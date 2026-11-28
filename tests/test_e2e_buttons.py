"""Click-through of the dashboard buttons against the real API and database (in-process)."""

from decimal import Decimal

from sqlalchemy import select

from app.models import User
from app.models_menu import MenuItem, MenuItemVariant
from app.models_orders import Order
from tests.test_e2e_dashboard import Dash, _order, linked, menu, people  # noqa: F401
from tests.test_intake import shop  # noqa: F401


def _btn(at, label=None, key_prefix=None):
    return [b for b in at.button if (label and b.label == label)
            or (key_prefix and b.key and b.key.startswith(key_prefix))]


def _mgr(db, linked, people):  # noqa: F811
    d = Dash(db, linked, people["manager"])
    d.page("المنيو")
    return d


def test_menu_filters_and_edit_back_buttons(db_session, linked, menu, people):  # noqa: F811
    d = _mgr(db_session, linked, people)
    assert _btn(d.at, key_prefix="edit-"), "no item cards"
    q = [t for t in d.at.text_input if t.label.startswith("🔎")][0]
    q.set_value("zzz-no-match").run()
    assert any("مفيش أصناف مطابقة" in w.value for w in d.at.warning)
    q.set_value("").run()
    only_off = [t for t in d.at.toggle if t.label == "اللي نفد بس"][0]
    only_off.set_value(True).run()
    assert not d.at.exception
    only_off.set_value(False).run()
    _btn(d.at, key_prefix="edit-")[0].click().run()          # تعديل
    assert _btn(d.at, key_prefix="menu-back")
    _btn(d.at, key_prefix="menu-back")[0].click().run()      # رجوع للمنيو
    assert _btn(d.at, key_prefix="edit-") and not d.at.exception


def test_save_price_availability_and_look(db_session, linked, menu, people):  # noqa: F811
    d = _mgr(db_session, linked, people)
    _btn(d.at, key_prefix="edit-")[0].click().run()
    item_id = d.at.session_state["menu_item_id"]
    price = [t for t in d.at.text_input if t.label.startswith("السعر الجديد")][0]
    price.set_value("777")
    _btn(d.at, label="💾 حفظ السعر")[0].click().run()
    db_session.expire_all()
    var = db_session.scalars(select(MenuItemVariant).where(
        MenuItemVariant.item_id == item_id, MenuItemVariant.is_default.is_(True))).first()
    assert var.price == Decimal("777")
    sw = [t for t in d.at.toggle if t.label == "الصنف متاح للطلب"][0]
    sw.set_value(False).run()
    db_session.expire_all()
    assert db_session.get(MenuItem, item_id).is_available is False
    sw = [t for t in d.at.toggle if t.label == "الصنف متاح للطلب"][0]
    sw.set_value(True).run()
    db_session.expire_all()
    assert db_session.get(MenuItem, item_id).is_available is True
    emoji = [t for t in d.at.text_input if t.label.startswith("إيموجي الصنف")][0]
    emoji.set_value("🥩")
    _btn(d.at, label="حفظ")[0].click().run()
    db_session.expire_all()
    assert db_session.get(MenuItem, item_id).emoji == "🥩"


def test_look_form_refuses_a_non_web_photo_link(db_session, linked, menu, people):  # noqa: F811
    d = _mgr(db_session, linked, people)
    _btn(d.at, key_prefix="edit-")[0].click().run()
    item_id = d.at.session_state["menu_item_id"]
    photo = [t for t in d.at.text_input if t.label.startswith("رابط صورة")][0]
    photo.set_value("javascript:alert(1)")
    _btn(d.at, label="حفظ")[0].click().run()
    assert d.at.error and not d.at.exception
    db_session.expire_all()
    assert db_session.get(MenuItem, item_id).photo_url is None


def test_add_new_item_button_and_form(db_session, linked, menu, people):  # noqa: F811
    d = _mgr(db_session, linked, people)
    _btn(d.at, key_prefix="menu-new")[0].click().run()       # ➕ صنف جديد
    assert _btn(d.at, key_prefix="menu-back")
    ti = {t.label: t for t in d.at.text_input}
    ti["الفئة"].set_value("الحلويات")
    ti["الاسم"].set_value("بسبوسة")
    ti["السعر (فاضي = عند الكاشير)"].set_value("60")
    [b for b in d.at.button if b.label == "إضافة"][0].click().run()
    db_session.expire_all()
    assert db_session.scalar(select(MenuItem).where(MenuItem.name == "بسبوسة"))
    assert not d.at.exception


def test_new_item_back_button(db_session, linked, menu, people):  # noqa: F811
    d = _mgr(db_session, linked, people)
    _btn(d.at, key_prefix="menu-new")[0].click().run()
    _btn(d.at, key_prefix="menu-back")[0].click().run()
    assert _btn(d.at, key_prefix="edit-")


def test_staff_add_and_deactivate_buttons(db_session, linked, menu, people):  # noqa: F811
    d = Dash(db_session, linked, people["manager"])
    d.page("الموظفون")
    ti = {t.label: t for t in d.at.text_input}
    ti["الاسم"].set_value("سارة محمود")
    ti["الإيميل"].set_value("sara@beit-lahma.example")
    [t for t in d.at.text_input if t.label.startswith("باسورد")][0].set_value("Temp-pass-12345")
    d.at.selectbox[0].set_value("cashier")
    [b for b in d.at.button if b.label == "إضافة"][0].click().run()
    print("DBG2", [e.value for e in d.at.error], [e.value for e in d.at.exception])
    assert not d.at.exception, d.at.exception
    db_session.expire_all()
    u = db_session.scalar(select(User).where(User.email == "sara@beit-lahma.example"))
    assert u is not None and u.is_active
    _btn(d.at, key_prefix=f"deact-{u.id}")[0].click().run()
    db_session.expire_all()
    assert db_session.get(User, u.id).is_active is False


def test_refresh_buttons_and_pending_confirm_reject(db_session, linked, menu, people):  # noqa: F811
    _order(db_session, menu)
    d = Dash(db_session, linked, people["manager"])
    d.page("الطلبات")
    _btn(d.at, label="🔄 تحديث")[0].click().run()
    assert not d.at.exception
    d.page("المطبخ")
    _btn(d.at, label="🔄 تحديث")[0].click().run()
    assert not d.at.exception
    # a pending order (a line with no price) can be confirmed and another rejected
    from app.models_orders import OrderLine
    o = db_session.scalar(select(Order))
    o.status = "pending"
    db_session.commit()
    d.page("الطلبات")
    _btn(d.at, key_prefix="ok-")[0].click().run()
    db_session.expire_all()
    assert db_session.get(Order, o.id).status == "confirmed"
    o.status = "pending"
    db_session.commit()
    d.page("الطلبات")
    _btn(d.at, key_prefix="no-")[0].click().run()
    db_session.expire_all()
    assert db_session.get(Order, o.id).status == "rejected"


def test_bot_page_buttons(db_session, linked, menu, people):  # noqa: F811
    d = Dash(db_session, linked, people["manager"])
    d.page("البوت")
    dels = _btn(d.at, key_prefix="del-")
    assert dels, "no linked chat in the fixture"
    dels[0].click().run()
    assert not d.at.exception
