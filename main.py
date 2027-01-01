import asyncio
import logging
import os
import sqlite3
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "998347915"))
SUPPORT = os.getenv("SUPPORT_USERNAME", "@MK_WY")
SHAM_CASH_INFO = os.getenv("SHAM_CASH_INFO", "تواصل مع المالك للحصول على عنوان التحويل.")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Set it in Termux first.")

bot = Bot(BOT_TOKEN)
dp = Dispatcher()

DB_FILE = "abu_yazan.db"

CATEGORIES = {
    "old": "📱 أرقام قديمة",
    "clean": "✅ أرقام سليمة",
    "spam": "⛔ أرقام سبام",
    "channels": "📢 قنوات وخدمات إعلانية",
}

STATUS_LABELS = {
    "pending": "⏳ قيد المراجعة",
    "paid": "✅ مدفوع",
    "rejected": "❌ مرفوض",
}


class AddProductFSM(StatesGroup):
    category = State()
    name = State()
    stars_price = State()
    manual_price = State()
    description = State()


class RechargeFSM(StatesGroup):
    amount = State()


db = sqlite3.connect(DB_FILE, check_same_thread=False)
db.row_factory = sqlite3.Row
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA foreign_keys=ON")

db.executescript("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    balance INTEGER DEFAULT 0,
    joined_at TEXT
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    name TEXT NOT NULL,
    stars_price INTEGER NOT NULL,
    manual_price INTEGER NOT NULL,
    description TEXT DEFAULT '',
    active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    product_id INTEGER,
    method TEXT NOT NULL,
    amount INTEGER NOT NULL,
    status TEXT DEFAULT 'pending',
    charge_id TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS receipts (
    user_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL
);
""")
db.execute("INSERT OR IGNORE INTO settings VALUES ('maintenance', '0')")
db.commit()


def is_owner(user_id: int) -> bool:
    return user_id == OWNER_ID


def is_maintenance() -> bool:
    row = db.execute("SELECT value FROM settings WHERE key='maintenance'").fetchone()
    return bool(row and row["value"] == "1")


def save_user(user) -> None:
    db.execute(
        """
        INSERT INTO users(user_id, username, joined_at)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET username=excluded.username
        """,
        (user.id, user.username or "", datetime.now().isoformat()),
    )
    db.commit()


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛍️ المتجر", callback_data="store")],
        [
            InlineKeyboardButton(text="👤 حسابي", callback_data="account"),
            InlineKeyboardButton(text="💳 شحن الرصيد", callback_data="recharge"),
        ],
        [
            InlineKeyboardButton(text="📦 طلباتي", callback_data="myorders"),
            InlineKeyboardButton(text="📋 الشروط", callback_data="rules"),
        ],
        [InlineKeyboardButton(text="🆘 الدعم الفني", url=f"https://t.me/{SUPPORT.lstrip('@')}")],
    ])


def owner_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 الإحصائيات", callback_data="admin_stats")],
        [
            InlineKeyboardButton(text="📦 المنتجات", callback_data="admin_products"),
            InlineKeyboardButton(text="➕ إضافة منتج", callback_data="admin_add_product"),
        ],
        [
            InlineKeyboardButton(text="🧾 الطلبات", callback_data="admin_orders"),
            InlineKeyboardButton(text="👥 المستخدمون", callback_data="admin_users"),
        ],
        [InlineKeyboardButton(text="🔧 تبديل الصيانة", callback_data="admin_maintenance")],
    ])


def back_button(target: str = "home") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 رجوع", callback_data=target)]
    ])


@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    save_user(message.from_user)
    if is_maintenance() and not is_owner(message.from_user.id):
        await message.answer("🔧 البوت تحت الصيانة حالياً.")
        return
    await message.answer(
        f"🌟 أهلاً بك في متجر أبو يزن\n\n🆔 معرفك: {message.from_user.id}",
        reply_markup=main_menu(),
    )


@dp.message(Command("admin"))
async def admin(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        return
    await state.clear()
    await message.answer("👑 لوحة تحكم المالك", reply_markup=owner_menu())


@dp.callback_query(F.data == "admin_add_product")
async def admin_add_product_start(call: CallbackQuery, state: FSMContext):
    if not is_owner(call.from_user.id):
        await call.answer("غير مصرح.", show_alert=True)
        return
    cats = "\n".join(f"`{k}`: {v}" for k, v in CATEGORIES.items())
    await state.set_state(AddProductFSM.category)
    await call.message.edit_text(f"أرسل رمز القسم:\n{cats}", parse_mode="Markdown")
    await call.answer()


@dp.message(AddProductFSM.category)
async def fsm_cat(message: Message, state: FSMContext):
    cat = (message.text or "").strip()
    if cat not in CATEGORIES:
        await message.answer("❌ قسم غير صحيح. أعد المحاولة.")
        return
    await state.update_data(category=cat)
    await state.set_state(AddProductFSM.name)
    await message.answer("أرسل اسم المنتج:")


@dp.message(AddProductFSM.name)
async def fsm_name(message: Message, state: FSMContext):
    name = (message.text or "").strip()
    if len(name) < 2:
        await message.answer("❌ الاسم قصير جداً.")
        return
    await state.update_data(name=name)
    await state.set_state(AddProductFSM.stars_price)
    await message.answer("أرسل السعر بالنجوم (رقم صحيح موجب):")


@dp.message(AddProductFSM.stars_price)
async def fsm_stars(message: Message, state: FSMContext):
    try:
        val = int((message.text or "").strip())
        if val < 1:
            raise ValueError
    except ValueError:
        await message.answer("❌ أدخل رقماً صحيحاً أكبر من 0.")
        return
    await state.update_data(stars_price=val)
    await state.set_state(AddProductFSM.manual_price)
    await message.answer("أرسل السعر اليدوي (رقم صحيح موجب):")


@dp.message(AddProductFSM.manual_price)
async def fsm_manual(message: Message, state: FSMContext):
    try:
        val = int((message.text or "").strip())
        if val < 1:
            raise ValueError
    except ValueError:
        await message.answer("❌ أدخل رقماً صحيحاً أكبر من 0.")
        return
    await state.update_data(manual_price=val)
    await state.set_state(AddProductFSM.description)
    await message.answer("أرسل وصف المنتج:")


@dp.message(AddProductFSM.description)
async def fsm_desc(message: Message, state: FSMContext):
    data = await state.get_data()
    desc = (message.text or "").strip()
    db.execute(
        """
        INSERT INTO products(category, name, stars_price, manual_price, description)
        VALUES (?, ?, ?, ?, ?)
        """,
        (data["category"], data["name"], data["stars_price"], data["manual_price"], desc),
    )
    db.commit()
    await state.clear()
    await message.answer("✅ تمت إضافة المنتج.", reply_markup=owner_menu())


@dp.message(Command("addbalance"))
async def cmd_add_balance(message: Message):
    if not is_owner(message.from_user.id):
        return
    parts = (message.text or "").split()
    if len(parts) != 3:
        await message.answer("الاستخدام: /addbalance user_id amount")
        return
    try:
        user_id, amount = int(parts[1]), int(parts[2])
    except ValueError:
        await message.answer("❌ قيم غير صالحة.")
        return
    cur = db.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, user_id))
    db.commit()
    if cur.rowcount == 0:
        await message.answer("❌ المستخدم غير موجود.")
        return
    await message.answer("✅ تم تحديث الرصيد.")
    try:
        await bot.send_message(user_id, f"💳 تم إضافة {amount} إلى رصيدك.")
    except Exception:
        pass


@dp.callback_query(F.data == "recharge")
async def recharge_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(RechargeFSM.amount)
    await call.message.edit_text("💳 أرسل مبلغ الشحن المطلوب (رقم موجب):", reply_markup=back_button("home"))
    await call.answer()


@dp.message(RechargeFSM.amount)
async def recharge_amount(message: Message, state: FSMContext):
    try:
        amount = int((message.text or "").strip())
        if amount < 1:
            raise ValueError
    except ValueError:
        await message.answer("❌ أدخل رقماً صحيحاً.")
        return
    cur = db.execute(
        """
        INSERT INTO orders(user_id, product_id, method, amount, status, created_at)
        VALUES (?, NULL, 'recharge', ?, 'pending', ?)
        """,
        (message.from_user.id, amount, datetime.now().isoformat()),
    )
    order_id = cur.lastrowid
    db.execute("INSERT OR REPLACE INTO receipts(user_id, order_id) VALUES (?, ?)", (message.from_user.id, order_id))
    db.commit()
    await state.clear()
    await message.answer(
        f"🧾 طلب شحن #{order_id}\nالمبلغ: {amount}\n{SHAM_CASH_INFO}\nأرسل صورة الإيصال هنا."
    )


@dp.callback_query(F.data.startswith("balance_buy_"))
async def balance_buy(call: CallbackQuery):
    product_id = int(call.data.split("_")[2])
    p = db.execute("SELECT * FROM products WHERE id=? AND active=1", (product_id,)).fetchone()
    u = db.execute("SELECT balance FROM users WHERE user_id=?", (call.from_user.id,)).fetchone()
    if not p or not u or u["balance"] < p["manual_price"]:
        await call.answer("الرصيد غير كافٍ أو المنتج غير متاح.", show_alert=True)
        return
    with db:
        db.execute("UPDATE users SET balance = balance - ? WHERE user_id=?", (p["manual_price"], call.from_user.id))
        db.execute(
            """
            INSERT INTO orders(user_id, product_id, method, amount, status, created_at)
            VALUES (?, ?, 'balance', ?, 'paid', ?)
            """,
            (call.from_user.id, product_id, p["manual_price"], datetime.now().isoformat()),
        )
    await call.message.answer(f"✅ تم الشراء من الرصيد: {p['name']}")
    await bot.send_message(OWNER_ID, f"💰 شراء بالرصيد: مستخدم {call.from_user.id} - {p['name']}")
    await call.answer()


@dp.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    try:
        kind, product_id, user_id = query.invoice_payload.split(":")
        p = db.execute("SELECT * FROM products WHERE id=? AND active=1", (int(product_id),)).fetchone()
        ok = (
            kind == "product"
            and int(user_id) == query.from_user.id
            and p is not None
            and query.currency == "XTR"
            and query.total_amount == p["stars_price"]
        )
    except Exception:
        ok = False
    await query.answer(ok=ok, error_message=None if ok else "تعذر التحقق من الفاتورة.")


@dp.message(F.successful_payment)
async def successful_payment(message: Message):
    payment = message.successful_payment
    try:
        kind, product_id, user_id = payment.invoice_payload.split(":")
        if kind != "product" or int(user_id) != message.from_user.id:
            return
        p = db.execute("SELECT * FROM products WHERE id=? AND active=1", (int(product_id),)).fetchone()
        if not p:
            return
        db.execute(
            """
            INSERT INTO orders(user_id, product_id, method, amount, status, charge_id, created_at)
            VALUES (?, ?, 'telegram_stars', ?, 'paid', ?, ?)
            """,
            (message.from_user.id, p["id"], payment.total_amount, payment.telegram_payment_charge_id, datetime.now().isoformat()),
        )
        db.commit()
        await message.answer("✅ تم الدفع وتسجيل طلبك بنجاح.")
        await bot.send_message(OWNER_ID, f"⭐ دفع نجوم: {message.from_user.id} - {p['name']} ({payment.total_amount})")
    except Exception as exc:
        logging.exception("Payment error: %s", exc)
        await message.answer("تعذر تسجيل الطلب. تواصل مع الدعم.")


@dp.callback_query(F.data.startswith(("approve_", "reject_")))
async def review_order(call: CallbackQuery):
    if not is_owner(call.from_user.id):
        await call.answer("غير مصرح.", show_alert=True)
        return
    action, order_id_str = call.data.split("_")
    order_id = int(order_id_str)
    order = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not order or order["status"] != "pending":
        await call.answer("تمت مراجعة الطلب مسبقاً.", show_alert=True)
        return
    status = "paid" if action == "approve" else "rejected"
    with db:
        db.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
        db.execute("DELETE FROM receipts WHERE order_id=?", (order_id,))
        if status == "paid" and order["method"] == "recharge":
            db.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (order["amount"], order["user_id"]))
    await bot.send_message(
        order["user_id"],
        "✅ تم اعتماد العملية بنجاح." if status == "paid" else "❌ تم رفض العملية.",
    )
    await call.message.edit_caption(caption=f"طلب #{order_id} - {STATUS_LABELS[status]}")
    await call.answer("تم التحديث.")


async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        db.close()
