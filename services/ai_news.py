"""Bản tin AI mỗi sáng (mặc định 8h30, sau bản tin RSS 8h) tới Zalo controller + Zoom,
như services/morning_news; ``/tinai`` đọc ngay tại kênh đang gọi, ``/tinai gui`` gửi ngay
cả 2 kênh. Đi thẳng tới nguồn gốc thay vì bản chuyển tải:

=================  ==========================================  ==========================
Nguồn              Cách đọc                                    Lấy gì
=================  ==========================================  ==========================
AI News            RSS latent.space/feed (Substack, ~1 MB)     bài "[AINews]" mới nhất
Hugging Face       JSON /api/daily_papers                      5 bài nhiều upvote nhất
arXiv cs.AI        Atom export.arxiv.org/api/query             bài mới nộp
alphaXiv           Jina Reader trang chủ                       bài đang được bàn
Artificial         Jina Reader trang chủ                       bài phân tích mới, model
Analysis                                                       vừa được đánh giá
The Batch          Jina Reader deeplearning.ai/the-batch       số mới nhất (tuần)
=================  ==========================================  ==========================

LMArena (arena.ai) chặn bot kể cả qua Jina: không đọc được bằng code, bỏ.

Bài gốc trên X: bản tóm tắt AI News dẫn hàng chục bài X; code đọc thêm
``AI_NEWS_X_POSTS`` bài đầu (mặc định 3, 0 = tắt) qua services/x_reader (chỉ 1 bài,
không ghép thread, có hạn chót riêng) để AI viết từ chữ gốc thay vì câu tóm tắt lại.
Đọc lỗi cả loạt thì ghi "Chưa đọc được: Bài gốc trên X" và theo dõi như 1 nguồn.

Cách làm (giống bản tin RSS): code tải + bóc từng nguồn (mỗi nguồn 1 hạn chót, lỗi thì
bỏ nguồn đó), gắn số "bài N" cho bài báo, rồi MỘT lượt AI viết bản tin tiếng Việt từ
đúng dữ liệu đã rào (core.untrusted); câu có con số không có trong nguồn bị code bỏ
(services.morning_news._drop_unsourced_numbers); danh sách link cuối bài do code ghi, AI
không tự viết URL. Bản tin hôm nay tổng hợp tối đa 1 lần (RAM 1 chuỗi), ``/tinai moi``
ép làm lại. Nguồn lỗi ``_DEAD_DAYS`` ngày liền thì báo chủ bot 1 lần.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import html
import json
import logging
import re
from dataclasses import dataclass, field
from typing import NamedTuple
from zoneinfo import ZoneInfo

from ai import orchestrator
from core import alerts, config, memtrim, untrusted
from core import database as db
from services import morning_news, web_reader, x_reader

logger = logging.getLogger(__name__)
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
_LAST_SENT_KEY = "ai_news:last_sent_date"
_HEALTH_KEY = "ai_news:source_health"
_BATCH_KEY = "ai_news:batch_issue"
CATCHUP_HOURS = 3
_POLL_SEC = 15 * 60
_DEAD_DAYS = 3
_SOURCE_TIMEOUT_SEC = 30.0
_JINA = "https://r.jina.ai/"
_UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
    )
}
_JINA_HEADERS = {"X-Return-Format": "markdown", "Accept": "text/plain"}
_RSS_MAX_BYTES = 4 * 1024 * 1024  # kho smol.ai cả năm ~2,3 MB
_PAGE_MAX_BYTES = 512 * 1024
_SMOL_MAX_AGE = dt.timedelta(days=4)
_SMOL_CHARS = 1800
_PAPER_SUMMARY_CHARS = 280
_MAX_PAPERS = 8
_MIN_BODY_CHARS = 80
_X_POST_CHARS = 700
_X_POST_BUDGET_SEC = 10.0
_X_STATUS_RE = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/[A-Za-z0-9_]{1,15}/status/\d+")

URLS = {
    # AI News (smol.ai) đăng trên Substack Latent Space từ cuối 2026 (news.smol.ai chuyển
    # hướng về latent.space/news, feed cũ dừng ở 09/2026): lấy bài "[AINews] ..." mới nhất.
    "smol": "https://latent.space/feed",
    "hf": "https://huggingface.co/api/daily_papers?limit=20",
    "arxiv": (
        "https://export.arxiv.org/api/query?search_query=cat:cs.AI"
        "&sortBy=submittedDate&sortOrder=descending&max_results=10"
    ),
    "alphaxiv": "https://www.alphaxiv.org/",
    "aa": "https://artificialanalysis.ai/",
    "batch": "https://www.deeplearning.ai/the-batch/",
}
LABELS = {
    "smol": "AI News (Latent Space)",
    "hf": "Hugging Face Papers",
    "arxiv": "arXiv cs.AI",
    "alphaxiv": "alphaXiv",
    "aa": "Artificial Analysis",
    "batch": "The Batch",
    "x": "Bài gốc trên X",
}
_task: asyncio.Task | None = None
_shared: tuple[str, str] | None = None
_shared_lock = asyncio.Lock()


class RunResult(NamedTuple):
    content: str | None
    sent_zalo: bool
    sent_zoom: bool


@dataclass(frozen=True)
class AiItem:
    source: str  # key nguồn
    kind: str  # news | paper | rank | issue
    title: str
    url: str
    summary: str = ""
    published: dt.datetime | None = None
    extra: dict = field(default_factory=dict)


def enabled_sources() -> list[str]:
    raw = (config.AI_NEWS_SOURCES or "").strip()
    if not raw:
        return list(URLS)
    wanted = [part.strip().lower() for part in raw.split(",") if part.strip()]
    return [key for key in URLS if key in wanted]


# ─── Tải ─────────────────────────────────────────────────────────────────────


async def fetch_bytes(url: str, *, max_bytes: int = _PAGE_MAX_BYTES) -> bytes:
    """Tải 1 URL cố định (có kiểm SSRF/redirect của web_reader, trần byte)."""
    response = await web_reader._get_public(url, max_bytes=max_bytes, headers=_UA)
    if response.status_code != 200:
        raise web_reader.WebReaderError(f"HTTP {response.status_code}")
    return response.content


async def fetch_markdown(url: str) -> str:
    """Trang render JS/chặn IP máy chủ: markdown qua Jina Reader (cắt ở trần byte)."""
    response = await web_reader._get_public(
        f"{_JINA}{url}", max_bytes=_PAGE_MAX_BYTES, truncate=True, headers=_JINA_HEADERS
    )
    if response.status_code != 200:
        raise web_reader.WebReaderError(f"Jina HTTP {response.status_code}")
    text = response.text
    if "Performing security verification" in text[:4000] or "Just a moment" in text[:400]:
        raise web_reader.WebReaderError("trang chặn bot (challenge page)")
    return text


# ─── Bóc từng nguồn (thuần code, test offline) ───────────────────────────────

_WS_RE = re.compile(r"\s+")
_TAG_RE = re.compile(r"<[^>]+>")
_MD_BOLD_RE = re.compile(r"\*\*|__|(?<!\w)\*(?!\s)|(?<!\s)\*(?!\w)")
_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")


def _plain(text: str) -> str:
    text = html.unescape(_TAG_RE.sub(" ", text or ""))
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _MD_BOLD_RE.sub("", text)
    return _WS_RE.sub(" ", text).strip()


def _entry_time(entry) -> dt.datetime | None:
    import calendar

    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    try:
        return dt.datetime.fromtimestamp(calendar.timegm(parsed), dt.timezone.utc)
    except (OverflowError, TypeError, ValueError):
        return None


def parse_smol(content: bytes, now: dt.datetime) -> list[AiItem]:
    """Bản tóm tắt ngày mới nhất của AI News: bài có "[AINews]" trong tiêu đề (feed Latent
    Space lẫn podcast/bài khác), chọn theo ngày đăng; không có bài gắn nhãn thì lấy bài
    mới nhất (feed news.smol.ai cũ)."""
    import feedparser

    parsed = feedparser.parse(content)
    if not parsed.entries:
        raise ValueError("feed rỗng")
    labelled = [e for e in parsed.entries if "[ainews]" in str(e.get("title") or "").lower()]
    dated = [(_entry_time(e), e) for e in (labelled or parsed.entries)]
    dated = [(t, e) for t, e in dated if t is not None]
    if not dated:
        raise ValueError("feed không ghi ngày")
    when, entry = max(dated, key=lambda pair: pair[0])
    if now - when > _SMOL_MAX_AGE:
        raise ValueError(f"bản mới nhất đã {(now - when).days} ngày")
    raw_summary = str(entry.get("summary") or entry.get("description") or "")
    summary = _plain(raw_summary)
    content_list = entry.get("content") or []
    raw_content = str(content_list[0].get("value", "")) if content_list else ""
    if len(summary) < 200 and raw_content:
        # Substack: description chỉ là phụ đề 1 dòng, bài nằm ở content:encoded.
        summary = _plain(raw_content)
    x_links = list(dict.fromkeys(_X_STATUS_RE.findall(raw_content or raw_summary)))
    return [
        AiItem(
            "smol",
            "news",
            _plain(re.sub(r"^\s*\[AINews\]\s*", "", str(entry.get("title") or "AI News"))),
            str(entry.get("link") or "https://news.smol.ai/"),
            summary[:_SMOL_CHARS],
            when,
            {"x_links": x_links},
        )
    ]


def parse_hf(content: bytes, limit: int = 5) -> list[AiItem]:
    data = json.loads(content.decode("utf-8", "replace"))
    if not isinstance(data, list):
        raise ValueError("JSON không phải danh sách")
    rows = []
    for item in data:
        paper = item.get("paper") if isinstance(item, dict) else None
        if not isinstance(paper, dict) or not paper.get("id") or not paper.get("title"):
            continue
        upvotes = paper.get("upvotes") or item.get("upvotes") or 0
        published = None
        raw = str(item.get("publishedAt") or paper.get("publishedAt") or "")
        if raw:
            try:
                published = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                published = None
        rows.append(
            AiItem(
                "hf",
                "paper",
                _plain(str(paper["title"])),
                f"https://huggingface.co/papers/{paper['id']}",
                _plain(str(paper.get("summary") or ""))[:_PAPER_SUMMARY_CHARS],
                published,
                {"upvotes": int(upvotes) if str(upvotes).isdigit() else 0},
            )
        )
    rows.sort(key=lambda r: -r.extra.get("upvotes", 0))
    return rows[:limit]


def parse_arxiv(content: bytes, limit: int = 8) -> list[AiItem]:
    import feedparser

    parsed = feedparser.parse(content)
    out = []
    for entry in parsed.entries[:limit]:
        link = str(entry.get("link") or entry.get("id") or "")
        title = _plain(str(entry.get("title") or ""))
        if not link or not title:
            continue
        out.append(
            AiItem(
                "arxiv",
                "paper",
                title,
                link,
                _plain(str(entry.get("summary") or ""))[:_PAPER_SUMMARY_CHARS],
                _entry_time(entry),
            )
        )
    if not out:
        raise ValueError("không có bài nào")
    return out


_ALPHAXIV_RE = re.compile(r"\[([^\]\n]+)\]\((https://www\.alphaxiv\.org/abs/[^)\s]+)\)")


def parse_alphaxiv(markdown: str, limit: int = 6) -> list[AiItem]:
    out: list[AiItem] = []
    seen: set[str] = set()
    for match in _ALPHAXIV_RE.finditer(markdown or ""):
        title, url = _plain(match.group(1)), match.group(2)
        if not title or title.startswith("Image ") or url in seen:
            continue
        seen.add(url)
        out.append(AiItem("alphaxiv", "paper", title, url))
        if len(out) >= limit:
            break
    if not out:
        raise ValueError("không thấy bài nào")
    return out


_AA_ARTICLE_RE = re.compile(r"\[([^\]\n]+)\]\((https://artificialanalysis\.ai/articles/[^)\s]+)\)")
_AA_MODEL_RE = re.compile(
    r"\[!\[[^\]]*\]\([^)]*\)([^\]\n]+)\]\((https://artificialanalysis\.ai/models/[^)\s]+)\)"
)


def parse_aa(markdown: str, limit: int = 4) -> list[AiItem]:
    out: list[AiItem] = []
    seen: set[str] = set()
    for match in _AA_ARTICLE_RE.finditer(markdown or ""):
        title, url = _plain(match.group(1)), match.group(2)
        if not title or url in seen:
            continue
        seen.add(url)
        out.append(AiItem("aa", "news", title, url))
        if len(out) >= limit:
            break
    models: list[str] = []
    for match in _AA_MODEL_RE.finditer(markdown or ""):
        name = _plain(match.group(1))
        base = re.sub(r"\s*\((?:Low|Medium|High|Xhigh|Minimal|Max)\)\s*$", "", name, flags=re.I)
        if base and base not in models:
            models.append(base)
        if len(models) >= 6:
            break
    if models:
        out.append(
            AiItem(
                "aa",
                "rank",
                "Model vừa được Artificial Analysis đánh giá",
                "https://artificialanalysis.ai/models",
                ", ".join(models),
            )
        )
    if not out:
        raise ValueError("không thấy bài/model nào")
    return out


_BATCH_RE = re.compile(r"https://www\.deeplearning\.ai/the-batch/issue-(\d+)")


def parse_batch(markdown: str) -> list[AiItem]:
    numbers = {int(n) for n in _BATCH_RE.findall(markdown or "")}
    if not numbers:
        raise ValueError("không thấy số The Batch nào")
    latest = max(numbers)
    return [
        AiItem(
            "batch",
            "issue",
            f"The Batch số {latest}",
            f"https://www.deeplearning.ai/the-batch/issue-{latest}/",
            "",
            extra={"issue": latest},
        )
    ]


async def _load(key: str, now: dt.datetime) -> list[AiItem]:
    url = URLS[key]
    if key == "smol":
        return parse_smol(await fetch_bytes(url, max_bytes=_RSS_MAX_BYTES), now)
    if key == "hf":
        return parse_hf(await fetch_bytes(url), config.AI_NEWS_PAPERS)
    if key == "arxiv":
        return parse_arxiv(await fetch_bytes(url))
    if key == "alphaxiv":
        return parse_alphaxiv(await fetch_markdown(url))
    if key == "aa":
        return parse_aa(await fetch_markdown(url))
    if key == "batch":
        return parse_batch(await fetch_markdown(url))
    raise ValueError(f"nguồn lạ {key}")


async def collect(now: dt.datetime) -> tuple[list[AiItem], dict[str, str | None]]:
    """(mọi mục đọc được, nguồn -> lỗi hoặc None). Tuần tự, mỗi nguồn 1 hạn chót."""
    items: list[AiItem] = []
    errors: dict[str, str | None] = {}
    for key in enabled_sources():
        try:
            got = await asyncio.wait_for(_load(key, now), _SOURCE_TIMEOUT_SEC)
            items.extend(got)
            errors[key] = None
            logger.info("ai_news: nguồn %s OK (%d mục).", key, len(got))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            errors[key] = f"{type(exc).__name__}: {exc}"[:200]
            logger.warning("ai_news: nguồn %s lỗi: %s", key, errors[key])
    memtrim.request("tin AI")
    return items, errors


async def collect_x_posts(items: list[AiItem], limit: int) -> tuple[list[AiItem], str | None]:
    """Bài gốc trên X mà bản tóm tắt AI News dẫn: (mục đọc được, lỗi nếu không đọc được bài
    nào). Không có link X thì ([], None) và không tính là nguồn."""
    links = [url for item in items for url in item.extra.get("x_links", [])][:limit]
    out: list[AiItem] = []
    last_error = None
    for url in links:
        try:
            post = await x_reader.fetch_post(url, budget_sec=_X_POST_BUDGET_SEC)
        except x_reader.XReaderError as exc:
            last_error = f"{type(exc).__name__}: {exc}"[:200]
            logger.info("ai_news: không đọc được bài X %s (%s).", url, exc)
            continue
        text = _WS_RE.sub(" ", post.body).strip()
        if not text:
            continue
        out.append(
            AiItem(
                "x",
                "xpost",
                f"@{post.author}",
                f"https://x.com/{post.author}/status/{post.id}",
                text[:_X_POST_CHARS],
                post.created_at,
            )
        )
    return out, (last_error if links and not out else None)


async def _track_health(errors: dict[str, str | None], now: dt.datetime) -> None:
    today = now.date()
    try:
        raw = await db.get_setting(_HEALTH_KEY)
        state = json.loads(raw) if raw else {}
    except Exception:
        logger.warning("ai_news: không đọc được trạng thái nguồn.", exc_info=True)
        return
    if not isinstance(state, dict):
        state = {}
    new_state: dict[str, dict] = {}
    for key, error in errors.items():
        if error is None:
            continue
        old = state.get(key) if isinstance(state.get(key), dict) else {}
        try:
            since = dt.date.fromisoformat(str(old.get("since")))
        except ValueError:
            since = today
        alerted = bool(old.get("alerted"))
        days = (today - since).days + 1
        if days >= _DEAD_DAYS and not alerted:
            alerted = alerts.send(
                f"⚠️ Bản tin AI: nguồn {LABELS.get(key, key)} lỗi {days} ngày liền.\n"
                f"{URLS.get(key, '')}\nLỗi gần nhất: {error}\n"
                "Trang có thể đổi cấu trúc hoặc chặn bot - xem services/ai_news.py, tắt bằng AI_NEWS_SOURCES.",
                key=f"ai_news_source:{key}",
            )
        new_state[key] = {"since": since.isoformat(), "alerted": alerted}
    if new_state == state:
        return
    try:
        await db.set_setting(_HEALTH_KEY, json.dumps(new_state, ensure_ascii=False))
    except Exception:
        logger.warning("ai_news: không lưu được trạng thái nguồn.", exc_info=True)


# ─── Tổng hợp bằng AI ─────────────────────────────────────────────────────────

_GROUNDING = (
    "Bên dưới là dữ liệu THẬT đọc từ các nguồn AI (bản tóm tắt ngày của AI News, bài báo "
    "Hugging Face/arXiv/alphaXiv, bài phân tích Artificial Analysis, The Batch, bài gốc "
    "trên X mà AI News dẫn). PHẢI tổng "
    "hợp từ đúng dữ liệu đó; không bịa thêm sự kiện, sản phẩm, con số, tên người/công ty "
    "không có trong nguồn. Chỉ dùng con số có trong nguồn (câu có số lạ sẽ bị hệ thống "
    "xoá). Tên model, công ty, bài báo giữ nguyên tiếng Anh như nguồn ghi."
)
_STYLE = (
    "Viết tiếng Việt, gọn, dễ đọc trên điện thoại, giọng người am hiểu kể cho bạn nghe, "
    "KHÔNG thêm tiêu đề tổng (hệ thống tự thêm), không chào hỏi, không lời kết, không "
    "markdown heading (#), không bảng, không tự viết URL. Chia đúng các phần sau bằng tiêu "
    "đề plain-text (bỏ phần không có dữ liệu):\n"
    "🧠 TIN CHÍNH HÔM NAY\n"
    "📄 BÀI BÁO ĐÁNG ĐỌC\n"
    "📊 XẾP HẠNG & PHÂN TÍCH\n"
    "📚 THE BATCH TUẦN NÀY\n"
    "- TIN CHÍNH: 3-6 câu từ bản tóm tắt AI News, bài gốc trên X (ghi rõ ai đăng) và bài "
    "phân tích nếu có, mỗi câu 1 ý.\n"
    '- BÀI BÁO: mỗi bài 1 câu nói nó làm được gì/đáng chú ý vì sao, kết thúc bằng "(bài N)" '
    "đúng số của bài; chọn tối đa 5 bài hay nhất, ưu tiên bài nhiều upvote.\n"
    "- XẾP HẠNG: 1-3 câu về bài phân tích/model vừa được đánh giá (nếu có).\n"
    "- THE BATCH: 1 câu giới thiệu số mới (nếu có)."
)
_SECTION_RE = re.compile(r"\n+(?=(?:🧠|📄|📊|📚) [^\n]*$)", re.MULTILINE)
_HEADER = "🤖 BẢN TIN AI — "


def _today_line(now: dt.datetime) -> str:
    return f"Hôm nay là {now:%d/%m/%Y} (giờ Việt Nam)."


def numbered_papers(items: list[AiItem]) -> list[AiItem]:
    """Bài báo theo thứ tự: Hugging Face (nhiều upvote), alphaXiv, arXiv; trần _MAX_PAPERS."""
    order = {"hf": 0, "alphaxiv": 1, "arxiv": 2}
    papers = [i for i in items if i.kind == "paper"]
    papers.sort(key=lambda i: order.get(i.source, 9))
    seen: set[str] = set()
    out: list[AiItem] = []
    for paper in papers:
        key = paper.url.rstrip("/").lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(paper)
        if len(out) >= _MAX_PAPERS:
            break
    return out


def build_prompt(items: list[AiItem], papers: list[AiItem], now: dt.datetime) -> str:
    blocks: list[str] = []
    for item in items:
        if item.kind == "news":
            blocks.append(f"[{LABELS[item.source]}] {item.title}\n{item.summary}".strip())
        elif item.kind == "xpost":
            blocks.append(f"[{LABELS[item.source]}, {item.title} đăng] {item.summary}")
    for number, paper in enumerate(papers, 1):
        meta = LABELS[paper.source]
        if paper.extra.get("upvotes"):
            meta += f", {paper.extra['upvotes']} upvote"
        blocks.append(f"Bài {number} - {paper.title} ({meta})\n{paper.summary}".strip())
    for item in items:
        if item.kind == "rank":
            blocks.append(f"[{LABELS[item.source]}] {item.title}: {item.summary}")
        elif item.kind == "issue":
            blocks.append(f"[{LABELS[item.source]}] {item.title} vừa ra.")
    fenced = untrusted.wrap_untrusted("\n\n".join(blocks), "tin AI")
    return f"{_today_line(now)} Viết bản tin AI sáng nay.\n{_GROUNDING}\n{_STYLE}\n\n{fenced}"


def _links(items: list[AiItem], papers: list[AiItem]) -> str:
    lines = ["🔗 LINK"]
    for number, paper in enumerate(papers, 1):
        lines.append(f"{number}. {paper.title}\n   {paper.url}")
    for item in items:
        if item.kind in ("news", "issue") or (item.kind == "rank"):
            lines.append(f"• {LABELS[item.source]}: {item.title}\n   {item.url}")
        elif item.kind == "xpost":
            lines.append(f"• X {item.title}: {item.summary[:60].rstrip()}…\n   {item.url}")
    lines.append("💬 Gửi lại link để em đọc nguyên bài ngay trong chat.")
    return "\n".join(lines)


def _sources_line(errors: dict[str, str | None]) -> str:
    ok = [LABELS[k] for k, e in errors.items() if e is None]
    bad = [LABELS[k] for k, e in errors.items() if e is not None]
    text = "Nguồn: " + ", ".join(ok) if ok else ""
    if bad:
        text += (" · " if text else "") + "Chưa đọc được: " + ", ".join(bad)
    return text


def _tidy(body: str) -> str:
    return _SECTION_RE.sub("\n\n", body).strip()


def header(mode: str, now: dt.datetime) -> str:
    if mode == "on_demand":
        return f"🤖 TIN AI — {now:%d/%m/%Y %H:%M}"
    return f"{_HEADER}{now:%d/%m/%Y}"


async def build_digest(mode: str = "morning", now: dt.datetime | None = None) -> str | None:
    """Đọc các nguồn, 1 lượt AI viết bản tin. None khi không nguồn nào đọc được hoặc AI trả
    lời bất thường."""
    now = now or dt.datetime.now(VN_TZ)
    items, errors = await collect(now)
    if config.AI_NEWS_X_POSTS:
        x_items, x_error = await collect_x_posts(items, config.AI_NEWS_X_POSTS)
        items.extend(x_items)
        if x_items or x_error:
            errors["x"] = x_error
    await _track_health(errors, now)
    if not items:
        logger.warning("ai_news: mọi nguồn đều lỗi, không có gì để tổng hợp.")
        return None
    papers = numbered_papers(items)
    prompt = build_prompt(items, papers, now)
    response = await orchestrator.ask(prompt)
    raw_body = (getattr(response, "text", None) or "").strip()
    if not raw_body:
        return None
    known = [i.summary + " " + i.title for i in items] + [
        " ".join(str(n) for n in range(1, _MAX_PAPERS + 1))
    ]
    body = _tidy(morning_news._drop_unsourced_numbers(raw_body, known))
    if len(body) < _MIN_BODY_CHARS:
        logger.warning("ai_news: model trả lời bất thường (%d ký tự) - bỏ, không gửi.", len(body))
        return None
    parts = [header(mode, now), body]
    sources = _sources_line(errors)
    if sources:
        parts.append(sources)
    parts.append(_links(items, papers))
    content = "\n\n".join(parts)
    batch = next((i for i in items if i.kind == "issue"), None)
    if batch is not None:
        try:
            await db.set_setting(_BATCH_KEY, str(batch.extra.get("issue", "")))
        except Exception:
            logger.warning("ai_news: không lưu được số The Batch.", exc_info=True)
    return content


def reset_shared_state() -> None:
    global _shared
    _shared = None


async def shared_digest(now: dt.datetime | None = None, *, force: bool = False) -> str | None:
    """Bản tin AI của hôm nay: tổng hợp tối đa 1 lần/ngày (``force`` làm lại)."""
    global _shared
    today = (now or dt.datetime.now(VN_TZ)).date().isoformat()
    async with _shared_lock:
        if not force and _shared is not None and _shared[0] == today:
            return _shared[1]
        content = await build_digest(now=now)
        if content:
            _shared = (today, content)
        return content


# ─── Gửi theo lịch (Zalo controller + Zoom, như morning_news) ───────────────


async def run_once(force: bool = False, now: dt.datetime | None = None) -> RunResult:
    now = now or dt.datetime.now(VN_TZ)
    today = now.date().isoformat()
    if not force and await db.get_setting(_LAST_SENT_KEY) == today:
        return RunResult(None, False, False)
    content = await shared_digest(now, force=force)
    if not content:
        return RunResult(None, False, False)
    # Dùng chung 2 đường gửi của bản tin RSS (Zalo controller qua outbox, Zoom qua pairing).
    sent_zalo = await morning_news._send_to_zalo(content)
    sent_zoom = await morning_news._send_to_zoom(content)
    if sent_zalo or sent_zoom:
        await db.set_setting(_LAST_SENT_KEY, today)
    else:
        logger.info("ai_news: có nội dung nhưng chưa pair Zalo lẫn Zoom, chưa gửi được.")
    return RunResult(content, sent_zalo, sent_zoom)


def is_due(now: dt.datetime) -> bool:
    start = now.replace(
        hour=config.AI_NEWS_HOUR_VN, minute=config.AI_NEWS_MINUTE_VN, second=0, microsecond=0
    )
    return start <= now < start + dt.timedelta(hours=CATCHUP_HOURS)


async def _loop() -> None:
    while True:
        try:
            if is_due(dt.datetime.now(VN_TZ)):
                await run_once()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("ai_news: lỗi khi tạo/gửi bản tin AI.")
        await asyncio.sleep(_POLL_SEC)


def start() -> None:
    global _task
    if not config.AI_NEWS_ENABLED:
        return
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())


async def stop() -> None:
    global _task
    if _task is None:
        return
    _task.cancel()
    try:
        await _task
    except asyncio.CancelledError:
        pass
    _task = None


# ─── Lệnh /tinai (mọi kênh) ──────────────────────────────────────────────────


async def command(argument: str) -> list[str]:
    """``/tinai``: bản tin hôm nay (tổng hợp nếu chưa có); ``/tinai moi``: làm lại;
    ``/tinai gui``: gửi ngay tới Zalo + Zoom."""
    from core.text_normalize import fold

    arg = fold(" ".join((argument or "").split()))
    if arg in {"gui", "send", "phat"}:
        result = await run_once(force=True)
        if result.content is None:
            return [
                "Không tổng hợp được bản tin AI lúc này (các nguồn đều lỗi hoặc AI trả lời bất thường)."
            ]
        sent = [name for ok, name in ((result.sent_zalo, "Zalo"), (result.sent_zoom, "Zoom")) if ok]
        if not sent:
            return [
                "Đã tổng hợp được bản tin AI nhưng chưa gửi được tới Zalo/Zoom (chưa pair hoặc gửi lỗi)."
            ]
        return [f"✅ Đã gửi bản tin AI tới {' + '.join(sent)}."]
    content = await shared_digest(force=arg in {"moi", "lam lai", "refresh"})
    if not content:
        return [
            "Không tổng hợp được bản tin AI lúc này (các nguồn đều lỗi hoặc AI trả lời bất thường)."
        ]
    return [content]
