import secrets
from datetime import datetime
from sqlalchemy import BigInteger, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column as col

class Base(DeclarativeBase):
    created_at: Mapped[datetime] = col(server_default=func.now())
    updated_at: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = col(primary_key=True)
    tg_id: Mapped[int] = col(BigInteger, unique=True)
    first_name: Mapped[str | None] = col(nullable=True)
    last_name: Mapped[str | None] = col(nullable=True)
    username: Mapped[str | None] = col(nullable=True)
    token: Mapped[str] = col(unique=True, default=lambda: secrets.token_urlsafe(16))
    draft: Mapped[int | None]  # conversation awaiting a message
    banned: Mapped[bool] = col(default=False)
    last_sent: Mapped[float] = col(default=0)

class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("owner_id", "starter_id"),)
    id: Mapped[int] = col(primary_key=True)
    owner_id: Mapped[int] = col(ForeignKey("users.id"), index=True)
    starter_id: Mapped[int] = col(ForeignKey("users.id"), index=True)
    active: Mapped[bool] = col(default=True)

class Message(Base):  # routing data only, no content
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("sender_id", "source_id"),)
    id: Mapped[int] = col(primary_key=True)
    conversation_id: Mapped[int] = col(ForeignKey("conversations.id"), index=True)
    sender_id: Mapped[int] = col(ForeignKey("users.id"))
    source_id: Mapped[int] = col(BigInteger)

class Block(Base):
    __tablename__ = "blocked_users"
    blocker_id: Mapped[int] = col(ForeignKey("users.id"), primary_key=True)
    blocked_id: Mapped[int] = col(ForeignKey("users.id"), primary_key=True)

class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("message_id", "reporter_id"),)
    id: Mapped[int] = col(primary_key=True)
    message_id: Mapped[int] = col(ForeignKey("messages.id"))
    reporter_id: Mapped[int] = col(ForeignKey("users.id"))
