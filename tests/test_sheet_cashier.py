"""Sheet row cashier column: the person who tapped confirm; for auto-confirmed orders the
cashier on shift (or empty)."""
from sqlalchemy import select

from app.chat import cashier_actions as ca
from app.models_orders import Order
from tests.test_board import _order
from tests.test_e2e_dashboard import people  # noqa: F401
from tests.test_intake import shop  # noqa: F401
from tests.test_menu_buttons_v18 import linked, menu  # noqa: F401


def _row(db, by):
    order = db.scalar(select(Order))
    return ca.sheet_row(order, ca._lines(db, order), None, by,
                        ca._cashier_name(db, order) if by == ca.AUTO_BY else by)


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
