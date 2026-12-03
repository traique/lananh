"""Mẫu rút gọn từ nguồn thật (khảo sát 01/12/2026) cho test services/ai_news.py -
không mạng. Ngày trong mẫu được test đặt gần "bây giờ" của test."""

# Feed Substack Latent Space: lẫn podcast; bài AINews có "[AINews]" trong tiêu đề.
SMOL_RSS = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>AINews</title><description>Weekday recaps of top News for AI Engineers</description><link>https://news.smol.ai/</link>
<item><title>not much happened today</title><link>https://news.smol.ai/issues/26-09-09-not-much/</link><pubDate>Wed, 09 Sep 2026 05:44:39 GMT</pubDate><description>Cũ.</description></item>
<item><title>Podcast: Your Brain Is Not RAM</title><link>https://www.latent.space/p/brain-not-ram</link><pubDate>{PUBDATE2}</pubDate><description>Tập podcast, không phải AINews.</description></item>
<item><title>[AINews] OpenAI ships GPT-5.6, Anthropic discloses incidents</title><link>https://www.latent.space/p/ainews-gpt56</link><pubDate>{PUBDATE}</pubDate><description>**Anthropic** disclosed four cyber incidents involving **Claude** during third-party security tests, with an independent investigation by **METR** underway. **OpenAI** reported significant improvements in **ChatGPT**&apos;s factual accuracy and introduced faster **GPT-5.6** models. *&quot;Scale utility for all&quot;* strategy highlights over **1 billion weekly users**.</description><content:encoded><![CDATA[<p>Bài đầy đủ rất dài.</p>]]></content:encoded></item>
</channel></rss>"""

HF_JSON = """[
 {"paper": {"id": "2611.41771", "title": "Terrain-Grounded Imagination: A Recipe for Training Perceptive Legged Locomotion", "summary": "Model-free reinforcement learning for perceptive legged locomotion queries the simulator up to billions of times.", "upvotes": 0}, "publishedAt": "2026-11-30T00:00:00.000Z", "title": "Terrain-Grounded Imagination"},
 {"paper": {"id": "2611.38050", "title": "NL2Repo-Pro: Benchmarking Multilingual Production-Scale Library Development", "summary": "Coding agents have progressed from writing single functions to resolving issues in real repositories.", "upvotes": 11}, "publishedAt": "2026-11-29T00:00:00.000Z"},
 {"paper": {"id": "2611.40949", "title": "Will It Render? Learned Attention Steering for Object Presence in Text-to-Video", "summary": "Text-to-video diffusion models generate increasingly realistic videos, yet often fail to render all objects.", "upvotes": 2}, "publishedAt": "2026-11-30T00:00:00.000Z"},
 {"paper": {"id": "", "title": "Thiếu id"}},
 {"nope": 1}
]"""

ARXIV_ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>arXiv Query</title>
  <entry>
    <id>http://arxiv.org/abs/2611.41910v1</id>
    <title>SelfGuard: Self-Supervised Deviation Modeling for
  Multi-Modal Jailbreak Detection</title>
    <updated>2026-11-30T18:59:51Z</updated>
    <link href="https://arxiv.org/abs/2611.41910v1" rel="alternate" type="text/html"/>
    <summary>Multi-modal large language models (MLLMs) achieve strong vision-language reasoning ability but remain vulnerable to jailbreak attacks.</summary>
  </entry>
  <entry>
    <id>http://arxiv.org/abs/2611.41900v1</id>
    <title>When and Why Muon Wins: A Complexity-Theoretic Separation from SGD</title>
    <updated>2026-11-30T18:00:00Z</updated>
    <link href="https://arxiv.org/abs/2611.41900v1" rel="alternate" type="text/html"/>
    <summary>We study the Muon optimizer.</summary>
  </entry>
</feed>"""

ALPHAXIV_MD = """Title: alphaXiv

URL Source: https://www.alphaxiv.org/

Markdown Content:
### [Explore](https://www.alphaxiv.org/)
[](https://www.alphaxiv.org/abs/2611.41696)
[Platonic Reasoning: Open-World Multimodal Reasoning Without Training on Paired Data](https://www.alphaxiv.org/abs/2611.41696)
[![Image 3: thumb](https://x/y.png)](https://www.alphaxiv.org/abs/2611.41582)
[Mixture of Looped Modalities](https://www.alphaxiv.org/abs/2611.41582)
[Mixture of Looped Modalities](https://www.alphaxiv.org/abs/2611.41582)
"""

AA_MD = """Title: AI Model & API Providers Analysis | Artificial Analysis

URL Source: https://artificialanalysis.ai/

Markdown Content:
### [Intelligence](https://artificialanalysis.ai/#intelligence)
Artificial Analysis Intelligence Index · Higher is better
[Thinking Machines has released Inkling 2 Mini, an open weights looped transformer](https://artificialanalysis.ai/articles/inkling-2-mini)
New language model evaluation · 20 Nov
[![Image 8: Inkling Small (High)](https://artificialanalysis.ai/img/logos/thinking-machines.svg)Inkling 2 Mini](https://artificialanalysis.ai/models/inkling-2-mini)
[Google continues to accelerate its release cadence with Gemini 4 Neon](https://artificialanalysis.ai/articles/gemini-4-neon-intelligence-gain)
[![Image 9: Gemini 4 Neon (Xhigh)](https://artificialanalysis.ai/img/logos/google.svg)Gemini 4 Neon (Low)](https://artificialanalysis.ai/models/gemini-4-neon)
[![Image 10: Gemini 4 Neon (Xhigh)](https://artificialanalysis.ai/img/logos/google.svg)Gemini 4 Neon (High)](https://artificialanalysis.ai/models/gemini-4-neon)
[![Image 13: K2 Horizon 32B](https://artificialanalysis.ai/img/logos/ifm.svg)K2 Horizon 32B](https://artificialanalysis.ai/models/k2-horizon-32b)
[Google continues to accelerate its release cadence with Gemini 4 Neon](https://artificialanalysis.ai/articles/gemini-4-neon-intelligence-gain)
"""

BATCH_MD = """Title: DeepLearning.AI

URL Source: https://www.deeplearning.ai/the-batch/

Markdown Content:
[](https://www.deeplearning.ai/the-batch/issue-381)
Read more
[](https://www.deeplearning.ai/the-batch/issue-286)
[](https://www.deeplearning.ai/the-batch/issue-380)
"""

ANTIBOT_MD = """Title: Just a moment...

URL Source: https://arena.ai/leaderboard/text

Markdown Content:
## Performing security verification
"""

# hn.algolia.com/api/v1/search?tags=story (khảo sát 03/12/2026): xếp theo điểm, có thêm
# _highlightResult (bỏ ở đây). Tin 1 không phải AI; tin 3 link tới bài arXiv của mẫu HF
# (NL2Repo-Pro, 2611.38050); tin 4 ít điểm; tin 5 thiếu objectID.
HN_JSON = """{"hits": [
 {"objectID": "46100001", "title": "NSA advises immediate transition to post-quantum cryptography", "url": "https://www.nsa.gov/x", "points": 1682, "num_comments": 610, "created_at_i": 1796180000},
 {"objectID": "46100002", "title": "Anthropic and OpenAI should release their secret internal models", "url": "https://example.com/internal-models", "points": 567, "num_comments": 312, "created_at_i": 1796170000},
 {"objectID": "46100003", "title": "NL2Repo-Pro: can coding agents build a whole library?", "url": "https://arxiv.org/abs/2611.38050v2", "points": 240, "num_comments": 95, "created_at_i": 1796160000},
 {"objectID": "46100004", "title": "Show HN: My weekend LLM toy", "url": "https://example.com/toy", "points": 12, "num_comments": 3, "created_at_i": 1796150000},
 {"title": "GPT without an id", "points": 300, "num_comments": 1}
], "nbHits": 5}"""
