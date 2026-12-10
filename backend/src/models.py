from sqlalchemy import CheckConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from .database.base import Base


class DemoCounter(Base):
    __tablename__ = "demo_counter"
    __table_args__ = (
        CheckConstraint("value >= 0", name="ck_demo_counter_value_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    value: Mapped[int] = mapped_column(default=0, server_default=text("0"))
