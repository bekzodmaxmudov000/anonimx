
import asyncio
import logging
import os
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(
        asyncio.WindowsSelectorEventLoopPolicy()
    )

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart, CommandObject
from aiogram.types import (
    Message as TgMessage,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton as B,
    ReplyKeyboardMarkup,
    KeyboardButton as KB,
)
from dotenv import load_dotenv
from sqlalchemy import select, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
)

from db import Base, User, Conversation, Message, Block, Report
import service as sv


load_dotenv()

ADMINS = {
    int(x)
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip()
}

router = Router()
router.message.filter(F.chat.type == "private")


MENU = ReplyKeyboardMarkup(
    resize_keyboard=True,
    keyboard=[
        [
            KB(text="🔗 Mening havolam"),
            KB(text="💬 Suhbatlar"),
        ],
        [KB(text="ℹ️ Yordam")],
    ],
)


HELP = (
    "Havolangizni ulashing va anonim xabarlar oling. "
    "Har bir xabar uchun «Javob berish»ni bosing.\n"
    "Maxfiylik: suhbatdosh profilingizni ko'rmaydi. "
    "Bot Telegram ID'ingizni saqlaydi, "
    "xabar matnini saqlamaydi; shikoyat qilingan "
    "xabar adminga yuboriladi. "
    "Mutlaq anonimlik kafolatlanmaydi."
)


def kb(*rows):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                B(text=t, callback_data=d)
                for t, d in r
            ]
            for r in rows
        ]
    )


# START
@router.message(CommandStart())
async def start(
    m: TgMessage,
    command: CommandObject,
    db,
    bot: Bot,
):
    is_new_user = False

    async with db() as s:
        existing_user = await s.scalar(
            select(User).where(
                User.tg_id == m.from_user.id
            )
        )
        is_new_user = existing_user is None

        me = await sv.get_user(s, m.from_user.id)

        # Save the latest Telegram profile information.
        me.first_name = m.from_user.first_name
        me.last_name = m.from_user.last_name
        me.username = m.from_user.username
        me.draft = None

        text = "Xush kelibsiz!"

        if command.args:
            try:
                await sv.open_link(s, me, command.args)
                text = "✍️ Anonim xabaringizni yuboring:"
            except sv.Denied as e:
                text = str(e)

        await s.commit()

    # Notify admins only for first-time users.
    if is_new_user:
        username = (
            f"@{m.from_user.username}"
            if m.from_user.username
            else "Username mavjud emas"
        )

        notification = (
            "🆕 YANGI FOYDALANUVCHI!\n\n"
            f"👤 Ism: {m.from_user.full_name}\n"
            f"🔗 Username: {username}\n"
            f"🆔 Telegram ID: {m.from_user.id}\n"
            f"📅 Sana: {m.date.strftime('%Y-%m-%d %H:%M:%S')}"
        )

        for admin_id in ADMINS:
            try:
                await bot.send_message(admin_id, notification)
            except TelegramAPIError:
                logging.warning(
                    "Admin notification failed: %s",
                    admin_id,
                )

    await m.answer(text, reply_markup=MENU)
# PERSONAL LINK
@router.message(F.text == "🔗 Mening havolam")
async def link(m: TgMessage, db, bot: Bot):
    async with db() as s:
        me = await sv.get_user(s, m.from_user.id)
        await s.commit()

    url = (
        f"https://t.me/{(await bot.me()).username}"
        f"?start={me.token}"
    )

    await m.answer(
        f"Sizning havolangiz:\n<code>{url}</code>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    B(
                        text="📤 Ulashish",
                        url=f"https://t.me/share/url?url={url}",
                    )
                ]
            ]
        ),
    )


# HELP
@router.message(
    F.text.in_({"ℹ️ Yordam", "/help", "/privacy"})
)
async def help_(m: TgMessage):
    await m.answer(HELP, reply_markup=MENU)


# CONVERSATIONS
@router.message(F.text == "💬 Suhbatlar")
async def convs(m: TgMessage, db):
    async with db() as s:
        me = await sv.get_user(s, m.from_user.id)

        cs = (
            await s.scalars(
                select(Conversation)
                .where(
                    Conversation.active,
                    or_(
                        Conversation.owner_id == me.id,
                        Conversation.starter_id == me.id,
                    ),
                )
                .order_by(Conversation.id.desc())
                .limit(20)
            )
        ).all()

        await s.commit()

    rows = [
        [
            (f"✍️ Suhbat #{c.id}", f"w:{c.id}"),
            ("❌ Tugatish", f"e:{c.id}"),
        ]
        for c in cs
    ]

    await m.answer(
        "Faol suhbatlar:" if rows else "Faol suhbatlar yo'q.",
        reply_markup=kb(*rows),
    )


# ADMIN PANEL
@router.message(
    Command(
        "admin",
        "stats",
        "users",
        "user",
        "ban",
        "unban",
    ),
    F.from_user.id.in_(ADMINS),
)
async def admin(
    m: TgMessage,
    command: CommandObject,
    db,
):
    async with db() as s:

        if command.command == "admin":
            text = (
                "🔐 ANONIMX ADMIN PANEL\n\n"
                "/stats — Statistika\n"
                "/users — Foydalanuvchilar\n"
                "/users 2 — Keyingi sahifa\n"
                "/user TELEGRAM_ID — Foydalanuvchi ma'lumoti\n"
                "/ban REPORT_ID — Shikoyat bo'yicha bloklash\n"
                "/unban REPORT_ID — Blokdan chiqarish"
            )

        elif command.command == "stats":
            users = await s.scalar(
                select(func.count()).select_from(User)
            )

            messages = await s.scalar(
                select(func.count()).select_from(Message)
            )

            reports = await s.scalar(
                select(func.count()).select_from(Report)
            )

            active = await s.scalar(
                select(func.count())
                .select_from(User)
                .where(User.banned == False)
            )

            banned = await s.scalar(
                select(func.count())
                .select_from(User)
                .where(User.banned == True)
            )

            text = (
                "📊 ANONIMX STATISTIKA\n\n"
                f"👥 Jami foydalanuvchilar: {users}\n"
                f"✅ Faol foydalanuvchilar: {active}\n"
                f"🚫 Bloklanganlar: {banned}\n"
                f"📩 Xabarlar: {messages}\n"
                f"⚠️ Shikoyatlar: {reports}"
            )

        elif command.command == "users":
            arg = command.args or "1"
            page = int(arg) if arg.isdecimal() else 1
            page = max(1, page)

            limit = 20
            offset = (page - 1) * limit

            users = (
                await s.scalars(
                    select(User)
                    .order_by(User.id.desc())
                    .offset(offset)
                    .limit(limit)
                )
            ).all()

            total = await s.scalar(
                select(func.count()).select_from(User)
            )

            if not users:
                text = "Bu sahifada foydalanuvchilar yo'q."
            else:
                lines = [
                    f"👥 FOYDALANUVCHILAR — {page}-sahifa\n"
                ]

                for u in users:
                    status = (
                        "🚫 Bloklangan"
                        if u.banned
                        else "✅ Faol"
                    )

                    name = " ".join(
                        part for part in [u.first_name, u.last_name] if part
                    ) or "Ism mavjud emas"
                    username = (
                        f"@{u.username}"
                        if u.username
                        else "Username mavjud emas"
                    )

                    lines.append(
                        f"👤 {name}\n"
                        f"🔗 {username}\n"
                        f"🆔 Telegram ID: {u.tg_id}\n"
                        f"Holat: {status}\n"
                    )

                lines.append(
                    f"Jami foydalanuvchilar: {total}\n"
                    f"Keyingi sahifa: /users {page + 1}"
                )

                text = "\n".join(lines)

        elif command.command == "user":
            arg = command.args or ""

            if not arg.isdecimal():
                text = "Foydalanish: /user TELEGRAM_ID"
            else:
                u = await s.scalar(
                    select(User).where(
                        User.tg_id == int(arg)
                    )
                )

                if not u:
                    text = "Foydalanuvchi topilmadi."
                else:
                    status = (
                        "🚫 Bloklangan"
                        if u.banned
                        else "✅ Faol"
                    )

                    name = " ".join(
                        part for part in [u.first_name, u.last_name] if part
                    ) or "Ism mavjud emas"
                    username = (
                        f"@{u.username}"
                        if u.username
                        else "Username mavjud emas"
                    )

                    text = (
                        "👤 FOYDALANUVCHI MA'LUMOTI\n\n"
                        f"Ism: {name}\n"
                        f"Username: {username}\n"
                        f"Ichki ID: {u.id}\n"
                        f"Telegram ID: {u.tg_id}\n"
                        f"Holat: {status}\n"
                        f"Ro'yxatdan o'tgan: {u.created_at}"
                    )

        else:
            arg = command.args or ""

            r = (
                await s.get(Report, int(arg))
                if arg.isdecimal()
                else None
            )

            if not r:
                text = "Shikoyat raqami topilmadi."
            else:
                msg = await s.get(Message, r.message_id)

                if not msg:
                    text = "Xabar topilmadi."
                else:
                    sender = await s.get(User, msg.sender_id)

                    if not sender:
                        text = "Foydalanuvchi topilmadi."
                    else:
                        sender.banned = (
                            command.command == "ban"
                        )
                        await s.commit()

                        text = (
                            "🚫 Foydalanuvchi bloklandi."
                            if command.command == "ban"
                            else "✅ Foydalanuvchi blokdan chiqarildi."
                        )

    await m.answer(text)


# MESSAGE RELAY
@router.message(
    F.content_type.in_(
        {
            "text",
            "photo",
            "video",
            "voice",
            "audio",
            "document",
            "sticker",
            "animation",
            "video_note",
        }
    )
)
async def relay(m: TgMessage, db, bot: Bot):
    if m.text and m.text.startswith("/"):
        return await m.answer("Noma'lum buyruq.")

    async with db() as s:
        try:
            me = await sv.get_user(s, m.from_user.id)

            msg, to = await sv.prepare(
                s,
                me,
                m.message_id,
            )

            await bot.send_message(
                to.tg_id,
                f"📩 Yangi anonim xabar! "
                f"(suhbat #{msg.conversation_id})",
            )

            await bot.copy_message(
                to.tg_id,
                m.chat.id,
                m.message_id,
                reply_markup=kb(
                    [("↩️ Javob berish", f"r:{msg.id}")],
                    [
                        ("🚫 Bloklash", f"b:{msg.id}"),
                        ("⚠️ Shikoyat", f"p:{msg.id}"),
                    ],
                    [("🗑 O'chirish", f"d:{msg.id}")],
                ),
            )

            await s.commit()
            text = "✅ Yuborildi."

        except sv.Denied as e:
            text = str(e)

        except IntegrityError:
            await s.rollback()
            return

        except TelegramAPIError:
            await s.rollback()
            text = "❌ Yetkazib bo'lmadi. Keyinroq urinib ko'ring."

    await m.answer(text)


# UNSUPPORTED CONTENT
@router.message()
async def unsupported(m: TgMessage):
    await m.answer(
        "Bu turdagi xabar qo'llab-quvvatlanmaydi."
    )


# CALLBACK BUTTONS
@router.callback_query(
    F.data.regexp(r"^[rbpdwe]:\d+$")
)
async def buttons(
    q: CallbackQuery,
    db,
    bot: Bot,
):
    act, n = q.data.split(":")

    async with db() as s:
        me = await sv.get_user(s, q.from_user.id)

        try:
            if act in "we":
                c = await sv.member(s, me, int(n))

                if act == "w":
                    me.draft = c.id
                    text = "✍️ Javobingizni yozing:"
                else:
                    c.active = False
                    text = "Suhbat tugatildi."

            else:
                msg = await sv.received(
                    s,
                    me,
                    int(n),
                )

                if act == "r":
                    me.draft = msg.conversation_id
                    text = "✍️ Javobingizni yozing:"

                elif act == "b":
                    await s.merge(
                        Block(
                            blocker_id=me.id,
                            blocked_id=msg.sender_id,
                        )
                    )
                    text = "🚫 Foydalanuvchi bloklandi."

                elif act == "d":
                    await q.message.delete()
                    text = "🗑 Xabar o'chirildi."

                else:
                    rep = Report(
                        message_id=msg.id,
                        reporter_id=me.id,
                    )

                    s.add(rep)
                    await s.flush()

                    sent = 0

                    for a in ADMINS:
                        try:
                            await bot.send_message(
                                a,
                                f"⚠️ Shikoyat #{rep.id}\n"
                                f"/ban {rep.id}",
                            )

                            await bot.copy_message(
                                a,
                                q.from_user.id,
                                q.message.message_id,
                            )

                            sent += 1

                        except TelegramAPIError:
                            pass

                    if not sent:
                        raise sv.Denied(
                            "Shikoyatni yuborib bo'lmadi."
                        )

                    text = "⚠️ Shikoyat yuborildi."

            await s.commit()

        except sv.Denied as e:
            text = str(e)

        except IntegrityError:
            await s.rollback()
            text = "Allaqachon yuborilgan."

        except TelegramAPIError:
            await s.rollback()
            text = "Amalni bajarib bo'lmadi."

    # Reply va suhbatni davom ettirishda modal oyna ochilmaydi
    if act in ("r", "w"):
        await q.answer()
        await q.message.answer(text)
    else:
        await q.answer(text, show_alert=True)


# MAIN
async def main():
    logging.basicConfig(
        level=logging.WARNING
    )

    engine = create_async_engine(
        os.environ["DATABASE_URL"],
        pool_pre_ping=True,
        pool_recycle=300,
        pool_timeout=30,
        connect_args={
            "connect_timeout": 15,
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 5,
        },
    )

    async with engine.begin() as c:
        await c.run_sync(
            Base.metadata.create_all
        )

    dp = Dispatcher(
        db=async_sessionmaker(
            engine,
            expire_on_commit=False,
        )
    )

    dp.include_router(router)

    bot = Bot(
        os.environ["BOT_TOKEN"]
    )

    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
