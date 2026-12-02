"""Test services/x_reader.py (đọc bài/thread X) và chỗ nối vào web_reader, article_reader,
chat_context - dữ liệu giả, không gọi mạng."""

import json

import httpx
import pytest

from services import article_reader, chat_context, web_reader, x_reader

ROOT, MID, LAST, OTHER_REPLY, QUOTED, PARENT = (
    "1977755427569111362",
    "1977755430093980034",
    "1977755433172443626",
    "1977755431000000000",
    "1933551237296775168",
    "1977755400000000000",
)


def _payload(post_id, text, *, author="karpathy", parent=None, **extra):
    data = {
        "__typename": "Tweet",
        "id_str": post_id,
        "text": text,
        "lang": "en",
        "created_at": "2025-10-13T15:16:42.000Z",
        "favorite_count": 1234,
        "user": {"screen_name": author, "name": author.capitalize()},
        "entities": {},
    }
    if parent:
        data["in_reply_to_status_id_str"] = parent
    data.update(extra)
    return data


def _escaped(obj) -> str:
    # Trang x.com nhúng JSON trong chuỗi JS: dấu " thành \".
    return json.dumps(obj, separators=(",", ":")).replace('"', '\\"')


class FakeX:
    """Giả cdn.syndication + trang x.com; đếm lệnh để kiểm trần."""

    def __init__(self, posts: dict, pages: dict | None = None):
        self.posts = posts
        self.pages = pages or {}
        self.synd_calls: list[str] = []
        self.page_calls: list[str] = []
        self.fail_synd = False

    async def fetch(self, url, *, params=None, headers=None, timeout_sec, max_bytes):
        if url == x_reader.SYND_URL:
            post_id = params["id"]
            self.synd_calls.append(post_id)
            if self.fail_synd:
                raise httpx.ConnectError("boom")
            if post_id not in self.posts:
                return 404, "application/json", b""
            return 200, "application/json", json.dumps(self.posts[post_id]).encode()
        post_id = url.rsplit("/", 1)[-1]
        self.page_calls.append(post_id)
        page = self.pages.get(post_id)
        if page is None:
            return 503, "text/html", b""
        return 200, "text/html; charset=utf-8", page.encode()


@pytest.fixture
def thread_posts():
    quoted = _payload(QUOTED, "Software 2.0 &amp; more", author="someone")
    return {
        PARENT: _payload(PARENT, "What are you building next?", author="fan"),
        ROOT: _payload(
            ROOT,
            "@fan Excited to release new repo: nanochat! https://t.co/AAA https://t.co/IMG",
            parent=PARENT,
            note_tweet={"id": "x"},
            entities={
                "urls": [{"url": "https://t.co/AAA", "expanded_url": "https://github.com/k/n"}],
                "media": [{"url": "https://t.co/IMG"}],
            },
            mediaDetails=[
                {
                    "type": "photo",
                    "url": "https://t.co/IMG",
                    "media_url_https": "https://pbs.twimg.com/media/a.png",
                }
            ],
            quoted_tweet=quoted,
        ),
        MID: _payload(MID, "Second post of the thread", parent=ROOT),
        OTHER_REPLY: _payload(OTHER_REPLY, "nice!", author="random", parent=ROOT),
        LAST: _payload(LAST, "Third and last post", parent=MID),
    }


@pytest.fixture
def thread_pages():
    full = (
        "Excited to release new repo: nanochat! https://t.co/ZZZ\n\nIt weighs ~8,000 lines "
        "of imo quite clean code and it\\u2019s fun."
    )
    root_page = (
        "<html>"
        + _escaped({"rest_id": ROOT})
        + _escaped({"rest_id": MID})
        + _escaped({"rest_id": OTHER_REPLY})
        + _escaped({"text": full})
        + _escaped({"expanded_url": "https://github.com/k/n", "url": "https://t.co/ZZZ"})
        + "</html>"
    )
    mid_page = "<html>" + _escaped({"rest_id": MID}) + _escaped({"rest_id": LAST}) + "</html>"
    last_page = "<html>" + _escaped({"rest_id": LAST}) + "</html>"
    return {ROOT: root_page, MID: mid_page, LAST: last_page}


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://x.com/karpathy/status/123456", x_reader.Target("123456", "karpathy")),
        ("https://twitter.com/jack/status/20?s=20&t=abc", x_reader.Target("20", "jack")),
        ("https://mobile.twitter.com/jack/statuses/20", x_reader.Target("20", "jack")),
        ("https://fxtwitter.com/jack/status/20/photo/1", x_reader.Target("20", "jack")),
        ("https://x.com/i/web/status/20", x_reader.Target("20", None)),
        ("https://x.com/i/status/20", x_reader.Target("20", None)),
        (
            "https://publish.twitter.com/?url=https://twitter.com/jack/status/20",
            x_reader.Target("20", "jack"),
        ),
        ("https://x.com/home", None),
        ("https://x.com/jack", None),
        ("https://x.com.evil.com/jack/status/20", None),
        ("https://notx.com/jack/status/20", None),
        ("ftp://x.com/jack/status/20", None),
        ("20", None),
    ],
)
def test_nhan_dien_link_x(url, expected):
    assert x_reader.parse_target(url) == expected
    assert x_reader.is_x_url(url) is (expected is not None)


def test_id_tran_chi_nhan_khi_cho_phep():
    assert x_reader.parse_target("1977755427569111362", allow_id=True) == x_reader.Target(
        "1977755427569111362"
    )


def test_lam_sach_chu_bai(thread_posts):
    post = x_reader.to_post(thread_posts[ROOT])
    # Bỏ @tên đầu câu của bài trả lời, bỏ link ảnh t.co, mở link t.co.
    assert post.text == "Excited to release new repo: nanochat! https://github.com/k/n"
    assert post.photos == ["https://pbs.twimg.com/media/a.png"]
    assert post.quote is not None and post.quote.text == "Software 2.0 & more"
    assert post.is_note and post.parent == PARENT


async def test_ghep_thread_tu_bai_giua(monkeypatch, thread_posts, thread_pages):
    fake = FakeX(thread_posts, thread_pages)
    monkeypatch.setattr(x_reader, "_fetch", fake.fetch)

    thread = await x_reader.fetch_thread(f"https://x.com/karpathy/status/{MID}")

    # Đi ngược tới bài gốc của tác giả, đi xuôi qua trang; bình luận người khác bị bỏ.
    assert [p.id for p in thread.posts] == [ROOT, MID, LAST]
    assert [p.author for p in thread.context] == ["fan"]
    assert not thread.partial and thread.page_ok and thread.longform_missing == 0
    # Bài dài lấy đủ chữ từ trang dù X gói link t.co khác syndication.
    assert thread.posts[0].full_text.startswith(
        "Excited to release new repo: nanochat! https://github"
    )
    assert "it’s fun." in thread.posts[0].full_text
    assert thread.url == f"https://x.com/karpathy/status/{MID}"

    text = x_reader.format_thread(thread)
    assert text.startswith("🐦 Thread của Karpathy (@karpathy) trên X\n3 bài · 22:16 13/10/2025")
    assert "↩️ Đang trả lời @fan: What are you building next?" in text
    assert "1/3 Excited to release" in text and "3/3 Third and last post" in text
    assert "🖼️ 1 ảnh" in text
    assert "💬 Trích dẫn @someone: Software 2.0 & more" in text
    assert "nice!" not in text
    assert text.endswith(f"🔗 https://x.com/karpathy/status/{MID}")


async def test_bai_khong_ton_tai(monkeypatch):
    monkeypatch.setattr(x_reader, "_fetch", FakeX({}).fetch)
    with pytest.raises(x_reader.XPostUnavailable):
        await x_reader.fetch_thread("https://x.com/jack/status/1")


async def test_loi_mang_khong_bi_coi_la_bai_bi_xoa(monkeypatch, thread_posts):
    fake = FakeX(thread_posts)
    fake.fail_synd = True
    monkeypatch.setattr(x_reader, "_fetch", fake.fetch)
    with pytest.raises(x_reader.XReaderError) as info:
        await x_reader.fetch_thread(f"https://x.com/karpathy/status/{ROOT}")
    assert not isinstance(info.value, x_reader.XPostUnavailable)


async def test_khong_tai_duoc_trang_van_tra_bai_kem_ghi_chu(monkeypatch, thread_posts):
    fake = FakeX({LAST: thread_posts[LAST], MID: thread_posts[MID], ROOT: thread_posts[ROOT]})
    monkeypatch.setattr(x_reader, "_fetch", fake.fetch)
    monkeypatch.setattr(x_reader.asyncio, "sleep", _no_sleep)

    thread = await x_reader.fetch_thread(f"https://x.com/karpathy/status/{MID}")

    assert [p.id for p in thread.posts] == [ROOT, MID]
    assert not thread.page_ok and thread.longform_missing == 1
    text = x_reader.format_thread(thread)
    assert "chưa dò được các bài tiếp theo" in text
    assert "1 bài dài chỉ lấy được phần đầu" in text
    # Thử lại trang 1 lần rồi thôi, không vượt trần.
    assert len(fake.page_calls) <= x_reader.MAX_PAGES


async def _no_sleep(_seconds):
    return None


async def test_tran_so_id_kiem_moi_vong(monkeypatch, thread_posts):
    many = [str(1977755440000000000 + i) for i in range(20)]
    page = "<html>" + "".join(_escaped({"rest_id": i}) for i in many) + "</html>"
    posts = {LAST: _payload(LAST, "single post")}
    posts.update({i: _payload(i, "reply", author="random", parent=LAST) for i in many})
    fake = FakeX(posts, {LAST: page})
    monkeypatch.setattr(x_reader, "_fetch", fake.fetch)

    thread = await x_reader.fetch_thread(f"https://x.com/karpathy/status/{LAST}")

    assert [p.id for p in thread.posts] == [LAST]
    assert len(fake.synd_calls) == 1 + x_reader.MAX_PROBE_PER_HOP


def test_cat_bot_thread_dai(thread_posts):
    posts = [x_reader.to_post(_payload(str(10**18 + i), "chữ " * 100)) for i in range(10)]
    thread = x_reader.Thread(start_id=posts[0].id, posts=posts)
    text = x_reader.format_thread(thread, max_chars=1500)
    assert len(text) < 1800
    assert "[... thread dài, đã cắt bớt" in text
    assert text.endswith(thread.url)


# ─── Nối vào web_reader (chat AI, /agent doc_link) ───────────────────────────


async def test_read_url_doc_link_x_bang_x_reader(monkeypatch):
    async def fake_read_text(url, *, max_chars):
        return f"thread {url} {max_chars}"

    async def no_jina(*args, **kwargs):
        raise AssertionError("không được gọi Jina")

    monkeypatch.setattr(x_reader, "read_text", fake_read_text)
    monkeypatch.setattr(web_reader, "_get_public", no_jina)
    text = await web_reader.read_url("https://x.com/jack/status/20")
    assert text.startswith("thread https://x.com/jack/status/20")


async def test_read_url_x_bi_xoa_bao_loi_khong_thu_jina(monkeypatch):
    async def gone(url, *, max_chars):
        raise x_reader.XPostUnavailable("bài đã bị ẩn hoặc xoá")

    async def no_jina(*args, **kwargs):
        raise AssertionError("không được gọi Jina")

    monkeypatch.setattr(x_reader, "read_text", gone)
    monkeypatch.setattr(web_reader, "_get_public", no_jina)
    with pytest.raises(web_reader.WebReaderError, match="bài X"):
        await web_reader.read_url("https://x.com/jack/status/20")


async def test_read_url_x_loi_mang_quay_ve_jina(monkeypatch):
    async def broken(url, *, max_chars):
        raise x_reader.XReaderError("X trả HTTP 500")

    async def jina(url, **kwargs):
        return httpx.Response(200, text="jina text", request=httpx.Request("GET", url))

    async def public(url):
        return url

    monkeypatch.setattr(x_reader, "read_text", broken)
    monkeypatch.setattr(web_reader, "_get_public", jina)
    monkeypatch.setattr(web_reader, "normalize_public_http_url_async", public)
    assert await web_reader.read_url("https://x.com/jack/status/20") == "jina text"


# ─── Dán link trong chat ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text,expected",
    [
        ("https://x.com/karpathy/status/123", ("url", "https://x.com/karpathy/status/123")),
        ("đọc bài này https://twitter.com/a/status/9.", ("url", "https://twitter.com/a/status/9")),
        # Kèm yêu cầu (dịch, tóm tắt, hỏi) -> chat AI đọc link rồi trả lời.
        ("dịch giúp anh https://x.com/karpathy/status/123", None),
        ("tóm tắt https://x.com/karpathy/status/123", None),
        ("https://x.com/karpathy", None),
    ],
)
def test_find_request_link_x(text, expected):
    assert article_reader.find_request(text) == expected


async def test_dan_link_x_tra_nguyen_thread_kem_goi_y_dich(monkeypatch, thread_posts, thread_pages):
    monkeypatch.setattr(x_reader, "_fetch", FakeX(thread_posts, thread_pages).fetch)
    reply = await article_reader.maybe_handle(f"https://x.com/karpathy/status/{ROOT}")
    assert reply.startswith("🐦 Thread của Karpathy")
    assert reply.endswith(
        'nhắn "dịch bài này" để em dịch sang tiếng Việt, "tóm tắt bài này" để tóm gọn.'
    )


async def test_khong_hoi_noi_tiep_duoc_thi_khong_goi_y_dich(
    monkeypatch, thread_posts, thread_pages
):
    monkeypatch.setattr(x_reader, "_fetch", FakeX(thread_posts, thread_pages).fetch)
    reply = await article_reader.maybe_handle(
        f"https://x.com/karpathy/status/{ROOT}", follow_up=False
    )
    assert reply.startswith("🐦 Thread của Karpathy") and "dịch bài này" not in reply


async def test_cong_doc_bai_goi_y_dich_theo_quyen_doc_link(monkeypatch):
    from services import quick_reply

    seen = {}

    async def fake_handle(text, *, follow_up=True):
        seen["follow_up"] = follow_up
        return "ok"

    monkeypatch.setattr(article_reader, "maybe_handle", fake_handle)
    monkeypatch.setenv("CHAT_READ_LINKS_MEMBERS", "0")
    turn = quick_reply.QuickTurn(-5, "https://x.com/a/status/1", "zalo", False, True)
    assert await quick_reply._article(turn) == "ok"
    assert seen["follow_up"] is False


async def test_bai_tieng_viet_khong_goi_y_dich(monkeypatch):
    posts = {LAST: _payload(LAST, "Chào cả nhà", lang="vi")}
    monkeypatch.setattr(x_reader, "_fetch", FakeX(posts, {}).fetch)
    monkeypatch.setattr(x_reader.asyncio, "sleep", _no_sleep)
    reply = await article_reader.maybe_handle(f"https://x.com/karpathy/status/{LAST}")
    assert "Chào cả nhà" in reply and "dịch bài này" not in reply


async def test_dan_link_x_loi_bao_that(monkeypatch):
    monkeypatch.setattr(x_reader, "_fetch", FakeX({}).fetch)
    reply = await article_reader.maybe_handle("https://x.com/jack/status/1")
    assert reply.startswith("❌ Không đọc được bài X này (bài không tồn tại")
    assert reply.endswith("https://x.com/jack/status/1")


@pytest.mark.parametrize("text", ["dịch bài này", "tóm tắt thread này", "tweet này nói gì"])
def test_cau_noi_tiep_ve_thread_vua_doc(text):
    assert chat_context._PAGE_FOLLOW_UP_RE.search(text)
