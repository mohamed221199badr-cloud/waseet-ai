"""Sheet row cashier column: the person who tapped confirm; for auto-confirmed orders the
cashier on shift (or empty)."""
from sqlalchemy import select

from app.chat import cashier_actions as ca
from app.models_orders import Order
from tests.test_board import _order
from tests.test_e2e_dashboard import people  # noqa: F401
from tests.test_intake import shop  # noqa: F401
from tests.test_menu_buttons_v18 import linked, menu  # noqa: F401


def _row(db, by, chat_id=None):
    order = db.scalar(select(Order))
    return ca.sheet_row(order, ca._lines(db, order), None, by,
                        ca.cashier_label(db, order, by, chat_id))


def test_manual_confirm_uses_the_confirmer_name(db_session, linked, menu, people):  # noqa: F811
    _order(db_session, menu)
    assert _row(db_session, "منى حسن")["cashier"] == "منى حسن"


def test_auto_confirm_uses_cashier_on_shift_or_empty(db_session, linked, menu, people):  # noqa: F811
    from app import shifts
    _order(db_session, menu)
    assert _row(db_session, ca.AUTO_BY)["cashier"] == ""
    shifts.open_shift(db_session, people["cashier"])
    db_session.commit()
    order = db_session.scalar(select(Order))
    order.created_at = order.created_at.replace(tzinfo=None) if False else order.created_at
    assert _row(db_session, ca.AUTO_BY)["cashier"] == "أحمد سمير"


def test_manual_confirm_with_mapped_account_shows_both(db_session, linked, menu, people):  # noqa: F811
    from app.models_roles import StaffChannel
    _order(db_session, menu)
    mona = people["cashier2"]
    db_session.add(StaffChannel(business_id=mona.business_id, user_id=mona.id,
                                channel="telegram", address="777"))
    db_session.commit()
    assert _row(db_session, "Mona", 777)["cashier"] == "Mona / منى حسن"
    assert _row(db_session, "منى حسن", 777)["cashier"] == "منى حسن"  # identical: once
    assert _row(db_session, "Mona", 999)["cashier"] == "Mona"        # unmapped chat
    assert _row(db_session, "Mona", None)["cashier"] == "Mona"
