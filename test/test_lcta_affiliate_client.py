"""API lcta tạo link affiliate: mock bằng httpx.MockTransport, không ra mạng thật."""

import asyncio
import json
import logging

import httpx
import pytest

from services import http_client, lcta_affiliate_client as lcta

SRC1 = "https://shopee.vn/product/1/2"
SRC2 = "https://shopee.vn/product/3/4"
AFF1 = "https://s.shopee.vn/an_redir?origin_link=x&affiliate_id=1&sub_id=facebook----"
AFF2 = "https://s.shopee.vn/an_redir?origin_link=y&affiliate_id=1&sub_id=facebook----"


def _install(monkeypatch, handler):
    """Thay client dùng chung bằng MockTransport; trả danh sách request đã nhận."""
    seen = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    monkeypatch.setattr(
        http_client, "_client", httpx.AsyncClient(transport=httpx.MockTransport(wrapped))
    )
    monkeypatch.setenv("LCTA_API_KEY", "secret-key-123")
    monkeypatch.delenv("LCTA_API_URL", raising=False)
    return seen


@pytest.mark.asyncio
async def test_single_link_sends_key_header_and_returns_affiliate(monkeypatch, caplog):
    def handler(request):
        assert request.headers["x-api-key"] == "secret-key-123"
        assert json.loads(request.content) == {"urls": [SRC1], "channel": "facebook"}
        return httpx.Response(
            200, json={"ok": True, "results": [{"ok": True, "affiliate_url": AFF1}]}
        )

    seen = _install(monkeypatch, handler)
    with caplog.at_level(logging.DEBUG):
        result = await lcta.create_affiliate_links([SRC1])

    assert seen[0].method == "POST"
    assert str(seen[0].url) == "https://lcta.pages.dev/api/bot/create"
    assert result.created == {SRC1: AFF1} and result.errors == [] and not result.disabled
    assert "secret-key-123" not in caplog.text


@pytest.mark.asyncio
async def test_batch_matches_by_echoed_url_and_reports_per_link_error(monkeypatch):
    def handler(request):
        # Trả ngược thứ tự + echo link gốc: phải ghép theo url chứ không theo vị trí.
        return httpx.Response(
            200,
            json=[
                {"ok": False, "url": SRC2, "error": "không giải được link rút gọn"},
                {"ok": True, "url": SRC1, "affiliate_url": AFF1, "deduped": True},
            ],
        )

    _install(monkeypatch, handler)
    result = await lcta.create_affiliate_links([SRC1, SRC2])

    assert result.created == {SRC1: AFF1}
    assert result.errors == [(SRC2, "không giải được link rút gọn")]


@pytest.mark.asyncio
async def test_batch_without_echo_matches_by_order_and_flags_missing_items(monkeypatch):
    def handler(request):
        return httpx.Response(200, json={"results": [{"ok": True, "affiliate_url": AFF2}]})

    _install(monkeypatch, handler)
    result = await lcta.create_affiliate_links([SRC1, SRC2])

    assert result.created == {SRC1: AFF2}
    assert result.errors == [(SRC2, "lcta không trả kết quả cho link này")]


@pytest.mark.asyncio
async def test_more_than_ten_links_are_split_into_batches(monkeypatch):
    sources = [f"https://shopee.vn/product/9/{i}" for i in range(12)]

    def handler(request):
        urls = json.loads(request.content)["urls"]
        assert len(urls) <= 10
        return httpx.Response(
            200,
            json=[{"ok": True, "affiliate_url": f"https://s.shopee.vn/a{u[-2:]}"} for u in urls],
        )

    seen = _install(monkeypatch, handler)
    result = await lcta.create_affiliate_links(sources)

    assert len(seen) == 2 and len(result.created) == 12 and not result.errors


@pytest.mark.asyncio
async def test_missing_key_disables_feature_without_network(monkeypatch):
    def handler(request):
        raise AssertionError("không được gọi mạng khi thiếu key")

    _install(monkeypatch, handler)
    monkeypatch.delenv("LCTA_API_KEY")

    assert not lcta.enabled()
    result = await lcta.create_affiliate_links([SRC1])
    assert result.disabled and result.created == {}
    assert result.errors == [(SRC1, lcta.DISABLED_REASON)]


@pytest.mark.asyncio
async def test_empty_input_returns_without_network(monkeypatch):
    def handler(request):
        raise AssertionError("không được gọi mạng khi không có link")

    _install(monkeypatch, handler)
    result = await lcta.create_affiliate_links([])
    assert result.created == {} and result.errors == [] and not result.disabled


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response,expected",
    [
        (lambda: httpx.Response(401, json={"error": "unauthorized"}), "401"),
        (lambda: httpx.Response(500, text="boom"), "HTTP 500"),
        (lambda: httpx.Response(200, text="<html>"), "không gọi được lcta"),
        (lambda: httpx.Response(200, json={"ok": True}), "không đọc được phản hồi"),
    ],
)
async def test_api_failures_become_errors_not_exceptions(monkeypatch, caplog, response, expected):
    _install(monkeypatch, lambda request: response())
    with caplog.at_level(logging.WARNING):
        result = await lcta.create_affiliate_links([SRC1, SRC2])

    assert result.created == {} and not result.disabled
    assert [u for u, _ in result.errors] == [SRC1, SRC2]
    assert all(expected in reason for _, reason in result.errors)
    assert "secret-key-123" not in caplog.text


@pytest.mark.asyncio
async def test_network_error_and_timeout_fall_back_to_errors(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("refused")

    _install(monkeypatch, handler)
    result = await lcta.create_affiliate_links([SRC1])
    assert result.errors == [(SRC1, "không gọi được lcta (ConnectError)")]

    async def slow(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json=[])

    monkeypatch.setattr(
        http_client, "_client", httpx.AsyncClient(transport=httpx.MockTransport(slow))
    )
    monkeypatch.setattr(lcta, "TOTAL_TIMEOUT_SEC", 0.05)
    result = await lcta.create_affiliate_links([SRC1])
    assert result.created == {} and "không phản hồi" in result.errors[0][1]


@pytest.mark.asyncio
async def test_custom_base_url_from_env(monkeypatch):
    def handler(request):
        return httpx.Response(200, json=[{"ok": True, "affiliate_url": AFF1}])

    seen = _install(monkeypatch, handler)
    monkeypatch.setenv("LCTA_API_URL", "https://lcta.example.test/")
    await lcta.create_affiliate_links([SRC1])
    assert str(seen[0].url) == "https://lcta.example.test/api/bot/create"
