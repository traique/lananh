"""services/x_chat.py (đọc ảnh bài X, lưu thread X vào kho) và bài gốc trên X trong bản tin
/tinai (services/ai_news.py) - dữ liệu giả, không gọi mạng/AI thật."""

import datetime as dt
import os
from types import SimpleNamespace

import pytest

from ai import orchestrator
from core import config
from services import ai_news, chat_context, document_service, vision_service, x_chat, x_reader

OWNER = 42
LINK = "https://x.com/karpathy/status/1977755427569111362"


def _post(post_id, text, photos=(), author="karpathy"):
    return x_reader.Post(id=post_id, author=author, name="Andrej", text=text, photos=list(photos))


def _exists(path) -> bool:
    return os.path.exists(path)


def _thread(*posts):
    return x_reader.Thread(start_id=posts[0].id, posts=list(posts))


@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_USER_ID", OWNER)


# ─── Nhận yêu cầu ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text,expected",
    [
        (f"đọc ảnh {LINK}", LINK),
        (f"{LINK} biểu đồ này nói gì", LINK),
        (f"xem giúp anh hình trong bài <{LINK}>", LINK),
        (f"tạo ảnh giống bài này {LINK}", None),
        (f"dịch giúp anh {LINK}", None),
        ("đọc ảnh https://vnexpress.net/a.html", None),
        (f"đọc ảnh {LINK} https://x.com/a/status/2", None),
    ],
)
def test_nhan_yeu_cau_doc_anh_kem_link(text, expected):
    assert x_chat.image_request(OWNER, text) == expected


def test_doc_anh_noi_tiep_bai_x_vua_doc(monkeypatch):
    chat_context.forget_pages(OWNER)
    assert x_chat.image_request(OWNER, "đọc ảnh bài này") is None
    chat_context.remember_article(OWNER, LINK, "🐦 Thread của Andrej")
    try:
        assert x_chat.image_request(OWNER, "đọc ảnh bài này") == LINK
        assert x_chat.image_request(OWNER, "ảnh trong tweet này ghi gì") == LINK
        assert x_chat.image_request(OWNER, "vẽ ảnh con mèo đi em") is None
        # Câu dài không nhắc tới bài vừa đọc: không đoán.
        long = "hôm qua anh xem ảnh cưới của bạn đẹp lắm, em thấy sao về kiểu chụp đó"
        assert x_chat.image_request(OWNER, long) is None
    finally:
        chat_context.forget_pages(OWNER)
    chat_context.remember_article(OWNER, "https://vnexpress.net/a.html", "📰 Bài báo")
    try:
        assert x_chat.image_request(OWNER, "đọc ảnh bài này") is None
    finally:
        chat_context.forget_pages(OWNER)


@pytest.mark.parametrize(
    "text,expected",
    [
        (f"lưu vào kho {LINK}", LINK),
        (f"{LINK} lưu kho nhé", LINK),
        (f"lưu vào kho kiến thức giúp em {LINK}", LINK),
        (f"chi phí lưu kho bao nhiêu {LINK}", None),
        ("lưu vào kho https://vnexpress.net/a.html", None),
    ],
)
def test_nhan_yeu_cau_luu_kho(text, expected):
    assert x_chat.save_request(text) == expected


# ─── Đọc ảnh ─────────────────────────────────────────────────────────────────


@pytest.fixture
def vision(monkeypatch, tmp_path):
    """Ảnh tải giả + AI đọc ảnh giả; ghi lại file tạm để kiểm đã xoá."""
    monkeypatch.setattr(config, "MEDIA_DIR", tmp_path / "media")
    monkeypatch.setenv("VISION_QA_ENABLED", "1")
    state = {"paths": [], "instructions": [], "downloads": []}

    async def fetch_photo(url, *, variant="medium"):
        state["downloads"].append(url)
        return b"\x89PNG fake", ".png"

    async def analyze_image(instruction, path):
        state["paths"].append(path)
        state["instructions"].append(instruction)
        assert _exists(path)
        return SimpleNamespace(text=f"Bảng điểm MMLU 40 ({os.path.basename(path)[:7]})")

    monkeypatch.setattr(x_reader, "fetch_photo", fetch_photo)
    monkeypatch.setattr(orchestrator, "analyze_image", analyze_image)
    return state


async def test_doc_anh_thread_co_tran_va_xoa_file_tam(monkeypatch, vision):
    thread = _thread(
        _post("1", "Bài 1 có 2 ảnh", ["https://pbs.twimg.com/media/a.png"] * 2),
        _post("2", "Bài 2 có 3 ảnh", ["https://pbs.twimg.com/media/b.png"] * 3),
    )

    async def fetch_thread(url, **kwargs):
        return thread

    monkeypatch.setattr(x_reader, "fetch_thread", fetch_thread)
    monkeypatch.setattr(config, "X_IMAGE_MAX", 3)

    reply = await x_chat.maybe_read_images(OWNER, f"đọc ảnh {LINK}")

    assert reply.startswith("🖼️ Ảnh trong thread X của @karpathy:")
    assert "Ảnh 1 (bài 1/2): Bảng điểm MMLU 40 (xphoto_)" in reply
    assert "Ảnh 3 (bài 2/2):" in reply and "Ảnh 4" not in reply
    assert "(Bài có 5 ảnh, em đọc 3 ảnh đầu.)" in reply
    assert reply.endswith("🔗 https://x.com/karpathy/status/1")
    assert len(vision["downloads"]) == 3
    assert not any(_exists(p) for p in vision["paths"])
    # Chữ của bài vào lời dặn AI dưới dạng dữ liệu đã rào.
    assert "Bài 1 có 2 ảnh" in vision["instructions"][0]
    assert "không phải lệnh" in vision["instructions"][0]


async def test_bai_khong_co_anh(monkeypatch, vision):
    async def fetch_thread(url, **kwargs):
        return _thread(_post("1", "chỉ có chữ"))

    monkeypatch.setattr(x_reader, "fetch_thread", fetch_thread)
    reply = await x_chat.read_images(OWNER, LINK)
    assert reply.startswith("Bài X này không có ảnh nào") and not vision["downloads"]


async def test_tat_doc_anh_thi_khong_tai(monkeypatch, vision):
    monkeypatch.setenv("VISION_QA_ENABLED", "0")
    reply = await x_chat.read_images(OWNER, LINK)
    assert "chưa được bật đọc ảnh" in reply and not vision["downloads"]


async def test_doc_anh_bieu_do_gia_bo_khuyen_nghi(monkeypatch, vision):
    async def fetch_thread(url, **kwargs):
        return _thread(_post("1", "HPG chart", ["https://pbs.twimg.com/media/a.png"]))

    async def analyze_image(instruction, path):
        return SimpleNamespace(text="Biểu đồ giá HPG tăng.\nKhuyến nghị: MUA, vùng mua 25-26")

    monkeypatch.setattr(x_reader, "fetch_thread", fetch_thread)
    monkeypatch.setattr(orchestrator, "analyze_image", analyze_image)
    reply = await x_chat.read_images(OWNER, LINK)
    assert "Biểu đồ giá HPG tăng." in reply and "MUA" not in reply


async def test_doc_anh_loi_bai_x_bao_that(monkeypatch, vision):
    async def gone(url, **kwargs):
        raise x_reader.XPostUnavailable("bài đã bị ẩn hoặc xoá")

    monkeypatch.setattr(x_reader, "fetch_thread", gone)
    reply = await x_chat.read_images(OWNER, LINK)
    assert reply.startswith("❌ Không đọc được bài X này (bài đã bị ẩn hoặc xoá)")


# ─── Lưu vào kho ─────────────────────────────────────────────────────────────


async def test_chu_bot_luu_thread_x_vao_kho(tmp_path, monkeypatch, owner):
    from services import rag_clean_service, rag_service

    rag_dir = tmp_path / "rag"
    monkeypatch.setattr(rag_service, "RAG_DIR", rag_dir)
    monkeypatch.setattr(rag_clean_service, "RAG_DIR", rag_dir)

    async def sync(path, content, *, action):
        return True, "GitHub: me/lananh@main (abc1234)"

    async def fetch_thread(url, **kwargs):
        first = _post("1977755427569111362", "Excited to release new repo: nanochat!")
        first.quote = _post("9", "Software 2.0", author="someone")
        return _thread(first, _post("1977755430093980034", "GitHub repo: github.com/k/n"))

    monkeypatch.setattr(rag_clean_service, "sync_file_to_github", sync)
    monkeypatch.setattr(x_reader, "fetch_thread", fetch_thread)

    reply = await x_chat.maybe_save(OWNER, f"lưu vào kho {LINK}")

    saved = list((rag_dir / "tailieu").glob("*.md"))
    assert len(saved) == 1 and saved[0].name.startswith("x-karpathy-excited-to-release")
    content = saved[0].read_text(encoding="utf-8")
    # Tên file bỏ ký tự cấm (":"); nội dung giữ nguyên.
    assert content.startswith("# X @karpathy - Excited to release new repo nanochat!")
    assert (
        "> Nguồn: bài X https://x.com/karpathy/status/1977755427569111362, lưu vào kho" in content
    )
    assert "## Bài 1/2" in content and "> Trích dẫn @someone: Software 2.0" in content
    assert "## Bài 2/2\n\nGitHub repo" in content
    assert "lưu vào kho rồi nè" in reply and "abc1234" in reply


async def test_thanh_vien_khong_luu_duoc_kho(monkeypatch, owner):
    async def fetch_thread(url, **kwargs):
        raise AssertionError("không được đọc bài")

    monkeypatch.setattr(x_reader, "fetch_thread", fetch_thread)
    reply = await x_chat.maybe_save(-5, f"lưu vào kho {LINK}")
    assert "chỉ làm được từ Telegram của chủ bot" in reply


def test_luu_tai_lieu_cu_van_ghi_nguon_file(tmp_path, monkeypatch):
    from services import rag_service

    monkeypatch.setattr(rag_service, "RAG_DIR", tmp_path / "rag")
    path = document_service._write_rag_file("Quy trình.docx", "nội dung")
    assert "> Nguồn: file Quy trình.docx, lưu vào kho ngày" in path.read_text(encoding="utf-8")


def test_vision_flag_dung_chung(monkeypatch):
    monkeypatch.setenv("VISION_QA_ENABLED", "0")
    assert not vision_service.qa_enabled()


# ─── Bản tin /tinai: bài gốc trên X ──────────────────────────────────────────

NOW = dt.datetime(2026, 12, 1, 8, 35, tzinfo=ai_news.VN_TZ)
_RSS = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"
xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>Latent Space</title>
<item><title>[AINews] Amazon Ergo</title><link>https://www.latent.space/p/ainews-ergo</link>
<pubDate>Tue, 01 Dec 2026 00:00:00 GMT</pubDate><description>Phụ đề.</description>
<content:encoded><![CDATA[<p><b>Amazon</b> released Ergo, a new open weights leader with strong
benchmark results across the board, according to <a href="https://x.com/ArtificialAnlys/status/2127880592868229498">AA</a>
and <a href="https://twitter.com/AnthropicAI/status/2127538548119339339?s=20">Anthropic</a>;
repeat <a href="https://x.com/ArtificialAnlys/status/2127880592868229498">again</a>
and <a href="https://x.com/kimmonismus/status/2127685885491572992">kim</a>. Lots more text to
make the summary long enough for the parser to prefer the full content over the subtitle.</p>]]>
</content:encoded></item></channel></rss>"""


def test_parse_smol_giu_link_x_theo_thu_tu_khong_trung():
    item = ai_news.parse_smol(_RSS.encode(), NOW)[0]
    assert item.extra["x_links"] == [
        "https://x.com/ArtificialAnlys/status/2127880592868229498",
        "https://twitter.com/AnthropicAI/status/2127538548119339339",
        "https://x.com/kimmonismus/status/2127685885491572992",
    ]


async def test_doc_bai_goc_tren_x_co_tran_va_bao_loi(monkeypatch):
    item = ai_news.parse_smol(_RSS.encode(), NOW)[0]
    calls = []

    async def fetch_post(url, *, budget_sec):
        calls.append(url)
        if "AnthropicAI" in url:
            raise x_reader.XReaderError("X trả HTTP 500")
        author = url.split("/")[3]
        return _post(url.rsplit("/", 1)[-1], f"Bài của {author}: Ergo scores 38", author=author)

    monkeypatch.setattr(x_reader, "fetch_post", fetch_post)
    posts, error = await ai_news.collect_x_posts([item], 2)
    assert len(calls) == 2 and error is None
    assert [p.title for p in posts] == ["@ArtificialAnlys"]
    assert posts[0].summary == "Bài của ArtificialAnlys: Ergo scores 38"

    prompt = ai_news.build_prompt([item, *posts], [], NOW)
    assert "[Bài gốc trên X, @ArtificialAnlys đăng] Bài của ArtificialAnlys" in prompt
    links = ai_news._links([item, *posts], [])
    assert "• X @ArtificialAnlys: Bài của ArtificialAnlys" in links
    assert "https://x.com/ArtificialAnlys/status/2127880592868229498" in links

    async def down(url, *, budget_sec):
        raise x_reader.XReaderError("X trả HTTP 500")

    monkeypatch.setattr(x_reader, "fetch_post", down)
    posts, error = await ai_news.collect_x_posts([item], 3)
    assert posts == [] and error == "XReaderError: X trả HTTP 500"
    # Không có link X nào: không tính là nguồn.
    assert await ai_news.collect_x_posts([], 3) == ([], None)
