"""services/story_cluster.py: gộp tin cùng chuyện khác link, không gộp nhầm tin khác."""

from services import story_cluster as sc


def _same(a: str, b: str) -> bool:
    return sc.same_story(sc.title_tokens(a), sc.title_tokens(b))


def test_tu_tieu_de_bo_dau_bo_tu_chung_va_so_ngan():
    tokens = sc.title_tokens("Giá vàng hôm nay 3/12/2026: SJC tăng lên 160 triệu đồng")
    assert tokens == {"vang", "sjc", "160", "trieu", "dong"}


def test_cung_chuyen_o_hai_bao_thi_gop():
    assert _same(
        "Giá vàng miếng SJC lập đỉnh mới 160 triệu đồng",
        "Vàng miếng SJC lập kỷ lục 160 triệu đồng mỗi lượng",
    )
    assert _same(
        "SelfGuard: Self-Supervised Deviation Modeling for Multi-Modal Jailbreak Detection",
        "SelfGuard: Self-Supervised Deviation Modeling for\n  Multi-Modal Jailbreak Detection",
    )


def test_chuyen_khac_cung_khuon_tieu_de_thi_khong_gop():
    assert not _same("Giá vàng hôm nay 3/12: SJC tăng 1 triệu", "Giá bạc hôm nay 3/12: tăng mạnh")
    assert not _same(
        "Hà Nội ra mắt tuyến metro mới", "Hà Nội ra mắt ứng dụng tra cứu tuyến xe buýt"
    )
    assert not _same("FPT lãi kỷ lục quý 3", "FPT chia cổ tức 20% bằng tiền")
    # Tiêu đề quá ngắn không bao giờ bị gộp theo chữ.
    assert not _same("Tin A", "Tin A")


def test_group_giu_thu_tu_ban_dau_la_dai_dien_va_gop_theo_key():
    items = [
        ("hf", "NL2Repo-Pro: Benchmarking Production-Scale Library Development", "2611.38050"),
        ("hn", "Show HN: Ask a question about anything", ""),
        ("arxiv", "Một tiêu đề khác hẳn nhưng cùng mã", "2611.38050"),
        ("alphaxiv", "NL2Repo-Pro: Benchmarking Production-Scale Library Development", ""),
    ]
    groups = sc.group(items, title=lambda i: i[1], key=lambda i: i[2])
    assert [[i[0] for i in g] for g in groups] == [["hf", "arxiv", "alphaxiv"], ["hn"]]
