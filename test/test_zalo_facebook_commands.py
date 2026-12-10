from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from channels import facebook_commands


@pytest.mark.asyncio
async def test_facebook_group_commands_use_separate_repository(monkeypatch):
    saved = {}

    async def fake_add(account_id, group_id, alias, group_name=""):
        saved.update(account_id=account_id, group_id=group_id, alias=alias)

    async def fake_name_of(account_id, group_id):
        return "Deal Team Hà Nội"

    async def no_refresh():
        return None

    monkeypatch.setattr(facebook_commands.facebook_repository, "add_group", fake_add)
    monkeypatch.setattr(facebook_commands.facebook_group_names, "name_of", fake_name_of)
    monkeypatch.setattr(facebook_commands.zalo_gateway_status, "refresh_groups", no_refresh)
    result = await facebook_commands.maybe_handle_facebook_command(
        "B", "/fb_themnhom 7212345678901234567 Deal Team"
    )

    # Group ID Zalo thật dài 16-19 chữ số; số 1-3 chữ số là số thứ tự /nhomzalo.
    assert saved == {"account_id": "B", "group_id": "7212345678901234567", "alias": "deal team"}
    assert "Không ảnh hưởng /tongket" in result.messages[0]
    # Thêm bằng group ID: hỏi gateway tên nhóm để hiện TÊN thay cho ID.
    assert "“Deal Team Hà Nội” (gợi nhớ: deal team)" in result.messages[0]
    assert "7212345678901234567" not in result.messages[0]


@pytest.mark.asyncio
async def test_regular_group_command_is_not_claimed():
    result = await facebook_commands.maybe_handle_facebook_command(
        "B", "/themnhom 123 Summary Team"
    )
    assert result is None


@pytest.mark.asyncio
async def test_fb_ok_requires_affiliate_for_original_shopee_link(monkeypatch):
    row = {
        "id": 7,
        "status": "PENDING_APPROVAL",
        "original_content": "Deal https://shopee.vn/product/1/2",
        "processed_content": "Deal https://shopee.vn/product/1/2",
    }

    async def fake_get_post(account_id, post_id):
        return row

    async def fake_links(account_id, urls):
        return {}

    monkeypatch.setattr(facebook_commands.facebook_repository, "get_post", fake_get_post)
    monkeypatch.setattr(facebook_commands.facebook_repository, "get_affiliate_links", fake_links)

    result = await facebook_commands.maybe_handle_facebook_command("B", "/fb_ok 7")
    assert "chưa có affiliate" in result.messages[0]


@pytest.mark.asyncio
async def test_fb_link_saves_link_then_ai_rewrites_caption_without_link(monkeypatch):
    source = "https://shopee.vn/product/1/2"
    row = {
        "id": 7,
        "status": "PENDING_APPROVAL",
        "original_content": f"Deal {source}",
        "processed_content": f"Deal {source}",
        "group_id": "g1",
        "sender_name": "Lan",
        "sender_id": "u1",
    }
    saved = {}

    async def fake_get_post(account_id, post_id):
        return {**row, "processed_content": saved.get("content", row["processed_content"])}

    async def fake_set_link(account_id, source_url, affiliate_url, **kwargs):
        saved["link"] = (source_url, affiliate_url)

    async def fake_update(account_id, post_id, content):
        saved["content"] = content
        return True

    async def fake_media(post_id):
        return []

    async def fake_links(account_id, urls):
        return {saved["link"][0]: saved["link"][1]} if "link" in saved else {}

    async def fake_rewrite(content):
        assert source in content
        return "Hời quá nè", True

    repo = facebook_commands.facebook_repository
    monkeypatch.setattr(repo, "get_post", fake_get_post)
    monkeypatch.setattr(repo, "set_affiliate_link", fake_set_link)
    monkeypatch.setattr(repo, "update_content", fake_update)
    monkeypatch.setattr(repo, "get_media", fake_media)
    monkeypatch.setattr(repo, "get_affiliate_links", fake_links)
    monkeypatch.setattr(facebook_commands.facebook_caption, "rewrite_caption", fake_rewrite)

    result = await facebook_commands.maybe_handle_facebook_command(
        "B", "/fb_link 7 https://s.shopee.vn/affiliate123"
    )

    assert saved["link"] == (source, "https://s.shopee.vn/affiliate123")
    assert saved["content"] == "Hời quá nè"
    message = result.messages[0]
    assert "AI đã viết lại" in message
    fc = facebook_commands.facebook_caption
    assert (
        "💬 Bình luận đầu tiên:\n" + fc.build_comment(["https://s.shopee.vn/affiliate123"], seed=7)
        in message
    )
    assert "Hời quá nè\n\n" + fc.COMMENT_CTAS[7 % len(fc.COMMENT_CTAS)] in message
    assert "/r/" not in message


@pytest.mark.asyncio
async def test_preview_includes_original_shopee_link_for_easy_copy(monkeypatch):
    source_url = "https://shopee.vn/product/1/2"
    row = {
        "id": 25,
        "status": "PENDING_APPROVAL",
        "original_content": f"Deal {source_url}",
        "processed_content": f"Deal {source_url}",
        "group_id": "g1",
        "sender_name": "Lan",
        "sender_id": "u1",
    }

    async def fake_get_post(account_id, post_id):
        return row

    async def fake_media(post_id):
        return []

    async def fake_links(account_id, urls):
        return {}

    monkeypatch.setattr(facebook_commands.facebook_repository, "get_post", fake_get_post)
    monkeypatch.setattr(facebook_commands.facebook_repository, "get_media", fake_media)
    monkeypatch.setattr(facebook_commands.facebook_repository, "get_affiliate_links", fake_links)

    preview = await facebook_commands._preview("B", 25)

    assert "Link Shopee gốc (chưa chuyển đổi):" in preview
    assert source_url in preview
    assert "/fb_link 25 <link-affiliate>" in preview
    # Two "_" on one line get eaten by markdown-italic renderers.
    assert all(line.count("_") < 2 for line in preview.splitlines() if line.startswith("/fb_"))
    assert "\n/fb_ok 25\n/fb_boqua 25" in preview


@pytest.mark.asyncio
async def test_prepare_post_notifies_secondary_admin_channels(monkeypatch):
    row = {
        "id": 25,
        "status": "PENDING_APPROVAL",
        "original_content": "Deal mới",
        "processed_content": "Deal mới",
        "group_id": "g1",
        "sender_name": "Lan",
        "sender_id": "u1",
    }
    notifications = []

    async def fake_get_post(account_id, post_id):
        return row

    async def fake_links(account_id, urls):
        return {}

    async def fake_media(post_id):
        return []

    async def fake_controller():
        return ""

    async def notify(text):
        notifications.append(text)

    monkeypatch.delenv("ZALO_CONTROLLER_ID", raising=False)
    monkeypatch.setattr(facebook_commands.facebook_repository, "get_post", fake_get_post)
    monkeypatch.setattr(facebook_commands.facebook_repository, "get_affiliate_links", fake_links)
    monkeypatch.setattr(facebook_commands.facebook_repository, "get_media", fake_media)
    from channels import zalo_session

    monkeypatch.setattr(zalo_session, "load_controller", fake_controller)
    facebook_commands.set_admin_notification_callback(notify)
    try:
        await facebook_commands.prepare_post("B", 25)
    finally:
        facebook_commands.set_admin_notification_callback(None)

    assert len(notifications) == 1
    assert "BÀI FACEBOOK CHỜ DUYỆT #25" in notifications[0]


@pytest.mark.asyncio
async def test_fb_reset_deletes_saved_posts_and_reports_sequence_reset(monkeypatch):
    seen = {}

    async def fake_reset(account_id):
        seen["account_id"] = account_id
        return 12, True

    monkeypatch.setattr(facebook_commands.facebook_repository, "reset_posts", fake_reset)

    result = await facebook_commands.maybe_handle_facebook_command("B", "/fb_reset xacnhan")

    assert seen == {"account_id": "B"}
    assert "12 bài" in result.messages[0]
    assert "#1" in result.messages[0]


@pytest.mark.asyncio
async def test_fb_reset_khong_xac_nhan_thi_chi_canh_bao_khong_xoa(monkeypatch):
    """Chạm nhầm /fb_reset trong menu Telegram (không đối số) không được xoá gì."""

    async def must_not_reset(account_id):
        raise AssertionError("không được xoá khi chưa xác nhận")

    async def pending(account_id):
        return 7

    monkeypatch.setattr(facebook_commands.facebook_repository, "reset_posts", must_not_reset)
    monkeypatch.setattr(facebook_commands.facebook_repository, "count_pending", pending)

    for text in ("/fb_reset", "/fb_reset ok", "/fb_reset xoa"):
        result = await facebook_commands.maybe_handle_facebook_command("B", text)
        assert "XOÁ TOÀN BỘ" in result.messages[0] and "7 bài chờ duyệt" in result.messages[0]
        assert "/fb_reset xacnhan" in result.messages[0]


@pytest.mark.parametrize("word", ["xacnhan", "XACNHAN", "xác nhận", "Xác Nhận"])
def test_fb_reset_nhan_tu_xac_nhan_co_dau_hoac_khong(word):
    assert facebook_commands._is_reset_confirmed(word)
    assert not facebook_commands._is_reset_confirmed("xac")


@pytest.mark.asyncio
async def test_fb_link_without_affiliate_url_shows_usage_and_never_touches_post(monkeypatch):
    async def fail(*args, **kwargs):
        raise AssertionError("repository must not be touched")

    monkeypatch.setattr(facebook_commands.facebook_repository, "get_post", fail)
    monkeypatch.setattr(facebook_commands.facebook_repository, "set_affiliate_link", fail)

    result = await facebook_commands.maybe_handle_facebook_command("B", "/fb_link 9")

    assert "/fb_link <post_id> <affiliate_url>" in result.messages[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "command,expected",
    [
        ("/fb_link 9 https://s.shopee.vn/aff1 https://s.shopee.vn/aff2", "không thuộc bài"),
        (
            "/fb_link 9 https://shopee.vn/product/1/2 https://evil.example/aff",
            "https://s.shopee.vn/",
        ),
        (
            "/fb_link 9 https://shopee.vn/product/1/2 https://s.shopee.vn.evil.example/x",
            "https://s.shopee.vn/",
        ),
    ],
)
async def test_fb_link_rejects_wrong_source_or_non_shopee_affiliate_host(
    monkeypatch, command, expected
):
    row = {
        "id": 9,
        "status": "PENDING_APPROVAL",
        "original_content": "A https://shopee.vn/product/1/2 B https://shopee.vn/product/3/4",
        "processed_content": "A https://shopee.vn/product/1/2 B https://shopee.vn/product/3/4",
    }

    async def fake_get_post(account_id, post_id):
        return row

    async def fail(*args, **kwargs):
        raise AssertionError("invalid link must not be saved")

    monkeypatch.setattr(facebook_commands.facebook_repository, "get_post", fake_get_post)
    monkeypatch.setattr(facebook_commands.facebook_repository, "set_affiliate_link", fail)
    monkeypatch.setattr(facebook_commands.facebook_repository, "update_content", fail)

    result = await facebook_commands.maybe_handle_facebook_command("B", command)

    assert expected in result.messages[0]


@pytest.mark.asyncio
async def test_fb_link_waits_for_every_product_before_rewriting(monkeypatch):
    first = "https://shopee.vn/product/1/2"
    second = "https://shopee.vn/product/3/4"
    row = {
        "id": 9,
        "status": "PENDING_APPROVAL",
        "original_content": f"A {first} B {second}",
        "processed_content": f"A {first} B {second}",
        "group_id": "g1",
        "sender_name": "Lan",
        "sender_id": "u1",
    }
    links = {}
    rewritten = []

    async def fake_get_post(account_id, post_id):
        return row

    async def fake_set_link(account_id, source_url, affiliate_url):
        links[source_url] = affiliate_url

    async def fake_update(account_id, post_id, content):
        rewritten.append(content)
        return True

    async def fake_media(post_id):
        return []

    async def fake_links(account_id, urls):
        return {u: links[u] for u in urls if u in links}

    async def fake_rewrite(content):
        return "Hai deal hời", True

    repo = facebook_commands.facebook_repository
    monkeypatch.setattr(repo, "get_post", fake_get_post)
    monkeypatch.setattr(repo, "set_affiliate_link", fake_set_link)
    monkeypatch.setattr(repo, "update_content", fake_update)
    monkeypatch.setattr(repo, "get_media", fake_media)
    monkeypatch.setattr(repo, "get_affiliate_links", fake_links)
    monkeypatch.setattr(facebook_commands.facebook_caption, "rewrite_caption", fake_rewrite)

    await facebook_commands.maybe_handle_facebook_command(
        "B", f"/fb_link 9 {second} https://s.shopee.vn/aff2"
    )
    assert links == {second: "https://s.shopee.vn/aff2"} and rewritten == []

    await facebook_commands.maybe_handle_facebook_command(
        "B", f"/fb_link 9 {first} https://s.shopee.vn/aff1"
    )
    assert rewritten == ["Hai deal hời"]


@pytest.mark.asyncio
async def test_fb_ok_posts_to_every_configured_page_and_retries_only_failed_one(monkeypatch):
    row = {
        "id": 42,
        "claim_token": "claim-42",
        "status": "PENDING_APPROVAL",
        "original_content": "Deal không có link Shopee",
        "processed_content": "Deal không có link Shopee",
    }
    targets: dict[str, dict] = {}

    async def fake_get_post(account_id, post_id):
        return row

    async def fake_links(account_id, urls):
        return {}

    async def fake_media(post_id):
        return []

    async def fake_claim(account_id, post_id):
        if row["status"] not in ("PENDING_APPROVAL", "ERROR"):
            return None
        row["status"] = "POSTING"
        return row

    async def fake_ensure_targets(post_id, page_keys):
        for key in page_keys:
            targets.setdefault(
                key, {"page_key": key, "status": "PENDING", "facebook_post_id": None}
            )

    async def fake_list_targets(post_id):
        return list(targets.values())

    calls = {"page1": 0, "page2": 0}

    async def fake_publish(content, media, page_key, *, before_create, on_created):
        calls[page_key] += 1
        await before_create()
        if page_key == "page2" and calls[page_key] == 1:
            raise facebook_commands.FacebookPublishError("page2 tạm lỗi")
        published = type("P", (), {})()
        published.post_id = f"{page_key}-post-id"
        await on_created(published.post_id)
        published.permalink_url = f"https://facebook.com/{page_key}"
        published.visibility_confirmed = True
        return published

    async def fake_record_posted(post_id, page_key, facebook_post_id, permalink_url, **claim):
        targets[page_key] = {
            "page_key": page_key,
            "status": "POSTED",
            "facebook_post_id": facebook_post_id,
        }

    async def fake_record_error(post_id, page_key, message, **claim):
        targets[page_key] = {
            "page_key": page_key,
            "status": "ERROR",
            "facebook_post_id": None,
            "error_message": message,
        }

    async def fake_finalize(account_id, post_id, **claim):
        if all(t["status"] == "POSTED" for t in targets.values()):
            row["status"] = "POSTED"
            return "POSTED"
        row["status"] = "ERROR"
        return "ERROR"

    monkeypatch.setattr(facebook_commands.facebook_repository, "get_post", fake_get_post)
    monkeypatch.setattr(facebook_commands.facebook_repository, "get_affiliate_links", fake_links)
    monkeypatch.setattr(facebook_commands.facebook_repository, "get_media", fake_media)
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def fake_keep(*args):
        yield

    async def fake_creating(post_id, page_key, token):
        assert token == "claim-42"
        targets[page_key]["status"] = "POSTING"

    monkeypatch.setattr(facebook_commands.facebook_repository, "keep_post_claim", fake_keep)
    monkeypatch.setattr(
        facebook_commands.facebook_repository, "mark_target_creating", fake_creating
    )
    monkeypatch.setattr(facebook_commands.facebook_repository, "claim_post", fake_claim)
    monkeypatch.setattr(
        facebook_commands.facebook_repository, "ensure_targets", fake_ensure_targets
    )
    monkeypatch.setattr(facebook_commands.facebook_repository, "list_targets", fake_list_targets)
    monkeypatch.setattr(
        facebook_commands.facebook_repository, "record_target_posted", fake_record_posted
    )
    monkeypatch.setattr(
        facebook_commands.facebook_repository, "record_target_error", fake_record_error
    )
    monkeypatch.setattr(
        facebook_commands.facebook_repository, "finalize_post_status", fake_finalize
    )
    monkeypatch.setattr(facebook_commands, "configured_page_keys", lambda: ["page1", "page2"])
    monkeypatch.setattr(facebook_commands, "publish_page_post", fake_publish)

    first = await facebook_commands.maybe_handle_facebook_command("B", "/fb_ok 42")
    assert "page1" in targets and targets["page1"]["status"] == "POSTED"
    assert targets["page2"]["status"] == "ERROR"
    assert "❌ Page 'page2'" in first.messages[0]
    assert row["status"] == "ERROR"

    second = await facebook_commands.maybe_handle_facebook_command("B", "/fb_ok 42")
    assert targets["page2"]["status"] == "POSTED"
    assert "không tạo lại" in second.messages[0]  # page1 untouched
    assert calls == {"page1": 1, "page2": 2}  # page1 published exactly once, never retried
    assert "tất cả" in second.messages[0].lower() or "tất cả" in second.messages[0]
    assert row["status"] == "POSTED"
    row = {
        "id": 11,
        "status": "PENDING_APPROVAL",
        "original_content": "A https://shopee.vn/product/1/2 B https://shopee.vn/product/3/4",
        "processed_content": "same",
    }

    async def fake_get_post(account_id, post_id):
        return row

    monkeypatch.setattr(facebook_commands.facebook_repository, "get_post", fake_get_post)
    result = await facebook_commands.maybe_handle_facebook_command(
        "B", "/fb_link 11 https://s.shopee.vn/one-aff-link"
    )
    assert "có 2 link Shopee" in result.messages[0]
    assert "<source_url> <affiliate_url>" in result.messages[0]


def _comment_flow(monkeypatch, *, targets, comment_error=None):
    source, affiliate = "https://shopee.vn/product/1/2", "https://s.shopee.vn/aff"
    row = {
        "id": 5,
        "claim_token": "tok",
        "status": "PENDING_APPROVAL",
        "original_content": f"Deal {source}",
        "processed_content": f"Deal hời {source}",
    }
    repo = facebook_commands.facebook_repository
    mocks = {
        name: AsyncMock(return_value=value)
        for name, value in {
            "ensure_targets": None,
            "get_media": [],
            "record_target_posted": None,
            "record_target_comment": None,
            "finalize_post_status": "ERROR",
        }.items()
    }
    for name, mock in mocks.items():
        monkeypatch.setattr(repo, name, mock)
    monkeypatch.setattr(repo, "get_post", AsyncMock(return_value=row))
    monkeypatch.setattr(repo, "get_affiliate_links", AsyncMock(return_value={source: affiliate}))
    monkeypatch.setattr(repo, "claim_post", AsyncMock(return_value=row))
    monkeypatch.setattr(repo, "list_targets", AsyncMock(side_effect=lambda post_id: targets))

    @asynccontextmanager
    async def keep(*args):
        yield

    async def fake_publish(content, media, page_key, **callbacks):
        mocks["captions"].append(content)
        targets[0].update(status="POSTED", facebook_post_id="p1")
        return SimpleNamespace(post_id="p1", permalink_url=None, visibility_confirmed=True)

    mocks["captions"] = []
    mocks["post_comment"] = AsyncMock(side_effect=comment_error, return_value="c1")
    monkeypatch.setattr(repo, "keep_post_claim", keep)
    monkeypatch.setattr(facebook_commands, "configured_page_keys", lambda: ["default"])
    monkeypatch.setattr(facebook_commands, "publish_page_post", fake_publish)
    monkeypatch.setattr(facebook_commands, "post_comment", mocks["post_comment"])
    return mocks, affiliate


@pytest.mark.asyncio
async def test_fb_ok_posts_link_free_caption_then_comments_affiliate_link(monkeypatch):
    targets = [
        {"page_key": "default", "status": "PENDING", "facebook_post_id": None, "comment_id": None}
    ]
    mocks, affiliate = _comment_flow(monkeypatch, targets=targets)

    result = await facebook_commands.maybe_handle_facebook_command("B", "/fb_ok 5")

    fc = facebook_commands.facebook_caption
    # Câu dẫn và câu mở bình luận đổi theo post_id để Page không lặp một câu.
    assert mocks["captions"] == ["Deal hời\n\n" + fc.COMMENT_CTAS[5 % len(fc.COMMENT_CTAS)]]
    mocks["post_comment"].assert_awaited_once_with(
        "p1", fc.build_comment([affiliate], seed=5), "default"
    )
    assert affiliate in mocks["post_comment"].await_args.args[1]
    mocks["record_target_comment"].assert_awaited_once_with(5, "default", "c1", "tok")
    assert mocks["finalize_post_status"].await_args.kwargs["needs_comment"] is True
    assert "đã thả link vào bình luận đầu tiên" in result.messages[0]


@pytest.mark.asyncio
async def test_fb_ok_retry_only_comments_when_post_already_created(monkeypatch):
    targets = [
        {"page_key": "default", "status": "POSTED", "facebook_post_id": "p1", "comment_id": None}
    ]
    mocks, affiliate = _comment_flow(
        monkeypatch,
        targets=targets,
        comment_error=[facebook_commands.FacebookPublishError("thiếu quyền"), "c2"],
    )

    first = await facebook_commands.maybe_handle_facebook_command("B", "/fb_ok 5")
    assert "chưa bình luận được link — thiếu quyền" in first.messages[0]
    mocks["record_target_comment"].assert_not_awaited()

    await facebook_commands.maybe_handle_facebook_command("B", "/fb_ok 5")
    assert mocks["captions"] == []  # post never recreated
    assert mocks["post_comment"].await_count == 2
    mocks["record_target_comment"].assert_awaited_once_with(5, "default", "c2", "tok")


@pytest.mark.asyncio
async def test_fb_loclai_rejects_pending_posts_that_fail_current_filter(monkeypatch):
    rows = [
        {
            "id": 65,
            "original_content": "💸15H BACK MÃ BÁCH HÓA https://s.shopee.vn/7AeDHTeF5m",
            "media_count": 1,
        },
        {
            "id": 70,
            "original_content": "Áo khoác dù chống nắng 159k https://s.shopee.vn/x",
            "media_count": 1,
        },
        {
            "id": 71,
            "original_content": "Quạt mini để bàn siêu êm https://s.shopee.vn/y",
            "media_count": 0,
        },
    ]
    rejected = []

    async def pending(account_id):
        return rows

    async def reject(account_id, post_id):
        rejected.append(post_id)
        return True

    monkeypatch.setattr(facebook_commands.facebook_repository, "list_pending_for_refilter", pending)
    monkeypatch.setattr(facebook_commands.facebook_repository, "reject_post", reject)

    result = await facebook_commands.maybe_handle_facebook_command("acc", "/fb_loclai")

    assert rejected == [65, 71]
    text = result.messages[0]
    assert "Đã bỏ 2/3" in text and "#65: chỉ báo mã giảm giá" in text
    assert "#71: có caption nhưng không có ảnh" in text


# ── /fb_link <post_id> auto: tự tạo link affiliate qua lcta ──


def _auto_fixture(monkeypatch, original: str, *, cached: dict | None = None):
    """Fake repository cho bài #9 + kho link; trả dict ghi lại những gì đã lưu."""
    from services import lcta_affiliate_client

    store = dict(cached or {})
    saved = {"links": [], "content": None}
    row = {
        "id": 9,
        "status": "PENDING_APPROVAL",
        "original_content": original,
        "processed_content": original,
        "group_id": "g1",
        "sender_name": "Lan",
        "sender_id": "u1",
    }

    async def fake_get_post(account_id, post_id):
        return {**row, "processed_content": saved["content"] or row["processed_content"]}

    async def fake_set_link(account_id, source_url, affiliate_url):
        assert account_id == "B"
        saved["links"].append((source_url, affiliate_url))
        store[source_url] = affiliate_url

    async def fake_links(account_id, urls):
        return {u: store[u] for u in urls if u in store}

    async def fake_update(account_id, post_id, content):
        saved["content"] = content
        return True

    async def fake_media(post_id):
        return []

    async def fake_rewrite(content):
        return "Bài AI viết lại", True

    repo = facebook_commands.facebook_repository
    monkeypatch.setattr(repo, "get_post", fake_get_post)
    monkeypatch.setattr(repo, "set_affiliate_link", fake_set_link)
    monkeypatch.setattr(repo, "get_affiliate_links", fake_links)
    monkeypatch.setattr(repo, "update_content", fake_update)
    monkeypatch.setattr(repo, "get_media", fake_media)
    monkeypatch.setattr(facebook_commands.facebook_caption, "rewrite_caption", fake_rewrite)
    monkeypatch.setenv("LCTA_API_KEY", "k")
    return saved, lcta_affiliate_client


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["/fb_link 9 auto", "/fb_link 9 AUTO", "/fb_link auto 9"])
async def test_fb_link_auto_creates_every_missing_link_then_rewrites(monkeypatch, command):
    s1, s2 = "https://shopee.vn/product/1/2", "https://shope.ee/abc"
    a1 = "https://s.shopee.vn/an_redir?origin_link=1&affiliate_id=7&sub_id=facebook----"
    a2 = "https://s.shopee.vn/an_redir?origin_link=2&affiliate_id=7&sub_id=facebook----"
    saved, lcta = _auto_fixture(monkeypatch, f"Deal {s1} và {s2}")
    calls = []

    async def fake_create(urls, channel="facebook"):
        calls.append((list(urls), channel))
        return lcta.LinkResult(created={s1: a1, s2: a2})

    monkeypatch.setattr(lcta, "create_affiliate_links", fake_create)

    result = await facebook_commands.maybe_handle_facebook_command("B", command)

    assert calls == [([s1, s2], "facebook")]
    assert saved["links"] == [(s1, a1), (s2, a2)]
    assert saved["content"] == "Bài AI viết lại"  # đủ link -> _auto_rewrite chạy như /fb_link tay
    message = result.messages[0]
    assert "Đã tạo và lưu 2/2 link affiliate" in message
    assert "AI đã viết lại" in message
    assert "💬 Bình luận đầu tiên:" in message and a1 in message and a2 in message
    assert "chưa được đổi sang affiliate" not in message
    assert "\n/fb_ok 9\n/fb_boqua 9" in message


@pytest.mark.asyncio
async def test_fb_link_auto_only_sends_links_still_missing_and_is_safe_to_repeat(monkeypatch):
    s1, s2 = "https://shopee.vn/product/1/2", "https://shopee.vn/product/3/4"
    a1, a2 = "https://s.shopee.vn/old1", "https://s.shopee.vn/an_redir?origin_link=2"
    saved, lcta = _auto_fixture(monkeypatch, f"Deal {s1} {s2}", cached={s1: a1})
    calls = []

    async def fake_create(urls, channel="facebook"):
        calls.append(list(urls))
        return lcta.LinkResult(created={u: a2 for u in urls})

    monkeypatch.setattr(lcta, "create_affiliate_links", fake_create)

    await facebook_commands.maybe_handle_facebook_command("B", "/fb_link 9 auto")
    second = await facebook_commands.maybe_handle_facebook_command("B", "/fb_link 9 auto")

    assert calls == [[s2]]  # link đã có affiliate không gửi lại; lần 2 không gọi API
    assert saved["links"] == [(s2, a2)]
    assert "đã có đủ link affiliate" in second.messages[0]


@pytest.mark.asyncio
async def test_fb_link_auto_reports_failed_links_and_keeps_post_blocked(monkeypatch):
    s1, s2 = "https://shopee.vn/product/1/2", "https://shope.ee/bad"
    a1 = "https://s.shopee.vn/an_redir?origin_link=1"
    saved, lcta = _auto_fixture(monkeypatch, f"Deal {s1} {s2}")

    async def fake_create(urls, channel="facebook"):
        return lcta.LinkResult(created={s1: a1}, errors=[(s2, "không giải được link")])

    monkeypatch.setattr(lcta, "create_affiliate_links", fake_create)

    result = await facebook_commands.maybe_handle_facebook_command("B", "/fb_link 9 auto")
    message = result.messages[0]

    assert saved["links"] == [(s1, a1)]
    assert saved["content"] is None  # còn thiếu link -> chưa viết lại bài
    assert "1/2 link affiliate" in message
    assert f"- {s2} (không giải được link)" in message
    assert "/fb_link 9 <source_url> <affiliate_url>" in message
    assert "chưa được đổi sang affiliate" in message  # preview vẫn cảnh báo
    ok = await facebook_commands.maybe_handle_facebook_command("B", "/fb_ok 9")
    assert "chưa có affiliate" in ok.messages[0] and "/fb_link 9 auto" in ok.messages[0]


@pytest.mark.asyncio
async def test_fb_link_auto_rejects_non_shopee_affiliate_from_api(monkeypatch):
    s1 = "https://shopee.vn/product/1/2"
    saved, lcta = _auto_fixture(monkeypatch, f"Deal {s1}")

    async def fake_create(urls, channel="facebook"):
        return lcta.LinkResult(created={s1: "https://evil.example/aff"})

    monkeypatch.setattr(lcta, "create_affiliate_links", fake_create)

    result = await facebook_commands.maybe_handle_facebook_command("B", "/fb_link 9 auto")

    assert saved["links"] == []
    assert "0/1 link affiliate" in result.messages[0]
    assert "không phải s.shopee.vn" in result.messages[0]


@pytest.mark.asyncio
async def test_fb_link_auto_without_key_tells_manual_syntax_and_calls_nothing(monkeypatch):
    s1 = "https://shopee.vn/product/1/2"
    saved, lcta = _auto_fixture(monkeypatch, f"Deal {s1}")
    monkeypatch.delenv("LCTA_API_KEY")

    def no_network(request):
        raise AssertionError("không được gọi mạng khi thiếu key")

    import httpx

    from services import http_client

    monkeypatch.setattr(
        http_client, "_client", httpx.AsyncClient(transport=httpx.MockTransport(no_network))
    )

    result = await facebook_commands.maybe_handle_facebook_command("B", "/fb_link 9 auto")

    assert saved["links"] == []
    assert "Chưa cấu hình tạo link tự động" in result.messages[0]
    assert "/fb_link 9 <affiliate_url>" in result.messages[0]
    # Preview chưa có key thì không gợi "auto", chỉ dòng nhập tay.
    assert "/fb_link 9 auto" not in result.messages[0]


@pytest.mark.asyncio
async def test_fb_link_auto_api_error_falls_back_to_manual_hint(monkeypatch):
    s1 = "https://shopee.vn/product/1/2"
    saved, lcta = _auto_fixture(monkeypatch, f"Deal {s1}")

    async def fake_create(urls, channel="facebook"):
        return lcta.LinkResult(errors=[(s1, "lcta không phản hồi trong 25 giây")])

    monkeypatch.setattr(lcta, "create_affiliate_links", fake_create)

    result = await facebook_commands.maybe_handle_facebook_command("B", "/fb_link 9 auto")

    assert saved["links"] == []
    assert "không phản hồi trong 25 giây" in result.messages[0]
    assert "/fb_link 9 <source_url> <affiliate_url>" in result.messages[0]


@pytest.mark.asyncio
async def test_fb_link_auto_on_post_without_shopee_links(monkeypatch):
    saved, lcta = _auto_fixture(monkeypatch, "Bài không có link")

    async def fail(*args, **kwargs):
        raise AssertionError("không có link thì không gọi lcta")

    monkeypatch.setattr(lcta, "create_affiliate_links", fail)
    result = await facebook_commands.maybe_handle_facebook_command("B", "/fb_link 9 auto")
    assert "không có link Shopee" in result.messages[0]


@pytest.mark.asyncio
async def test_preview_suggests_auto_only_when_key_configured(monkeypatch):
    s1 = "https://shopee.vn/product/1/2"
    _auto_fixture(monkeypatch, f"Deal {s1}")

    with_key = await facebook_commands._preview("B", 9)
    monkeypatch.delenv("LCTA_API_KEY")
    without_key = await facebook_commands._preview("B", 9)

    assert "/fb_link 9 auto" in with_key and "/fb_link 9 <link-affiliate>" in with_key
    assert "/fb_link 9 auto" not in without_key and "/fb_link 9 <link-affiliate>" in without_key
    for text in (with_key, without_key):
        assert all(line.count("_") < 2 for line in text.splitlines() if line.startswith("/fb_"))
