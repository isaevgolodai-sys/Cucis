import asyncio
import random
import sqlite3
import os
import hashlib
import re
import json
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.utils.keyboard import InlineKeyboardBuilder

# ==================== КОНФИГ ====================
API_TOKEN = "7987312881:AAG_VZSZt_9tcsiQ2vuHJ2DAEv048KUE-24"
ADMIN_ID = 8795141293
CHANNEL_LINK = "https://t.me/vipka_solomki1"
CHANNEL_USERNAME = "@vipka_solomki1"
ADMIN_USERNAME = "@Solomka_lgs"

bot = Bot(token=API_TOKEN)
dp = Dispatcher()

# ==================== БД ====================
conn = sqlite3.connect("database.db", check_same_thread=False)
cursor = conn.cursor()

cursor.executescript("""
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    diamonds INTEGER DEFAULT 6,
    premium_expiry TEXT DEFAULT NULL,
    banned INTEGER DEFAULT 0,
    ban_reason TEXT DEFAULT '',
    last_daily_premium TEXT DEFAULT NULL,
    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_video_history (
    user_id INTEGER,
    video_id INTEGER,
    PRIMARY KEY (user_id, video_id)
);

CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS payment_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    amount INTEGER,
    payment_id TEXT UNIQUE,
    receipt_file_id TEXT,
    status TEXT DEFAULT 'waiting',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS referrals (
    referrer_id INTEGER,
    referred_id INTEGER PRIMARY KEY,
    reward_given INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS token_tasks (
    user_id INTEGER,
    token TEXT,
    status TEXT DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, token)
);

CREATE TABLE IF NOT EXISTS user_tokens_submit (
    user_id INTEGER PRIMARY KEY,
    submit_count INTEGER DEFAULT 0,
    last_submit_date TEXT
);

CREATE TABLE IF NOT EXISTS tiktok_tasks (
    user_id INTEGER PRIMARY KEY,
    task_text TEXT,
    completed INTEGER DEFAULT 0,
    submitted_proof TEXT
);

CREATE TABLE IF NOT EXISTS user_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_user_id INTEGER,
    to_user_id INTEGER,
    message_text TEXT,
    replied INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS banned_tokens (
    token TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS user_agreement (
    user_id INTEGER PRIMARY KEY,
    agreed INTEGER DEFAULT 0
);
""")

# Настройки по умолчанию
default_settings = [
    ('reqs', '2200 0000 0000 0000\nТинькофф\nИван Иванов'),
    ('diamonds_10', '50'), ('diamonds_20', '100'), ('diamonds_30', '150'),
    ('diamonds_40', '200'), ('diamonds_50', '250'), ('diamonds_100', '450'),
    ('diamonds_150', '650'), ('diamonds_1000', '4000'), ('premium_price', '500'),
    ('welcome_media', ''), ('welcome_media_type', ''), ('welcome_caption', ''),
    ('tiktok_task_1', 'зайдите в тт напишите "детское питание" именно с двумя "е" и напишите ♥@vipka_solomki1 лучшее♥'),
    ('tiktok_task_2', 'напишите ♥@vipka_solomki1 имба♥'),
    ('tiktok_task_3', 'напишите 🔞@vipka_solomki1 бесплатное 💎')
]

for key, value in default_settings:
    cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value))
conn.commit()

# ==================== FSM СОСТОЯНИЯ ====================
class AdminBroadcastState(StatesGroup):
    waiting_for_text = State()
    waiting_for_media = State()

class AdminAnswerState(StatesGroup):
    waiting_for_answer = State()

class TicketPaymentState(StatesGroup):
    waiting_for_receipt = State()

class AddVideoState(StatesGroup):
    waiting_for_video = State()

class AddPhotoState(StatesGroup):
    waiting_for_photo = State()

class TokenTaskState(StatesGroup):
    waiting_for_token = State()

class AdminGiveDiamondsState(StatesGroup):
    waiting_for_user_id = State()
    waiting_for_amount = State()

class AdminGivePremiumState(StatesGroup):
    waiting_for_user_id = State()
    waiting_for_days = State()

class AdminBanState(StatesGroup):
    waiting_for_user_id = State()
    waiting_for_reason = State()

class AdminSettingsState(StatesGroup):
    waiting_for_reqs = State()
    waiting_for_price = State()

class CaptchaState(StatesGroup):
    waiting_for_emoji = State()

class WelcomeMediaState(StatesGroup):
    waiting_for_media = State()

# ==================== УТИЛИТЫ ====================
def get_setting(key):
    cursor.execute("SELECT value FROM settings WHERE key=?", (key,))
    row = cursor.fetchone()
    return row[0] if row else None

def update_setting(key, value):
    cursor.execute("REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
    conn.commit()

def generate_payment_id(user_id):
    raw = f"{user_id}_{datetime.now().timestamp()}_{random.randint(1000, 9999)}"
    return hashlib.md5(raw.encode()).hexdigest()[:10]

def add_diamonds(user_id, amount):
    cursor.execute("UPDATE users SET diamonds = diamonds + ? WHERE user_id=?", (amount, user_id))
    conn.commit()

def remove_diamonds(user_id, amount):
    cursor.execute("SELECT diamonds FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if row and row[0] >= amount:
        cursor.execute("UPDATE users SET diamonds = diamonds - ? WHERE user_id=?", (amount, user_id))
        conn.commit()
        return True
    return False

def is_premium(user_id):
    cursor.execute("SELECT premium_expiry FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if row and row[0]:
        try:
            expiry = datetime.fromisoformat(row[0])
            if expiry > datetime.now():
                return True
        except:
            pass
    return False

def get_user_diamonds(user_id):
    cursor.execute("SELECT diamonds FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    return row[0] if row else 0

def can_send_message(user_id):
    cursor.execute("SELECT banned, ban_reason FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if row and row[0] == 1:
        return False, row[1]
    return True, None

def daily_premium_check():
    cursor.execute("SELECT user_id, premium_expiry FROM users WHERE premium_expiry IS NOT NULL")
    users = cursor.fetchall()
    today = datetime.now().date().isoformat()
    for user_id, expiry_str in users:
        if not expiry_str:
            continue
        expiry = datetime.fromisoformat(expiry_str)
        if expiry > datetime.now():
            cursor.execute("SELECT last_daily_premium FROM users WHERE user_id=?", (user_id,))
            last = cursor.fetchone()[0]
            if last != today:
                add_diamonds(user_id, 20)
                cursor.execute("UPDATE users SET last_daily_premium=? WHERE user_id=?", (today, user_id))
                conn.commit()
                asyncio.create_task(bot.send_message(user_id, "⭐ Ежедневный бонус премиума: +20💎"))
    conn.commit()

# ==================== КЛАВИАТУРЫ ====================
def main_keyboard(user_id):
    diamonds = get_user_diamonds(user_id)
    premium = "⭐" if is_premium(user_id) else ""
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🎬 Смотреть видео (2💎)")],
            [KeyboardButton(text="📸 Купить фото (1💎)"), KeyboardButton(text=f"💎 {diamonds}💎")],
            [KeyboardButton(text="⭐ Премиум"), KeyboardButton(text="💼 Заработать")],
            [KeyboardButton(text="📞 Связаться с админом"), KeyboardButton(text="✍️ Написать админу")]
        ],
        resize_keyboard=True
    )
    return kb

def admin_panel():
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить видео", callback_data="admin_add_video")],
        [InlineKeyboardButton(text="🖼 Добавить фото", callback_data="admin_add_photo")],
        [InlineKeyboardButton(text="📝 Приветствие", callback_data="admin_welcome")],
        [InlineKeyboardButton(text="💰 Запросы на оплату", callback_data="admin_payments")],
        [InlineKeyboardButton(text="🎁 Проверить TikTok", callback_data="admin_tiktok")],
        [InlineKeyboardButton(text="🤖 Проверить токены", callback_data="admin_tokens")],
        [InlineKeyboardButton(text="📢 Рассылка", callback_data="admin_broadcast")],
        [InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton(text="💎 Выдать алмазы", callback_data="admin_give_diamonds")],
        [InlineKeyboardButton(text="⭐ Выдать премиум", callback_data="admin_give_premium")],
        [InlineKeyboardButton(text="🚫 Заблокировать", callback_data="admin_ban")],
        [InlineKeyboardButton(text="📋 Все пользователи", callback_data="admin_users")],
        [InlineKeyboardButton(text="💬 Ответить юзеру", callback_data="admin_answer_user")],
        [InlineKeyboardButton(text="💾 Бэкап БД", callback_data="admin_backup")],
        [InlineKeyboardButton(text="⚙️ Реквизиты/Цены", callback_data="admin_settings")]
    ])
    return kb

def back_to_admin():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="◀️ Назад в админку", callback_data="admin_back")]])

# ==================== ПРОВЕРКА ПОДПИСКИ ====================
async def check_subscription(user_id):
    try:
        member = await bot.get_chat_member(CHANNEL_USERNAME, user_id)
        return member.status in ["member", "creator", "administrator"]
    except:
        return False

async def send_agreement(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Принимаю", callback_data="agree_accept")],
        [InlineKeyboardButton(text="❌ Отклоняю", callback_data="agree_decline")]
    ])
    await message.answer(
        "📜 **Пользовательское соглашение**\n\n"
        "1. Алмазы не возвращаются\n"
        "2. Запрещено использовать бота для спама\n"
        "3. Администрация вправе заблокировать за нарушение\n\n"
        "Нажимая «Принимаю», вы соглашаетесь с правилами.",
        parse_mode="Markdown",
        reply_markup=kb
    )

# ==================== ОСНОВНЫЕ ХЭНДЛЕРЫ ====================
@dp.message(Command("start"))
async def start(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    
    can, reason = can_send_message(user_id)
    if not can:
        await message.answer(f"🚫 **Вы забанены**\n\nПричина: {reason}\n\nСвяжитесь с {ADMIN_USERNAME}", parse_mode="Markdown")
        return
    
    cursor.execute("INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)", (user_id, message.from_user.username))
    conn.commit()
    
    # Проверка рефералки
    if len(message.text.split()) > 1 and message.text.split()[1].startswith("ref_"):
        try:
            referrer_id = int(message.text.split()[1].replace("ref_", ""))
            if referrer_id != user_id:
                cursor.execute("INSERT OR IGNORE INTO referrals (referrer_id, referred_id, reward_given) VALUES (?, ?, 0)", (referrer_id, user_id))
                conn.commit()
                cursor.execute("SELECT reward_given FROM referrals WHERE referred_id=?", (user_id,))
                row = cursor.fetchone()
                if row and row[0] == 0:
                    add_diamonds(referrer_id, 2)
                    cursor.execute("UPDATE referrals SET reward_given=1 WHERE referred_id=?", (user_id,))
                    conn.commit()
                    await bot.send_message(referrer_id, f"🎉 По вашей ссылке зарегистрировался новый пользователь! +2💎")
        except:
            pass
    
    cursor.execute("SELECT agreed FROM user_agreement WHERE user_id=?", (user_id,))
    agreed = cursor.fetchone()
    if not agreed or agreed[0] == 0:
        await send_agreement(message)
        return
    
    if not await check_subscription(user_id):
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📢 Подписаться на канал", url=CHANNEL_LINK)],
            [InlineKeyboardButton(text="🔄 Проверить подписку", callback_data="check_sub")]
        ])
        await message.answer(
            f"🔒 **Для доступа к боту подпишитесь на канал!**\n\n{CHANNEL_LINK}",
            parse_mode="Markdown",
            reply_markup=kb
        )
        return
    
    emojis = ["🐱", "🐶", "🐭", "🐹", "🐰", "🦊", "🐻", "🐼", "🐨", "🐯"]
    target_emoji = random.choice(emojis)
    await state.update_data(captcha_emoji=target_emoji)
    await state.set_state(CaptchaState.waiting_for_emoji)
    
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=target_emoji)]],
        resize_keyboard=True
    )
    await message.answer(f"🤖 **Проверка на бота**\n\nНажми на эту эмодзи: {target_emoji}", reply_markup=kb)

@dp.callback_query(F.data == "check_sub")
async def check_sub_callback(callback: types.CallbackQuery):
    if await check_subscription(callback.from_user.id):
        await callback.message.delete()
        await start(callback.message, dp.fsm.storage)
    else:
        await callback.answer("❌ Вы не подписаны!", show_alert=True)

@dp.callback_query(F.data == "agree_accept")
async def agree_accept(callback: types.CallbackQuery):
    cursor.execute("REPLACE INTO user_agreement (user_id, agreed) VALUES (?, ?)", (callback.from_user.id, 1))
    conn.commit()
    await callback.message.delete()
    await start(callback.message, dp.fsm.storage)

@dp.callback_query(F.data == "agree_decline")
async def agree_decline(callback: types.CallbackQuery):
    await callback.message.answer("❌ Вы отклонили соглашение. Бот недоступен.")

@dp.message(CaptchaState.waiting_for_emoji)
async def captcha_check(message: types.Message, state: FSMContext):
    data = await state.get_data()
    target = data.get("captcha_emoji")
    if message.text == target:
        await state.clear()
        
        pinned_msg = await message.answer(
            f"🔗 **Наши ресурсы**\n\n📢 Канал: {CHANNEL_LINK}\n👤 Админ: {ADMIN_USERNAME}\n\nПри блокировке бота вы найдёте нас там!",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📢 Подписаться", url=CHANNEL_LINK)],
                [InlineKeyboardButton(text="👤 Связаться", url=f"https://t.me/{ADMIN_USERNAME[1:]}")]
            ])
        )
        try:
            await pinned_msg.pin()
        except:
            pass
        
        welcome_media = get_setting("welcome_media")
        welcome_type = get_setting("welcome_media_type")
        welcome_caption = get_setting("welcome_caption") or f"👋 Привет, {message.from_user.first_name}!\n\n💎 У тебя 6 алмазов\n🎬 Смотри видео (2💎)\n📸 Покупай фото (1💎)\n⭐ Премиум даёт +20💎 в день\n\nПриятного использования!"
        
        if welcome_media and welcome_type == "video":
            await message.answer_video(welcome_media, caption=welcome_caption, reply_markup=main_keyboard(message.from_user.id))
        elif welcome_media and welcome_type == "photo":
            await message.answer_photo(welcome_media, caption=welcome_caption, reply_markup=main_keyboard(message.from_user.id))
        else:
            await message.answer(welcome_caption, reply_markup=main_keyboard(message.from_user.id))
    else:
        await message.answer("❌ Неправильная эмодзи! Попробуйте ещё раз /start")

# ==================== ОСНОВНЫЕ КНОПКИ ====================
@dp.message(F.text == "🎬 Смотреть видео (2💎)")
async def watch_video(message: types.Message):
    user_id = message.from_user.id
    
    if not await check_subscription(user_id):
        await message.answer(f"❌ Подпишитесь на {CHANNEL_LINK} чтобы смотреть видео")
        return
    
    if remove_diamonds(user_id, 2):
        cursor.execute("SELECT id, file_id FROM videos")
        all_videos = cursor.fetchall()
        
        if not all_videos:
            add_diamonds(user_id, 2)
            await message.answer("😕 Видео пока нет, алмазы возвращены.")
            return
        
        cursor.execute("SELECT video_id FROM user_video_history WHERE user_id=?", (user_id,))
        watched = {row[0] for row in cursor.fetchall()}
        
        available = [v for v in all_videos if v[0] not in watched]
        if not available:
            cursor.execute("DELETE FROM user_video_history WHERE user_id=?", (user_id,))
            conn.commit()
            available = all_videos
        
        video = random.choice(available)
        cursor.execute("INSERT OR IGNORE INTO user_video_history (user_id, video_id) VALUES (?, ?)", (user_id, video[0]))
        conn.commit()
        
        await message.answer_video(video[1], caption="🎬 Вот твоё видео! Спасибо за 2💎")
    else:
        await message.answer(f"❌ Не хватает алмазов! У вас {get_user_diamonds(user_id)}💎\nКупите или заработайте в «💼 Заработать»")

@dp.message(F.text == "📸 Купить фото (1💎)")
async def buy_photo(message: types.Message):
    user_id = message.from_user.id
    
    if not await check_subscription(user_id):
        await message.answer(f"❌ Подпишитесь на {CHANNEL_LINK} чтобы покупать фото")
        return
    
    if remove_diamonds(user_id, 1):
        cursor.execute("SELECT file_id FROM photos")
        photos = cursor.fetchall()
        if photos:
            photo = random.choice(photos)[0]
            await message.answer_photo(photo, caption="📸 Вот твоё фото!")
        else:
            add_diamonds(user_id, 1)
            await message.answer("😕 Фото пока нет, алмазы возвращены.")
    else:
        await message.answer(f"❌ Мало алмазов! У вас {get_user_diamonds(user_id)}💎")

@dp.message(F.text.startswith("💎"))
async def show_diamonds(message: types.Message):
    diamonds = get_user_diamonds(message.from_user.id)
    await message.answer(f"💰 У вас {diamonds}💎")

@dp.message(F.text == "⭐ Премиум")
async def premium_menu(message: types.Message):
    user_id = message.from_user.id
    price = get_setting("premium_price")
    reqs = get_setting("reqs")
    
    if is_premium(user_id):
        cursor.execute("SELECT premium_expiry FROM users WHERE user_id=?", (user_id,))
        expiry = cursor.fetchone()[0]
        await message.answer(f"⭐ У вас уже есть премиум!\nДействует до: {expiry}\nЕжедневно +20💎")
        return
    
    payment_id = generate_payment_id(user_id)
    cursor.execute("INSERT INTO payment_requests (user_id, amount, payment_id) VALUES (?, ?, ?)", (user_id, 0, payment_id))
    conn.commit()
    
    await message.answer(
        f"⭐ **Премиум подписка**\n\n"
        f"💰 Цена: {price}₽\n"
        f"🎁 Бонус: +20💎 каждый день\n"
        f"🧾 Реквизиты: {reqs}\n"
        f"🆔 Ваш ID для оплаты: `{payment_id}`\n\n"
        f"📌 Инструкция:\n1. Переведите {price}₽ на реквизиты\n2. Нажмите «Оплатил» и пришлите чек",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Оплатил премиум", callback_data=f"pay_premium_{payment_id}")]
        ])
    )

@dp.message(F.text == "💎 Купить алмазы")
async def buy_diamonds_menu(message: types.Message):
    amounts = [10, 20, 30, 40, 50, 100, 150, 1000]
    kb = InlineKeyboardBuilder()
    for a in amounts:
        price = get_setting(f"diamonds_{a}")
        kb.button(text=f"{a}💎 = {price}₽", callback_data=f"buy_diamonds_{a}")
    kb.adjust(2)
    await message.answer("💎 **Выбери пакет алмазов:**", parse_mode="Markdown", reply_markup=kb.as_markup())

@dp.callback_query(F.data.startswith("buy_diamonds_"))
async def process_diamonds_buy(callback: types.CallbackQuery):
    amount = int(callback.data.split("_")[2])
    price = get_setting(f"diamonds_{amount}")
    reqs = get_setting("reqs")
    payment_id = generate_payment_id(callback.from_user.id)
    cursor.execute("INSERT INTO payment_requests (user_id, amount, payment_id) VALUES (?, ?, ?)", (callback.from_user.id, amount, payment_id))
    conn.commit()
    
    await callback.message.answer(
        f"💎 **Покупка {amount}💎**\n\n"
        f"💰 Цена: {price}₽\n"
        f"🧾 Реквизиты: {reqs}\n"
        f"🆔 Ваш ID: `{payment_id}`\n\n"
        f"📌 Инструкция:\n"
        f"1️⃣ Переведите {price}₽ на реквизиты\n"
        f"2️⃣ Нажмите «✅ Оплатил»\n"
        f"3️⃣ Пришлите чек (скриншот)",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Оплатил", callback_data=f"pay_confirm_{payment_id}")]
        ])
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("pay_confirm_") | F.data.startswith("pay_premium_"))
async def confirm_payment(callback: types.CallbackQuery, state: FSMContext):
    parts = callback.data.split("_")
    payment_id = parts[2] if len(parts) > 2 else parts[1]
    await state.update_data(payment_id=payment_id)
    await callback.message.answer("📎 **Пришлите скриншот чека** (фото):", parse_mode="Markdown")
    await state.set_state(TicketPaymentState.waiting_for_receipt)
    await callback.answer()

@dp.message(TicketPaymentState.waiting_for_receipt, F.photo)
async def get_receipt(message: types.Message, state: FSMContext):
    data = await state.get_data()
    payment_id = data['payment_id']
    photo_file_id = message.photo[-1].file_id
    
    cursor.execute("UPDATE payment_requests SET status='waiting_admin', receipt_file_id=? WHERE payment_id=?", (photo_file_id, payment_id))
    conn.commit()
    
    await message.answer("✅ **Чек получен!** Администратор проверит и начислит в ближайшее время.", parse_mode="Markdown")
    await state.clear()
    
    cursor.execute("SELECT user_id, amount FROM payment_requests WHERE payment_id=?", (payment_id,))
    req = cursor.fetchone()
    if req:
        user_id, amount = req
        text = f"💰 **Новая оплата!**\n\n🆔 ID: {payment_id}\n👤 От: @{message.from_user.username}\n💎 Алмазы: {amount if amount > 0 else 'Премиум'}"
        await bot.send_photo(ADMIN_ID, photo_file_id, caption=text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Принять", callback_data=f"admin_accept_{payment_id}")],
            [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"admin_decline_{payment_id}")]
        ]))

# ==================== ЗАРАБОТАТЬ ====================
@dp.message(F.text == "💼 Заработать")
async def earn_menu(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Реферальная система", callback_data="earn_ref")],
        [InlineKeyboardButton(text="🤖 Добавить бота (токен)", callback_data="earn_token")],
        [InlineKeyboardButton(text="🎬 TikTok задание", callback_data="earn_tiktok")]
    ])
    await message.answer("💼 **Заработать алмазы**\nВыберите способ:", parse_mode="Markdown", reply_markup=kb)

@dp.callback_query(F.data == "earn_ref")
async def earn_ref(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    bot_username = (await bot.get_me()).username
    ref_link = f"https://t.me/{bot_username}?start=ref_{user_id}"
    
    cursor.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id=?", (user_id,))
    ref_count = cursor.fetchone()[0]
    
    await callback.message.answer(
        f"👥 **Реферальная система**\n\n"
        f"За каждого приглашённого друга вы получаете +2💎\n"
        f"Ваша реферальная ссылка:\n`{ref_link}`\n\n"
        f"Приглашено друзей: {ref_count}\n"
        f"🔗 Отправьте ссылку друзьям и получайте алмазы!",
        parse_mode="Markdown"
    )
    await callback.answer()

@dp.callback_query(F.data == "earn_token")
async def earn_token(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    
    cursor.execute("SELECT submit_count, last_submit_date FROM user_tokens_submit WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    
    if row:
        count, last_date = row
        if last_date:
            last = datetime.fromisoformat(last_date)
            days_since = (datetime.now() - last).days
            if days_since < 3 and count >= 3:
                await callback.message.answer(f"⏳ Вы уже отправили 3 токена. Следующая попытка через {3 - days_since} дня(ей)")
                await callback.answer()
                return
    
    await callback.message.answer(
        "🤖 **Задание: добавить бота**\n\n"
        "1. Создайте бота у @BotFather\n"
        "2. Получите API токен\n"
        "3. Пришлите токен сюда\n\n"
        "⚠️ Токен не должен быть от этого бота\n"
        "✅ За каждый валидный токен +3💎\n"
        "📌 Лимит: 3 токена в 3 дня"
    )
    await state.set_state(TokenTaskState.waiting_for_token)
    await callback.answer()

@dp.message(TokenTaskState.waiting_for_token)
async def process_token(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    token = message.text.strip()
    
    if not re.match(r'^\d+:[A-Za-z0-9_-]+$', token):
        await message.answer("❌ Неверный формат токена.")
        return
    
    cursor.execute("SELECT token FROM banned_tokens WHERE token=?", (token,))
    if cursor.fetchone():
        await message.answer("❌ Этот токен уже был использован")
        return
    
    cursor.execute("SELECT submit_count, last_submit_date FROM user_tokens_submit WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    today = datetime.now().isoformat()
    
    if row:
        count, last_date = row
        if last_date:
            last = datetime.fromisoformat(last_date)
            if (datetime.now() - last).days < 3:
                if count >= 3:
                    await message.answer("❌ Лимит 3 токена в 3 дня исчерпан")
                    await state.clear()
                    return
                cursor.execute("UPDATE user_tokens_submit SET submit_count=submit_count+1, last_submit_date=? WHERE user_id=?", (today, user_id))
            else:
                cursor.execute("UPDATE user_tokens_submit SET submit_count=1, last_submit_date=? WHERE user_id=?", (today, user_id))
        else:
            cursor.execute("UPDATE user_tokens_submit SET submit_count=1, last_submit_date=? WHERE user_id=?", (today, user_id))
    else:
        cursor.execute("INSERT INTO user_tokens_submit (user_id, submit_count, last_submit_date) VALUES (?, 1, ?)", (user_id, today))
    
    cursor.execute("INSERT INTO token_tasks (user_id, token, status) VALUES (?, ?, 'pending')", (user_id, token))
    conn.commit()
    
    await message.answer("✅ Токен принят! Администратор проверит и начислит алмазы.")
    await bot.send_message(ADMIN_ID, f"🤖 **Новый токен**\nОт: {user_id}\nТокен: {token}")
    await state.clear()

@dp.callback_query(F.data == "earn_tiktok")
async def earn_tiktok(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    
    cursor.execute("SELECT completed FROM tiktok_tasks WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if row and row[0] == 1:
        await callback.message.answer("✅ Вы уже выполнили TikTok задание!")
        await callback.answer()
        return
    
    tasks = [
        get_setting("tiktok_task_1"),
        get_setting("tiktok_task_2"),
        get_setting("tiktok_task_3")
    ]
    task = random.choice(tasks)
    
    cursor.execute("REPLACE INTO tiktok_tasks (user_id, task_text, completed) VALUES (?, ?, 0)", (user_id, task))
    conn.commit()
    
    await callback.message.answer(
        f"🎬 **TikTok задание**\n\n"
        f"📝 Задание:\n{task}\n\n"
        f"📌 Сделайте скриншот и отправьте сюда\n"
        f"✅ Награда: 20💎\n"
        f"👨‍💻 Проверяет администратор",
        parse_mode="Markdown"
    )
    await callback.answer()

@dp.message(F.photo)
async def tiktok_proof(message: types.Message):
    cursor.execute("SELECT task_text, completed FROM tiktok_tasks WHERE user_id=?", (message.from_user.id,))
    row = cursor.fetchone()
    if row and row[1] == 0:
        photo = message.photo[-1].file_id
        cursor.execute("UPDATE tiktok_tasks SET submitted_proof=? WHERE user_id=?", (photo, message.from_user.id))
        conn.commit()
        await message.answer("📸 Скриншот отправлен на проверку! Ожидайте награды.")
        await bot.send_message(ADMIN_ID, f"🎬 **Новый TikTok скриншот**\nОт: {message.from_user.id}\nТекст: {row[0]}")

# ==================== СВЯЗЬ С АДМИНОМ ====================
@dp.message(F.text == "📞 Связаться с админом")
async def contact_admin(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👤 Написать админу", url=f"https://t.me/{ADMIN_USERNAME[1:]}")],
        [InlineKeyboardButton(text="📢 Наш канал", url=CHANNEL_LINK)]
    ])
    await message.answer(f"📞 **Связь с администрацией**\n\n👤 Админ: {ADMIN_USERNAME}\n📢 Канал: {CHANNEL_LINK}\n\nПри блокировке бота вы сможете найти нас там!", parse_mode="Markdown", reply_markup=kb)

@dp.message(F.text == "✍️ Написать админу")
async def write_to_admin(message: types.Message):
    cursor.execute("INSERT INTO user_messages (from_user_id, to_user_id, message_text) VALUES (?, ?, ?)", 
                   (message.from_user.id, ADMIN_ID, message.text))
    conn.commit()
    await message.answer("✍️ Ваше сообщение отправлено администратору. Ответ придёт сюда.")
    await bot.send_message(ADMIN_ID, f"📨 **Новое сообщение от пользователя**\nID: {message.from_user.id}\nТекст: {message.text}")

# ==================== АДМИН ПАНЕЛЬ ====================
@dp.message(Command("admin"))
async def admin_menu(message: types.Message):
    if message.from_user.id == ADMIN_ID:
        await message.answer("🔧 **Админ панель**\nВыберите действие:", parse_mode="Markdown", reply_markup=admin_panel())

@dp.callback_query(F.data == "admin_back")
async def admin_back(callback: types.CallbackQuery):
    await callback.message.edit_text("🔧 **Админ панель**", reply_markup=admin_panel())
    await callback.answer()

@dp.callback_query(F.data == "admin_add_video")
async def admin_add_video(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    await callback.message.answer("📹 Отправьте видео (можно несколько). Когда закончите - /done")
    await state.set_state(AddVideoState.waiting_for_video)
    await callback.answer()

@dp.message(AddVideoState.waiting_for_video, F.video)
async def add_video_handler(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    file_id = message.video.file_id
    cursor.execute("INSERT INTO videos (file_id) VALUES (?)", (file_id,))
    conn.commit()
    await message.answer(f"✅ Видео добавлено!")

@dp.message(AddVideoState.waiting_for_video, Command("done"))
async def finish_add_video(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("✅ Добавление видео завершено", reply_markup=admin_panel())

@dp.callback_query(F.data == "admin_add_photo")
async def admin_add_photo(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    await callback.message.answer("🖼 Отправьте фото. Когда закончите - /done")
    await state.set_state(AddPhotoState.waiting_for_photo)
    await callback.answer()

@dp.message(AddPhotoState.waiting_for_photo, F.photo)
async def add_photo_handler(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    file_id = message.photo[-1].file_id
    cursor.execute("INSERT INTO photos (file_id) VALUES (?)", (file_id,))
    conn.commit()
    await message.answer(f"✅ Фото добавлено!")

@dp.message(AddPhotoState.waiting_for_photo, Command("done"))
async def finish_add_photo(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("✅ Добавление фото завершено", reply_markup=admin_panel())

@dp.callback_query(F.data == "admin_welcome")
async def admin_welcome(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📹 Видео", callback_data="welcome_video")],
        [InlineKeyboardButton(text="🖼 Фото", callback_data="welcome_photo")],
        [InlineKeyboardButton(text="📝 Только текст", callback_data="welcome_text")],
        [InlineKeyboardButton(text="🗑 Удалить медиа", callback_data="welcome_clear")]
    ])
    await callback.message.answer("🎬 **Настройка приветствия**", parse_mode="Markdown", reply_markup=kb)
    await callback.answer()

@dp.callback_query(F.data == "welcome_video")
async def welcome_video(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("📹 Отправьте видео для приветствия:")
    await state.set_state(WelcomeMediaState.waiting_for_media)
    await state.update_data(media_type="video")
    await callback.answer()

@dp.callback_query(F.data == "welcome_photo")
async def welcome_photo(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("🖼 Отправьте фото для приветствия:")
    await state.set_state(WelcomeMediaState.waiting_for_media)
    await state.update_data(media_type="photo")
    await callback.answer()

@dp.callback_query(F.data == "welcome_text")
async def welcome_text(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("📝 Отправьте текст приветствия:")
    await state.set_state(WelcomeMediaState.waiting_for_media)
    await state.update_data(media_type="text")
    await callback.answer()

@dp.callback_query(F.data == "welcome_clear")
async def welcome_clear(callback: types.CallbackQuery):
    update_setting("welcome_media", "")
    update_setting("welcome_media_type", "")
    await callback.message.answer("✅ Приветствие очищено")
    await callback.answer()

@dp.message(WelcomeMediaState.waiting_for_media)
async def save_welcome_media(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    data = await state.get_data()
    media_type = data.get("media_type")
    
    if media_type == "video" and message.video:
        update_setting("welcome_media", message.video.file_id)
        update_setting("welcome_media_type", "video")
        await message.answer("✅ Видео приветствия сохранено!")
    elif media_type == "photo" and message.photo:
        update_setting("welcome_media", message.photo[-1].file_id)
        update_setting("welcome_media_type", "photo")
        await message.answer("✅ Фото приветствия сохранено!")
    elif media_type == "text":
        update_setting("welcome_caption", message.text)
        await message.answer("✅ Текст приветствия сохранён!")
    else:
        await message.answer("❌ Отправьте корректный файл")
        return
    
    await state.clear()
    await message.answer("🔧 Админ панель", reply_markup=admin_panel())

@dp.callback_query(F.data == "admin_payments")
async def admin_payments(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    cursor.execute("SELECT payment_id, user_id, amount, status FROM payment_requests WHERE status IN ('waiting_admin', 'waiting')")
    payments = cursor.fetchall()
    
    if not payments:
        await callback.message.answer("📭 Нет активных запросов")
    else:
        text = "💰 **Запросы на оплату:**\n\n"
        for p in payments:
            text += f"🆔 {p[0]} | Юзер: {p[1]} | {'⭐' if p[2]==0 else f'{p[2]}💎'} | {p[3]}\n"
        await callback.message.answer(text, parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data.startswith("admin_accept_"))
async def admin_accept_payment(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    payment_id = callback.data.split("_")[2]
    cursor.execute("SELECT user_id, amount FROM payment_requests WHERE payment_id=?", (payment_id,))
    row = cursor.fetchone()
    if row:
        user_id, amount = row
        if amount == 0:
            expiry = (datetime.now() + timedelta(days=30)).isoformat()
            cursor.execute("UPDATE users SET premium_expiry=? WHERE user_id=?", (expiry, user_id))
            await bot.send_message(user_id, f"✅ **Премиум активирован!**\nДействует до: {expiry}\nЕжедневно +20💎", parse_mode="Markdown")
        else:
            add_diamonds(user_id, amount)
            await bot.send_message(user_id, f"✅ **Оплата подтверждена!**\nНачислено {amount}💎", parse_mode="Markdown")
        
        cursor.execute("UPDATE payment_requests SET status='approved' WHERE payment_id=?", (payment_id,))
        conn.commit()
        await callback.message.edit_text(f"✅ Платёж {payment_id} принят")
    await callback.answer()

@dp.callback_query(F.data.startswith("admin_decline_"))
async def admin_decline_payment(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    payment_id = callback.data.split("_")[2]
    cursor.execute("SELECT user_id FROM payment_requests WHERE payment_id=?", (payment_id,))
    row = cursor.fetchone()
    if row:
        user_id = row[0]
        await bot.send_message(user_id, "❌ **Ваш платёж отклонён.**", parse_mode="Markdown")
        cursor.execute("UPDATE payment_requests SET status='declined' WHERE payment_id=?", (payment_id,))
        conn.commit()
        await callback.message.edit_text(f"❌ Платёж {payment_id} отклонён")
    await callback.answer()

@dp.callback_query(F.data == "admin_tiktok")
async def admin_tiktok_tasks(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    cursor.execute("SELECT user_id, task_text, submitted_proof FROM tiktok_tasks WHERE completed=0 AND submitted_proof IS NOT NULL")
    tasks = cursor.fetchall()
    
    if not tasks:
        await callback.message.answer("📭 Нет заданий на проверку")
    else:
        for task in tasks:
            user_id, task_text, proof = task
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ Принять (+20💎)", callback_data=f"tiktok_accept_{user_id}")],
                [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"tiktok_decline_{user_id}")]
            ])
            await bot.send_photo(ADMIN_ID, proof, caption=f"🎬 TikTok задание\nОт: {user_id}\n{task_text}", reply_markup=kb)
    await callback.answer()

@dp.callback_query(F.data.startswith("tiktok_accept_"))
async def tiktok_accept(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    user_id = int(callback.data.split("_")[2])
    add_diamonds(user_id, 20)
    cursor.execute("UPDATE tiktok_tasks SET completed=1 WHERE user_id=?", (user_id,))
    conn.commit()
    await bot.send_message(user_id, "✅ **Задание TikTok выполнено!** +20💎", parse_mode="Markdown")
    await callback.message.edit_text(f"✅ Задание принято, +20💎")
    await callback.answer()

@dp.callback_query(F.data.startswith("tiktok_decline_"))
async def tiktok_decline(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    user_id = int(callback.data.split("_")[2])
    cursor.execute("UPDATE tiktok_tasks SET submitted_proof=NULL WHERE user_id=?", (user_id,))
    conn.commit()
    await bot.send_message(user_id, "❌ **Задание TikTok отклонено.**", parse_mode="Markdown")
    await callback.message.edit_text(f"❌ Задание отклонено")
    await callback.answer()

@dp.callback_query(F.data == "admin_tokens")
async def admin_tokens(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    cursor.execute("SELECT user_id, token FROM token_tasks WHERE status='pending'")
    tokens = cursor.fetchall()
    
    if not tokens:
        await callback.message.answer("📭 Нет токенов на проверку")
    else:
        text = "🤖 **Токены на проверку:**\n"
        for t in tokens:
            text += f"👤 {t[0]} | {t[1]}\n"
            cursor.execute("UPDATE token_tasks SET status='approved' WHERE user_id=? AND token=?", (t[0], t[1]))
            add_diamonds(t[0], 3)
            await bot.send_message(t[0], "✅ Ваш токен одобрен! +3💎")
        conn.commit()
        await callback.message.answer(text + "\n✅ Все токены приняты и начислено по 3💎")
    await callback.answer()

@dp.callback_query(F.data == "admin_broadcast")
async def admin_broadcast(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    await callback.message.answer("📢 Отправьте текст рассылки:")
    await state.set_state(AdminBroadcastState.waiting_for_text)
    await callback.answer()

@dp.message(AdminBroadcastState.waiting_for_text, F.text)
async def broadcast_text(message: types.Message, state: FSMContext):
    await state.update_data(broadcast_text=message.text)
    await message.answer("✉️ Теперь отправьте фото/видео или /skip")
    await state.set_state(AdminBroadcastState.waiting_for_media)

@dp.message(AdminBroadcastState.waiting_for_media, F.photo)
async def broadcast_photo(message: types.Message, state: FSMContext):
    await state.update_data(broadcast_media=message.photo[-1].file_id, broadcast_type="photo")
    await message.answer("✅ Нажмите /send для отправки")

@dp.message(AdminBroadcastState.waiting_for_media, F.video)
async def broadcast_video(message: types.Message, state: FSMContext):
    await state.update_data(broadcast_media=message.video.file_id, broadcast_type="video")
    await message.answer("✅ Нажмите /send для отправки")

@dp.message(AdminBroadcastState.waiting_for_media, Command("skip"))
async def broadcast_skip(message: types.Message, state: FSMContext):
    await state.update_data(broadcast_media=None)
    await message.answer("📢 Нажмите /send для отправки")

@dp.message(Command("send"))
async def broadcast_send(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    data = await state.get_data()
    text = data.get("broadcast_text", "")
    media = data.get("broadcast_media")
    media_type = data.get("broadcast_type")
    
    cursor.execute("SELECT user_id FROM users")
    users = cursor.fetchall()
    
    success = 0
    for user in users:
        try:
            if media and media_type == "photo":
                await bot.send_photo(user[0], media, caption=text)
            elif media and media_type == "video":
                await bot.send_video(user[0], media, caption=text)
            else:
                await bot.send_message(user[0], text)
            success += 1
            await asyncio.sleep(0.05)
        except:
            pass
    
    await message.answer(f"✅ Рассылка завершена. Отправлено: {success}")
    await state.clear()

@dp.callback_query(F.data == "admin_stats")
async def admin_stats(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    cursor.execute("SELECT COUNT(*) FROM users")
    total_users = cursor.fetchone()[0]
    cursor.execute("SELECT SUM(diamonds) FROM users")
    total_diamonds = cursor.fetchone()[0] or 0
    cursor.execute("SELECT COUNT(*) FROM users WHERE premium_expiry > datetime('now')")
    premium_users = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM videos")
    videos_count = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM photos")
    photos_count = cursor.fetchone()[0]
    
    text = f"📊 **Статистика**\n\n👥 Пользователей: {total_users}\n⭐ Премиум: {premium_users}\n💎 Алмазов: {total_diamonds}\n🎬 Видео: {videos_count}\n📸 Фото: {photos_count}"
    await callback.message.answer(text, parse_mode="Markdown", reply_markup=back_to_admin())
    await callback.answer()

@dp.callback_query(F.data == "admin_give_diamonds")
async def admin_give_diamonds(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    await callback.message.answer("💎 Введите USER_ID:")
    await state.set_state(AdminGiveDiamondsState.waiting_for_user_id)
    await callback.answer()

@dp.message(AdminGiveDiamondsState.waiting_for_user_id)
async def give_diamonds_user_id(message: types.Message, state: FSMContext):
    try:
        user_id = int(message.text)
        await state.update_data(target_user_id=user_id)
        await message.answer("💰 Введите количество алмазов:")
        await state.set_state(AdminGiveDiamondsState.waiting_for_amount)
    except:
        await message.answer("❌ Ошибка")

@dp.message(AdminGiveDiamondsState.waiting_for_amount)
async def give_diamonds_amount(message: types.Message, state: FSMContext):
    try:
        amount = int(message.text)
        data = await state.get_data()
        user_id = data['target_user_id']
        add_diamonds(user_id, amount)
        await message.answer(f"✅ Выдано {amount}💎 пользователю {user_id}")
        await bot.send_message(user_id, f"🎁 Администратор выдал {amount}💎")
        await state.clear()
    except:
        await message.answer("❌ Ошибка")

@dp.callback_query(F.data == "admin_give_premium")
async def admin_give_premium(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    await callback.message.answer("⭐ Введите USER_ID:")
    await state.set_state(AdminGivePremiumState.waiting_for_user_id)
    await callback.answer()

@dp.message(AdminGivePremiumState.waiting_for_user_id)
async def give_premium_user_id(message: types.Message, state: FSMContext):
    try:
        user_id = int(message.text)
        await state.update_data(target_user_id=user_id)
        await message.answer("📅 Введите количество дней:")
        await state.set_state(AdminGivePremiumState.waiting_for_days)
    except:
        await message.answer("❌ Ошибка")

@dp.message(AdminGivePremiumState.waiting_for_days)
async def give_premium_days(message: types.Message, state: FSMContext):
    try:
        days = int(message.text)
        data = await state.get_data()
        user_id = data['target_user_id']
        expiry = (datetime.now() + timedelta(days=days)).isoformat()
        cursor.execute("UPDATE users SET premium_expiry=? WHERE user_id=?", (expiry, user_id))
        conn.commit()
        await message.answer(f"✅ Выдан премиум на {days} дней")
        await bot.send_message(user_id, f"⭐ Вам выдан премиум на {days} дней!")
        await state.clear()
    except:
        await message.answer("❌ Ошибка")

@dp.callback_query(F.data == "admin_ban")
async def admin_ban(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    await callback.message.answer("🚫 Введите USER_ID для блокировки:")
    await state.set_state(AdminBanState.waiting_for_user_id)
    await callback.answer()

@dp.message(AdminBanState.waiting_for_user_id)
async def ban_user_id(message: types.Message, state: FSMContext):
    try:
        user_id = int(message.text)
        await state.update_data(target_user_id=user_id)
        await message.answer("📝 Введите причину:")
        await state.set_state(AdminBanState.waiting_for_reason)
    except:
        await message.answer("❌ Ошибка")

@dp.message(AdminBanState.waiting_for_reason)
async def ban_reason(message: types.Message, state: FSMContext):
    reason = message.text
    data = await state.get_data()
    user_id = data['target_user_id']
    cursor.execute("UPDATE users SET banned=1, ban_reason=? WHERE user_id=?", (reason, user_id))
    conn.commit()
    await message.answer(f"✅ Пользователь {user_id} заблокирован")
    await bot.send_message(user_id, f"🚫 Вы забанены\nПричина: {reason}\nСвяжитесь с {ADMIN_USERNAME}")
    await state.clear()

@dp.callback_query(F.data == "admin_users")
async def admin_users(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    cursor.execute("SELECT user_id, username, diamonds, banned FROM users LIMIT 50")
    users = cursor.fetchall()
    
    text = "📋 **Пользователи:**\n\n"
    for u in users:
        status = "🚫" if u[3] == 1 else "✅"
        text += f"{status} ID: {u[0]} | @{u[1] or 'None'} | 💎{u[2]}\n"
    
    await callback.message.answer(text, parse_mode="Markdown", reply_markup=back_to_admin())
    await callback.answer()

@dp.callback_query(F.data == "admin_answer_user")
async def admin_answer_user(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    cursor.execute("SELECT id, from_user_id, message_text FROM user_messages WHERE replied=0")
    messages = cursor.fetchall()
    
    if not messages:
        await callback.message.answer("📭 Нет сообщений")
    else:
        text = "💬 **Сообщения:**\n\n"
        for m in messages:
            text += f"ID: {m[0]} | От: {m[1]}\n{m[2]}\n\n"
        await callback.message.answer(text)
        await callback.message.answer("✍️ Введите ID сообщения и ответ:\nПример: `15 Текст ответа`")
        await state.set_state(AdminAnswerState.waiting_for_answer)
    await callback.answer()

@dp.message(AdminAnswerState.waiting_for_answer)
async def send_answer(message: types.Message, state: FSMContext):
    parts = message.text.split(" ", 1)
    if len(parts) < 2:
        await message.answer("❌ Формат: ID сообщения и текст")
        return
    try:
        msg_id = int(parts[0])
        answer_text = parts[1]
        cursor.execute("SELECT from_user_id FROM user_messages WHERE id=?", (msg_id,))
        row = cursor.fetchone()
        if row:
            user_id = row[0]
            await bot.send_message(user_id, f"📨 **Ответ:**\n{answer_text}", parse_mode="Markdown")
            cursor.execute("UPDATE user_messages SET replied=1 WHERE id=?", (msg_id,))
            conn.commit()
            await message.answer(f"✅ Ответ отправлен")
        else:
            await message.answer("❌ Не найдено")
    except:
        await message.answer("❌ Ошибка")
    await state.clear()

@dp.callback_query(F.data == "admin_backup")
async def admin_backup(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = cursor.fetchall()
    backup = {}
    for table in tables:
        cursor.execute(f"SELECT * FROM {table[0]}")
        backup[table[0]] = cursor.fetchall()
    
    with open("backup.json", "w") as f:
        json.dump(backup, f, default=str)
    
    await callback.message.answer_document(FSInputFile("backup.json"), caption="💾 Бэкап БД")
    os.remove("backup.json")
    await callback.answer()

@dp.callback_query(F.data == "admin_settings")
async def admin_settings(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("❌ Доступ запрещён")
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏦 Реквизиты", callback_data="settings_reqs")],
        [InlineKeyboardButton(text="💰 Цены на алмазы", callback_data="settings_prices")],
        [InlineKeyboardButton(text="⭐ Цена премиума", callback_data="settings_premium")]
    ])
    await callback.message.answer("⚙️ **Настройки**", parse_mode="Markdown", reply_markup=kb)
    await callback.answer()

@dp.callback_query(F.data == "settings_reqs")
async def settings_reqs(callback: types.CallbackQuery, state: FSMContext):
    reqs = get_setting("reqs")
    await callback.message.answer(f"🏦 Текущие реквизиты:\n{reqs}\n\nВведите новые:")
    await state.set_state(AdminSettingsState.waiting_for_reqs)
    await callback.answer()

@dp.message(AdminSettingsState.waiting_for_reqs)
async def update_reqs(message: types.Message, state: FSMContext):
    update_setting("reqs", message.text)
    await message.answer("✅ Реквизиты обновлены")
    await state.clear()

@dp.callback_query(F.data == "settings_prices")
async def settings_prices(callback: types.CallbackQuery):
    kb = InlineKeyboardBuilder()
    for a in [10,20,30,40,50,100,150,1000]:
        price = get_setting(f"diamonds_{a}")
        kb.button(text=f"{a}💎 = {price}₽", callback_data=f"price_edit_{a}")
    kb.adjust(2)
    await callback.message.answer("💰 Выберите пакет:", reply_markup=kb.as_markup())
    await callback.answer()

@dp.callback_query(F.data.startswith("price_edit_"))
async def edit_price(callback: types.CallbackQuery, state: FSMContext):
    amount = callback.data.split("_")[2]
    await state.update_data(edit_amount=amount)
    await callback.message.answer(f"Введите новую цену для {amount}💎:")
    await state.set_state(AdminSettingsState.waiting_for_price)
    await callback.answer()

@dp.message(AdminSettingsState.waiting_for_price)
async def update_price(message: types.Message, state: FSMContext):
    data = await state.get_data()
    if 'edit_amount' in data:
        update_setting(f"diamonds_{data['edit_amount']}", message.text)
        await message.answer(f"✅ Цена обновлена")
    elif 'edit_premium' in data:
        update_setting("premium_price", message.text)
        await message.answer(f"✅ Цена премиума обновлена")
    await state.clear()

@dp.callback_query(F.data == "settings_premium")
async def settings_premium(callback: types.CallbackQuery, state: FSMContext):
    price = get_setting("premium_price")
    await callback.message.answer(f"⭐ Текущая цена: {price}₽\n\nВведите новую:")
    await state.set_state(AdminSettingsState.waiting_for_price)
    await state.update_data(edit_premium=True)
    await callback.answer()

# ==================== ЗАПУСК ====================
async def daily_task():
    while True:
        daily_premium_check()
        await asyncio.sleep(3600)

async def main():
    asyncio.create_task(daily_task())
    print("Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())