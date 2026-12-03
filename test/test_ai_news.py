"""services/ai_news.py: bóc từng nguồn (không mạng), dựng prompt có số bài, bản tin 1 lượt
AI + soát số, lịch gửi 8h30 tới Zalo + Zoom, lệnh /tinai."""

import datetime as dt
import email.utils
from types import SimpleNamespace

import pytest

import _ai_news_samples as samples
from ai import orchestrator
from core import alerts, config
from core import database as db
from services import ai_news, morning_news

VN = ai_news.VN_TZ
NOW = dt.datetime(2026, 12, 1, 8, 35, tzinfo=VN)


def _smol_rss(when: dt.datetime) -> bytes:
    stamp = email.utils.format_datetime(when.astimezone(dt.timezone.utc))
    newer = email.utils.format_datetime((when + dt.timedelta(hours=2)).astimezone(dt.timezone.utc))
    return samples.SMOL_RSS.replace("{PUBDATE}", stamp).replace("{PUBDATE2}", newer).encode()


@pytest.fixture
def store(monkeypatch):
    settings: dict[str, str] = {}

    async def get_setting(key):
        return settings.get(key)

    async def set_setting(key, value):
        settings[key] = value

    monkeypatch.setattr(db, "get_setting", get_setting)
    monkeypatch.setattr(db, "set_setting", set_setting)
    monkeypatch.setattr(config, "AI_NEWS_SOURCES", "")
    ai_news.reset_shared_state()
    yield settings
    ai_news.reset_shared_state()


@pytest.fixture
def sources(monkeypatch):
    """Mọi nguồn trả mẫu thật; state[key] = "lỗi" để làm nguồn đó lỗi."""
    bodies = {
        ai_news.URLS["smol"]: _smol_rss(NOW - dt.timedelta(hours=5)),
        ai_news.URLS["hf"]: samples.HF_JSON.encode(),
        ai_news.URLS["arxiv"]: samples.ARXIV_ATOM.encode(),
        ai_news.URLS["hn"]: samples.HN_JSON.encode(),  # link thật có thêm mốc 24 giờ
    }
    pages = {
        ai_news.URLS["alphaxiv"]: samples.ALPHAXIV_MD,
        ai_news.URLS["aa"]: samples.AA_MD,
        ai_news.URLS["batch"]: samples.BATCH_MD,
    }
    state = {"down": set(), "fetched": []}

    async def fetch_bytes(url, *, max_bytes=0):
        state["fetched"].append(url)
        if any(key in url for key in state["down"]):
            raise ai_news.web_reader.WebReaderError("HTTP 503")
        return next(body for prefix, body in bodies.items() if url.startswith(prefix))

    async def fetch_markdown(url):
        state["fetched"].append(url)
        if any(key in url for key in state["down"]):
            raise ai_news.web_reader.WebReaderError("HTTP 503")
        return pages[url]

    monkeypatch.setattr(ai_news, "fetch_bytes", fetch_bytes)
    monkeypatch.setattr(ai_news, "fetch_markdown", fetch_markdown)
    return state


@pytest.fixture
def ai(monkeypatch):
    prompts: list[str] = []
    reply = {
        "text": (
            "🧠 TIN CHÍNH HÔM NAY\n"
            "Anthropic công bố bốn sự cố an ninh liên quan Claude, METR đang điều tra độc lập. "
            "OpenAI nói ChatGPT bớt bịa và ra GPT-5.6 nhanh hơn, hơn 1 billion người dùng mỗi tuần.\n"
            "Mô hình mới đạt 97% trên bài kiểm tra bí ẩn.\n"
            "📄 BÀI BÁO ĐÁNG ĐỌC\n"
            "NL2Repo-Pro đo coding agent xây cả thư viện sản phẩm thật (bài 1).\n"
            "Platonic Reasoning suy luận đa phương thức không cần dữ liệu ghép cặp (bài 3).\n"
            "📊 XẾP HẠNG & PHÂN TÍCH\n"
            "Artificial Analysis vừa đánh giá Inkling 2 Mini và Gemini 4 Neon.\n"
            "📚 THE BATCH TUẦN NÀY\n"
            "The Batch số 381 vừa ra."
        )
    }

    async def ask(prompt, *args, **kwargs):
        prompts.append(prompt)
        return SimpleNamespace(text=reply["text"])

    monkeypatch.setattr(orchestrator, "ask", ask)
    return SimpleNamespace(prompts=prompts, reply=reply)


# ─── Bóc nguồn ──────────────────────────────────────────────────────────────


def test_parse_smol_lay_ban_moi_nhat_bo_markdown_va_entity():
    items = ai_news.parse_smol(_smol_rss(NOW - dt.timedelta(hours=5)), NOW)
    assert len(items) == 1 and items[0].kind == "news"
    assert items[0].title == "OpenAI ships GPT-5.6, Anthropic discloses incidents"
    assert items[0].url == "https://www.latent.space/p/ainews-gpt56"  # bỏ podcast mới hơn
    assert items[0].summary.startswith("Anthropic disclosed four cyber incidents involving Claude")
    assert "**" not in items[0].summary and "ChatGPT's factual" in items[0].summary
    assert '"Scale utility for all"' in items[0].summary
    with pytest.raises(ValueError, match="ngày"):
        ai_news.parse_smol(_smol_rss(NOW - dt.timedelta(days=10)), NOW)


def test_parse_hf_xep_theo_upvote_va_bo_dong_hong():
    items = ai_news.parse_hf(samples.HF_JSON.encode(), limit=2)
    assert [i.extra["upvotes"] for i in items] == [11, 2]
    assert items[0].url == "https://huggingface.co/papers/2611.38050"
    assert items[0].title.startswith("NL2Repo-Pro") and items[0].published.year == 2026
    assert items[0].summary.startswith("Coding agents")


def test_parse_arxiv_alphaxiv_aa_batch():
    arxiv = ai_news.parse_arxiv(samples.ARXIV_ATOM.encode())
    assert [i.title for i in arxiv] == [
        "SelfGuard: Self-Supervised Deviation Modeling for Multi-Modal Jailbreak Detection",
        "When and Why Muon Wins: A Complexity-Theoretic Separation from SGD",
    ]
    assert arxiv[0].url == "https://arxiv.org/abs/2611.41910v1" and arxiv[0].published is not None
    alphaxiv = ai_news.parse_alphaxiv(samples.ALPHAXIV_MD)
    assert [i.title for i in alphaxiv] == [
        "Platonic Reasoning: Open-World Multimodal Reasoning Without Training on Paired Data",
        "Mixture of Looped Modalities",
    ]
    aa = ai_news.parse_aa(samples.AA_MD)
    assert [i.kind for i in aa] == ["news", "news", "rank"]
    assert aa[0].title.startswith("Thinking Machines has released Inkling 2 Mini")
    assert aa[2].summary == "Inkling 2 Mini, Gemini 4 Neon, K2 Horizon 32B"
    batch = ai_news.parse_batch(samples.BATCH_MD)
    assert batch[0].title == "The Batch số 381" and batch[0].extra == {"issue": 381}
    assert batch[0].url == "https://www.deeplearning.ai/the-batch/issue-381/"
    with pytest.raises(ValueError):
        ai_news.parse_batch("không có gì")
    with pytest.raises(ValueError):
        ai_news.parse_alphaxiv(samples.ANTIBOT_MD)


def test_parse_hn_chi_lay_tin_ai_du_diem_link_dung_tu_ma_so():
    items = ai_news.parse_hn(samples.HN_JSON.encode())
    # Bỏ tin không phải AI (1682 điểm), tin ít điểm, tin thiếu mã số.
    assert [i.title for i in items] == [
        "Anthropic and OpenAI should release their secret internal models",
        "NL2Repo-Pro: can coding agents build a whole library?",
    ]
    assert items[0].kind == "discuss" and items[0].summary == "567 điểm, 312 bình luận"
    assert items[0].url == "https://news.ycombinator.com/item?id=46100002"
    assert items[1].extra["link"] == "https://arxiv.org/abs/2611.38050v2"
    assert ai_news.parse_hn(b'{"hits": []}') == []  # hôm nay không có tin AI: không phải lỗi
    with pytest.raises(ValueError):
        ai_news.parse_hn(b'{"message": "rate limited"}')


def test_cung_bai_bao_o_nhieu_nguon_chi_giu_1_ban_va_len_dau():
    hf = ai_news.parse_hf(samples.HF_JSON.encode())
    copy_on_arxiv = ai_news.AiItem(
        "arxiv", "paper", "Một tiêu đề khác", "https://arxiv.org/abs/2611.40949v1"
    )
    same_title_alphaxiv = ai_news.AiItem(
        "alphaxiv", "paper", hf[2].title, "https://www.alphaxiv.org/abs/2611.40949"
    )
    hn = ai_news.parse_hn(samples.HN_JSON.encode())
    papers, discussions = ai_news.rank_stories([*hn, copy_on_arxiv, *hf, same_title_alphaxiv])
    assert [p.url for p in papers] == [
        "https://huggingface.co/papers/2611.40949",  # 3 nguồn cùng đưa lên đầu
        "https://huggingface.co/papers/2611.38050",  # có thêm Hacker News
        "https://huggingface.co/papers/2611.41771",
    ]
    assert papers[0].extra["also"] == ["alphaXiv", "arXiv cs.AI"]
    assert papers[1].extra["also"] == ["Hacker News (240 điểm, 95 bình luận)"]
    assert [d.url for d in discussions] == ["https://news.ycombinator.com/item?id=46100002"]


# ─── Bản tin ────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_build_digest_mot_luot_ai_dung_du_lieu_rao_va_link_do_code_ghi(store, sources, ai):
    content = await ai_news.build_digest(now=NOW)
    assert content is not None and content.startswith("🤖 BẢN TIN AI — 01/12/2026")
    prompt = ai.prompts[0]
    assert len(ai.prompts) == 1
    assert "Bài 1 - NL2Repo-Pro" in prompt and "11 upvote" in prompt
    assert "Bài 4 - Platonic Reasoning" in prompt  # 3 bài HF trước, alphaXiv sau, arXiv cuối
    assert "Bài 6 - SelfGuard" in prompt and "[AI News (Latent Space)]" in prompt
    assert "The Batch số 381 vừa ra" in prompt and "Inkling 2 Mini, Gemini 4 Neon" in prompt
    # Câu có số lạ ("97%") bị bỏ; số có trong nguồn ("1 billion", "5.6", "381") giữ.
    assert "3 bài" not in prompt  # (chỉ chắc numbering)
    assert "97%" not in content and "GPT-5.6" in content and "The Batch số 381" in content
    assert "🧠 TIN CHÍNH HÔM NAY" in content and "\n\n📄 BÀI BÁO ĐÁNG ĐỌC" in content
    links = content.split("🔗 LINK", 1)[1]
    assert "1. NL2Repo-Pro" in links and "https://huggingface.co/papers/2611.38050" in links
    assert "• AI News (Latent Space): OpenAI ships GPT-5.6" in links
    assert "https://www.latent.space/p/ainews-gpt56" in links
    assert "• The Batch: The Batch số 381" in links
    assert "Nguồn: AI News (Latent Space), Hugging Face Papers, arXiv cs.AI, alphaXiv" in content
    # Hacker News: tin bàn bài NL2Repo-Pro gộp vào bài 1, tin còn lại có phần + link riêng.
    assert "Bài 1 - NL2Repo-Pro" in prompt and "cũng có trên Hacker News (240 điểm" in prompt
    assert "[Hacker News] Anthropic and OpenAI should release" in prompt
    assert (
        "• Hacker News: Anthropic and OpenAI should release their secret internal models" in links
    )
    assert "https://news.ycombinator.com/item?id=46100002" in links
    assert "item?id=46100003" not in links
    hn_url = next(u for u in sources["fetched"] if "hn.algolia" in u)
    since = int((NOW - dt.timedelta(hours=24)).timestamp())
    assert hn_url.endswith(f"&numericFilters=created_at_i%3E{since}")
    assert store["ai_news:batch_issue"] == "381"


@pytest.mark.asyncio
async def test_nguon_loi_van_co_ban_tin_va_bao_sau_3_ngay(store, sources, ai, monkeypatch):
    sources["down"] = {"latent.space", "arena"}
    sent: list[str] = []
    monkeypatch.setattr(alerts, "send", lambda text, **kw: sent.append(text) or True)
    content = await ai_news.build_digest(now=NOW)
    assert content and "Chưa đọc được: AI News (Latent Space)" in content
    assert "[AI News (Latent Space)]" not in ai.prompts[0]
    assert sent == []
    await ai_news.build_digest(now=NOW + dt.timedelta(days=2))
    assert len(sent) == 1 and "AI News (Latent Space)" in sent[0]
    sources["down"] = set(ai_news.URLS.values())
    assert await ai_news.build_digest(now=NOW) is None
    assert len(ai.prompts) == 2  # mọi nguồn lỗi thì không gọi AI


@pytest.mark.asyncio
async def test_ai_tra_loi_ngan_thi_khong_gui(store, sources, ai):
    ai.reply["text"] = "Hôm nay không có gì."
    assert await ai_news.build_digest(now=NOW) is None


@pytest.mark.asyncio
async def test_run_once_gui_zalo_zoom_mot_lan_moi_ngay(store, sources, ai, monkeypatch):
    sent = {"zalo": [], "zoom": []}

    async def to_zalo(content):
        sent["zalo"].append(content)
        return True

    async def to_zoom(content):
        sent["zoom"].append(content)
        return True

    monkeypatch.setattr(morning_news, "_send_to_zalo", to_zalo)
    monkeypatch.setattr(morning_news, "_send_to_zoom", to_zoom)
    result = await ai_news.run_once(now=NOW)
    assert result.sent_zalo and result.sent_zoom and result.content.startswith("🤖 BẢN TIN AI")
    assert store[ai_news._LAST_SENT_KEY] == "2026-12-01"
    assert await ai_news.run_once(now=NOW + dt.timedelta(hours=1)) == (None, False, False)
    assert len(ai.prompts) == 1  # bản tin hôm nay dùng chung, không tổng hợp lại
    forced = await ai_news.run_once(force=True, now=NOW)
    assert forced.sent_zalo and len(sent["zalo"]) == 2 and len(ai.prompts) == 2
    monkeypatch.setattr(config, "AI_NEWS_HOUR_VN", 8)
    monkeypatch.setattr(config, "AI_NEWS_MINUTE_VN", 30)
    assert ai_news.is_due(NOW) and not ai_news.is_due(NOW.replace(hour=8, minute=20))
    assert not ai_news.is_due(NOW.replace(hour=11, minute=31))


@pytest.mark.asyncio
async def test_lenh_tinai(store, sources, ai, monkeypatch):
    first = await ai_news.command("")
    assert first[0].startswith("🤖 BẢN TIN AI") and len(ai.prompts) == 1
    assert (await ai_news.command(""))[0] == first[0] and len(ai.prompts) == 1
    assert (await ai_news.command("moi"))[0].startswith("🤖") and len(ai.prompts) == 2

    async def to_zalo(content):
        return True

    async def to_zoom(content):
        return False

    monkeypatch.setattr(morning_news, "_send_to_zalo", to_zalo)
    monkeypatch.setattr(morning_news, "_send_to_zoom", to_zoom)
    assert await ai_news.command("gửi") == ["✅ Đã gửi bản tin AI tới Zalo."]
