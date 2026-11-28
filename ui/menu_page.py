"""Menu screen: a card grid grouped by category (emoji or photo per item), an item editor
with a back button, a new-item form, and CSV import. The Telegram bot reads this menu
directly; this screen only calls the same menu API as before."""

from html import escape
from urllib.parse import quote

import streamlit as st

from ui import menu_style as ms

COLS = 3
CARD_CSS = """<style>
[data-testid='stVerticalBlockBorderWrapper'] {border-radius: 16px;}
.mtile {width: 100%; aspect-ratio: 4 / 3; border-radius: 12px; overflow: hidden;
  background: #F4F6F9 center / cover no-repeat; display: flex; align-items: center;
  justify-content: center; font-size: 56px; margin-bottom: 8px;}
.mtile.off {filter: grayscale(0.7); opacity: 0.6;}
.mcard-name {font-weight: 700; font-size: 17px; text-align: center; min-height: 2.7em;
  display: flex; align-items: center; justify-content: center; line-height: 1.35;}
.mcard-price {color: #1B7F5C; font-weight: 600; text-align: center; min-height: 1.6em;}
.mcard-off {color: #D1495B; font-weight: 600; text-align: center; min-height: 1.6em;}
.mhead {font-size: 22px; font-weight: 700; margin: 18px 0 4px;}
</style>"""


def menu_page() -> None:
    api = st.session_state.api
    st.markdown(CARD_CSS, unsafe_allow_html=True)
    st.title("المنيو")
    view = st.session_state.get("menu_view", "list")
    if view == "item":
        _item_view(api)
    elif view == "new":
        _new_item_view(api)
    else:
        tab_items, tab_import = st.tabs(["الأصناف", "استيراد CSV"])
        with tab_items:
            _list_view(api)
        with tab_import:
            _import_tab(api)


def _go(view: str, item_id: str | None = None) -> None:
    st.session_state["menu_view"] = view
    st.session_state["menu_item_id"] = item_id
    st.rerun()


def _back(label: str = "🔙 رجوع للمنيو") -> None:
    if st.button(label, key="menu-back"):
        _go("list")


def _thumb(item: dict) -> None:
    """A fixed 4:3 tile for every item: the photo (cropped to fill) when the item has a link,
    otherwise the emoji (item's own or its category's) on a plain tile of the same size."""
    off = "" if item["is_available"] else " off"
    if item.get("photo_url"):
        url = quote(item["photo_url"], safe=":/?&=%#~@+,;")
        html = f"<div class='mtile{off}' style=\"background-image:url('{url}')\"></div>"
    else:
        html = f"<div class='mtile{off}'>{escape(ms.item_emoji(item))}</div>"
    st.markdown(html, unsafe_allow_html=True)


def _list_view(api) -> None:
    items = api.menu_items()
    if not items:
        st.info("مفيش أصناف لسه. ضيف أول صنف أو استورد ملف CSV.")
    total = len(items)
    off = sum(1 for i in items if not i["is_available"])
    a, b, c, d = st.columns([1, 1, 1, 1.4])
    a.metric("الأصناف", total)
    b.metric("متاح", total - off)
    c.metric("نفد", off)
    if d.button("➕ صنف جديد", type="primary", key="menu-new"):
        _go("new")
    f1, f2, f3 = st.columns([2, 2, 1.4])
    query = f1.text_input("🔎 ابحث باسم الصنف", key="menu-q")
    cats = ["الكل"] + sorted({i["category"] for i in items})
    category = f2.selectbox("الفئة", cats, key="menu-cat")
    only_off = f3.toggle("اللي نفد بس", key="menu-off")
    shown = ms.filter_items(items, query, category, only_off)
    if items and not shown:
        st.warning("مفيش أصناف مطابقة.")
    for cat, group in ms.group_by_category(shown):
        st.markdown(f"<div class='mhead'>{ms.category_emoji(cat)} {cat} "
                    f"<span style='color:#8A94A6;font-size:15px'>({len(group)})</span></div>",
                    unsafe_allow_html=True)
        for start in range(0, len(group), COLS):
            cols = st.columns(COLS)
            for col, item in zip(cols, group[start:start + COLS]):
                with col, st.container(border=True):
                    _thumb(item)
                    st.markdown(f"<div class='mcard-name'>{escape(item['name'])}</div>",
                                unsafe_allow_html=True)
                    if item["is_available"]:
                        st.markdown(f"<div class='mcard-price'>{ms.price_text(item)}</div>",
                                    unsafe_allow_html=True)
                    else:
                        st.markdown("<div class='mcard-off'>نفد</div>", unsafe_allow_html=True)
                    if st.button("تعديل", key=f"edit-{item['id']}", use_container_width=True):
                        _go("item", item["id"])


def _find(api, item_id):
    return next((i for i in api.menu_items() if i["id"] == item_id), None)


def _item_view(api) -> None:
    _back()
    item = _find(api, st.session_state.get("menu_item_id"))
    if item is None:
        st.warning("الصنف مش موجود.")
        return
    left, right = st.columns([1, 2])
    with left:
        _thumb(item)
    with right:
        st.subheader(item["name"])
        st.caption(f"{ms.category_emoji(item['category'])} {item['category']} | البيع: "
                   f"{'بالوزن' if item['sold_by'] == 'weight' else 'بالقطعة'}"
                   + (f" ({item['unit_label']})" if item.get("unit_label") else ""))
        if item.get("aliases"):
            st.caption("أسماء تانية: " + "، ".join(a["alias"] for a in item["aliases"]))

    with st.container(border=True):
        st.markdown("### 💰 السعر")
        for v in item["variants"]:
            price = f"{v['price']} جنيه" if v["price"] is not None else "السعر عند الكاشير"
            st.write(f"- {v['name']}: {price}" + (" (الأساسي)" if v["is_default"] else ""))
        with st.form(f"price-form-{item['id']}", border=False):
            new_price = st.text_input("السعر الجديد للأساسي (بالجنيه)")
            if st.form_submit_button("💾 حفظ السعر") and new_price:
                default = next(v for v in item["variants"] if v["is_default"])
                api.update_variant(item["id"], default["id"], price=new_price)
                st.rerun()

    with st.container(border=True):
        st.markdown("### 📦 التوفر")
        available = st.toggle("الصنف متاح للطلب", value=item["is_available"],
                              key=f"avail-{item['id']}-{item['is_available']}")
        st.caption("لو قفلته، الصنف مش بيظهر للعملاء في البوت. بيتحفظ على طول أول ما تغيّر المفتاح.")
        if available != item["is_available"]:
            api.set_availability(item["id"], available)
            st.rerun()

    with st.container(border=True):
        st.markdown("### 🎨 الشكل في اللوحة")
        _look_form(api, item)


def _look_form(api, item) -> None:
    with st.form(f"look-{item['id']}", border=False):
        emoji = st.text_input("إيموجي الصنف (فاضي = إيموجي الفئة)", value=item.get("emoji") or "",
                              max_chars=8)
        photo = st.text_input("رابط صورة (https://...)", value=item.get("photo_url") or "")
        st.caption("الصورة بتظهر هنا في اللوحة بس، ومش بتتغير في بوت تيليجرام.")
        if st.form_submit_button("حفظ"):
            try:
                api.update_item(item["id"], emoji=emoji.strip() or None,
                                photo_url=photo.strip() or None)
                st.rerun()
            except Exception as exc:  # ApiError text is already user-readable
                st.error(getattr(exc, "detail", str(exc)))


def _new_item_view(api) -> None:
    _back()
    with st.form("add_item"):
        st.subheader("صنف جديد")
        category = st.text_input("الفئة")
        name = st.text_input("الاسم")
        variant = st.text_input("اسم السعر/الحجم", value="سعر 1")
        price = st.text_input("السعر (فاضي = عند الكاشير)")
        sold_by = st.selectbox("البيع", ["unit", "weight"],
                               format_func=lambda x: "بالقطعة" if x == "unit" else "بالوزن")
        unit_label = st.text_input("وحدة الوزن (مثال: كيلو)")
        emoji = st.text_input("إيموجي (اختياري)", max_chars=8)
        photo = st.text_input("رابط صورة (اختياري، https://...)")
        if st.form_submit_button("إضافة"):
            try:
                api.create_menu_item({
                    "category": category, "name": name, "sold_by": sold_by,
                    "unit_label": unit_label or None,
                    "emoji": emoji.strip() or None, "photo_url": photo.strip() or None,
                    "variants": [{"name": variant, "price": price or None}],
                })
                _go("list")
            except Exception as exc:
                st.error(getattr(exc, "detail", str(exc)))


def _import_tab(api) -> None:
    st.caption("ملف CSV بالأعمدة: category, item, variant, price, sold_by "
               "(واختياري: unit_label, kind, min_quantity, aliases, sort_order, "
               "description). التجربة أولاً مش بتكتب أي حاجة.")
    uploaded = st.file_uploader("ملف المنيو", type=["csv"])
    if uploaded is None:
        return
    text = uploaded.getvalue().decode("utf-8-sig")
    if st.button("تجربة الاستيراد (بدون حفظ)"):
        result = api.import_menu(text, dry_run=True)
        _show_import_result(result, "هيتحفظ")
        st.session_state["import_csv"] = text
    if "import_csv" in st.session_state and st.button("حفظ فعلي"):
        result = api.import_menu(st.session_state.pop("import_csv"), dry_run=False)
        _show_import_result(result, "اتحفظ")


def _show_import_result(result, verb) -> None:
    if result["errors"]:
        st.error(f"{len(result['errors'])} خطأ - لم يُحفظ شيء:")
        for e in result["errors"]:
            st.write(f"- سطر {e['row']}, عمود {e['column']}: {e['reason']}")
    else:
        st.success(f"{verb}: {result['created']} جديد، {result['updated']} متحدث، "
                   f"{result['unchanged']} بدون تغيير")
