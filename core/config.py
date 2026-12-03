import logging
import os
import re
from pathlib import Path

import jinja2
import yaml
from dotenv import load_dotenv

from core import address

load_dotenv()

logger = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()


def _parse_allowed_user_id(raw: str) -> int:
    """Parse ALLOWED_USER_ID thành int.

    Không dùng str.isdigit() vì hai lý do: ID âm (chat/group ID của Telegram
    có dạng -100...) bị coi là không hợp lệ nên bot báo "thiếu biến môi
    trường" thay vì báo giá trị sai; và isdigit() trả True cho ký tự số
    unicode như "²" trong khi int() lại ném ValueError, làm crash ngay lúc
    import module thay vì báo lỗi cấu hình tử tế.
    """
    if not raw:
        return 0
    try:
        return int(raw)
    except ValueError:
        logger.warning(
            "ALLOWED_USER_ID không phải số nguyên hợp lệ (nhận %r) — coi như chưa cấu hình.",
            raw,
        )
        return 0


_allowed_id_raw = os.getenv("ALLOWED_USER_ID", "0").strip()
ALLOWED_USER_ID = _parse_allowed_user_id(_allowed_id_raw)

# 9Router — gateway OpenAI-compatible dùng làm provider ĐẦU TIÊN của provider-chain
# (router9 -> api1 -> api2), thay cho cookie tài khoản Gemini cá nhân trước đây.
# Không rotate/hết hạn như cookie, chỉ cần 1 API key tĩnh.
ROUTER9_API_KEY = os.getenv("ROUTER9_API_KEY", "").strip()
ROUTER9_BASE_URL = os.getenv("ROUTER9_BASE_URL", "https://ninerouter-v2.onrender.com").strip()
ROUTER9_MODEL = os.getenv("ROUTER9_MODEL", "gpt-4o-mini").strip()

# 2 API key cho provider-chain (router9 -> api1 -> api2). GOOGLE_AI_STUDIO_API_KEY
# (tên biến cũ) vẫn được đọc để tương thích ngược, coi như alias của _1 nếu
# GOOGLE_AI_STUDIO_API_KEY_1 chưa được set riêng.
GOOGLE_AI_STUDIO_API_KEY_1 = (
    os.getenv("GOOGLE_AI_STUDIO_API_KEY_1", "").strip()
    or os.getenv("GOOGLE_AI_STUDIO_API_KEY", "").strip()
    or None
)
GOOGLE_AI_STUDIO_API_KEY_2 = os.getenv("GOOGLE_AI_STUDIO_API_KEY_2", "").strip() or None
# Alias giữ tương thích ngược cho code/tài liệu cũ còn tham chiếu tên này.
GOOGLE_AI_STUDIO_API_KEY = GOOGLE_AI_STUDIO_API_KEY_1
GOOGLE_AI_STUDIO_MODEL = os.getenv("GOOGLE_AI_STUDIO_MODEL", "gemini-3.5-flash-lite").strip()


def _thinking_budget(raw: str) -> int | None:
    value = (raw or "").strip()
    if not value:
        return None
    try:
        return max(-1, int(value))
    except ValueError:
        logger.warning("GEMINI_CHAT_THINKING_BUDGET=%r không phải số nguyên - bỏ qua.", raw)
        return None


# Token suy luận (thinking) tối đa của Gemini cho lượt CHAT: trống = mặc định của model;
# 0 = tắt suy luận (nhanh, đỡ quota); -1 = model tự quyết. Lượt JSON/tiện ích (router
# tool, trích trí nhớ, việc phụ ngắn) luôn 0. Model từ chối tham số thì tự bỏ.
GEMINI_CHAT_THINKING_BUDGET = _thinking_budget(os.getenv("GEMINI_CHAT_THINKING_BUDGET", ""))

HAS_ANY_AI_STUDIO_KEY = bool(GOOGLE_AI_STUDIO_API_KEY_1 or GOOGLE_AI_STUDIO_API_KEY_2)


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        return int(raw)
    except ValueError:
        return default


# Timeout cho 1 lượt gọi 9Router (giữ tên biến ROUTER9_CALL_TIMEOUT_SEC; alias
# GEMINI_COOKIE_CALL_TIMEOUT_SEC cũ vẫn được đọc nếu ROUTER9_CALL_TIMEOUT_SEC
# chưa set riêng, để không phá cấu hình Render đã lưu sẵn từ trước).
# 120s (trước 45s): client luôn xin stream (xem openai_compatible.
# post_chat_completion) nên byte chảy liên tục, không còn bị proxy trung gian
# cắt 504; timeout này là chặn TỔNG thời gian 1 lượt gọi. 120s đủ rộng cho
# bước tổng hợp cuối /phantich nhưng vẫn giới hạn thời gian chờ khi 9Router
# gặp sự cố để provider-chain còn kịp fallback.
ROUTER9_CALL_TIMEOUT_SEC = _env_int(
    "ROUTER9_CALL_TIMEOUT_SEC",
    _env_int("GEMINI_COOKIE_CALL_TIMEOUT_SEC", 120),
)
ROUTER9_MAX_CONCURRENCY = _env_int("ROUTER9_MAX_CONCURRENCY", 4)
# 9Router tự tra web: gửi web_search_options (chuẩn OpenAI Chat Completions)
# tới model ROUTER9_WEB_SEARCH_MODEL (trống = model đang dùng cho chat). TẮT mặc
# định: tài liệu 9Router không mô tả web search trong /chat/completions, và
# gateway từng âm thầm bỏ qua `tools`. Khi bật, câu trả lời chỉ được tin là đã
# tra web nếu kèm annotations url_citation - không có thì coi như chưa tra.
ROUTER9_WEB_SEARCH = _env_bool("ROUTER9_WEB_SEARCH", False)
ROUTER9_WEB_SEARCH_MODEL = os.getenv("ROUTER9_WEB_SEARCH_MODEL", "").strip()

# Khoảng nghỉ (giây) giữa các lệnh gọi LLM liên tiếp trong 1 lượt phân tích
# (news -> bull -> bear -> manager -> tổng hợp cuối, xem stock/debate.py và
# stock/analysis.py::analyze_symbol) - giãn tải cho gateway 9Router.
ROUTER9_STEP_DELAY_SEC = _env_int("ROUTER9_STEP_DELAY_SEC", 3)

# Groq — gateway OpenAI-compatible, provider thứ 2 của provider-chain.
# (router9 -> groq -> openrouter -> api1 -> api2). GROQ_REALTIME_MODEL là model
# dùng khi cần Groq TỰ tra web (tool browser_search chạy phía server Groq) -
# xem GROQ_WEB_SEARCH bên dưới; built-in web search có thể phát sinh phí theo
# Groq. Danh mục model free đổi theo thời gian - xem README mục Provider-chain
# nếu model mặc định ngừng hoạt động.
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip()
# meta-llama/llama-4-scout-17b-16e-instruct (giá trị cũ) đã bị Groq khai tử
# (shutdown 17/07/2026, xem console.groq.com/docs/deprecations) - request sẽ
# lỗi 400/404 nếu còn dùng model đó. qwen/qwen3.6-27b hiện là model vision
# DUY NHẤT Groq liệt kê ở console.groq.com/docs/vision, miễn phí (free tier).
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.6-27b").strip()
# groq/compound và groq/compound-mini (giá trị mặc định cũ) đã bị Groq khai tử
# (shutdown 21/09/2026, console.groq.com/docs/deprecations) - mọi request lỗi.
# Thay bằng tool browser_search trên openai/gpt-oss-* (console.groq.com/docs/
# browser-search: hỗ trợ openai/gpt-oss-20b, gpt-oss-120b, gpt-oss-safeguard-20b).
# Render env còn lưu giá trị compound cũ thì tự đổi về mặc định mới (có log).
_GROQ_DEFAULT_REALTIME_MODEL = "openai/gpt-oss-120b"
_GROQ_DECOMMISSIONED_MODELS = {"groq/compound", "groq/compound-mini"}


def _normalize_groq_realtime_model(raw: str) -> str:
    value = (raw or "").strip()
    if not value:
        return _GROQ_DEFAULT_REALTIME_MODEL
    if value.lower() in _GROQ_DECOMMISSIONED_MODELS:
        logger.warning(
            "GROQ_REALTIME_MODEL=%s đã bị Groq khai tử - dùng %s (tool browser_search).",
            value,
            _GROQ_DEFAULT_REALTIME_MODEL,
        )
        return _GROQ_DEFAULT_REALTIME_MODEL
    return value


GROQ_REALTIME_MODEL = _normalize_groq_realtime_model(os.getenv("GROQ_REALTIME_MODEL", ""))
# Groq tự tra web (browser_search) cho câu cần thông tin mới khi Tavily tắt/lỗi/
# quá mỏng, và cho nhánh tra cứu bắt buộc (giá vàng, tỷ giá...). Chỉ có hiệu
# lực khi GROQ_REALTIME_MODEL là model openai/gpt-oss-*.
GROQ_WEB_SEARCH = _env_bool("GROQ_WEB_SEARCH", True)
GROQ_CALL_TIMEOUT_SEC = _env_int("GROQ_CALL_TIMEOUT_SEC", 30)
# GROQ_CALL_TIMEOUT_SEC chỉ là timeout từng pha của httpx (connect/đọc từng
# chunk) - với response stream nhỏ giọt nó không bao giờ hết hạn. Biến dưới
# chặn TỔNG thời gian 1 lượt gọi (kể cả chờ semaphore) để provider-chain
# chắc chắn chuyển tiếp được.
GROQ_TOTAL_TIMEOUT_SEC = _env_int("GROQ_TOTAL_TIMEOUT_SEC", 90)
GROQ_MAX_CONCURRENCY = _env_int("GROQ_MAX_CONCURRENCY", 4)
# Mức suy luận của gpt-oss trên Groq cho chat, JSON utility (router tool, trích trí
# nhớ) và tools /agent: Groq mặc định "medium" - token suy luận tính vào max_tokens
# và trần 8K token/phút, thêm độ trễ. "low" | "medium" | "high"; "off" = để Groq tự
# chọn. Chỉ gửi cho model openai/gpt-oss-* (model khác không nhận tham số này). Lượt
# tự tra web (browser_search) luôn "low" theo khuyến nghị của Groq.
_GROQ_REASONING_EFFORTS = {"low", "medium", "high"}


def _groq_reasoning_effort(raw: str) -> str:
    value = (raw or "").strip().lower()
    if value in ("", "off", "0", "none"):
        return ""
    if value not in _GROQ_REASONING_EFFORTS:
        logger.warning("GROQ_REASONING_EFFORT=%r không hợp lệ - dùng 'low'.", raw)
        return "low"
    return value


GROQ_REASONING_EFFORT = _groq_reasoning_effort(os.getenv("GROQ_REASONING_EFFORT", "low"))
# Groq Whisper (console.groq.com/docs/speech-to-text): chép lời tin nhắn thoại
# (services/voice_service.py), cùng GROQ_API_KEY nhưng bucket rate-limit audio
# riêng (cooldown "groq_stt", không khoá Groq chat). Nhận flac/mp3/mp4/m4a/ogg/
# wav/webm - KHÔNG nhận AAC thô (ADTS): định dạng đó chỉ đi Gemini.
GROQ_STT_MODEL = os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo").strip()

# OpenRouter — gateway OpenAI-compatible miễn phí, provider thứ 3 của
# provider-chain. Model mặc định có hậu tố ":free" (không tốn phí) - danh mục
# model free trên OpenRouter đổi theo thời gian, xem README nếu model mặc
# định ngừng hoạt động.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip()
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-3-super-120b-a12b:free").strip()
# google/gemma-4-31b-it:free (giá trị cũ) không phải tên model có thật trên
# OpenRouter (không khớp bất kỳ slug nào trong openrouter.ai/collections/free-models
# - mọi request sẽ trả 400 "model not found"). google/gemma-4-26b-a4b-it:free
# là model Gemma 4 free hiện có, hỗ trợ vision (ảnh + video) trên OpenRouter.
OPENROUTER_VISION_MODEL = os.getenv(
    "OPENROUTER_VISION_MODEL", "google/gemma-4-26b-a4b-it:free"
).strip()
OPENROUTER_CALL_TIMEOUT_SEC = _env_int("OPENROUTER_CALL_TIMEOUT_SEC", 30)
# Chặn tổng thời gian 1 lượt gọi OpenRouter - xem chú thích GROQ_TOTAL_TIMEOUT_SEC.
OPENROUTER_TOTAL_TIMEOUT_SEC = _env_int("OPENROUTER_TOTAL_TIMEOUT_SEC", 90)
OPENROUTER_MAX_CONCURRENCY = _env_int("OPENROUTER_MAX_CONCURRENCY", 4)
# OpenRouter tự tra web qua plugin "web" (openrouter.ai/docs/guides/features/
# web-search). TẮT mặc định: tra web TỐN CREDIT kể cả với model ":free" (Exa
# ~$0.007/request) - tài khoản không nạp credit sẽ lỗi. Bật khi đã nạp credit.
OPENROUTER_WEB_SEARCH = _env_bool("OPENROUTER_WEB_SEARCH", False)
# Đọc PDF qua OpenRouter (dự phòng sau Gemini, services/document_service.py):
# plugin file-parser với engine MIỄN PHÍ "cloudflare-ai" (openrouter.ai/docs/
# features/multimodal/pdfs). Không đặt engine thì OpenRouter tự dùng mistral-ocr
# TỐN TIỀN cho model không đọc PDF native - nên engine luôn được ghim; giá trị
# khác "cloudflare-ai" (mistral-ocr, native) bị coi như tắt. Rỗng = tắt hẳn.
OPENROUTER_PDF_ENGINE = os.getenv("OPENROUTER_PDF_ENGINE", "cloudflare-ai").strip().lower()

# Tavily — web search dùng làm grounding cho chat, bật/tắt qua lệnh
# /tavily on|off (ai/tavily_client.py: get_enabled()/set_enabled()), mặc định
# tắt. Không thuộc provider-chain (router9/groq/openrouter/api1/api2) - chỉ
# chèn kết quả search vào prompt trước khi gọi provider hiện hành.
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()
TAVILY_BASE_URL = os.getenv("TAVILY_BASE_URL", "https://api.tavily.com").strip()
TAVILY_CALL_TIMEOUT_SEC = _env_int("TAVILY_CALL_TIMEOUT_SEC", 20)

# Lọc link lạ trong câu trả lời chat (core/urls.py): link không có trong tin
# người dùng/dữ liệu tra cứu bị hiện dạng hxxps://ten[.]mien. "untrusted" (mặc
# định): chỉ lọc lượt có dữ liệu ngoài (Tavily, đọc trang...) trong prompt -
# đúng lượt có thể bị prompt injection; "all": lọc mọi lượt chat; "off": tắt.
# Lượt provider tự tra web (Google Search, browser_search) luôn lọc (trừ "off"):
# URL trích dẫn của provider là nguồn được phép; không có dữ liệu ngoài của bot
# trong prompt thì lọc lỏng - giữ link không query, chỉ vô hiệu link mang dữ liệu.
REPLY_URL_FILTER = os.getenv("REPLY_URL_FILTER", "untrusted").strip().lower() or "untrusted"

# Giới hạn số request đồng thời tới VCI trên toàn app (xem
# stock/providers.py::get_vnstock_semaphore(), tên cũ từ thời còn dùng vnstock -
# thư viện đã bỏ 16/11/2026) - tránh bắn hơn chục request
# song song cho 1 lượt phân tích khiến VCI rate-limit/chặn tạm thời, làm cả
# valuation lẫn khối ngoại đều rỗng cùng lúc.
VNSTOCK_MAX_CONCURRENCY = _env_int("VNSTOCK_MAX_CONCURRENCY", 3)

# Agnes AI (gateway bên thứ ba, tương thích OpenAI - xem ai/agnes_client.py) -
# dùng riêng cho lệnh /anh (tạo ảnh), KHÔNG thuộc provider-chain chat chính.
AGNES_API_KEY = os.getenv("AGNES_API_KEY", "").strip()
AGNES_BASE_URL = os.getenv("AGNES_BASE_URL", "https://apihub.agnes-ai.com/v1").strip()
AGNES_IMAGE_MODEL = os.getenv("AGNES_IMAGE_MODEL", "agnes-image-2.1-flash").strip()
AGNES_CALL_TIMEOUT_SEC = _env_int("AGNES_CALL_TIMEOUT_SEC", 90)
TAVILY_MAX_RESULTS = _env_int("TAVILY_MAX_RESULTS", 5)

# Web reader (đọc link/RSS bất kỳ cho /agent) - dùng Jina Reader (r.jina.ai,
# miễn phí, không cần key) để lấy text sạch từ 1 URL, và feedparser để đọc
# RSS/Atom. Xem services/web_reader.py.
WEB_READER_TIMEOUT_SEC = _env_int("WEB_READER_TIMEOUT_SEC", 20)
WEB_READER_MAX_CHARS = _env_int("WEB_READER_MAX_CHARS", 6000)
RSS_READER_MAX_ITEMS = _env_int("RSS_READER_MAX_ITEMS", 8)
# Trần số byte tải về cho 1 trang/feed (đọc dạng stream, dừng ngay khi vượt) -
# 1 link PDF/video vài chục MB không được phép nạp trọn vào RAM 512 MB.
WEB_READER_MAX_BYTES = max(64 * 1024, _env_int("WEB_READER_MAX_BYTES", 2 * 1024 * 1024))


# ─── Provider-chain (router9 -> groq -> openrouter -> api1 -> api2) + trí nhớ
# hội thoại ────────────────────────────────────────────────────────────────
# 9Router chết -> chuyển hẳn sang provider kế tiếp (không thử lại router9 mỗi
# tin, chỉ có background probe + /userouter9 + đổi env mới kích hoạt thử lại
# router9). Groq/OpenRouter/API hết quota (429) -> cooldown cố định rồi tự
# thử lại (xem ai/provider_state.py).
# Số LƯỢT hỏi-đáp gần nhất của phiên đưa vào prompt (mỗi lượt = 2 dòng lịch sử;
# trước đây là số DÒNG nên 8 chỉ còn ~4 lượt). prompt_budget vẫn cắt tin cũ nhất
# khi vượt ngân sách.
CHAT_HISTORY_TURNS = _env_int("CHAT_HISTORY_TURNS", 10)
CHAT_SESSION_TIMEOUT_SEC = _env_int("CHAT_SESSION_TIMEOUT_SEC", 21600)  # 6 giờ


def _env_temperature(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    try:
        value = float(raw) if raw else default
    except ValueError:
        logger.warning("%s=%r không phải số - dùng %s.", name, raw, default)
        value = default
    return max(0.0, min(2.0, value))


# Nhiệt độ lượt chat tự do (không dữ liệu tra cứu/tool/cổ phiếu - lượt đó dùng 0,55).
# 0,95 cũ làm Gemini flash-lite hay lẫn chữ Trung/Nhật/Hàn (lượt bị bộ lọc CJK bỏ,
# tốn thêm 1 provider); 0,8 vẫn giữ giọng tự nhiên.
CHAT_TEMPERATURE = _env_temperature("CHAT_TEMPERATURE", 0.8)
# Số dòng chat_messages giữ lại cho MỖI người (tin người dùng + câu trả lời,
# xoay vòng): đủ cho tool search_history ("hôm trước em nói gì về ...") mà vẫn có
# trần - mỗi thành viên Zalo cũng giữ chừng này dòng trên Supabase free 500 MB.
CHAT_MESSAGES_RETENTION_LIMIT = max(200, min(2000, _env_int("CHAT_MESSAGES_RETENTION_LIMIT", 1000)))
ROUTER9_PROBE_INTERVAL_SEC = _env_int(
    "ROUTER9_PROBE_INTERVAL_SEC", _env_int("COOKIE_PROBE_INTERVAL_SEC", 900)
)  # 15 phút
API_QUOTA_COOLDOWN_SEC = _env_int("API_QUOTA_COOLDOWN_SEC", 3600)  # 60 phút
# Hạn chót TỔNG cho 1 lượt trả lời qua provider-chain (mọi provider + lượt thử
# lại cộng dồn). Phải nhỏ hơn 240s - thời gian zalo-gateway chờ /message trước
# khi bỏ cuộc - để người dùng nhận được thông báo lỗi rõ ràng thay vì im lặng
# và slot MAX_CONCURRENT_TURNS được trả lại.
CHAT_TURN_TIMEOUT_SEC = max(30, min(230, _env_int("CHAT_TURN_TIMEOUT_SEC", 200)))
# Cập nhật trí nhớ dài hạn chạy NỀN sau mỗi lượt chat (ngoài hạn chót lượt):
# vẫn phải có trần riêng để 1 lượt gọi Gemini treo không giữ task mãi.
MEMORY_UPDATE_TIMEOUT_SEC = max(15, min(180, _env_int("MEMORY_UPDATE_TIMEOUT_SEC", 90)))
# /ragxuly dọn file dài theo từng phần, chạy nền ngoài khoá lượt chat; trần
# TỔNG cho cả file (trước đây chỉ có 180s/phần, file 50 phần = 2,5 giờ).
RAG_CLEAN_TOTAL_TIMEOUT_SEC = max(120, min(3600, _env_int("RAG_CLEAN_TOTAL_TIMEOUT_SEC", 900)))

# Webhook inbox (core/webhook_inbox.py): số lần thử tối đa cho 1 sự kiện
# Telegram/Zoom trước khi chuyển DEAD (ngừng thử, báo chủ bot 1 lần), và số
# ngày giữ dòng DEAD để tra cứu trước khi xoá.
WEBHOOK_MAX_ATTEMPTS = max(1, _env_int("WEBHOOK_MAX_ATTEMPTS", 8))
WEBHOOK_DEAD_RETENTION_DAYS = max(1, _env_int("WEBHOOK_DEAD_RETENTION_DAYS", 14))

# services/monitor_service.py::_monitor_loop() - chu kỳ kiểm tra "TOÀN BỘ
# provider trong PROVIDER_ORDER cùng lúc không dùng được" (router9 chết/tắt
# VÀ mọi provider cooldown còn lại đều đang exhausted). Chỉ đọc state trong
# RAM (provider_state), không gọi API nào nên có thể để ngắn (mặc định 5
# phút) mà không tốn quota.
MONITOR_INTERVAL_SEC = _env_int("MONITOR_INTERVAL_SEC", 300)  # 5 phút

# Thứ tự ưu tiên thử provider, đọc từ env PROVIDER_ORDER (vd "api1,api2,router9"
# để dùng API chính thức làm xương sống - xem README mục Provider-chain để
# cân nhắc trước khi đổi). Mặc định: router9 -> groq -> openrouter -> api1 ->
# api2. Chi phí phụ thuộc provider/model/tool thực tế; Gemini official đứng cuối
# làm lưới an toàn.
_PROVIDER_ORDER_RAW = os.getenv("PROVIDER_ORDER", "router9,groq,openrouter,api1,api2").strip()
# Gemini Live (ai/live_client.py) làm provider chat dự phòng CUỐI khi
# LIVE_CHAT_FALLBACK=1: "live" chưa có trong PROVIDER_ORDER thì được thêm vào cuối
# chuỗi; 0 (mặc định) = bỏ "live" khỏi chuỗi kể cả khi PROVIDER_ORDER có ghi. Mặc định
# TẮT: lượt chữ cuối cùng phải mở WebSocket âm thanh - chậm nhất và tốn RAM nhất trên
# Render 512 MB. Chỉ dùng cho chat thường (không tra web/JSON/cổ phiếu).
LIVE_CHAT_FALLBACK = _env_bool("LIVE_CHAT_FALLBACK", False)


def _parse_provider_order(raw: str, *, live: bool = True) -> list[str]:
    valid = {"router9", "groq", "openrouter", "api1", "api2", "live"}
    order = [p.strip().lower() for p in raw.split(",") if p.strip()]
    # Tương thích ngược: cấu hình cũ còn ghi "cookie" (Render env đã lưu từ
    # trước khi đổi sang 9Router) -> coi như "router9".
    order = ["router9" if p == "cookie" else p for p in order]
    order = [p for p in order if p in valid]
    seen = set()
    deduped = []
    for p in order:
        if p not in seen:
            seen.add(p)
            deduped.append(p)
    # Đảm bảo đủ cả 5 provider (thêm provider bị thiếu vào cuối theo thứ tự
    # mặc định), để không vô tình loại hẳn 1 provider chỉ vì gõ thiếu trong env.
    for p in ("router9", "groq", "openrouter", "api1", "api2"):
        if p not in deduped:
            deduped.append(p)
    if not live:
        return [p for p in deduped if p != "live"]
    if "live" not in deduped:
        deduped.append("live")
    return deduped


PROVIDER_ORDER = _parse_provider_order(_PROVIDER_ORDER_RAW, live=LIVE_CHAT_FALLBACK)
# Ảnh (viết prompt từ ảnh, hỏi đáp về ảnh, đọc hoá đơn - orchestrator.analyze_image) đi
# chuỗi riêng. 9Router gửi ảnh cho model chat chung (ROUTER9_MODEL); gateway có thể lặng
# lẽ bỏ ảnh khi model phía sau không đọc ảnh, model vẫn trả lời và tự bịa cả cảnh (ảnh cô
# gái đạp xe dưới cây hoa giấy ra prompt "áo trench coat, tựa tường bê tông"). Mặc định
# ưu tiên Gemini (đọc ảnh chắc chắn), rồi OpenRouter/Groq với model vision riêng.
VISION_PROVIDER_ORDER = _parse_provider_order(
    os.getenv("VISION_PROVIDER_ORDER", "api1,api2,openrouter,groq,router9"), live=False
)

# ─── Scheduler: reminder + daily digest danh mục (Bước 6) ──────────────────
# Giờ ngủ TỐI ĐA của vòng nhắc việc (scheduler.py): vòng ngủ đúng tới lần đến hạn kế tiếp
# và được đánh thức khi đặt/hoãn nhắc, nên nhịp này chỉ là lưới an toàn (vd nhắc ghi từ
# instance khác lúc deploy chồng) - đặt lớn để bớt truy vấn DB khi rảnh.
REMINDER_CHECK_INTERVAL_SEC = _env_int("REMINDER_CHECK_INTERVAL_SEC", 120)
ENABLE_DAILY_DIGEST = _env_bool("ENABLE_DAILY_DIGEST", True)
# Cảnh báo danh mục cuối phiên (chạm stop/target, breakout Donchian) - services/portfolio_alerts.py.
ENABLE_PORTFOLIO_ALERTS = _env_bool("ENABLE_PORTFOLIO_ALERTS", True)
DAILY_DIGEST_HOUR_VN = _env_int("DAILY_DIGEST_HOUR_VN", 8)
# Mặc định digest bỏ qua cuối tuần/ngày lễ (giá vẫn là phiên trước, gửi lại y bản cũ).
DIGEST_ON_NON_TRADING_DAYS = _env_bool("DIGEST_ON_NON_TRADING_DAYS", False)

# Bản tin buổi sáng tổng hợp từ RSS, gửi qua Zalo + Zoom cho chủ bot lúc
# MORNING_NEWS_HOUR_VN giờ VN - xem services/morning_news.py. Nguồn RSS mặc
# định gồm kinh doanh/chứng khoán + tin tổng hợp VnExpress/Tuổi Trẻ/GenK; đổi qua
# env MORNING_NEWS_RSS_FEEDS (phân cách bằng dấu phẩy) nếu muốn nguồn khác.
MORNING_NEWS_ENABLED = _env_bool("MORNING_NEWS_ENABLED", True)
MORNING_NEWS_HOUR_VN = _env_int("MORNING_NEWS_HOUR_VN", 8)
_MORNING_NEWS_RSS_FEEDS_RAW = os.getenv(
    "MORNING_NEWS_RSS_FEEDS",
    # Giữ nguyên 3 nguồn kinh tế/chứng khoán hiện tại, đồng thời bổ sung
    # các feed tin tổng hợp VnExpress/Tuổi Trẻ/GenK để bản tin sáng có thêm
    # thời sự và công nghệ nổi bật.
    "https://vnexpress.net/rss/kinh-doanh.rss,"
    "https://cafef.vn/thi-truong-chung-khoan.rss,"
    "https://vietstock.vn/830/chung-khoan/co-phieu.rss,"
    "https://vnexpress.net/rss/tin-moi-nhat.rss,"
    "https://tuoitre.vn/home.rss,"
    "https://genk.vn/rss/home.rss",
)
MORNING_NEWS_RSS_FEEDS = [
    url.strip() for url in _MORNING_NEWS_RSS_FEEDS_RAW.split(",") if url.strip()
]

# Bản tin sáng CÁ NHÂN (services/morning_brief.py): mỗi người tự bật bằng /bantin
# trên kênh của mình (mặc định không ai nhận). Thời tiết theo thành phố riêng, âm
# lịch, nhắc việc hôm nay, vàng/tỷ giá, danh mục (ngày giao dịch), tin (Telegram
# tắt mặc định - đúng lựa chọn không gửi tin RSS qua Telegram).
MORNING_BRIEF_ENABLED = _env_bool("MORNING_BRIEF_ENABLED", True)
MORNING_BRIEF_DEFAULT_HOUR = max(4, min(12, _env_int("MORNING_BRIEF_DEFAULT_HOUR", 7)))
# Trần số thành viên Zalo bật bản tin (RAM + vệ sinh chống khoá Zalo).
MORNING_BRIEF_MAX_MEMBERS = max(0, min(100, _env_int("MORNING_BRIEF_MAX_MEMBERS", 20)))
# Zalo controller / Zoom của chủ bot đã bật bản tin -> bản tin RSS 8h gộp vào
# bản tin cá nhân (1 tin thay vì 2) thay vì gửi riêng.
MORNING_BRIEF_ABSORB_NEWS = _env_bool("MORNING_BRIEF_ABSORB_NEWS", True)
# 1 câu mở đầu giọng Lan Anh do AI viết (chỉ chủ bot, tốn 1 lượt AI/ngày).
MORNING_BRIEF_AI_INTRO = _env_bool("MORNING_BRIEF_AI_INTRO", False)
# Dòng tổng chi tiêu tháng này của chính người nhận (chỉ hiện khi đã ghi khoản nào).
MORNING_BRIEF_EXPENSES = _env_bool("MORNING_BRIEF_EXPENSES", True)
# Khuyến mãi điện máy / trung tâm thương mại (services/deals): bản tin hằng ngày
# /khuyenmai on [giờ], gom lại mỗi DEALS_REFRESH_HOURS giờ, tối đa DEALS_MAX_ITEMS deal/tin.
DEALS_ENABLED = _env_bool("DEALS_ENABLED", True)
DEALS_DEFAULT_HOUR = max(6, min(22, _env_int("DEALS_DEFAULT_HOUR", 9)))
DEALS_REFRESH_HOURS = max(1, min(48, _env_int("DEALS_REFRESH_HOURS", 6)))
DEALS_MAX_ITEMS = max(3, min(30, _env_int("DEALS_MAX_ITEMS", 10)))
# Tối đa số người dùng Zalo nhận bản tin khuyến mãi (0 = tắt trên Zalo).
DEALS_MAX_MEMBERS = max(0, min(100, _env_int("DEALS_MAX_MEMBERS", 20)))
# Bản tin AI mỗi sáng (services/ai_news.py): giờ:phút VN, nguồn (csv: smol,hf,arxiv,
# alphaxiv,aa,batch; trống = tất cả), số bài Hugging Face lấy theo upvote.
AI_NEWS_ENABLED = _env_bool("AI_NEWS_ENABLED", True)
AI_NEWS_HOUR_VN = max(0, min(23, _env_int("AI_NEWS_HOUR_VN", 8)))
AI_NEWS_MINUTE_VN = max(0, min(59, _env_int("AI_NEWS_MINUTE_VN", 30)))
AI_NEWS_SOURCES = os.getenv("AI_NEWS_SOURCES", "").strip()
AI_NEWS_PAPERS = max(1, min(10, _env_int("AI_NEWS_PAPERS", 5)))
# Tin ngắn kiểu "cafe 45k", "đổ xăng 1tr2" được ghi chi tiêu bằng code (không tốn AI);
# false = chỉ ghi khi nói rõ "ghi chi tiêu ..." (router AI) hoặc /chitieu.
EXPENSE_CHAT_CAPTURE = _env_bool("EXPENSE_CHAT_CAPTURE", True)

# Giờ đăng (giờ VN, dạng HH:MM, nhiều mốc cách nhau bằng dấu phẩy) của Page chứng
# khoán riêng - xem services/market_page.py. Giá trị sai định dạng thì dùng mặc định.
MARKET_NEWS_TIMES_VN = os.getenv("MARKET_NEWS_TIMES_VN", "08:30").strip()
MARKET_STOCK_TIMES_VN = os.getenv("MARKET_STOCK_TIMES_VN", "15:20").strip()

CHAT_SKILL_PATH = Path(os.getenv("CHAT_SKILL_PATH", "chat_skill.yaml").strip())
# File tham chiếu văn phong/thuật ngữ dịch Nhật-Việt cho lệnh /dich (tùy chọn,
# fail-open nếu thiếu - xem services/translate_service.py::_reference_guide).
TRANSLATE_REFERENCE_PATH = os.getenv("TRANSLATE_REFERENCE_PATH", "translate_reference.txt").strip()
# Giới hạn độ dài nội dung /dich (ký tự): đoạn quá dài dễ vượt timeout 9Router
# và chết giữa chừng - chặn trước với thông báo thân thiện thay vì lỗi mờ nhạt.
TRANSLATE_MAX_CHARS = _env_int("TRANSLATE_MAX_CHARS", 4000)
_CHAT_SKILL_TEMPLATE_PATH = (
    Path(__file__).resolve().parent.parent / "templates" / "chat_skill_prompt.j2"
)
# Phần phân tích cổ phiếu của persona: chỉ nối sau phần lõi ở lượt liên quan cổ
# phiếu/đầu tư (load_chat_skill(stock=True)) - xem templates/chat_skill_stock.j2.
_CHAT_SKILL_STOCK_TEMPLATE_PATH = _CHAT_SKILL_TEMPLATE_PATH.with_name("chat_skill_stock.j2")
# PERSONA_STOCK_SPLIT=0: lượt nào cũng gửi persona đầy đủ (lõi + phần cổ phiếu) như
# trước khi tách - công tắc quay lại nhanh mà không cần deploy code.
PERSONA_STOCK_SPLIT = _env_bool("PERSONA_STOCK_SPLIT", True)

# Jinja Environment dựng 1 lần ở module level (thay vì mỗi lần render), giống
# cách stock_analysis.py compile template của nó. Environment tự cache template
# đã compile bên trong.
_CHAT_SKILL_ENV = jinja2.Environment(
    loader=jinja2.FileSystemLoader(_CHAT_SKILL_TEMPLATE_PATH.parent),
    trim_blocks=True,
    lstrip_blocks=True,
)

# Biến thể persona theo người đang trò chuyện (xem load_chat_skill):
# - "owner": chủ bot (Telegram/Zoom, ALLOWED_USER_ID) - có hồ sơ user_profile.
# - "zalo_admin": người dùng Zalo được cấp quyền quản trị - KHÔNG hồ sơ chủ bot.
# - "member": thành viên Zalo thường - không hồ sơ, phân tích chỉ để tham khảo.
PERSONA_OWNER = "owner"
PERSONA_ZALO_ADMIN = "zalo_admin"
PERSONA_MEMBER = "member"
PERSONA_VARIANTS = (PERSONA_OWNER, PERSONA_ZALO_ADMIN, PERSONA_MEMBER)

# Gợi ý trình bày theo kênh, nối SAU persona đã cache (không nằm trong cache):
# Zalo chỉ hiện chữ thuần (channels/zalo_text.py bỏ được tiêu đề/đậm/gạch đầu
# dòng nhưng KHÔNG bỏ được bảng, link markdown); Telegram đổi markdown-lite sang
# HTML (tg_format.py) nhưng không có bảng/tiêu đề #; Zoom đổi GFM sang markdown
# Zoom (channels/zoom.py) nhưng bảng dễ vỡ trên điện thoại.
_CHANNEL_STYLE_HINTS = {
    "zalo": (
        "KÊNH ĐANG TRẢ LỜI: Zalo - chỉ hiển thị chữ thuần. Viết ngắn gọn như nhắn tin; "
        "không dùng bảng, tiêu đề (#), chữ đậm hay link dạng [chữ](url) - cần liệt kê thì "
        "xuống dòng với dấu •."
    ),
    "telegram": (
        "KÊNH ĐANG TRẢ LỜI: Telegram - dùng markdown nhẹ (chữ đậm, gạch đầu dòng) khi cần; "
        "không dùng bảng hay tiêu đề kiểu #, muốn tách mục thì dùng chữ đậm."
    ),
    "zoom": (
        "KÊNH ĐANG TRẢ LỜI: Zoom - dùng markdown nhẹ (chữ đậm, gạch đầu dòng) khi cần; "
        "không dùng bảng."
    ),
}

# Giá trị giữ chỗ trong user_profile (chủ bot chưa điền): "..." hoặc "vd: ..." -
# render nguyên văn sẽ khiến model tưởng tên anh là "...".
_PROFILE_PLACEHOLDERS = {"", "...", "…"}

# Cache theo (phần, biến thể persona, cách xưng hô riêng): cách xưng hô chỉ áp cho
# biến thể Zalo và nằm trong danh sách đóng core/address.ADDRESS_FORMS, nên phần lõi
# tối đa 1 + 2 * (len(ADDRESS_FORMS) + 1) chuỗi (~15 chuỗi x ~10 KB); bản rút gọn
# (load_chat_skill_compact) cùng số chuỗi x ~2 KB; phần cổ phiếu không phụ thuộc
# biến thể hay cách xưng hô (1 chuỗi ~5 KB).
_PART_CORE = "core"
_PART_STOCK = "stock"
_PART_COMPACT = "compact"
_PART_TEMPLATES = {
    _PART_CORE: _CHAT_SKILL_TEMPLATE_PATH.name,
    _PART_STOCK: _CHAT_SKILL_STOCK_TEMPLATE_PATH.name,
    _PART_COMPACT: "chat_skill_compact.j2",
}
_chat_skill_cache: dict[tuple[str, str, str | None], str] = {}


def _profile_value_filled(value) -> bool:
    if value is None:
        return False
    text = str(value).strip()
    return text not in _PROFILE_PLACEHOLDERS and not text.lower().startswith("vd:")


def _filled_profile(user_profile: dict | None) -> dict:
    """Các mục user_profile chủ bot đã điền thật (bỏ "note" và mục còn giữ chỗ)."""
    return {
        key: value
        for key, value in (user_profile or {}).items()
        if key != "note" and _profile_value_filled(value)
    }


def _render_chat_skill(
    variant: str = PERSONA_OWNER, address_form: str | None = None, part: str = _PART_CORE
) -> str:
    """Đọc + render 1 phần persona (_PART_*) từ đĩa. Không cache — xem load_chat_skill()."""
    try:
        raw = CHAT_SKILL_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""

    if CHAT_SKILL_PATH.suffix.lower() not in (".yaml", ".yml"):
        # File .txt cũ: cả persona nằm ở phần lõi.
        return raw.strip() if part == _PART_CORE else ""

    try:
        data = yaml.safe_load(raw)
        template = _CHAT_SKILL_ENV.get_template(_PART_TEMPLATES[part])
        profile = _filled_profile(data["persona"].get("user_profile"))
        if part == _PART_CORE and variant == PERSONA_OWNER and not profile:
            logger.info(
                "chat_skill.yaml: persona.user_profile vẫn để trống ('...') - điền tên, công "
                "việc, phong cách để Lan Anh trò chuyện đúng với anh hơn."
            )
        return template.render(
            p=data["persona"],
            tv=data["tone_of_voice"],
            quirks=data.get("quirks") or {},
            mood=data.get("energy_and_mood") or {},
            continuity=data.get("continuity") or {},
            rules=data["rules"],
            cm=data["content_modes"],
            variant=variant,
            profile=profile,
            address=(
                {"user": address_form, "ai": address.self_word(address_form)}
                if address_form
                else None
            ),
        ).strip()
    except Exception:
        logger.exception("Lỗi parse/render chat_skill.yaml, dùng nội dung thô làm dự phòng.")
        # Nội dung thô đã gồm mọi phần: phần cổ phiếu không lặp lại lần nữa.
        return raw.strip() if part == _PART_CORE else ""


def _cached_part(part: str, variant: str, form: str | None) -> str:
    key = (part, variant, form)
    cached = _chat_skill_cache.get(key)
    if cached is None:
        cached = _render_chat_skill(variant, form, part)
        _chat_skill_cache[key] = cached
    return cached


# TELEGRAM_RICH_MESSAGES bật: Telegram tự dựng tiêu đề/bảng từ markdown (tg_format.py).
_TELEGRAM_RICH_STYLE_HINT = (
    "KÊNH ĐANG TRẢ LỜI: Telegram - hiển thị được markdown (chữ đậm, gạch đầu dòng, tiêu "
    "đề #, bảng nhỏ khi cần so sánh); vẫn ưu tiên trả lời gọn như nhắn tin."
)


def channel_style_hint(channel: str | None) -> str:
    """1 dòng gợi ý trình bày theo kênh (rỗng nếu kênh lạ/không truyền)."""
    key = (channel or "").strip().lower()
    if key == "telegram" and TELEGRAM_RICH_MESSAGES:
        return _TELEGRAM_RICH_STYLE_HINT
    return _CHANNEL_STYLE_HINTS.get(key, "")


def load_chat_skill(
    force_reload: bool = False,
    *,
    variant: str | None = None,
    include_owner_profile: bool = True,
    channel: str | None = None,
    address_form: str | None = None,
    stock: bool = True,
) -> str:
    """Nạp persona/rules cho chat tự nhiên. Định dạng mặc định là YAML có
    cấu trúc (chat_skill.yaml), render qua templates/chat_skill_prompt.j2 (phần
    lõi) + templates/chat_skill_stock.j2 (phần phân tích cổ phiếu) thành
    system_instruction gửi cho provider. Nếu CHAT_SKILL_PATH trỏ tới file .txt
    (cấu hình cũ), đọc thẳng làm văn bản để tương thích ngược.

    Kết quả được cache sau lần gọi đầu tiên. Hàm này nằm trên đường đi của
    MọI tin nhắn chat (orchestrator.chat()), nên nếu không cache thì mỗi tin
    nhắn đều phải đọc đĩa + parse YAML + render lại Jinja — toàn bộ đều là
    việc lặp lại vô ích vì persona là file tĩnh, chỉ đổi khi deploy lại.

    Truyền force_reload=True để bỏ cache và đọc lại từ đĩa.

    ``variant`` (PERSONA_*): "owner" có hồ sơ chủ bot (user_profile);
    "zalo_admin" và "member" KHÔNG có - bắt buộc cho mọi người dùng không phải
    chủ bot, nếu không thông tin chủ bot tự điền sẽ lộ sang họ. Không truyền
    variant thì theo tham số cũ ``include_owner_profile`` (True = "owner",
    False = "member").

    ``channel`` ("telegram" | "zalo" | "zoom"): nối thêm 1 dòng gợi ý trình bày
    theo kênh SAU persona đã cache (gợi ý không nằm trong cache).

    ``address_form`` (core/address.py, vd "chị", "cô"): cách gọi riêng do chủ
    bot đặt cho 1 thành viên Zalo - chỉ áp cho biến thể Zalo, giá trị ngoài
    danh sách bị bỏ qua. Biến thể chủ bot luôn giữ address_form của YAML.

    ``stock`` (mặc định True = persona đầy đủ): False bỏ phần phân tích cổ phiếu -
    lượt chat không liên quan cổ phiếu/đầu tư (services/channel_chat_service.
    run_chat_turn), để câu chuyện đời thường không bị kéo sang cổ phiếu và bớt
    ~1/3 token persona. PERSONA_STOCK_SPLIT=0 thì luôn trả bản đầy đủ. Phần lõi
    đứng trước và không đổi giữa hai dạng (giữ đầu prompt ổn định cho cache).
    """
    variant = _persona_variant(variant, include_owner_profile)
    form = None if variant == PERSONA_OWNER else address.normalize(address_form)
    if force_reload:
        _chat_skill_cache.clear()
    persona = _cached_part(_PART_CORE, variant, form)
    if persona and (stock or not PERSONA_STOCK_SPLIT):
        # Phần cổ phiếu không đổi theo biến thể (luật theo biến thể nằm ở lõi): 1 bản
        # cache chung. Template này mà đọc ``variant`` thì phải đổi lại khoá.
        section = _cached_part(_PART_STOCK, PERSONA_OWNER, None)
        if section:
            persona = f"{persona}\n\n{section}"
    hint = channel_style_hint(channel)
    return f"{persona}\n\n{hint}" if persona and hint else persona


def _persona_variant(variant: str | None, include_owner_profile: bool = True) -> str:
    if variant is None:
        return PERSONA_OWNER if include_owner_profile else PERSONA_MEMBER
    if variant not in PERSONA_VARIANTS:
        # Giá trị lạ: KHÔNG bao giờ rơi về biến thể chủ bot (lộ hồ sơ).
        logger.warning("Biến thể persona %r không hợp lệ, dùng 'member'.", variant)
        return PERSONA_MEMBER
    return variant


def load_chat_skill_compact(
    *,
    variant: str | None = None,
    channel: str | None = None,
    address_form: str | None = None,
) -> str:
    """Persona RÚT GỌN (~1,5-2k ký tự, templates/chat_skill_compact.j2, cùng nguồn
    chat_skill.yaml): danh tính, xưng hô, giọng và luật an toàn theo biến thể, bỏ ví
    dụ giọng/nét riêng/nhịp cảm xúc/phần cổ phiếu. Dùng cho provider có trần token
    mỗi phút nhỏ (Groq free ~8K TPM) khi bản đầy đủ không vừa - xem
    ai/prompt_budget.fit_groq_chat. Tham số như load_chat_skill; rỗng khi
    CHAT_SKILL_PATH là file .txt cũ (caller dùng bản đầy đủ)."""
    variant = _persona_variant(variant)
    form = None if variant == PERSONA_OWNER else address.normalize(address_form)
    persona = _cached_part(_PART_COMPACT, variant, form)
    hint = channel_style_hint(channel)
    return f"{persona}\n\n{hint}" if persona and hint else persona


def is_owner_user_id(user_id: int) -> bool:
    """Chủ bot = ALLOWED_USER_ID (Telegram và Zoom dùng chung). Zalo user mang
    internal_user_id ÂM nên không bao giờ khớp."""
    return bool(ALLOWED_USER_ID) and user_id == ALLOWED_USER_ID


# ─── Zoom Team Chat (webhook, chữ ký, gửi tin, pairing) ─────────────────────
ZOOM_ENABLED = _env_bool("ZOOM_ENABLED", False)
ZOOM_CLIENT_ID = os.getenv("ZOOM_CLIENT_ID", "").strip()
ZOOM_CLIENT_SECRET = os.getenv("ZOOM_CLIENT_SECRET", "").strip()
ZOOM_BOT_JID = os.getenv("ZOOM_BOT_JID", "").strip()
# ZOOM_VERIFICATION_TOKEN: cơ chế xác thực CŨ (app kiểu "General App + Chatbot").
ZOOM_VERIFICATION_TOKEN = os.getenv("ZOOM_VERIFICATION_TOKEN", "").strip()
# ZOOM_SECRET_TOKEN: cơ chế MỚI (Access > Token > Secret Token trên Marketplace,
# đi cùng Event Subscriptions) — ưu tiên dùng cái này nếu app hỗ trợ.
ZOOM_SECRET_TOKEN = os.getenv("ZOOM_SECRET_TOKEN", "").strip()
ZOOM_ACCOUNT_ID = os.getenv("ZOOM_ACCOUNT_ID", "").strip()
ZOOM_WEBHOOK_PATH = "/webhook/zoom"

# ─── Đọc nhóm/kênh Telegram bằng tài khoản Telegram của chủ bot (channels/telegram_user.py) ──
# api_id/api_hash lấy ở my.telegram.org; chuỗi phiên sinh 1 lần bằng
# scripts/telegram_login.py chạy trên máy mình (docs/telegram-nhom.md). Chuỗi phiên =
# toàn quyền tài khoản: chỉ đặt ở biến môi trường, không lưu DB, không ghi log.
TELEGRAM_USER_API_ID = _env_int("TELEGRAM_USER_API_ID", 0)
TELEGRAM_USER_API_HASH = os.getenv("TELEGRAM_USER_API_HASH", "").strip()
TELEGRAM_USER_SESSION = os.getenv("TELEGRAM_USER_SESSION", "").strip()

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
MEDIA_DIR = Path(os.getenv("MEDIA_DIR", "media").strip())

# Timeout cho các request tới Telegram Bot API, đặc biệt là tải ảnh/file.
# Render đôi khi đọc stream từ Telegram chậm hơn timeout mặc định của
# python-telegram-bot, dẫn tới telegram.error.TimedOut ở download_to_drive().
TELEGRAM_CONNECT_TIMEOUT = float(os.getenv("TELEGRAM_CONNECT_TIMEOUT", "30"))
TELEGRAM_READ_TIMEOUT = float(os.getenv("TELEGRAM_READ_TIMEOUT", "90"))
TELEGRAM_WRITE_TIMEOUT = float(os.getenv("TELEGRAM_WRITE_TIMEOUT", "90"))
TELEGRAM_POOL_TIMEOUT = float(os.getenv("TELEGRAM_POOL_TIMEOUT", "30"))
TELEGRAM_MEDIA_RETRIES = int(os.getenv("TELEGRAM_MEDIA_RETRIES", "3"))

# ─── Trải nghiệm Telegram (handlers/turn_feedback.py, tg_format.py) ──────────
# Lượt chat chạy quá chừng này giây thì gửi 1 dòng trạng thái giọng Lan Anh (câu
# trả lời sửa đè lên đúng dòng đó); 0 = không gửi.
TELEGRAM_STATUS_DELAY_SEC = max(0, min(60, _env_int("TELEGRAM_STATUS_DELAY_SEC", 7)))
# Thả 👀 lên tin phải xếp hàng sau lượt đang chạy, xong đổi 👌 (lỗi 😢).
TELEGRAM_BUSY_REACTIONS = _env_bool("TELEGRAM_BUSY_REACTIONS", True)
# Nút 👍/👎/🔄 Thử lại/✂️ Ngắn hơn dưới câu trả lời chat (chỉ câu mới nhất giữ nút).
TELEGRAM_ANSWER_BUTTONS = _env_bool("TELEGRAM_ANSWER_BUTTONS", True)
# Hiện chữ đang sinh dần bằng bản nháp (sendMessageDraft) cho lượt chat thường;
# tin cuối vẫn là bản đã lọc link/kiểm policy. Mặc định tắt.
TELEGRAM_STREAM_DRAFTS = _env_bool("TELEGRAM_STREAM_DRAFTS", False)
# Gửi câu trả lời bằng tin "rich" gốc (Bot API 10.1: tiêu đề, bảng, khối code do
# Telegram dựng); bị từ chối thì quay về HTML. Mặc định tắt tới khi chủ bot thấy
# app của mình hiển thị ổn.
TELEGRAM_RICH_MESSAGES = _env_bool("TELEGRAM_RICH_MESSAGES", False)


def ensure_media_dir() -> None:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)


WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
WEBHOOK_PATH = "/webhook"
DIAGNOSE_PATH = "/diagnose"

WEBHOOK_BASE_URL = (
    os.getenv("WEBHOOK_BASE_URL", "").strip() or os.getenv("RENDER_EXTERNAL_URL", "").strip()
)


def _site_url(raw: str) -> str:
    """Gốc URL tuyệt đối cho link canonical/sitemap. Gõ thiếu giao thức
    ("lananh.onrender.com") thì thêm https:// - không thì mọi link tuyệt đối thành
    đường dẫn tương đối, Google báo sitemap có URL không hợp lệ."""
    url = raw.strip().rstrip("/")
    return f"https://{url}" if url and "://" not in url else url


# Địa chỉ công khai của web LCTA cho link canonical, og:url, sitemap.xml (vd khi trỏ
# tên miền riêng). Trống = WEBHOOK_BASE_URL.
SITE_BASE_URL = _site_url(os.getenv("SITE_BASE_URL", "").strip() or WEBHOOK_BASE_URL)
# Tên địa điểm cho "vị trí hiện tại" ở /thoi-tiet: tra ngược toạ độ qua Nominatim của
# OpenStreetMap (tối đa 1 lượt/giây, có cache). Tắt (=0) nếu bị chặn hoặc không muốn gửi
# toạ độ ra ngoài - trang khi đó ghi toạ độ thay cho tên.
NOMINATIM_ENABLED = _env_bool("NOMINATIM_ENABLED", True)


def _site_verification(raw: str) -> str:
    """Mã xác minh Google Search Console. Nhận phần content hoặc cả thẻ
    <meta name="google-site-verification" content="..."> dán nguyên từ Search Console."""
    found = re.search(r"""content\s*=\s*["']([^"']+)""", raw)
    token = (found.group(1) if found else raw).strip()
    if token and not re.fullmatch(r"[A-Za-z0-9_-]{10,100}", token):
        logger.warning("GOOGLE_SITE_VERIFICATION không đúng dạng mã của Google, bỏ qua")
        return ""
    return token


# Xác minh quyền sở hữu site trong Google Search Console bằng cách "Thẻ HTML": mọi trang
# công khai in thẻ meta này (trống = không in).
GOOGLE_SITE_VERIFICATION = _site_verification(os.getenv("GOOGLE_SITE_VERIFICATION", ""))

# Khoá mã hoá đối xứng (Fernet) dùng để mã hoá các giá trị nhạy cảm (vd
# __Secure-1PSIDTS đã rotate) trước khi lưu vào bảng settings trong DB. Tạo
# bằng: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# Bắt buộc trong mọi runtime có DB: các giá trị nhạy cảm lưu trong settings
# (session Zalo, v.v.) không được phép hạ cấp về plaintext khi thiếu hoặc cấu
# hình sai khoá.
SETTINGS_ENC_KEY = os.getenv("SETTINGS_ENC_KEY", "").strip() or None
# Khoá cũ khi xoay khoá (nhiều khoá cách nhau dấu phẩy) - xem core/crypto.py.
SETTINGS_ENC_KEY_OLD = os.getenv("SETTINGS_ENC_KEY_OLD", "").strip() or None
# Từ chối giá trị settings chưa mã hoá (bật sau khi mọi secret đã có prefix enc:).
SETTINGS_REJECT_PLAINTEXT = _env_bool("SETTINGS_REJECT_PLAINTEXT", False)
# SSL tới Postgres: "require" (mặc định, mã hoá nhưng KHÔNG xác thực chứng chỉ
# server - hành vi cũ) hoặc "verify-full" (xác thực chứng chỉ + hostname; cần
# DATABASE_SSL_CA trỏ tới file CA của Supabase nếu CA đó không có trong hệ thống).
DATABASE_SSL_MODE = os.getenv("DATABASE_SSL_MODE", "require").strip().lower() or "require"
DATABASE_SSL_CA = os.getenv("DATABASE_SSL_CA", "").strip() or None
# Trần thời gian MỞ 1 kết nối DB mới (asyncpg mặc định 60s): Supabase treo/mất
# mạng thì lượt chat fail nhanh thay vì giữ khoá người dùng + slot
# MAX_CONCURRENT_TURNS cả phút cho mỗi câu lệnh.
DB_CONNECT_TIMEOUT_SEC = max(2, min(60, _env_int("DB_CONNECT_TIMEOUT_SEC", 8)))
# Circuit breaker DB (core/database.py): khi cả lần thử lại sau reconnect cũng
# mất kết nối (hoặc mở kết nối quá DB_CONNECT_TIMEOUT_SEC), coi DB sập trong
# chừng này giây - mọi lệnh DB báo lỗi ngay thay vì treo; hết hạn cho 1 lệnh
# thăm dò đi qua. 0 = tắt breaker.
DB_BREAKER_OPEN_SEC = max(0, min(600, _env_int("DB_BREAKER_OPEN_SEC", 30)))
# Pool kết nối DB (asyncpg). Supabase free: Session Pooler cho tối đa 15 kết nối, giữ
# 8 cho bot (~20 vòng nền + lượt chat dùng chung) để còn chỗ cho sao lưu/SQL editor.
# MIN chỉ là số kết nối mở sẵn lúc tạo pool: kết nối rảnh quá 60 s vẫn bị đóng (xem
# max_inactive_connection_lifetime ở core/database.py).
DB_POOL_MAX_SIZE = max(1, min(50, _env_int("DB_POOL_MAX_SIZE", 8)))
DB_POOL_MIN_SIZE = max(0, min(DB_POOL_MAX_SIZE, _env_int("DB_POOL_MIN_SIZE", 2)))
# Số prepared statement cache trên mỗi kết nối. Trống = tự chọn theo cổng DATABASE_URL:
# 6543 (Supabase transaction pooler, không giữ prepared statement giữa các lượt) -> 0;
# cổng khác (Session Pooler 5432, kết nối trực tiếp) -> 100 như mặc định asyncpg - mỗi
# câu lệnh 1 vòng mạng thay vì 2.
_db_statement_cache = os.getenv("DB_STATEMENT_CACHE_SIZE", "").strip()
DB_STATEMENT_CACHE_SIZE: int | None = (
    max(0, min(1000, _env_int("DB_STATEMENT_CACHE_SIZE", 100))) if _db_statement_cache else None
)

# Secret riêng cho endpoint /diagnose (KHÔNG dùng chung với WEBHOOK_SECRET), truyền
# qua header X-Diagnose-Token thay vì query string để tránh lộ qua access log.
DIAGNOSE_SECRET = os.getenv("DIAGNOSE_SECRET", "").strip() or None

# Đăng nhập trang /admin (xem web.py). ADMIN_PASS đồng thời làm khoá ký cookie
# phiên đăng nhập (HMAC) - đổi ADMIN_PASS sẽ tự vô hiệu mọi phiên đang mở.
ADMIN_USER = os.getenv("ADMIN_USER", "").strip() or None
ADMIN_PASS = os.getenv("ADMIN_PASS", "").strip() or None
ADMIN_SESSION_TTL_SEC = _env_int("ADMIN_SESSION_TTL_SEC", 12 * 3600)


def validate(require_webhook: bool = False) -> None:
    missing = []
    if not TELEGRAM_TOKEN:
        missing.append("TELEGRAM_TOKEN")
    if not ALLOWED_USER_ID:
        missing.append("ALLOWED_USER_ID")
    if not ROUTER9_API_KEY and not (GOOGLE_AI_STUDIO_API_KEY_1 or GOOGLE_AI_STUDIO_API_KEY_2):
        missing.append("ROUTER9_API_KEY (hoặc GOOGLE_AI_STUDIO_API_KEY_1/2)")
    if not DATABASE_URL:
        missing.append("DATABASE_URL")
    if not SETTINGS_ENC_KEY:
        missing.append("SETTINGS_ENC_KEY")

    if require_webhook:
        if not WEBHOOK_SECRET:
            missing.append("WEBHOOK_SECRET")
        if not WEBHOOK_BASE_URL:
            missing.append(
                "WEBHOOK_BASE_URL (hoặc deploy trên Render để tự có RENDER_EXTERNAL_URL)"
            )

    if ZOOM_ENABLED and not (ZOOM_SECRET_TOKEN or ZOOM_VERIFICATION_TOKEN):
        missing.append(
            "ZOOM_SECRET_TOKEN (hoặc ZOOM_VERIFICATION_TOKEN nếu dùng cơ chế xác thực cũ)"
        )
    if ZOOM_ENABLED and not (ZOOM_CLIENT_ID and ZOOM_CLIENT_SECRET and ZOOM_BOT_JID):
        missing.append("ZOOM_CLIENT_ID/ZOOM_CLIENT_SECRET/ZOOM_BOT_JID (cần đủ để gửi tin Zoom)")

    if missing:
        raise RuntimeError(
            "Thiếu biến môi trường bắt buộc: "
            + ", ".join(missing)
            + "\nXem hướng dẫn trong README.md"
        )

    try:
        from cryptography.fernet import Fernet

        # Thiếu khoá đã nằm trong ``missing`` ở trên; "" ở đây chỉ để Fernet báo không hợp lệ.
        Fernet((SETTINGS_ENC_KEY or "").encode())
    except Exception as exc:
        raise RuntimeError(
            "SETTINGS_ENC_KEY không hợp lệ; cần Fernet key URL-safe base64 44 ký tự. "
            'Tạo bằng: python -c "from cryptography.fernet import Fernet; '
            'print(Fernet.generate_key().decode())"'
        ) from exc
