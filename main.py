import asyncio
import logging
import os
import sqlite3
import uuid
import shutil
from datetime import datetime, timezone
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    LabeledPrice, PreCheckoutQuery
)
from aiogram.exceptions import TelegramBadRequest

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = 998347915
OWNER_USERNAME = "@MK_WY"
DB_PATH = Path("abu_yazan.db")
BACKUP_DIR = Path("backups")
BACKUP_DIR.mkdir(exist_ok=True)

if not BOT_TOKEN:
    raise SystemExit("BOT_TOKEN is missing. Set it in Termux before running.")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
)
log = logging.getLogger("abu_yazan")

bot = Bot(BOT_TOKEN)
dp = Dispatcher()

# ------------------------- Database -------------------------

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            joined_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            stars_price INTEGER NOT NULL CHECK(stars_price > 0),
            sham_amount TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS orders (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            method TEXT NOT NULL,
            amount TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            proof_file_id TEXT,
            payment_charge_id TEXT,
            FOREIGN KEY(user_id) REFERENCES users(user_id),
            FOREIGN KEY(product_id) REFERENCES products(id)
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """)
        con.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",
            ("sham_info", "يرجى التواصل مع المالك للحصول على بيانات التحويل.")
        )
        con.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",
            ("welcome", "مرحباً بك في بوت أبو يزن 🛍️\\nاختر القسم الذي تريد تصفحه.")
        )

def is_owner(user_id: int) -> bool:
    return user_id == OWNER_ID

def get_setting(key, default=""):
    with db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

def set_setting(key, value):
    with db() as con:
        con.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value)
        )

def register_user(user):
    with db() as con:
        con.execute(
            """INSERT INTO users(user_id,username,first_name,joined_at)
               VALUES(?,?,?,?)
               ON CONFLICT(user_id) DO UPDATE SET
               username=excluded.username, first_name=excluded.first_name""",
            (user.id, user.username or "", user.first_name or "",
             datetime.now(timezone.utc).isoformat())
        )

def get_product(product_id):
    with db() as con:
        return con.execute(
            "SELECT * FROM products WHERE id=? AND active=1", (product_id,)
        ).fetchone()

def categories():
    with db() as con:
        rows = con.execute(
            "SELECT DISTINCT category FROM products WHERE active=1 ORDER BY category"
        ).fetchall()
        return [r["category"] for r in rows]

def products_in(category):
    with db() as con:
        return con.execute(
            "SELECT * FROM products WHERE category=? AND active=1 ORDER BY id DESC",
            (category,)
        ).fetchall()

def create_order(user_id, product_id, method, amount, status):
    order_id = uuid.uuid4().hex[:10].upper()
    with db() as con:
        con.execute(
            """INSERT INTO orders(id,user_id,product_id,method,amount,status,created_at)
               VALUES(?,?,?,?,?,?,?)""",
            (order_id, user_id, product_id, method, str(amount), status,
             datetime.now(timezone.utc).isoformat())
        )
    return order_id

def update_order(order_id, status, proof=None, charge=None):
    with db() as con:
        con.execute(
            """UPDATE orders SET status=?, proof_file_id=COALESCE(?,proof_file_id),
               payment_charge_id=COALESCE(?,payment_charge_id) WHERE id=?""",
            (status, proof, charge, order_id)
        )

# ------------------------- Keyboards -------------------------

def main_kb():
    rows = []
    for cat in categories():
        rows.append([InlineKeyboardButton(text=f"🛍️ {cat}", callback_data=f"cat:{cat}")])
    rows += [
        [InlineKeyboardButton(text="📦 طلباتي", callback_data="myorders"),
         InlineKeyboardButton(text="🆘 الدعم الفني", url="https://t.me/MK_WY")],
        [InlineKeyboardButton(text="📋 الشروط", callback_data="rules")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)

def product_kb(items):
    rows = []
    for p in items:
        rows.append([InlineKeyboardButton(
            text=f"{p['name']} — ⭐ {p['stars_price']}",
            callback_data=f"product:{p['id']}"
        )])
    rows.append([InlineKeyboardButton(text="⬅️ رجوع", callback_data="home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def payment_kb(product_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⭐ الدفع عبر النجوم", callback_data=f"pay:stars:{product_id}"),
            InlineKeyboardButton(text="💵 الدفع عبر شام كاش", callback_data=f"pay:sham:{product_id}")
        ],
        [InlineKeyboardButton(text="⬅️ رجوع", callback_data="home")]
    ])

def admin_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 الإحصائيات", callback_data="admin:stats"),
         InlineKeyboardButton(text="📦 المنتجات", callback_data="admin:products")],
        [InlineKeyboardButton(text="🧾 الطلبات المعلقة", callback_data="admin:pending"),
         InlineKeyboardButton(text="💾 نسخة احتياطية", callback_data="admin:backup")],
        [InlineKeyboardButton(text="💳 تعليمات شام كاش", callback_data="admin:payinfo")]
    ])

# ------------------------- Buyer flow -------------------------

@dp.message(CommandStart())
async def start(message: Message):
    register_user(message.from_user)
    welcome = get_setting("welcome", "مرحباً بك في بوت أبو يزن 🛍️")
    await message.answer(welcome, reply_markup=main_kb())

@dp.callback_query(F.data == "home")
async def home(call: CallbackQuery):
    await call.message.edit_text(
        get_setting("welcome", "مرحباً بك في بوت أبو يزن 🛍️"),
        reply_markup=main_kb()
    )
    await call.answer()

@dp.callback_query(F.data.startswith("cat:"))
async def show_category(call: CallbackQuery):
    category = call.data.split(":", 1)[1]
    items = products_in(category)
    if not items:
        await call.answer("لا توجد منتجات متاحة حالياً.", show_alert=True)
        return
    await call.message.edit_text(
        f"🛍️ القسم: {category}\\n\\nاختر السلعة التي تريدها:",
        reply_markup=product_kb(items)
    )
    await call.answer()

@dp.callback_query(F.data.startswith("product:"))
async def show_product(call: CallbackQuery):
    product_id = int(call.data.split(":")[1])
    p = get_product(product_id)
    if not p:
        await call.answer("هذه السلعة غير متاحة.", show_alert=True)
        return
    text = (
        f"🛍️ **سلعتك هي: {p['name']}**\\n\\n"
        f"📂 القسم: {p['category']}\\n"
        f"📝 التفاصيل: {p['description'] or 'لا توجد تفاصيل إضافية.'}\\n\\n"
        f"⭐ السعر: {p['stars_price']} نجمة\\n"
        f"💵 سعر شام كاش: {p['sham_amount']}\\n\\n"
        "اختر طريقة الدفع:"
    )
    await call.message.edit_text(text, reply_markup=payment_kb(product_id), parse_mode="Markdown")
    await call.answer()

@dp.callback_query(F.data.startswith("pay:stars:"))
async def pay_stars(call: CallbackQuery):
    product_id = int(call.data.rsplit(":", 1)[1])
    p = get_product(product_id)
    if not p:
        await call.answer("المنتج غير متاح.", show_alert=True)
        return
    order_id = create_order(call.from_user.id, product_id, "telegram_stars",
                            p["stars_price"], "invoice_created")
    payload = f"abu_yazan:{order_id}"
    await bot.send_invoice(
        chat_id=call.from_user.id,
        title=f"سلعتك هي: {p['name']}",
        description=f"شراء {p['name']} من بوت أبو يزن",
        payload=payload,
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=p["name"], amount=int(p["stars_price"]))],
        start_parameter=f"order_{order_id}"
    )
    await call.answer()

@dp.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    payload = query.invoice_payload
    if not payload.startswith("abu_yazan:"):
        await query.answer(ok=False, error_message="فاتورة غير معروفة.")
        return
    order_id = payload.split(":", 1)[1]
    with db() as con:
        row = con.execute(
            "SELECT o.*,p.name,p.stars_price FROM orders o JOIN products p "
            "ON p.id=o.product_id WHERE o.id=? AND o.user_id=?",
            (order_id, query.from_user.id)
        ).fetchone()
    if not row or row["status"] != "invoice_created":
        await query.answer(ok=False, error_message="الطلب غير صالح أو تمت معالجته.")
        return
    if query.currency != "XTR" or query.total_amount != row["stars_price"]:
        await query.answer(ok=False, error_message="قيمة الفاتورة غير مطابقة.")
        return
    await query.answer(ok=True)

@dp.message(F.successful_payment)
async def successful_payment(message: Message):
    payment = message.successful_payment
    payload = payment.invoice_payload
    if not payload.startswith("abu_yazan:"):
        return
    order_id = payload.split(":", 1)[1]
    with db() as con:
        row = con.execute("SELECT * FROM orders WHERE id=? AND user_id=?",
                          (order_id, message.from_user.id)).fetchone()
    if not row:
        await message.answer("تم استلام الدفع، لكن تعذر ربطه بالطلب. تواصل مع المالك.")
        await bot.send_message(OWNER_ID, f"⚠️ دفعة نجوم غير مرتبطة بطلب: {order_id}")
        return
    update_order(order_id, "paid", charge=payment.telegram_payment_charge_id)
    await message.answer(
        f"✅ تم استلام دفعك بنجاح!\\nرقم الطلب: `{order_id}`\\n"
        "سيتم التواصل معك لإتمام تسليم المنتج.",
        parse_mode="Markdown"
    )
    await bot.send_message(
        OWNER_ID,
        f"⭐ دفع نجوم مكتمل\\nالطلب: {order_id}\\nالمستخدم: {message.from_user.id}\\n"
        f"المبلغ: {payment.total_amount} نجمة"
    )

@dp.callback_query(F.data.startswith("pay:sham:"))
async def pay_sham(call: CallbackQuery):
    product_id = int(call.data.rsplit(":", 1)[1])
    p = get_product(product_id)
    if not p:
        await call.answer("المنتج غير متاح.", show_alert=True)
        return
    order_id = create_order(call.from_user.id, product_id, "sham_cash",
                            p["sham_amount"], "awaiting_proof")
    info = get_setting("sham_info", "يرجى التواصل مع المالك.")
    await call.message.answer(
        f"💵 **سلعتك هي: {p['name']}**\\n"
        f"💰 المبلغ المطلوب: **{p['sham_amount']}**\\n"
        f"🧾 رقم الطلب: `{order_id}`\\n\\n"
        f"بيانات التحويل:\\n{info}\\n\\n"
        "بعد التحويل أرسل صورة إثبات الدفع هنا. لا ترسل بيانات بطاقتك أو كلمات المرور.",
        parse_mode="Markdown"
    )
    await call.answer("تم إنشاء طلب شام كاش.")

@dp.message(F.photo)
async def receive_proof(message: Message):
    # Attach proof to the latest unpaid Sham Cash order belonging to this user.
    with db() as con:
        row = con.execute(
            """SELECT * FROM orders WHERE user_id=? AND method='sham_cash'
               AND status='awaiting_proof' ORDER BY created_at DESC LIMIT 1""",
            (message.from_user.id,)
        ).fetchone()
    if not row:
        return
    file_id = message.photo[-1].file_id
    update_order(row["id"], "proof_submitted", proof=file_id)
    caption = (
        f"🧾 إثبات تحويل جديد\\nالطلب: {row['id']}\\n"
        f"المستخدم: {message.from_user.id}\\nالمبلغ: {row['amount']}\\n\\n"
        f"للقبول: /approve {row['id']}\\nللرفض: /reject {row['id']}"
    )
    await bot.send_photo(OWNER_ID, file_id, caption=caption)
    await message.answer("وصل إثبات التحويل إلى المالك للمراجعة. لن يتم اعتماد الطلب قبل الموافقة.")

@dp.callback_query(F.data == "myorders")
async def my_orders(call: CallbackQuery):
    with db() as con:
        rows = con.execute(
            """SELECT o.id,o.method,o.amount,o.status,o.created_at,p.name
               FROM orders o JOIN products p ON p.id=o.product_id
               WHERE o.user_id=? ORDER BY o.created_at DESC LIMIT 10""",
            (call.from_user.id,)
        ).fetchall()
    if not rows:
        await call.answer("ليس لديك طلبات حتى الآن.", show_alert=True)
        return
    lines = ["📦 **آخر طلباتك:**"]
    for r in rows:
        lines.append(f"• `{r['id']}` — {r['name']} — {r['amount']} — {r['status']}")
    await call.message.answer("\\n".join(lines), parse_mode="Markdown")
    await call.answer()

@dp.callback_query(F.data == "rules")
async def rules(call: CallbackQuery):
    await call.message.answer(
        "📋 **الشروط**\\n"
        "• اشترِ المنتجات والخدمات المسموح بها قانونياً فقط.\\n"
        "• لا تشارك كلمات المرور أو رموز التحقق أو بيانات الدفع.\\n"
        "• الدفع عبر شام كاش يحتاج مراجعة يدوية.\\n"
        "• للاستفسار تواصل مع المالك: @MK_WY",
        parse_mode="Markdown"
    )
    await call.answer()

# ------------------------- Owner-only administration -------------------------

@dp.message(Command("admin"))
async def admin(message: Message):
    if not is_owner(message.from_user.id):
        await message.answer("⛔ هذه اللوحة مخصصة للمالك فقط.")
        return
    await message.answer("👑 لوحة تحكم أبو يزن", reply_markup=admin_kb())

@dp.message(Command("addproduct"))
async def add_product(message: Message):
    if not is_owner(message.from_user.id):
        return await message.answer("⛔ غير مصرح.")
    # /addproduct category|name|stars|sham_amount|description
    raw = message.text.partition(" ")[2].strip()
    parts = [x.strip() for x in raw.split("|", 4)]
    if len(parts) < 5:
        return await message.answer(
            "الصيغة:\\n/addproduct القسم|اسم السلعة|سعر النجوم|سعر شام كاش|الوصف\\n"
            "مثال:\\n/addproduct قنوات|تصميم إعلان|20|50000 ل.س|تصميم إعلان لقناة"
        )
    category, name, stars, sham_amount, description = parts
    try:
        stars = int(stars)
        if stars < 1:
            raise ValueError
    except ValueError:
        return await message.answer("سعر النجوم يجب أن يكون عدداً صحيحاً أكبر من صفر.")
    with db() as con:
        con.execute(
            """INSERT INTO products(category,name,description,stars_price,sham_amount,created_at)
               VALUES(?,?,?,?,?,?)""",
            (category, name, description, stars, sham_amount,
             datetime.now(timezone.utc).isoformat())
        )
    await message.answer(f"✅ تمت إضافة السلعة: {name}")

@dp.message(Command("delproduct"))
async def delete_product(message: Message):
    if not is_owner(message.from_user.id):
        return await message.answer("⛔ غير مصرح.")
    try:
        product_id = int(message.text.split(maxsplit=1)[1])
    except (IndexError, ValueError):
        return await message.answer("الاستخدام: /delproduct رقم_المنتج")
    with db() as con:
        cur = con.execute("UPDATE products SET active=0 WHERE id=?", (product_id,))
    await message.answer("✅ تم إخفاء المنتج." if cur.rowcount else "لم يتم العثور على المنتج.")

@dp.message(Command("setpayinfo"))
async def set_pay_info(message: Message):
    if not is_owner(message.from_user.id):
        return await message.answer("⛔ غير مصرح.")
    value = message.text.partition(" ")[2].strip()
    if not value:
        return await message.answer("الاستخدام: /setpayinfo بيانات التحويل وتعليماته")
    set_setting("sham_info", value)
    await message.answer("✅ تم تحديث تعليمات شام كاش.")

@dp.message(Command("approve"))
async def approve(message: Message):
    if not is_owner(message.from_user.id):
        return await message.answer("⛔ غير مصرح.")
    try:
        order_id = message.text.split(maxsplit=1)[1].strip().upper()
    except IndexError:
        return await message.answer("الاستخدام: /approve رقم_الطلب")
    with db() as con:
        row = con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not row or row["method"] != "sham_cash" or row["status"] != "proof_submitted":
        return await message.answer("الطلب غير موجود أو لا ينتظر الموافقة.")
    update_order(order_id, "paid")
    await bot.send_message(row["user_id"], f"✅ تم قبول تحويل شام كاش للطلب {order_id}.")
    await message.answer(f"✅ تم اعتماد الطلب {order_id}.")

@dp.message(Command("reject"))
async def reject(message: Message):
    if not is_owner(message.from_user.id):
        return await message.answer("⛔ غير مصرح.")
    try:
        order_id = message.text.split(maxsplit=1)[1].strip().upper()
    except IndexError:
        return await message.answer("الاستخدام: /reject رقم_الطلب")
    with db() as con:
        row = con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not row or row["method"] != "sham_cash" or row["status"] != "proof_submitted":
        return await message.answer("الطلب غير موجود أو لا ينتظر الموافقة.")
    update_order(order_id, "rejected")
    await bot.send_message(row["user_id"], f"❌ لم يتم قبول إثبات الطلب {order_id}. تواصل مع المالك.")
    await message.answer(f"تم رفض الطلب {order_id}.")

@dp.message(Command("orders"))
async def orders(message: Message):
    if not is_owner(message.from_user.id):
        return await message.answer("⛔ غير مصرح.")
    with db() as con:
        rows = con.execute(
            """SELECT o.id,o.user_id,o.method,o.amount,o.status,p.name
               FROM orders o JOIN products p ON p.id=o.product_id
               ORDER BY o.created_at DESC LIMIT 30"""
        ).fetchall()
    if not rows:
        return await message.answer("لا توجد طلبات.")
    lines = ["🧾 آخر الطلبات:"]
    for r in rows:
        lines.append(
            f"{r['id']} | {r['name']} | user {r['user_id']} | "
            f"{r['method']} | {r['amount']} | {r['status']}"
        )
    await message.answer("\\n".join(lines))

@dp.message(Command("products"))
async def list_products(message: Message):
    if not is_owner(message.from_user.id):
        return await message.answer("⛔ غير مصرح.")
    with db() as con:
        rows = con.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    if not rows:
        return await message.answer("لا توجد منتجات. أضف باستخدام /addproduct")
    lines = ["📦 المنتجات:"]
    for p in rows:
        lines.append(
            f"#{p['id']} | {p['category']} | {p['name']} | ⭐{p['stars_price']} | "
            f"شام: {p['sham_amount']} | {'فعال' if p['active'] else 'مخفي'}"
        )
    await message.answer("\\n".join(lines))

@dp.message(Command("stats"))
async def stats(message: Message):
    if not is_owner(message.from_user.id):
        return await message.answer("⛔ غير مصرح.")
    with db() as con:
        users = con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        total = co
