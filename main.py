import asyncio
import logging
import os
import sqlite3
import shutil
from datetime import datetime
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    Message, CallbackQuery, PreCheckoutQuery,
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton,
    LabeledPrice, FSInputFile
)

# ==================================================
#                 ABU YAZAN PRO
# ==================================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = 998347915
OWNER_USERNAME = "MK_WY"
SUPPORT_USERNAME = "MK_WY"

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "abu_yazan.db"
BACKUP_DIR = BASE_DIR / "backups"

if not BOT_TOKEN:
    raise RuntimeError(
        "BOT_TOKEN غير موجود. ضع توكن البوت في متغير البيئة."
    )

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

bot = Bot(BOT_TOKEN)
dp = Dispatcher()

db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA foreign_keys=ON")

# ==================================================
#                    DATABASE
# ==================================================

db.executescript("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT DEFAULT '',
    first_name TEXT DEFAULT '',
    balance INTEGER DEFAULT 0,
    joined_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    name TEXT NOT NULL,
    price INTEGER NOT NULL CHECK(price > 0),
    description TEXT DEFAULT '',
    stock INTEGER DEFAULT -1,
    active INTEGER DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    product_name TEXT NOT NULL,
    amount INTEGER NOT NULL,
    status TEXT DEFAULT 'paid',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    method TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    amount INTEGER NOT NULL,
    reference TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payment_charges (
    charge_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
""")

db.execute(
    "INSERT OR IGNORE INTO settings VALUES (?, ?)",
    ("maintenance", "0")
)
db.execute(
    "INSERT OR IGNORE INTO settings VALUES (?, ?)",
    ("payment_info", "يرجى التواصل مع المالك لمعرفة بيانات التحويل الرسمية.")
)
db.commit()

# ==================================================
#                    CONSTANTS
# ==================================================

CATEGORIES = {
    "old": "🟡 أرقام قديمة",
    "clean": "🟢 أرقام سليمة",
    "featured": "⭐ منتجات مميزة",
    "channels": "📢 قنوات وخدمات إعلانية"
}

class UserStates(StatesGroup):
    star_amount = State()
    manual_amount = State()
    manual_receipt = State()

# ==================================================
#                    HELPERS
# ==================================================

def now():
    return datetime.now().isoformat(timespec="seconds")


def owner(user_id):
    return user_id == OWNER_ID


def get_setting(key, default=""):
    row = db.execute(
        "SELECT value FROM settings WHERE key=?", (key,)
    ).fetchone()
    return row["value"] if row else default


def set_setting(key, value):
    db.execute("""
        INSERT INTO settings(key,value) VALUES (?,?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value
    """, (key, value))
    db.commit()


def save_user(user):
    db.execute("""
        INSERT INTO users(user_id,username,first_name,joined_at)
        VALUES (?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET
        username=excluded.username,
        first_name=excluded.first_name
    """, (
        user.id,
        user.username or "",
        user.first_name or "",
        now()
    ))
    db.commit()


def balance(user_id):
    row = db.execute(
        "SELECT balance FROM users WHERE user_id=?",
        (user_id,)
    ).fetchone()
    return row["balance"] if row else 0


def add_transaction(user_id, kind, amount, reference=""):
    db.execute("""
        INSERT INTO transactions
        (user_id,kind,amount,reference,created_at)
        VALUES (?,?,?,?,?)
    """, (user_id, kind, amount, reference, now()))


def main_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📱 شراء أرقام")],
            [KeyboardButton(text="📲 شراء SMS")],
            [
                KeyboardButton(text="💰 شحن رصيد"),
                KeyboardButton(text="📦 المتجر")
            ],
            [KeyboardButton(text="💸 تحويل رصيد")],
            [
                KeyboardButton(text="✅ مشترياتي"),
                KeyboardButton(text="👤 حسابي")
            ],
            [
                KeyboardButton(text="🆘 الدعم الفني"),
                KeyboardButton(text="📋 الشروط")
            ],
            [KeyboardButton(text="🌐 اللغة")]
        ],
        resize_keyboard=True,
        input_field_placeholder="اختر الخدمة المطلوبة..."
    )


def owner_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="📊 الإحصائيات"),
                KeyboardButton(text="📦 إدارة المنتجات")
            ],
            [
                KeyboardButton(text="🧾 الطلبات"),
                KeyboardButton(text="👥 المستخدمون")
            ],
            [
                KeyboardButton(text="💳 المدفوعات"),
                KeyboardButton(text="💰 إدارة الأرصدة")
            ],
            [
                KeyboardButton(text="🔧 الصيانة"),
                KeyboardButton(text="💾 النسخ الاحتياطي")
            ],
            [KeyboardButton(text="➕ تعليمات إضافة منتج")],
            [KeyboardButton(text="🏠 واجهة المشتري")]
        ],
        resize_keyboard=True
    )


def back_inline(target="home"):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🔙 رجوع",
            callback_data=target
        )]
    ])


def categories_keyboard():
    rows = []
    for key, title in CATEGORIES.items():
        rows.append([
            InlineKeyboardButton(
                text=title,
                callback_data=f"category:{key}"
            )
        ])
    rows.append([
        InlineKeyboardButton(text="🏠 الرئيسية", callback_data="home")
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def money(value):
    return f"{value:,} نقطة"


# ==================================================
#                    START
# ==================================================

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    save_user(message.from_user)

    if get_setting("maintenance") == "1" and not owner(message.from_user.id):
        await message.answer("🔧 المتجر تحت الصيانة حالياً.")
        return

    await message.answer(
        "🌟 مرحباً بك في بوت أبو يزن\n\n"
        "🛍️ متجر للخدمات والمنتجات الرقمية المشروعة.\n"
        f"💰 رصيدك: {money(balance(message.from_user.id))}\n\n"
        "اختر من القائمة بالأسفل:",
        reply_markup=main_keyboard()
    )


# ==================================================
#                    OWNER
# ==================================================

@dp.message(Command("admin"))
async def admin_panel(message: Message):
    if not owner(message.from_user.id):
        return

    await message.answer(
        "👑 لوحة تحكم المالك\n\n"
        "مرحباً بك في مركز إدارة أبو يزن.\n"
        "جميع بيانات الإدارة محمية بمعرف المالك.",
        reply_markup=owner_keyboard()
    )


@dp.message(F.text == "🏠 واجهة المشتري")
async def buyer_view(message: Message):
    if not owner(message.from_user.id):
        return
    await message.answer(
        "🌟 واجهة متجر أبو يزن",
        reply_markup=main_keyboard()
    )


@dp.message(F.text == "📊 الإحصائيات")
async def statistics(message: Message):
    if not owner(message.from_user.id):
        return

    users = db.execute(
        "SELECT COUNT(*) n FROM users"
    ).fetchone()["n"]

    products = db.execute(
        "SELECT COUNT(*) n FROM products WHERE active=1"
    ).fetchone()["n"]

    orders = db.execute(
        "SELECT COUNT(*) n FROM orders"
    ).fetchone()["n"]

    revenue = db.execute(
        "SELECT COALESCE(SUM(amount),0) n FROM orders WHERE status='paid'"
    ).fetchone()["n"]

    pending = db.execute(
        "SELECT COUNT(*) n FROM topups WHERE status='pending'"
    ).fetchone()["n"]

    await message.answer(
        "📊 إحصائيات المتجر\n\n"
        f"👥 المستخدمون: {users}\n"
        f"📦 المنتجات النشطة: {products}\n"
        f"🧾 الطلبات: {orders}\n"
        f"💰 إجمالي المبيعات: {money(revenue)}\n"
        f"⏳ طلبات الشحن المعلقة: {pending}"
    )


@dp.message(F.text == "📦 إدارة المنتجات")
async def manage_products(message: Message):
    if not owner(message.from_user.id):
        return

    rows = db.execute("""
        SELECT * FROM products ORDER BY id DESC LIMIT 30
    """).fetchall()

    text = "📦 إدارة المنتجات\n\n"

    if not rows:
        text += "لا توجد منتجات حالياً."
    else:
        for p in rows:
            stock = "غير محدود" if p["stock"] == -1 else str(p["stock"])
            text += (
                f"#{p['id']} | {p['name']}\n"
                f"السعر: {money(p['price'])}\n"
                f"المخزون: {stock}\n"
                f"الحالة: {'نشط' if p['active'] else 'مخفي'}\n\n"
            )

    text += (
        "إضافة: /addproduct category|name|price|stock|description\n"
        "إخفاء: /delproduct ID"
    )
    await message.answer(text)


@dp.message(F.text == "🧾 الطلبات")
async def orders_admin(message: Message):
    if not owner(message.from_user.id):
        return

    rows = db.execute("""
        SELECT * FROM orders ORDER BY id DESC LIMIT 25
    """).fetchall()

    text = "🧾 آخر الطلبات\n\n"

    for o in rows:
        text += (
            f"#{o['id']} | {o['product_name']}\n"
            f"المستخدم: {o['user_id']}\n"
            f"القيمة: {money(o['amount'])}\n"
            f"الحالة: {o['status']}\n\n"
        )

    await message.answer(text or "لا توجد طلبات.")


@dp.message(F.text == "👥 المستخدمون")
async def users_admin(message: Message):
    if not owner(message.from_user.id):
        return

    rows = db.execute("""
        SELECT * FROM users ORDER BY joined_at DESC LIMIT 30
    """).fetchall()

    text = "👥 أحدث المستخدمين\n\n"

    for u in rows:
        text += (
            f"ID: {u['user_id']}\n"
            f"الاسم: {u['first_name']}\n"
            f"المستخدم: @{u['username'] or 'غير متوفر'}\n"
            f"الرصيد: {money(u['balance'])}\n\n"
        )

    await message.answer(text or "لا يوجد مستخدمون.")


@dp.message(F.text == "💳 المدفوعات")
async def payments_admin(message: Message):
    if not owner(message.from_user.id):
        return

    rows = db.execute("""
        SELECT * FROM topups ORDER BY id DESC LIMIT 25
    """).fetchall()

    text = "💳 عمليات الشحن\n\n"

    for t in rows:
        text += (
            f"#{t['id']} | {t['method']}\n"
            f"المستخدم: {t['user_id']}\n"
            f"المبلغ: {money(t['amount'])}\n"
            f"الحالة: {t['status']}\n\n"
        )

    await message.answer(text or "لا توجد عمليات شحن.")


@dp.message(F.text == "💰 إدارة الأرصدة")
async def balance_help(message: Message):
    if not owner(message.from_user.id):
        return

    await message.answer(
        "💰 إدارة الأرصدة\n\n"
        "إضافة رصيد:\n"
        "/credit USER_ID AMOUNT\n\n"
        "مثال:\n"
        "/credit 123456789 100"
    )


@dp.message(F.text == "🔧 الصيانة")
async def maintenance_toggle(message: Message):
    if not owner(message.from_user.id):
        return

    value = "0" if get_setting("maintenance") == "1" else "1"
    set_setting("maintenance", value)

    await message.answer(
        "🔧 تم تحديث وضع الصيانة.\n"
        f"الحالة: {'مفعلة' if value == '1' else 'متوقفة'}"
    )


@dp.message(F.text == "💾 النسخ الاحتياطي")
async def backup(message: Message):
    if not owner(message.from_user.id):
        return

    BACKUP_DIR.mkdir(exist_ok=True)
    db.commit()

    filename = BACKUP_DIR / (
        "abu_yazan_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".db"
    )

    destination = sqlite3.connect(filename)
    db.backup(destination)
    destination.close()

    await message.answer_document(
        FSInputFile(filename),
        caption="💾 نسخة احتياطية من قاعدة بيانات المتجر."
    )


@dp.message(F.text == "➕ تعليمات إضافة منتج")
async def product_help(message: Message):
    if not owner(message.from_user.id):
        return

    await message.answer(
        "➕ إضافة منتج\n\n"
        "الصيغة:\n"
        "/addproduct channels|اسم المنتج|السعر|المخزون|الوصف\n\n"
        "الأقسام:\n"
        "old\nclean\nfeatured\nchannels\n\n"
        "المخزون -1 يعني غير محدود.\n\n"
        "مثال:\n"
        "/addproduct channels|إعلان قناة|50|-1|نشر إعلان في قناة"
    )


@dp.message(Command("addproduct"))
async def add_product(message: Message):
    if not owner(message.from_user.id):
        return

    raw = message.text.partition(" ")[2].split("|", 4)

    if len(raw) != 5:
        await message.answer("❌ صيغة المنتج غير صحيحة.")
        return

    category, name, price, stock, description = [
        x.strip() for x in raw
    ]

    if category not in CATEGORIES or not name:
        await message.answer("❌ القسم أو اسم المنتج غير صحيح.")
        return

    try:
        price = int(price)
        stock = int(stock)
        if price <= 0 or stock < -1:
            raise ValueError
    except ValueError:
        await message.answer("❌ تحقق من السعر والمخزون.")
        return

    db.execute("""
        INSERT INTO products
        (category,name,price,stock,description,created_at)
        VALUES (?,?,?,?,?,?)
    """, (category, name, price, stock, description, now()))
    db.commit()

    await message.answer("✅ تمت إضافة المنتج بنجاح.")


@dp.message(Command("delproduct"))
async def delete_product(message: Message):
    if not owner(message.from_user.id):
        return

    try:
        product_id = int(message.text.split()[1])
    except (IndexError, ValueError):
        await message.answer("استخدم /delproduct ID")
        return

    db.execute(
        "UPDATE products SET active=0 WHERE id=?",
        (product_id,)
    )
    db.commit()
    await message.answer("✅ تم إخفاء المنتج.")


@dp.message(Command("credit"))
async def admin_credit(message: Message):
    if not owner(message.from_user.id):
        return

    try:
        _, uid, amount = message.text.split()
        uid, amount = int(uid), int(amount)
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("الصيغة: /credit USER_ID AMOUNT")
        return

    exists = db.execute(
        "SELECT user_id FROM users WHERE user_id=?", (uid,)
    ).fetchone()

    if not exists:
        await message.answer("المستخدم غير موجود في قاعدة البيانات.")
        return

    db.execute(
        "UPDATE users SET balance=balance+? WHERE user_id=?",
        (amount, uid)
    )
    add_transaction(uid, "admin_credit", amount, "owner")
    db.commit()

    await message.answer("✅ تمت إضافة الرصيد.")
    try:
        await bot.send_message(
            uid, f"💰 تمت إضافة {money(amount)} إلى محفظتك."
        )
    except Exception:
        pass


@dp.message(Command("setpayinfo"))
async def set_payment_info(message: Message):
    if not owner(message.from_user.id):
        return

    info = message.text.partition(" ")[2].strip()
    if not info:
        await message.answer("اكتب بيانات وتعليمات التحويل بعد الأمر.")
        return

    set_setting("payment_info", info)
    await message.answer("✅ تم تحديث تعليمات الدفع اليدوي.")


# ==================================================
#                    STORE
# ==================================================

@dp.message(F.text.in_({"📦 المتجر", "📱 شراء أرقام", "📲 شراء SMS"}))
async def open_store(message: Message):
    if get_setting("maintenance") == "1" and not owner(message.from_user.id):
        await message.answer("🔧 المتجر تحت الصيانة.")
        return

    await message.answer(
        "🛍️ اختر القسم الذي تريد تصفحه:",
        reply_markup=categories_keyboard()
    )


@dp.callback_query(F.data.startswith("category:"))
async def category_view(call: CallbackQuery):
    key = call.data.split(":", 1)[1]

    if key not in CATEGORIES:
        await call.answer("القسم غير موجود.", show_alert=True)
        return

    rows = db.execute("""
        SELECT * FROM products
        WHERE category=? AND active=1
        ORDER BY id DESC
    """, (key,)).fetchall()

    buttons = []
    text = CATEGORIES[key] + "\n\n"

    if not rows:
        text += "لا توجد منتجات متاحة حالياً."
    else:
        for p in rows:
            stock = "متوفر" if p["stock"] == -1 else f"المتبقي: {p['stock']}"
            text += (
                f"📦 {p['name']}\n"
                f"💰 السعر: {money(p['price'])}\n"
                f"📦 {stock}\n\n"
            )
            buttons.append([
                InlineKeyboardButton(
                    text=f"🛒 {p['name'][:35]}",
                    callback_data=f"product:{p['id']}"
                )
            ])

    buttons.append([
        InlineKeyboardButton(text="🔙 الأقسام", callback_data="store")
    ])

    await call.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await call.answer()


@dp.callback_query(F.data == "store")
async def store_back(call: CallbackQuery):
    await call.message.edit_text(
        "🛍️ اختر القسم:",
        reply_markup=categories_keyboard()
    )
    await call.answer()


@dp.callback_query(F.data.startswith("product:"))
async def product_details(call: CallbackQuery):
    try:
        product_id = int(call.data.split(":")[1])
    except ValueError:
        await call.answer()
        return

    p = db.execute(
        "SELECT * FROM products WHERE id=? AND active=1",
        (product_id,)
    ).fetchone()

    if not p or (p["stock"] == 0):
        await call.answer("المنتج غير متوفر.", show_alert=True)
        return

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="🛒 تأكيد الشراء",
                callback_data=f"buy:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                text="🔙 رجوع",
                callback_data=f"category:{p['category']}"
            )
        ]
    ])

    await call.message.edit_text(
        f"📦 {p['name']}\n\n"
        f"📝 {p['description']}\n\n"
        f"💰 السعر: {money(p['price'])}\n"
        f"📦 المخزون: {'غير محدود' if p['stock'] == -1 else p['stock']}\n\n"
        "اضغط شراء لإتمام الطلب.",
        reply_markup=keyboard
    )
    await call.answer()


@dp.callback_query(F.data.startswith("buy:"))
async def buy_product(call: CallbackQuery):
    try:
        product_id = int(call.data.split(":")[1])
    except ValueError:
        await call.answer()
        return

    user_id = call.from_user.id

    # Atomic purchase: prevents negative balance and overselling.
    db.execute("B
