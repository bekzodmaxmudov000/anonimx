import time
from sqlalchemy import select, or_, and_
from db import User, Conversation, Message, Block

class Denied(Exception):
    pass

async def get_user(s, tg_id):
    u = await s.scalar(select(User).where(User.tg_id == tg_id))
    if not u:
        u = User(tg_id=tg_id); s.add(u); await s.flush()
    return u

async def blocked(s, a, b):
    q = select(Block).where(or_(and_(Block.blocker_id == a, Block.blocked_id == b),
                                and_(Block.blocker_id == b, Block.blocked_id == a)))
    return (await s.execute(q.limit(1))).first() is not None

async def open_link(s, me, token):
    owner = await s.scalar(select(User).where(User.token == token))
    if not owner or owner.banned:
        raise Denied("❌ Havola yaroqsiz.")
    if owner.id == me.id:
        raise Denied("O'zingizga xabar yubora olmaysiz.")
    if await blocked(s, me.id, owner.id):
        raise Denied("🚫 Xabar yuborib bo'lmaydi.")
    c = await s.scalar(select(Conversation).where(
        Conversation.owner_id == owner.id, Conversation.starter_id == me.id))
    if not c:
        c = Conversation(owner_id=owner.id, starter_id=me.id); s.add(c); await s.flush()
    c.active = True
    me.draft = c.id

async def member(s, user, conv_id):
    c = await s.get(Conversation, conv_id)
    if not c or user.id not in (c.owner_id, c.starter_id):
        raise Denied("Suhbat topilmadi.")
    return c

async def received(s, user, msg_id):
    """A message that was delivered to this user, or Denied."""
    m = await s.get(Message, msg_id)
    if not m or m.sender_id == user.id:
        raise Denied("Xabar topilmadi.")
    await member(s, user, m.conversation_id)
    return m

async def prepare(s, me, source_id, cooldown=3):
    """Validate and record a send; returns (message, recipient). Caller commits after delivery."""
    if me.banned:
        raise Denied("🚫 Siz bloklangansiz.")
    if not me.draft:
        raise Denied("Avval havolani oching yoki «Javob berish»ni bosing.")
    c = await member(s, me, me.draft)
    other = await s.get(User, c.starter_id if me.id == c.owner_id else c.owner_id)
    if not c.active or other.banned or await blocked(s, me.id, other.id):
        raise Denied("🚫 Bu suhbatga xabar yuborib bo'lmaydi.")
    if time.time() - me.last_sent < cooldown:
        raise Denied("⏳ Biroz kuting.")
    m = Message(conversation_id=c.id, sender_id=me.id, source_id=source_id)
    s.add(m); await s.flush()
    me.last_sent, me.draft = time.time(), None
    return m, other
