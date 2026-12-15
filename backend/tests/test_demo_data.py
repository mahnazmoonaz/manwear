from sqlalchemy import func, select

from app.models import Customer, Order, OrderCost, OrderItem, User
from app.services import demo_data


def test_demo_data_is_persian_and_idempotent(session):
    first = demo_data.run_demo(session)
    assert first["created"] is True

    names = set(session.scalars(select(Customer.name)))
    assert "فروشگاه پوشاک آریا" in names
    assert "مزون کت‌وشلوار راد" in names
    assert session.scalar(select(func.count()).select_from(Customer)) == 5

    delivered = session.scalar(select(Order).where(Order.status == "delivered"))
    item_total = session.scalar(
        select(func.coalesce(func.sum(OrderItem.qty * OrderItem.unit_price), 0)).where(OrderItem.order_id == delivered.id)
    )
    assert delivered.total_price == item_total
    assert delivered.note and "کت" in delivered.note
    assert session.scalar(select(OrderCost).where(OrderCost.order_id == delivered.id)) is not None

    sales = session.scalar(select(User).where(User.username == "demo_sales"))
    assert sales.full_name == "سارا محمدی"
    assert sales.password_hash.startswith("$argon2")

    second = demo_data.run_demo(session)
    assert second["created"] is False
    assert session.scalar(select(func.count()).select_from(Customer)) == 5
    assert session.scalar(select(func.count()).select_from(User).where(User.username.like("demo_%"))) == 6
