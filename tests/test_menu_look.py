"""Menu emoji and photo link (m015) through the API, and the menu screen's display helpers."""

from tests.helpers import auth_headers
from tests.test_menu import MENU, _item
from ui import menu_style as ms


def test_emoji_and_photo_url_roundtrip_and_clear(client, two_businesses):
    h = auth_headers(two_businesses["a"])
    item = _item(client, h, emoji="🥩", photo_url=" https://img.example/k.jpg ").json()
    assert item["emoji"] == "🥩" and item["photo_url"] == "https://img.example/k.jpg"
    r = client.patch(f"{MENU}/items/{item['id']}", headers=h,
                     json={"emoji": None, "photo_url": None})
    assert r.status_code == 200 and r.json()["emoji"] is None and r.json()["photo_url"] is None
    plain = _item(client, h, name="سجق", aliases=[]).json()
    assert plain["emoji"] is None and plain["photo_url"] is None  # old rows look as before


def test_photo_url_must_be_a_web_link(client, two_businesses):
    h = auth_headers(two_businesses["a"])
    assert _item(client, h, photo_url="javascript:alert(1)").status_code == 422
    item = _item(client, h, name="ب", aliases=[]).json()
    r = client.patch(f"{MENU}/items/{item['id']}", headers=h, json={"photo_url": "ftp://x/y"})
    assert r.status_code == 422


def test_category_and_item_emoji_fallbacks():
    assert ms.category_emoji("الفراخ") == "🍗" and ms.category_emoji("برجر ميكس") == "🍔"
    assert ms.category_emoji("شيء غريب") == ms.DEFAULT_EMOJI
    assert ms.item_emoji({"category": "الفراخ", "emoji": "🔥"}) == "🔥"
    assert ms.item_emoji({"category": "الفراخ", "emoji": " "}) == "🍗"


ITEMS = [
    {"id": "1", "category": "اللحوم", "name": "كفتة", "is_available": True, "unit_label": "كيلو",
     "aliases": [{"alias": "كفته"}], "variants": [{"is_default": True, "price": "420.00"}]},
    {"id": "2", "category": "الفراخ", "name": "فرخة", "is_available": False, "aliases": [],
     "variants": [{"is_default": True, "price": None}]},
]


def test_price_text_filter_and_grouping():
    assert ms.price_text(ITEMS[0]) == "420 جنيه / كيلو"
    assert ms.price_text(ITEMS[1]) == "السعر عند الكاشير"
    assert [i["id"] for i in ms.filter_items(ITEMS, "كفته")] == ["1"]   # matches an alias
    assert [i["id"] for i in ms.filter_items(ITEMS, only_unavailable=True)] == ["2"]
    assert [i["id"] for i in ms.filter_items(ITEMS, category="الفراخ")] == ["2"]
    assert [c for c, _ in ms.group_by_category(ITEMS)] == ["اللحوم", "الفراخ"]
