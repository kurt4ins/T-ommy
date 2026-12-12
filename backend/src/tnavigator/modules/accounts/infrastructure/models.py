"""Tables owned by the accounts module."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from tnavigator.db import Base, UpdatedAtMixin


class UserModel(UpdatedAtMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    age_confirmed_at: Mapped[datetime]
    consent_at: Mapped[datetime]
    calendar_token: Mapped[str] = mapped_column(String(64), unique=True)
    is_staff: Mapped[bool] = mapped_column(default=False, server_default=false())


class TelegramLinkModel(Base):
    __tablename__ = "telegram_links"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    linked_at: Mapped[datetime]


class TelegramLinkCodeModel(Base):
    __tablename__ = "telegram_link_codes"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    expires_at: Mapped[datetime]
