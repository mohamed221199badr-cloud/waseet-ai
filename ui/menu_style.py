"""Display helpers for the menu page: fallback emoji, price text, grouping, search."""

# first matching keyword wins; the last entry is the default
CATEGORY_EMOJI = [
    (("فراخ", "دجاج", "فرخ"), "🍗"), (("برجر",), "🍔"), (("حلوي", "حلو"), "🍰"),
    (("فطير", "فطاير", "فطائر", "مشلتت"), "🥟"), (("ضاني", "مصنعات", "قطعيات", "سجق"), "🍖"),
    (("لحم", "لحوم", "كفتة"), "🥩"), (("تصنيع", "تجهيز", "خدمات"), "🔪"),
    (("مشروب", "عصير"), "🥤"), (("سلطة", "سلطات"), "🥗"),
]
DEFAULT_EMOJI = "🍽️"


def category_emoji(category: str) -> str:
    for words, emoji in CATEGORY_EMOJI:
        if any(w in category for w in words):
            return emoji
    return DEFAULT_EMOJI


def item_emoji(item: dict) -> str:
    """The item's own emoji, else its category's."""
    return (item.get("emoji") or "").strip() or category_emoji(item.get("category", ""))


def price_text(item: dict) -> str:
    variants = item.get("variants") or []
    default = next((v for v in variants if v.get("is_default")), variants[0] if variants else None)
    if default is None or default.get("price") is None:
        return "السعر عند الكاشير"
    text = f"{float(default['price']):g} جنيه"
    return text + (f" / {item['unit_label']}" if item.get("unit_label") else "")


def filter_items(items: list[dict], query: str = "", category: str = "الكل",
                 only_unavailable: bool = False) -> list[dict]:
    q = query.strip().lower()
    out = []
    for it in items:
        if category != "الكل" and it["category"] != category:
            continue
        if only_unavailable and it["is_available"]:
            continue
        names = [it["name"]] + [a["alias"] for a in it.get("aliases") or []]
        if q and not any(q in n.lower() for n in names):
            continue
        out.append(it)
    return out


def group_by_category(items: list[dict]) -> list[tuple[str, list[dict]]]:
    groups: dict[str, list[dict]] = {}
    for it in items:
        groups.setdefault(it["category"], []).append(it)
    return list(groups.items())
