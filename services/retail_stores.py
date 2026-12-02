"""Danh bạ chuỗi bán lẻ cho /gia và /khuyenmai: tên người dùng gõ (bỏ dấu, viết liền, tên
miền) -> cửa hàng. Nơi bán đứng ở ĐẦU hoặc CUỐI câu, là từ trọn vẹn:

- "/gia samsung s26 fe dienmaycholon"  -> (Điện Máy Chợ Lớn, "samsung s26 fe")
- "/gia tgdd iphone 17"                -> (Thế Giới Di Động, "iphone 17")
- "/gia iphone 17 ở thế giới di động"  -> (Thế Giới Di Động, "iphone 17")
- "/khuyenmai samsung dienmayxanh"     (services/deals/sources.split_filter dùng lại bảng này)

``key`` trùng khoá cửa hàng của services/product_prices.STORES ở các chuỗi có đường tra
giá bằng code (tgdd, dmx, cps, hh); chuỗi khác /gia tra web giới hạn trong ``domain``.
Không ghi tên viết tắt quá ngắn dễ trùng tên sản phẩm (vd "hh", "nk").
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeVar

from core.text_normalize import fold

T = TypeVar("T")


@dataclass(frozen=True)
class Store:
    key: str
    label: str
    domain: str
    aliases: tuple[str, ...]  # đã bỏ dấu, chữ thường

    @property
    def names(self) -> tuple[str, ...]:
        return (*self.aliases, self.domain)


# fmt: off
STORES: tuple[Store, ...] = (
    Store("tgdd", "Thế Giới Di Động", "thegioididong.com",
          ("tgdd", "the gioi di dong", "thegioididong")),
    Store("dmx", "Điện máy Xanh", "dienmayxanh.com",
          ("dmx", "dien may xanh", "dienmayxanh")),
    Store("cholon", "Điện Máy Chợ Lớn", "dienmaycholon.com",
          ("cho lon", "cholon", "dien may cho lon", "dienmaycholon", "dmcl")),
    Store("cps", "CellphoneS", "cellphones.com.vn",
          ("cellphones", "cellphone", "cps")),
    Store("hh", "Hoàng Hà Mobile", "hoanghamobile.com",
          ("hoang ha", "hoangha", "hoang ha mobile", "hoanghamobile")),
    Store("nguyenkim", "Nguyễn Kim", "nguyenkim.com",
          ("nguyen kim", "nguyenkim")),
    Store("fpt", "FPT Shop", "fptshop.com.vn",
          ("fpt shop", "fptshop", "fpt")),
    Store("didongviet", "Di Động Việt", "didongviet.vn",
          ("di dong viet", "didongviet", "ddv")),
    Store("viettel", "Viettel Store", "viettelstore.vn",
          ("viettel store", "viettelstore")),
    Store("mediamart", "MediaMart", "mediamart.vn",
          ("media mart", "mediamart")),
    Store("phongvu", "Phong Vũ", "phongvu.vn",
          ("phong vu", "phongvu")),
)
# fmt: on
_BY_KEY = {s.key: s for s in STORES}
# Từ nối đứng trước tên nơi bán ở cuối câu: "iphone 17 ở tgdd", "tivi tại điện máy xanh".
CONNECTORS = frozenset({"o", "tai", "ben", "cua", "tren"})


def by_key(key: str) -> Store | None:
    return _BY_KEY.get(key)


def split_names(text: str, names: list[tuple[str, T]]) -> tuple[T | None, list[str], list[str]]:
    """Tách tên ở đầu hoặc cuối ``text`` theo bảng ``names`` [(tên đã bỏ dấu, giá trị)].
    Trả (giá trị khớp | None, các từ còn lại GIỮ NGUYÊN chữ gõ, các từ đó đã bỏ dấu). Tên dài
    được thử trước; tên ở cuối được bỏ luôn 1 từ nối đứng trước nó (ở, tại...)."""
    words = (text or "").split()
    folded = [fold(w) for w in words]
    for name, value in sorted(names, key=lambda n: -len(n[0])):
        parts = name.split()
        n = len(parts)
        if not parts or len(folded) < n:
            continue
        if folded[-n:] == parts:
            rest, rest_folded = words[:-n], folded[:-n]
            if len(rest) > 1 and rest_folded[-1] in CONNECTORS:
                rest, rest_folded = rest[:-1], rest_folded[:-1]
            return value, rest, rest_folded
        if folded[:n] == parts:
            return value, words[n:], folded[n:]
    return None, words, folded


_NAMES: list[tuple[str, Store]] = [(name, s) for s in STORES for name in s.names]


def split_store(text: str) -> tuple[Store | None, str]:
    """(cửa hàng | None, phần còn lại giữ nguyên chữ gõ)."""
    store, rest, _ = split_names(text, _NAMES)
    return store, " ".join(rest)
