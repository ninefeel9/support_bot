"""
SECRET SHOP — Бот поддержки (@secretxsupport_bot)
Запуск: python bot.py
"""
import asyncio
import logging
import aiosqlite
from datetime import datetime

from aiogram import Bot, Dispatcher, Router, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message, CallbackQuery,
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton,
)

# ── Конфиг ────────────────────────────────────────────────────
BOT_TOKEN  = "8730507884:AAEq0LYT4vRvIU-repvMfSVQ-iN83hHxnLA"
ADMIN_ID   = 7779119961
DB_PATH    = "support.db"
COINS_FOR_CONTENT = 50  # монет за предложенный контент

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("support-bot")

# ── База данных ────────────────────────────────────────────────

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
        PRAGMA journal_mode=WAL;

        CREATE TABLE IF NOT EXISTS tickets (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            username    TEXT,
            status      TEXT NOT NULL DEFAULT 'open',
            created_at  TEXT NOT NULL DEFAULT (datetime('now')),
            closed_at   TEXT
        );

        CREATE TABLE IF NOT EXISTS messages (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id  INTEGER NOT NULL,
            from_id    INTEGER NOT NULL,
            is_admin   INTEGER NOT NULL DEFAULT 0,
            text       TEXT,
            media_type TEXT,
            file_id    TEXT,
            sent_at    TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS content_proposals (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            username    TEXT,
            file_id     TEXT NOT NULL,
            media_type  TEXT NOT NULL,
            status      TEXT NOT NULL DEFAULT 'pending',
            coins_given INTEGER NOT NULL DEFAULT 0,
            created_at  TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """)
        await db.commit()


async def create_ticket(user_id: int, username: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO tickets (user_id, username) VALUES (?, ?)",
            (user_id, username)
        )
        await db.commit()
        return cur.lastrowid


async def get_open_ticket(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT id FROM tickets WHERE user_id=? AND status='open' ORDER BY id DESC LIMIT 1",
            (user_id,)
        ) as cur:
            row = await cur.fetchone()
            return row[0] if row else None


async def save_message(ticket_id: int, from_id: int, is_admin: bool,
                       text: str = None, media_type: str = None, file_id: str = None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO messages (ticket_id, from_id, is_admin, text, media_type, file_id) VALUES (?,?,?,?,?,?)",
            (ticket_id, from_id, 1 if is_admin else 0, text, media_type, file_id)
        )
        await db.commit()


async def close_ticket(ticket_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE tickets SET status='closed', closed_at=datetime('now') WHERE id=?",
            (ticket_id,)
        )
        await db.commit()


async def get_ticket_info(ticket_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT id, user_id, username, status, created_at FROM tickets WHERE id=?",
            (ticket_id,)
        ) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            return {"id": row[0], "user_id": row[1], "username": row[2],
                    "status": row[3], "created_at": row[4]}


async def get_all_open_tickets():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT id, user_id, username, created_at FROM tickets WHERE status='open' ORDER BY id DESC"
        ) as cur:
            rows = await cur.fetchall()
            return [{"id": r[0], "user_id": r[1], "username": r[2], "created_at": r[3]} for r in rows]


async def get_ticket_messages(ticket_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT from_id, is_admin, text, media_type, file_id, sent_at FROM messages WHERE ticket_id=? ORDER BY id",
            (ticket_id,)
        ) as cur:
            rows = await cur.fetchall()
            return [{"from_id": r[0], "is_admin": r[1], "text": r[2],
                     "media_type": r[3], "file_id": r[4], "sent_at": r[5]} for r in rows]


async def save_content_proposal(user_id: int, username: str, file_id: str, media_type: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO content_proposals (user_id, username, file_id, media_type) VALUES (?,?,?,?)",
            (user_id, username, file_id, media_type)
        )
        await db.commit()
        return cur.lastrowid


async def get_stats():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM tickets") as cur:
            total = (await cur.fetchone())[0]
        async with db.execute("SELECT COUNT(*) FROM tickets WHERE status='open'") as cur:
            open_c = (await cur.fetchone())[0]
        async with db.execute("SELECT COUNT(*) FROM tickets WHERE status='closed'") as cur:
            closed = (await cur.fetchone())[0]
        async with db.execute("SELECT COUNT(*) FROM content_proposals") as cur:
            proposals = (await cur.fetchone())[0]
        async with db.execute("SELECT COUNT(*) FROM content_proposals WHERE status='pending'") as cur:
            pending = (await cur.fetchone())[0]
    return {"total": total, "open": open_c, "closed": closed,
            "proposals": proposals, "pending": pending}


# ── Клавиатуры ────────────────────────────────────────────────

def user_main_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📩 Создать запрос")],
            [KeyboardButton(text="🎬 Предложить контент")],
        ],
        resize_keyboard=True,
    )


def admin_main_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📋 Открытые тикеты")],
            [KeyboardButton(text="🎬 Предложения контента"), KeyboardButton(text="📊 Статистика")],
        ],
        resize_keyboard=True,
    )


def ticket_actions_kb(ticket_id: int, user_id: int):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✉️ Ответить", callback_data=f"reply:{ticket_id}:{user_id}")],
        [InlineKeyboardButton(text="✅ Закрыть тикет", callback_data=f"close:{ticket_id}:{user_id}")],
        [InlineKeyboardButton(text="📜 История", callback_data=f"history:{ticket_id}")],
    ])


def content_actions_kb(proposal_id: int, user_id: int):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Принять (+50 монет)", callback_data=f"content:accept:{proposal_id}:{user_id}")],
        [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"content:reject:{proposal_id}:{user_id}")],
    ])


def cancel_kb():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Отмена")]],
        resize_keyboard=True,
    )


# ── Роутеры ───────────────────────────────────────────────────

router = Router()

# Состояния храним в памяти (user_id -> состояние)
user_states: dict = {}  # user_id -> {"state": ..., "data": ...}


def set_state(user_id: int, state: str, data: dict = None):
    user_states[user_id] = {"state": state, "data": data or {}}


def get_state(user_id: int):
    return user_states.get(user_id, {})


def clear_state(user_id: int):
    user_states.pop(user_id, None)


# ── /start ────────────────────────────────────────────────────

@router.message(CommandStart())
async def cmd_start(message: Message):
    uid = message.from_user.id
    clear_state(uid)

    if uid == ADMIN_ID:
        await message.answer(
            "👨‍💼 <b>Панель администратора</b>\n\n"
            "Здесь ты можешь отвечать на запросы пользователей и модерировать контент.",
            reply_markup=admin_main_kb(),
        )
    else:
        await message.answer(
            "👋 <b>Добро пожаловать в поддержку SECRET SHOP!</b>\n\n"
            "📩 <b>Создать запрос</b> — написать в поддержку\n"
            "🎬 <b>Предложить контент</b> — отправь видео или фото и получи <b>50 монет</b> бесплатно!\n\n"
            "Выбери действие 👇",
            reply_markup=user_main_kb(),
        )


# ── Пользователь: создать запрос ──────────────────────────────

@router.message(F.text == "📩 Создать запрос")
async def user_create_ticket(message: Message):
    uid = message.from_user.id
    if uid == ADMIN_ID:
        return

    existing = await get_open_ticket(uid)
    if existing:
        await message.answer(
            f"⚠️ У тебя уже есть открытый тикет <b>#{existing}</b>.\n"
            "Напиши своё сообщение — мы ответим как можно скорее!",
            reply_markup=cancel_kb(),
        )
        set_state(uid, "in_ticket", {"ticket_id": existing})
        return

    ticket_id = await create_ticket(uid, message.from_user.username or "")
    set_state(uid, "in_ticket", {"ticket_id": ticket_id})
    await message.answer(
        f"✅ Тикет <b>#{ticket_id}</b> создан!\n\n"
        "Напиши своё сообщение — администратор ответит в ближайшее время.\n"
        "Нажми <b>❌ Отмена</b> чтобы выйти.",
        reply_markup=cancel_kb(),
    )
    # Уведомить админа
    await message.bot.send_message(
        ADMIN_ID,
        f"🆕 <b>Новый тикет #{ticket_id}</b>\n"
        f"👤 Пользователь: @{message.from_user.username or 'без ника'} (ID: {uid})\n"
        f"🕐 {datetime.now().strftime('%H:%M %d.%m.%Y')}",
        reply_markup=ticket_actions_kb(ticket_id, uid),
    )


# ── Пользователь: предложить контент ─────────────────────────

@router.message(F.text == "🎬 Предложить контент")
async def user_propose_content(message: Message):
    uid = message.from_user.id
    if uid == ADMIN_ID:
        return

    set_state(uid, "waiting_content")
    await message.answer(
        "🎬 <b>Предложить контент</b>\n\n"
        "Отправь видео или фото, которое хочешь предложить.\n"
        "За каждый принятый материал ты получишь <b>50 монет</b> в основном боте!\n\n"
        "Нажми <b>❌ Отмена</b> чтобы выйти.",
        reply_markup=cancel_kb(),
    )


# ── Отмена ────────────────────────────────────────────────────

@router.message(F.text == "❌ Отмена")
async def user_cancel(message: Message):
    uid = message.from_user.id
    clear_state(uid)
    if uid == ADMIN_ID:
        await message.answer("↩️ Отменено.", reply_markup=admin_main_kb())
    else:
        await message.answer("↩️ Отменено.", reply_markup=user_main_kb())


# ── Пользователь: сообщение в тикете ─────────────────────────

@router.message(F.text | F.photo | F.video | F.document | F.voice | F.sticker)
async def handle_user_message(message: Message):
    uid = message.from_user.id
    if uid == ADMIN_ID:
        await handle_admin_message(message)
        return

    state = get_state(uid)

    # Ждём контент
    if state.get("state") == "waiting_content":
        if message.photo:
            file_id = message.photo[-1].file_id
            media_type = "photo"
        elif message.video:
            file_id = message.video.file_id
            media_type = "video"
        else:
            await message.answer("⚠️ Пожалуйста, отправь фото или видео.")
            return

        proposal_id = await save_content_proposal(
            uid, message.from_user.username or "", file_id, media_type
        )
        clear_state(uid)
        await message.answer(
            "✅ <b>Контент отправлен на проверку!</b>\n\n"
            "После одобрения тебе будет начислено <b>50 монет</b> в основном боте. 🎉",
            reply_markup=user_main_kb(),
        )
        # Уведомить админа
        caption = (
            f"🎬 <b>Новое предложение контента #{proposal_id}</b>\n"
            f"👤 @{message.from_user.username or 'без ника'} (ID: {uid})\n"
            f"📁 Тип: {media_type}"
        )
        if media_type == "photo":
            await message.bot.send_photo(ADMIN_ID, file_id, caption=caption,
                                         reply_markup=content_actions_kb(proposal_id, uid))
        else:
            await message.bot.send_video(ADMIN_ID, file_id, caption=caption,
                                         reply_markup=content_actions_kb(proposal_id, uid))
        return

    # Сообщение в тикет
    if state.get("state") == "in_ticket":
        ticket_id = state["data"]["ticket_id"]

        text = message.text or message.caption
        media_type = None
        file_id = None

        if message.photo:
            media_type, file_id = "photo", message.photo[-1].file_id
        elif message.video:
            media_type, file_id = "video", message.video.file_id
        elif message.document:
            media_type, file_id = "document", message.document.file_id
        elif message.voice:
            media_type, file_id = "voice", message.voice.file_id
        elif message.sticker:
            media_type, file_id = "sticker", message.sticker.file_id

        await save_message(ticket_id, uid, False, text, media_type, file_id)

        # Переслать админу
        fwd_text = (
            f"💬 <b>Тикет #{ticket_id}</b> | @{message.from_user.username or 'без ника'} (ID: {uid})\n"
        )
        if text:
            fwd_text += f"\n{text}"

        if media_type == "photo":
            await message.bot.send_photo(ADMIN_ID, file_id, caption=fwd_text,
                                         reply_markup=ticket_actions_kb(ticket_id, uid))
        elif media_type == "video":
            await message.bot.send_video(ADMIN_ID, file_id, caption=fwd_text,
                                         reply_markup=ticket_actions_kb(ticket_id, uid))
        elif media_type == "voice":
            await message.bot.send_voice(ADMIN_ID, file_id, caption=fwd_text,
                                         reply_markup=ticket_actions_kb(ticket_id, uid))
        elif media_type == "document":
            await message.bot.send_document(ADMIN_ID, file_id, caption=fwd_text,
                                            reply_markup=ticket_actions_kb(ticket_id, uid))
        else:
            await message.bot.send_message(ADMIN_ID, fwd_text,
                                           reply_markup=ticket_actions_kb(ticket_id, uid))

        await message.answer("✅ Сообщение отправлено! Ожидай ответа.")
        return

    # Если нет активного состояния
    await message.answer(
        "Выбери действие 👇",
        reply_markup=user_main_kb(),
    )


# ── Админ: сообщения ─────────────────────────────────────────

async def handle_admin_message(message: Message):
    state = get_state(ADMIN_ID)

    if state.get("state") == "replying":
        ticket_id = state["data"]["ticket_id"]
        user_id   = state["data"]["user_id"]
        info      = await get_ticket_info(ticket_id)

        if not info or info["status"] == "closed":
            await message.answer("⚠️ Тикет уже закрыт.", reply_markup=admin_main_kb())
            clear_state(ADMIN_ID)
            return

        text = message.text or message.caption
        media_type = None
        file_id = None

        if message.photo:
            media_type, file_id = "photo", message.photo[-1].file_id
        elif message.video:
            media_type, file_id = "video", message.video.file_id
        elif message.voice:
            media_type, file_id = "voice", message.voice.file_id
        elif message.document:
            media_type, file_id = "document", message.document.file_id

        await save_message(ticket_id, ADMIN_ID, True, text, media_type, file_id)

        # Отправить пользователю
        reply_header = f"👨‍💼 <b>Ответ поддержки (Тикет #{ticket_id}):</b>\n"
        if text:
            reply_text = reply_header + f"\n{text}"
        else:
            reply_text = reply_header

        try:
            if media_type == "photo":
                await message.bot.send_photo(user_id, file_id, caption=reply_text)
            elif media_type == "video":
                await message.bot.send_video(user_id, file_id, caption=reply_text)
            elif media_type == "voice":
                await message.bot.send_voice(user_id, file_id, caption=reply_text)
            elif media_type == "document":
                await message.bot.send_document(user_id, file_id, caption=reply_text)
            else:
                await message.bot.send_message(user_id, reply_text)

            await message.answer(
                f"✅ Ответ отправлен пользователю (Тикет #{ticket_id})",
                reply_markup=ticket_actions_kb(ticket_id, user_id),
            )
        except Exception as e:
            await message.answer(f"❌ Не удалось отправить: {e}", reply_markup=admin_main_kb())

        clear_state(ADMIN_ID)
        return

    # Если не в режиме ответа
    await message.answer("Выбери действие 👇", reply_markup=admin_main_kb())


# ── Админ: открытые тикеты ────────────────────────────────────

@router.message(F.text == "📋 Открытые тикеты")
async def admin_open_tickets(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    tickets = await get_all_open_tickets()
    if not tickets:
        await message.answer("✅ Нет открытых тикетов!", reply_markup=admin_main_kb())
        return

    text = f"📋 <b>Открытые тикеты ({len(tickets)}):</b>\n\n"
    buttons = []
    for t in tickets:
        uname = f"@{t['username']}" if t['username'] else f"ID:{t['user_id']}"
        text += f"<b>#{t['id']}</b> — {uname} ({t['created_at'][:16]})\n"
        buttons.append([InlineKeyboardButton(
            text=f"#{t['id']} — {uname}",
            callback_data=f"view:{t['id']}:{t['user_id']}"
        )])

    await message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))


# ── Админ: статистика ─────────────────────────────────────────

@router.message(F.text == "📊 Статистика")
async def admin_stats(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    s = await get_stats()
    await message.answer(
        f"📊 <b>Статистика</b>\n\n"
        f"🎫 Всего тикетов: <b>{s['total']}</b>\n"
        f"🟡 Открытых: <b>{s['open']}</b>\n"
        f"✅ Закрытых: <b>{s['closed']}</b>\n\n"
        f"🎬 Предложений контента: <b>{s['proposals']}</b>\n"
        f"⏳ На проверке: <b>{s['pending']}</b>",
        reply_markup=admin_main_kb(),
    )


# ── Коллбэки ─────────────────────────────────────────────────

@router.callback_query(F.data.startswith("reply:"))
async def cb_reply(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return await callback.answer()
    _, ticket_id, user_id = callback.data.split(":")
    ticket_id, user_id = int(ticket_id), int(user_id)

    info = await get_ticket_info(ticket_id)
    if not info or info["status"] == "closed":
        await callback.answer("Тикет закрыт!", show_alert=True)
        return

    set_state(ADMIN_ID, "replying", {"ticket_id": ticket_id, "user_id": user_id})
    uname = info.get("username") or f"ID:{user_id}"
    await callback.message.answer(
        f"✉️ Пишешь ответ на тикет <b>#{ticket_id}</b> (@{uname})\n"
        "Отправь сообщение (текст, фото, видео, голос).\n"
        "Нажми <b>❌ Отмена</b> чтобы выйти.",
        reply_markup=cancel_kb(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("close:"))
async def cb_close(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return await callback.answer()
    _, ticket_id, user_id = callback.data.split(":")
    ticket_id, user_id = int(ticket_id), int(user_id)

    await close_ticket(ticket_id)
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(f"✅ Тикет #{ticket_id} закрыт.", reply_markup=admin_main_kb())

    try:
        await callback.bot.send_message(
            user_id,
            f"✅ <b>Тикет #{ticket_id} закрыт.</b>\n"
            "Если появятся вопросы — создай новый запрос.",
            reply_markup=user_main_kb(),
        )
    except Exception:
        pass
    await callback.answer()


@router.callback_query(F.data.startswith("history:"))
async def cb_history(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return await callback.answer()
    ticket_id = int(callback.data.split(":")[1])
    msgs = await get_ticket_messages(ticket_id)

    if not msgs:
        await callback.answer("История пуста", show_alert=True)
        return

    text = f"📜 <b>История тикета #{ticket_id}:</b>\n\n"
    for m in msgs[-10:]:  # последние 10 сообщений
        who = "👨‍💼 Админ" if m["is_admin"] else "👤 Пользователь"
        time = m["sent_at"][11:16]
        content = m["text"] or f"[{m['media_type']}]"
        text += f"<b>{who}</b> {time}: {content}\n"

    await callback.message.answer(text)
    await callback.answer()


@router.callback_query(F.data.startswith("view:"))
async def cb_view_ticket(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return await callback.answer()
    _, ticket_id, user_id = callback.data.split(":")
    ticket_id, user_id = int(ticket_id), int(user_id)

    info = await get_ticket_info(ticket_id)
    if not info:
        await callback.answer("Тикет не найден", show_alert=True)
        return

    uname = f"@{info['username']}" if info['username'] else f"ID:{info['user_id']}"
    await callback.message.answer(
        f"🎫 <b>Тикет #{ticket_id}</b>\n"
        f"👤 {uname}\n"
        f"📅 Создан: {info['created_at'][:16]}\n"
        f"🔘 Статус: {info['status']}",
        reply_markup=ticket_actions_kb(ticket_id, user_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("content:"))
async def cb_content(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return await callback.answer()

    parts = callback.data.split(":")
    action, proposal_id, user_id = parts[1], int(parts[2]), int(parts[3])

    async with aiosqlite.connect(DB_PATH) as db:
        if action == "accept":
            await db.execute(
                "UPDATE content_proposals SET status='accepted', coins_given=? WHERE id=?",
                (COINS_FOR_CONTENT, proposal_id)
            )
            await db.commit()
            await callback.message.edit_caption(
                caption=callback.message.caption + f"\n\n✅ <b>Принято</b>",
                reply_markup=None,
            )
            try:
                await callback.bot.send_message(
                    user_id,
                    f"🎉 <b>Твой контент принят!</b>\n\n"
                    f"💰 Тебе начислено <b>{COINS_FOR_CONTENT} монет</b> в основном боте.\n"
                    f"Спасибо за вклад! 🙏",
                    reply_markup=user_main_kb(),
                )
            except Exception:
                pass
            await callback.answer(f"✅ Принято, {COINS_FOR_CONTENT} монет начислено")

        elif action == "reject":
            await db.execute(
                "UPDATE content_proposals SET status='rejected' WHERE id=?",
                (proposal_id,)
            )
            await db.commit()
            await callback.message.edit_caption(
                caption=callback.message.caption + "\n\n❌ <b>Отклонено</b>",
                reply_markup=None,
            )
            try:
                await callback.bot.send_message(
                    user_id,
                    "😔 <b>Твой контент не подошёл.</b>\n\n"
                    "Попробуй предложить другой материал!",
                    reply_markup=user_main_kb(),
                )
            except Exception:
                pass
            await callback.answer("❌ Отклонено")


# ── Предложения контента (список) ─────────────────────────────

@router.message(F.text == "🎬 Предложения контента")
async def admin_content_proposals(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT id, user_id, username, media_type, created_at FROM content_proposals WHERE status='pending' ORDER BY id DESC LIMIT 10"
        ) as cur:
            rows = await cur.fetchall()

    if not rows:
        await message.answer("✅ Нет новых предложений контента!", reply_markup=admin_main_kb())
        return

    await message.answer(
        f"🎬 <b>Ожидают проверки: {len(rows)}</b>\n"
        "Предложения приходят автоматически в чат.",
        reply_markup=admin_main_kb(),
    )


# ── Запуск ────────────────────────────────────────────────────

async def main():
    await init_db()
    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp  = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    await bot.delete_webhook(drop_pending_updates=True)
    log.info("✅ Бот поддержки запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
