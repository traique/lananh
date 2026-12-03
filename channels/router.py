"""Authenticated HTTP bridge used by the local zca-js process."""

import base64
import binascii
import dataclasses
import functools
import hmac
import ipaddress
import logging
import os
import time
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, ValidationError

import messages as messages_module
from channels import (
    facebook_intake,
    facebook_repository,
    telegram_groups,
    zalo_repository,
    zalo_session,
    zalo_users,
)
from channels.contracts import (
    ZaloGroupConfig,
    ZaloFacebookPostRequest,
    ZaloGroupMessageRequest,
    ZaloMessageRequest,
    ZaloMessageResponse,
    ZaloOutboxItem,
)
from channels.facebook_commands import maybe_handle_facebook_command
from channels.group_commands import maybe_handle_group_command
from channels.zalo_text import to_plain_text, zalo_rich_chunks
from ai.timeouts import turn_deadline
from core import alerts, idempotency, trace
from services import channel_dispatch, reply_audience, turn_control, usage_quota, voice_reply
from services.channel_chat_service import handle_channel_text, split_for_zalo
from services.channel_image_service import MAX_ZALO_IMAGE_BYTES, handle_channel_image
from services.concurrency import (
    TurnCancelled,
    assistant_turn,
    cancel_turn,
    channel_message_turn,
    run_cancellable,
)
from services.reminder_delivery import NotificationTarget, notification_target

logger = logging.getLogger(__name__)

# Bridge chỉ dành cho zalo-gateway chạy CÙNG container (gọi qua loopback). Trên
# Render cổng web là public nên ngoài bridge secret còn chặn theo địa chỉ gọi tới.
_DEFAULT_ALLOWED_HOSTS = "127.0.0.1,::1"
# Request đi qua proxy (Render, Cloudflare...) luôn mang 1 trong các header này;
# gateway gọi thẳng loopback thì không. Chặn cả khi uvicorn tin proxy
# (FORWARDED_ALLOW_IPS) và đã đổi client.host thành IP do header khai báo.
_FORWARDED_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip")
_REJECT_LOG_INTERVAL_SEC = 60.0
_last_reject_log = 0.0


@functools.lru_cache(maxsize=8)
def _parse_allowed_hosts(raw: str) -> tuple[tuple, frozenset[str]]:
    """Tách danh sách (vd "127.0.0.1,::1,10.0.0.0/8,testclient") thành mạng IP + tên host."""
    networks, names = [], set()
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            networks.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            names.add(item.lower())
    return tuple(networks), frozenset(names)


def _host_allowed(host: str | None) -> bool:
    if not host:
        return False
    raw = os.getenv("ZALO_BRIDGE_ALLOWED_HOSTS", "").strip() or _DEFAULT_ALLOWED_HOSTS
    networks, names = _parse_allowed_hosts(raw)
    if host.lower() in names:
        return True
    try:
        addr = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    # Socket dual-stack báo IPv4 dạng "::ffff:127.0.0.1".
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return any(addr in network for network in networks)


def _env_flag(name: str) -> bool:
    """Cờ mặc định TẮT; đặt biến = 1/true để bật."""
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _reject_caller(host: str | None, reason: str) -> None:
    global _last_reject_log
    now = time.monotonic()
    # Bot dò quét có thể gọi liên tục: log tối đa 1 dòng/phút.
    if now - _last_reject_log >= _REJECT_LOG_INTERVAL_SEC:
        _last_reject_log = now
        logger.warning("Chặn request /internal/zalo từ %s (%s).", host or "?", reason)
    raise HTTPException(403, "Forbidden")


async def _require_local_caller(request: Request) -> None:
    host = request.client.host if request.client else None
    if not _host_allowed(host):
        _reject_caller(host, "địa chỉ ngoài ZALO_BRIDGE_ALLOWED_HOSTS")
    if not _env_flag("ZALO_BRIDGE_ALLOW_FORWARDED") and any(
        name in request.headers for name in _FORWARDED_HEADERS
    ):
        _reject_caller(host, "request đi qua proxy")


router = APIRouter(
    prefix="/internal/zalo",
    tags=["zalo-internal"],
    dependencies=[Depends(_require_local_caller)],
)


class SessionPayload(BaseModel):
    cookie: list | dict
    imei: str
    userAgent: str
    accountId: str


class ControllerPayload(BaseModel):
    controllerId: str


class OutboxFailurePayload(BaseModel):
    error: str = ""
    chunks_sent: int = Field(default=0, ge=0)


class GatewayStatePayload(BaseModel):
    account_id: str = ""
    state: str = Field(pattern=r"^(connected|reconnecting|closed|login_required|send_failed)$")
    detail: str = Field(default="", max_length=300)


# Trạng thái gateway lần cuối đã báo chủ bot - chỉ báo khi ĐỔI trạng thái (hoặc
# send_failed mới) để một đợt mất kết nối dài không thành hàng loạt tin.
_last_reported_gateway_state: dict[str, str] = {}
_GATEWAY_STATE_TEXT = {
    "closed": "⚠️ Zalo gateway mất kết nối ({detail}). Đang tự kết nối lại từ session đã lưu.",
    "connected": "✅ Zalo gateway đã kết nối lại ({detail}).",
    "login_required": "🚨 Zalo gateway không kết nối lại được ({detail}). Dùng /zalo để đăng nhập lại.",
    "send_failed": "⚠️ Zalo gateway không gửi được trả lời ({detail}).",
}


def gateway_state_alert_text(account_id: str, state: str, detail: str) -> str | None:
    """Text cảnh báo cho chủ bot, hoặc None nếu không cần báo (trạng thái lặp,
    reconnecting, hoặc 'connected' khi trước đó chưa từng báo mất kết nối)."""
    previous = _last_reported_gateway_state.get(account_id)
    if state == "reconnecting":
        return None
    if state == "connected" and previous not in ("closed", "login_required"):
        _last_reported_gateway_state[account_id] = state
        return None
    if state == previous and state != "send_failed":
        return None
    _last_reported_gateway_state[account_id] = state
    template = _GATEWAY_STATE_TEXT.get(state)
    if template is None:
        return None
    return template.format(detail=detail or "không rõ")


def _secret():
    return os.getenv("ZALO_BRIDGE_SECRET", "").strip()


def _auth(value):
    expected = _secret()
    if not expected:
        raise HTTPException(503, "Zalo bridge is not configured")
    # So sánh bytes: header non-ASCII không làm compare_digest TypeError (500 thay vì 403).
    if not value or not hmac.compare_digest(str(value).encode(), expected.encode()):
        raise HTTPException(403, "Forbidden")


def _controller_env():
    return os.getenv("ZALO_CONTROLLER_ID", "").strip()


async def _controller():
    return _controller_env() or await zalo_session.load_controller()


async def _auth_sender(secret, sender):
    """Tương thích ngược: chỉ check bridge secret (KHÔNG còn yêu cầu
    sender == controller). Kể từ khi hỗ trợ nhiều Zalo user (channels/zalo_users.py),
    việc "sender này có được phép nói chuyện với bot không" chuyển hẳn sang
    zalo_users.resolve() bên trong từng endpoint - vì mỗi endpoint cần xử lý
    khác nhau khi chưa pair (im lặng + báo owner) so với khi bị khoá."""
    _auth(secret)


def _zalo_chunks(outputs: list[str]) -> list[str]:
    """Zalo không render markdown, lọc sạch trước khi cắt tin."""
    return [chunk for message in outputs for chunk in split_for_zalo(to_plain_text(message))]


@router.post("/gateway-state", status_code=204)
async def gateway_state(
    payload: GatewayStatePayload,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    """Gateway Node báo mất kết nối/kết nối lại/không gửi được tin - trước đây
    listener đóng chỉ set api=null, outbox/reminder/digest ứ đọng im lặng tới
    khi chủ bot gõ /zalo."""
    _auth(x_zalo_bridge_secret)
    logger.info(
        "Zalo gateway state=%s account=%s detail=%s",
        payload.state,
        payload.account_id,
        payload.detail,
    )
    text = gateway_state_alert_text(payload.account_id, payload.state, payload.detail)
    if text:
        # Mất/có lại kết nối gateway: gửi ngay (giữ đúng thứ tự mất -> có lại); lỗi gửi
        # 1 tin trả lời là cảnh báo nhẹ, được gom (services/notify_hub.py).
        alerts.send(text, urgent=payload.state != "send_failed")
    return Response(status_code=204)


@router.get("/session")
async def get_session(x_zalo_bridge_secret: str | None = Header(default=None)):
    _auth(x_zalo_bridge_secret)
    return await zalo_session.load_session() or {}


@router.put("/session", status_code=204)
async def put_session(
    payload: SessionPayload,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    _auth(x_zalo_bridge_secret)
    await zalo_session.save_session(payload.model_dump())
    return Response(status_code=204)


@router.delete("/session", status_code=204)
async def delete_session(x_zalo_bridge_secret: str | None = Header(default=None)):
    _auth(x_zalo_bridge_secret)
    await zalo_session.clear_session()
    return Response(status_code=204)


@router.get("/controller")
async def get_controller(x_zalo_bridge_secret: str | None = Header(default=None)):
    _auth(x_zalo_bridge_secret)
    return {"controllerId": await _controller()}


@router.put("/controller", status_code=204)
async def put_controller(
    payload: ControllerPayload,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    _auth(x_zalo_bridge_secret)
    if not payload.controllerId.strip():
        raise HTTPException(400, "Missing controllerId")
    await zalo_session.save_controller(payload.controllerId)
    # Người ghép đôi qua flow "/pair <mã>" (gateway) luôn trở thành ADMIN ĐẦU
    # TIÊN trong bảng zalo_users - giữ nguyên trải nghiệm ghép đôi cũ (owner
    # lấy mã từ Telegram /zalo, gửi /pair <mã> cho Zalo B), chỉ khác là giờ
    # định danh này còn được lưu vào zalo_users để dùng chung cơ chế phân
    # quyền multi-user với những người pair sau (/zalopair, /zaloadmin).
    await zalo_users.pair_as_admin(payload.controllerId.strip())
    return Response(status_code=204)


@router.delete("/controller", status_code=204)
async def delete_controller(x_zalo_bridge_secret: str | None = Header(default=None)):
    _auth(x_zalo_bridge_secret)
    await zalo_session.clear_controller()
    return Response(status_code=204)


@router.post("/message", response_model=ZaloMessageResponse)
async def receive(
    payload: ZaloMessageRequest,
    x_zalo_bridge_secret: str | None = Header(default=None),
    # FastAPI tiêm Request; test gọi thẳng hàm thì None (bỏ qua bước gửi bù).
    request: Request = None,  # type: ignore[assignment]
):
    await _auth_sender(x_zalo_bridge_secret, payload.sender_id)
    async with channel_message_turn(payload.account_id, payload.message_id, "text"):
        with notification_target(
            NotificationTarget(
                "zalo",
                payload.conversation_id,
                payload.account_id,
                event_key=f"zalo:{payload.account_id}:{payload.message_id}",
            )
        ):
            response = await _receive_text(payload)
    await _deliver_if_gateway_gave_up(request, payload, response)
    return response


async def _deliver_if_gateway_gave_up(
    request: Request | None, payload: ZaloMessageRequest, response: ZaloMessageResponse
) -> None:
    """Gateway chờ 1 lượt tối đa BRIDGE_TIMEOUT_MS (240 s) rồi báo lỗi cho người dùng;
    thời gian chờ khoá lượt (assistant_turn) CỘNG hạn chót AI có thể vượt mức đó. Khi đã
    có câu trả lời mà gateway đã ngắt kết nối thì gửi bù qua outbox thay vì bỏ mất (gateway
    vẫn nhận bản cache idempotency nếu hỏi lại đúng message_id). Outbox chỉ chở chữ: câu
    trả lời có ảnh/tin thoại thì gửi chữ kèm 1 dòng báo phần đó không gửi bù được (câu
    trả lời CHỈ có ảnh/tin thoại vẫn có dòng báo này, không im lặng)."""
    has_media = bool(response.image_b64) or response.voice is not None
    if request is None or not (response.messages or has_media):
        return
    try:
        gave_up = await request.is_disconnected()
    except Exception:
        return
    if not gave_up:
        return
    chunks = [chunk for chunk in response.messages if chunk]
    if has_media:
        chunks.append(messages_module.ZALO_LATE_MEDIA_NOTE)
    if not chunks:
        return
    chunks[0] = f"{messages_module.ZALO_LATE_REPLY_PREFIX}\n{chunks[0]}"
    try:
        for chunk in chunks:
            await zalo_repository.enqueue_outbox(payload.account_id, payload.conversation_id, chunk)
    except Exception:
        logger.warning(
            "Không gửi bù được câu trả lời tin Zalo %s qua outbox.",
            payload.message_id,
            exc_info=True,
        )
        return
    logger.info(
        "Gateway đã thôi chờ tin Zalo %s: gửi bù %d đoạn trả lời qua outbox.",
        payload.message_id,
        len(chunks),
    )


async def _is_controller(external_id: str) -> bool:
    """Người gửi là tài khoản Zalo của chủ bot (controller ghép đôi qua /pair) -
    KHÁC role admin: /zaloadmin cấp được admin cho người khác."""
    controller = await _controller()
    return bool(controller) and external_id == controller


def _audience(zalo_user: zalo_users.ZaloUser, sender_id: str) -> reply_audience.ReplyAudience:
    """Người nhận của lượt (services/reply_audience.py): cách gọi riêng chủ bot
    đặt cho người này (/zalopair <id> <tên> chị) và cách kiểm (lười) có phải
    chủ bot không - chỉ chủ bot thấy chi tiết lỗi kỹ thuật, nhãn ⚙️ API."""
    return reply_audience.ReplyAudience(
        address_form=getattr(zalo_user, "address_form", None),
        owner_check=functools.partial(_is_controller, sender_id),
    )


def media_turn(account_id: str, message_id: str, zalo_user: zalo_users.ZaloUser):
    """Mã lượt (core/trace.py) cho route ảnh/thoại/file Zalo - cùng dạng event_key
    "zalo:<account>:<message_id>" như tin chữ (services/channel_dispatch.py)."""
    return trace.turn(
        f"zalo:{account_id}:{message_id}",
        channel="zalo",
        user_kind="admin" if zalo_user.is_admin else "member",
    )


async def media_quota_gate(
    zalo_user: zalo_users.ZaloUser, account_id: str, message_id: str, kind: str
) -> tuple[ZaloMessageResponse | None, usage_quota.Decision]:
    """Quota ngày của thành viên cho ảnh/tin thoại/tài liệu (services/usage_quota.py):
    như tin chữ - SAU kiểm cache idempotency, TRƯỚC khoá lượt. (None, quyết định) =
    cho qua (chạy lượt trong usage_quota.scope); bị chặn thì trả (và cache) câu báo
    hết lượt hoặc phản hồi rỗng."""
    if not usage_quota.applies("zalo", zalo_user.is_admin):
        return None, usage_quota.ALLOW
    cached = await idempotency.get_zalo_response(account_id, message_id, kind)
    if cached is not None:
        return ZaloMessageResponse.model_validate(cached), usage_quota.ALLOW
    decision = await usage_quota.check(
        zalo_user.internal_user_id,
        channel="zalo",
        is_admin=zalo_user.is_admin,
        address_form=getattr(zalo_user, "address_form", None),
    )
    if decision.allowed:
        return None, decision
    response = ZaloMessageResponse(
        messages=[decision.notice] if decision.notice else [], provider=None
    )
    try:
        await idempotency.save_zalo_response(account_id, message_id, kind, response.model_dump())
    except Exception:
        logger.warning("Không lưu được cache câu báo hết lượt (%s/%s).", kind, message_id)
    return response, decision


def _chat_for(zalo_user: zalo_users.ZaloUser, sender_id: str):
    """handle_channel_text chạy trong ngữ cảnh người nhận của zalo_user. Tra tên
    module-level lúc gọi để test monkeypatch ``router.handle_channel_text`` vẫn có
    hiệu lực."""

    async def chat(user_id: int, text: str, is_admin: bool = True, quote_text: str | None = None):
        with reply_audience.use(_audience(zalo_user, sender_id)), turn_deadline():
            if quote_text:
                result = await handle_channel_text(user_id, text, is_admin, quote_text=quote_text)
            else:
                result = await handle_channel_text(user_id, text, is_admin)
            return await _with_voice(user_id, text, result, is_admin)

    return chat


async def _with_voice(user_id: int, text: str, result, is_admin: bool):
    """Kèm tin thoại /noi (services/voice_reply.py) cho câu trả lời trò chuyện - không
    đọc lệnh "/", tin cổ phiếu, ảnh. Trong CÙNG hạn chót của lượt; lỗi -> chỉ chữ."""
    if (
        not result.messages
        or text.lstrip().startswith("/")
        or result.market
        or result.image_b64
        or result.image_url
    ):
        return result
    voice = await voice_reply.zalo_voice(
        user_id, voice_reply.speakable_reply(list(result.messages)), is_admin=is_admin
    )
    return dataclasses.replace(result, voice=voice) if voice else result


async def _receive_text(payload: ZaloMessageRequest) -> ZaloMessageResponse:
    zalo_user = await zalo_users.resolve(payload.sender_id)
    if zalo_user is None:
        # Người lạ CHƯA pair: im lặng với sender (không lộ ra là bot chưa
        # cấu hình xong), chỉ âm thầm báo owner Telegram. KHÔNG cache
        # response rỗng - nếu owner pair xong rồi người này nhắn lại
        # (message_id mới) vẫn xử lý bình thường như mọi tin nhắn khác.
        # paired=False: gateway quên người này (vd vừa bị /zaloxoa) - thôi gửi
        # typing/"đã xem"/câu báo bận cho họ.
        cached = await idempotency.get_zalo_response(payload.account_id, payload.message_id, "text")
        if cached is not None:
            return ZaloMessageResponse.model_validate(cached).model_copy(update={"paired": False})
        zalo_users.notify_unpaired(payload.sender_id, payload.sender_name)
        return ZaloMessageResponse(messages=[], provider=None, paired=False)
    response = await _receive_paired_text(payload, zalo_user)
    # Đã pair (kể cả bị khoá, /huy huỷ xong trả rỗng, hết lượt im lặng): gateway nhớ.
    return response.model_copy(update={"paired": True})


async def _receive_paired_text(
    payload: ZaloMessageRequest, zalo_user: zalo_users.ZaloUser
) -> ZaloMessageResponse:
    if not zalo_user.is_active:
        return ZaloMessageResponse(messages=[messages_module.ZALO_LOCKED_REPLY], provider=None)
    audience = _audience(zalo_user, payload.sender_id)
    turn_key = f"zalo:{zalo_user.internal_user_id}"
    if turn_control.is_cancel(payload.text):
        # /huy: gateway gửi NGOÀI hàng đợi theo người gửi; huỷ phần việc AI đang
        # chạy của CHÍNH người này mà không lấy khoá lượt. Lượt bị huỷ tự trả lời
        # "em dừng rồi" qua response của nó.
        with reply_audience.use(audience):
            if cancel_turn(turn_key):
                return ZaloMessageResponse(messages=[], provider=None)
            text = await turn_control.nothing_to_cancel_for(zalo_user.internal_user_id)
        return ZaloMessageResponse(messages=[text], provider=None)

    # user_id RIÊNG cho từng external_id (zalo_user.internal_user_id) - KHÔNG
    # dùng config.ALLOWED_USER_ID, để cách ly hoàn toàn ngữ cảnh chat/trí nhớ
    # giữa từng người nhắn Zalo và giữa họ với chủ bot Telegram. Xem docstring
    # channels/zalo_users.py. Chuỗi cache -> /fb_* -> khoá lượt -> lệnh nhóm ->
    # chat dùng chung với Zoom (services/channel_dispatch.py).
    with reply_audience.use(audience):  # câu "em dừng rồi" theo cách gọi riêng
        payload_dict = await channel_dispatch.dispatch(
            channel_dispatch.DispatchRequest(
                account_id=payload.account_id,
                event_id=payload.message_id,
                cache_kind="text",
                user_id=zalo_user.internal_user_id,
                is_admin=zalo_user.is_admin,
                channel="zalo",
                text=payload.text,
                turn_key=turn_key,
                command_account_id=payload.account_id,
                quote_text=payload.quote_text,
            ),
            channel_dispatch.DispatchHandlers(
                chat=_chat_for(zalo_user, payload.sender_id),
                get_cached=idempotency.get_zalo_response,
                save_cached=idempotency.save_zalo_response,
                facebook=maybe_handle_facebook_command,
                group=maybe_handle_group_command,
                telegram=telegram_groups.maybe_handle_for,
                chunk=_zalo_chunks,
                rich_chunk=zalo_rich_chunks,
                turn=assistant_turn,
            ),
        )
    return ZaloMessageResponse.model_validate(payload_dict)


@router.post("/image-prompt", response_model=ZaloMessageResponse)
async def image_prompt(
    request: Request,
    x_zalo_bridge_secret: str | None = Header(default=None),
    x_zalo_sender_id: str = Header(),
    x_zalo_message_id: str = Header(),
    x_zalo_caption: str = Header(default=""),
    x_zalo_account_id: str = Header(default="zalo-bot"),
):
    await _auth_sender(x_zalo_bridge_secret, x_zalo_sender_id)
    try:
        size = int(request.headers.get("content-length", "0") or 0)
    except ValueError as exc:
        raise HTTPException(400, "Invalid Content-Length") from exc
    if size > MAX_ZALO_IMAGE_BYTES:
        raise HTTPException(413, "Image too large")
    body = await request.body()
    if len(body) > MAX_ZALO_IMAGE_BYTES:
        raise HTTPException(413, "Image too large")

    zalo_user = await zalo_users.resolve(x_zalo_sender_id)
    if zalo_user is None:
        zalo_users.notify_unpaired(x_zalo_sender_id)
        # paired=False: gateway quên người này (như /message).
        return ZaloMessageResponse(messages=[], provider=None, paired=False)
    if not zalo_user.is_active:
        return ZaloMessageResponse(
            messages=[messages_module.ZALO_LOCKED_REPLY], provider=None, paired=True
        )

    blocked, decision = await media_quota_gate(
        zalo_user, x_zalo_account_id, x_zalo_message_id, "image-prompt"
    )
    if blocked is not None:
        return blocked
    with (
        media_turn(x_zalo_account_id, x_zalo_message_id, zalo_user),
        usage_quota.scope(decision, zalo_user.internal_user_id),
    ):
        return await _image_prompt_turn(
            request,
            body,
            zalo_user,
            x_zalo_sender_id,
            x_zalo_message_id,
            x_zalo_caption,
            x_zalo_account_id,
        )


async def _image_prompt_turn(
    request: Request,
    body: bytes,
    zalo_user: zalo_users.ZaloUser,
    x_zalo_sender_id: str,
    x_zalo_message_id: str,
    x_zalo_caption: str,
    x_zalo_account_id: str,
) -> ZaloMessageResponse:
    async with assistant_turn(f"zalo:{zalo_user.internal_user_id}"):
        cached = await idempotency.get_zalo_response(
            x_zalo_account_id,
            x_zalo_message_id,
            "image-prompt",
        )
        if cached is not None:
            return ZaloMessageResponse.model_validate(cached)
        with reply_audience.use(_audience(zalo_user, x_zalo_sender_id)):
            try:
                messages, provider = await run_cancellable(
                    f"zalo:{zalo_user.internal_user_id}",
                    lambda: handle_channel_image(
                        zalo_user.internal_user_id,
                        body,
                        request.headers.get("content-type", ""),
                        unquote(x_zalo_caption)[:500],
                        x_zalo_message_id,
                    ),
                )
            except TurnCancelled:
                messages = [await turn_control.cancelled_text_for(zalo_user.internal_user_id)]
                provider = None
        response = ZaloMessageResponse(
            messages=_zalo_chunks(messages),
            provider=provider,
        )
        await idempotency.save_zalo_response(
            x_zalo_account_id,
            x_zalo_message_id,
            "image-prompt",
            response.model_dump(),
        )
        return response


@router.get("/facebook-groups/{account_id}", response_model=list[ZaloGroupConfig])
async def facebook_groups(
    account_id: str,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    _auth(x_zalo_bridge_secret)
    return [
        ZaloGroupConfig(group_id=group_id, alias=alias)
        for group_id, alias in await facebook_repository.list_groups(account_id)
    ]


@router.get("/groups/{account_id}", response_model=list[ZaloGroupConfig])
async def groups(
    account_id: str,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    _auth(x_zalo_bridge_secret)
    return [
        ZaloGroupConfig(group_id=group_id, alias=alias)
        for group_id, alias in await zalo_repository.list_groups(account_id)
    ]


@router.get("/known-senders/{account_id}")
async def known_senders(
    account_id: str,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    """Id Zalo đã pair và đang hoạt động (admin trước, tối đa 500 - khớp MAX_KNOWN_SENDERS
    của zalo-gateway/src/bridge.ts) để gateway nhận ra người quen ngay sau khi khởi động
    lại: Python sập lúc đó thì họ nhận câu báo sự cố thay vì im lặng. Chỉ đọc.
    ``account_id`` giữ cho đối xứng với /groups: pairing (bảng zalo_users) dùng chung cho
    đúng 1 bot Zalo, không tách theo tài khoản."""
    _auth(x_zalo_bridge_secret)
    users = await zalo_users.list_users()
    return {"sender_ids": [user.external_id for user in users if user.is_active][:500]}


@router.post("/group-message", status_code=204)
async def group_message(
    payload: ZaloGroupMessageRequest,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    _auth(x_zalo_bridge_secret)
    await zalo_repository.save_group_message(
        account_id=payload.account_id,
        group_id=payload.group_id,
        message_id=payload.message_id,
        sender_id=payload.sender_id,
        sender_name=payload.sender_name,
        text=payload.text,
        sent_at_ms=payload.sent_at_ms,
        quote_text=payload.quote_text,
        sender_role=payload.sender_role,
    )
    return Response(status_code=204)


# Bài Facebook: tối đa 10 ảnh, mỗi ảnh <= ZALO_IMAGE_MAX_BYTES, tổng <= 16 MiB.
_FACEBOOK_MAX_MEDIA = 10
_FACEBOOK_MEDIA_TOTAL_BYTES = 16 * 1024 * 1024
_FACEBOOK_IMAGE_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})


def _max_image_bytes() -> int:
    try:
        return int(os.getenv("ZALO_IMAGE_MAX_BYTES", str(8 * 1024 * 1024)))
    except ValueError:
        return 8 * 1024 * 1024


def _decode_facebook_media(payload: ZaloFacebookPostRequest) -> list[tuple[str, bytes]]:
    """Ảnh base64 của bài (đường JSON cũ) -> bytes, kiểm trần từng ảnh và tổng (400/413)."""
    media: list[tuple[str, bytes]] = []
    total_bytes = 0
    max_image_bytes = _max_image_bytes()
    for item in payload.media:
        try:
            body = base64.b64decode(item.data_b64, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise HTTPException(400, "Invalid image base64") from exc
        if not body or len(body) > max_image_bytes:
            raise HTTPException(413, "Image too large")
        total_bytes += len(body)
        if total_bytes > _FACEBOOK_MEDIA_TOTAL_BYTES:
            raise HTTPException(413, "Media payload too large")
        media.append((item.mime_type, body))
    return media


async def _read_form_media(items: list) -> list[tuple[str, bytes]]:
    """Các phần "media" nhị phân của bài multipart -> (mime, bytes), cùng trần như JSON."""
    media: list[tuple[str, bytes]] = []
    total_bytes = 0
    max_image_bytes = _max_image_bytes()
    for item in items:
        if isinstance(item, str) or not hasattr(item, "read"):
            raise HTTPException(400, "Invalid media part")
        mime = (item.content_type or "").split(";", 1)[0].strip().lower()
        if mime not in _FACEBOOK_IMAGE_TYPES:
            raise HTTPException(400, "Unsupported image type")
        body = await item.read(max_image_bytes + 1)
        if not body or len(body) > max_image_bytes:
            raise HTTPException(413, "Image too large")
        total_bytes += len(body)
        if total_bytes > _FACEBOOK_MEDIA_TOTAL_BYTES:
            raise HTTPException(413, "Media payload too large")
        media.append((mime, body))
    return media


async def _ingest_facebook_post(
    payload: ZaloFacebookPostRequest, media: list[tuple[str, bytes]]
) -> Response:
    if not payload.text.strip() and not media:
        raise HTTPException(400, "Empty Facebook post")
    await facebook_intake.ingest(
        facebook_intake.IncomingPost(
            account_id=payload.account_id,
            group_id=payload.group_id,
            sender_id=payload.sender_id,
            sender_name=payload.sender_name,
            message_ids=payload.message_ids,
            text=payload.text,
        ),
        media,
    )
    return Response(status_code=204)


@router.post("/facebook-group-post", status_code=204)
async def facebook_group_post(
    payload: ZaloFacebookPostRequest,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    """Bài đã gộp (ảnh + chữ cùng người gửi) từ nhóm nguồn Facebook, ảnh base64 trong
    JSON (gateway cũ; gateway hiện tại dùng /facebook-group-post-multipart). Lọc, chống
    trùng giữa các nhóm và ghi hàng chờ ở channels/facebook_intake.py; AI viết lại + gửi
    xem trước chạy nền. Bài bị lọc/trùng vẫn trả 204: gateway thử lại bài lỗi (4xx: 1 lần
    rồi bỏ, 5xx/mạng: backoff có giới hạn), không được thử lại bài bị lọc mãi."""
    _auth(x_zalo_bridge_secret)
    media = _decode_facebook_media(payload)
    payload.media.clear()  # bản base64 không còn cần, nhả RAM sớm
    return await _ingest_facebook_post(payload, media)


@router.post("/facebook-group-post-multipart", status_code=204)
async def facebook_group_post_multipart(
    request: Request,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    """Như /facebook-group-post nhưng gửi multipart: phần "meta" là JSON các trường của
    ZaloFacebookPostRequest (không có media), mỗi ảnh là 1 phần "media" nhị phân - không
    còn base64 (đỡ ~2,7 lần dung lượng ảnh trên heap gateway và 1 lần giải mã ở đây)."""
    _auth(x_zalo_bridge_secret)
    form = await request.form(max_files=_FACEBOOK_MAX_MEDIA, max_fields=2)
    try:
        meta = form.get("meta")
        if not isinstance(meta, str):
            raise HTTPException(400, "Missing meta")
        try:
            payload = ZaloFacebookPostRequest.model_validate_json(meta)
        except ValidationError as exc:
            raise HTTPException(422, "Invalid Facebook post meta") from exc
        media = await _read_form_media(form.getlist("media"))
    finally:
        await form.close()
    return await _ingest_facebook_post(payload, media)


@router.get("/outbox/{account_id}/{recipient_id}", response_model=list[ZaloOutboxItem])
async def outbox(
    account_id: str,
    recipient_id: str,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    _auth(x_zalo_bridge_secret)
    return [
        ZaloOutboxItem(id=row["id"], content=row["content"])
        for row in await zalo_repository.get_pending_outbox(account_id, recipient_id)
    ]


@router.post("/outbox/{item_id}/ack", status_code=204)
async def ack(
    item_id: int,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    _auth(x_zalo_bridge_secret)
    await zalo_repository.mark_outbox_sent(item_id)
    return Response(status_code=204)


@router.post("/outbox/{item_id}/failed")
async def outbox_failed(
    item_id: int,
    payload: OutboxFailurePayload,
    x_zalo_bridge_secret: str | None = Header(default=None),
):
    """Gateway báo gửi 1 tin outbox lỗi (sau khi đã gửi được ``chunks_sent`` đoạn).

    Tin được hẹn thử lại theo backoff; quá ZALO_OUTBOX_MAX_ATTEMPTS lần thì bỏ
    cuộc và báo chủ bot 1 lần, các tin phía sau không bị chặn."""
    _auth(x_zalo_bridge_secret)
    error = " ".join(payload.error.split())[: zalo_repository.OUTBOX_ERROR_MAX_CHARS]
    error = error or "lỗi không rõ"
    row = await zalo_repository.mark_outbox_failed(item_id, error, payload.chunks_sent)
    if row is None:
        return {"status": "ignored"}
    if row["failed"]:
        logger.warning(
            "Bỏ cuộc tin Zalo outbox #%s tới %s sau %s lần lỗi: %s",
            item_id,
            row["recipient_id"],
            row["attempts"],
            error,
        )
        alerts.send(
            messages_module.ZALO_OUTBOX_FAILED_ALERT.format(
                item_id=item_id,
                recipient=row["recipient_id"],
                attempts=row["attempts"],
                error=error[:200],
            )
        )
        return {"status": "failed", "attempts": row["attempts"]}
    logger.info("Tin Zalo outbox #%s lỗi lần %s, sẽ thử lại: %s", item_id, row["attempts"], error)
    return {"status": "retry", "attempts": row["attempts"]}


@router.get("/outbox/{account_id}")
async def account_outbox(account_id: str, x_zalo_bridge_secret: str | None = Header(default=None)):
    _auth(x_zalo_bridge_secret)
    return [dict(row) for row in await zalo_repository.get_account_outbox(account_id)]
