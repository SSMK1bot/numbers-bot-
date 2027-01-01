import asyncio
import logging
import os
import sqlite3
import uuid
import shutil
import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    LabeledPrice, PreCheckoutQuery, ReplyKeyboardMarkup, KeyboardButton
)
from aiogram.exceptions import TelegramBadRequest

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = 998347915
OWNER_USERNAME = "@MK_WY"
TONCENTER_API_KEY = os.getenv("TONCENTER_API_KEY", "").strip()
TON_POLL_SECONDS = int(os.getenv("TON_POLL_SECONDS", "20"))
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
            ton_price TEXT NOT NULL DEFAULT '0',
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
        # Safe migration for databases created by earlier bot versions.
        product_columns = [r["name"] for r in con.execute("PRAGMA table_info(products)").fetchall()]
        if "ton_price" not in product_columns:
            con.execute("ALTER TABLE products ADD COLUMN ton_price TEXT NOT NULL DEFAULT '0'")
        con.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",
            ("sham_info", "يرجى التواصل مع المالك للحصول على بيانات التحويل.")
        )
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", ("ton_wallet", ""))
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", ("ton_enabled", "1"))
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", ("stars_enabled", "1"))
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", ("sham_enabled", "1"))
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", ("proof_channel", ""))
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", ("updates_channel", ""))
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

def channel_chat_target(value: str):
    value = (value or "").strip()
    if value.startswith("https://t.me/"):
        return "@" + value.rstrip("/").split("/")[-1]
    return value

def channel_join_url(value: str):
    value = (value or "").strip()
    if not value:
        return ""
    if value.startswith(("https://t.me/", "http://t.me/")):
        return value
    if value.startswith("@"): 
        return "https://t.me/" + value[1:]
    return ""  # Private channel IDs need a public invite link to show users.

async def publish_paid_proof(order_id: str, method: str, amount: str):
    channel = channel_chat_target(get_setting("proof_channel", ""))
    if not channel:
        return
    try:
        await bot.send_message(
            channel,
            f"✅ إثبات دفع مكتمل\n🧾 الطلب: {order_id}\n💳 الطريقة: {method}\n💰 المبلغ: {amount}\n\nشكراً لثقتكم ببوت أبو يزن ❤️"
        )
    except Exception:
        log.exception("Could not publish paid proof to configured channel")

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
    proof_url = channel_join_url(get_setting("proof_channel", ""))
    updates_url = channel_join_url(get_setting("updates_channel", ""))
    channel_row = []
    if proof_url:
        channel_row.append(InlineKeyboardButton(text="🧾 قناة إثباتات الدفع", url=proof_url))
    if updates_url:
        channel_row.append(InlineKeyboardButton(text="📢 قناة التحديثات", url=updates_url))
    if channel_row:
        rows.append(channel_row)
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
    row = []
    if get_setting("stars_enabled", "1") == "1":
        row.append(InlineKeyboardButton(text="⭐ الدفع عبر النجوم", callback_data=f"pay:stars:{product_id}"))
    if get_setting("sham_enabled", "1") == "1":
        row.append(InlineKeyboardButton(text="💵 الدفع عبر شام كاش", callback_data=f"pay:sham:{product_id}"))
    if get_setting("ton_enabled", "1") == "1":
        row.append(InlineKeyboardButton(text="💎 الدفع عبر TON", callback_data=f"pay:ton:{product_id}"))
    rows = [row[i:i+2] for i in range(0, len(row), 2)]
    rows.append([InlineKeyboardButton(text="⬅️ رجوع", callback_data="home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def admin_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 الإحصائيات", callback_data="admin:stats"),
         InlineKeyboardButton(text="📦 المنتجات", callback_data="admin:products")],
        [InlineKeyboardButton(text="🧾 الطلبات المعلقة", callback_data="admin:pending"),
         InlineKeyboardButton(text="💾 نسخة احتياطية", callback_data="admin:backup")],
        [InlineKeyboardButton(text="💳 إعدادات الدفع", callback_data="admin:payinfo")],
        [InlineKeyboardButton(text="⚙️ إعدادات البوت", callback_data="admin:settings")]
    ])

# ------------------------- Buyer flow -------------------------

def start_reply_kb():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="🏠 البداية"), KeyboardButton(text="📦 طلباتي")]],
        resize_keyboard=True
    )

@dp.message(CommandStart())
async def start(message: Message):
    register_user(message.from_user)
    welcome = get_setting("welcome", "مرحباً بك في بوت أبو يزن 🛍️")
    await message.answer(welcome, reply_markup=start_reply_kb())
    await message.answer("اختر القسم الذي تريد تصفحه:", reply_markup=main_kb())

@dp.message(F.text == "🏠 البداية")
async def start_button(message: Message):
    await start(message)

@dp.message(F.text == "📦 طلباتي")
async def orders_button(message: Message):
    await message.answer("لعرض طلباتك اضغط زر 📦 طلباتي في القائمة الرئيسية.", reply_markup=main_kb())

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

@dp.callback_query(F.data.startswith("pay:ton:"))
async def pay_ton(call: CallbackQuery):
    product_id = int(call.data.rsplit(":", 1)[1])
    p = get_product(product_id)
    wallet = get_setting("ton_wallet", "").strip()
    if not p or get_setting("ton_enabled", "1") != "1":
        await call.answer("الدفع عبر TON غير متاح حالياً.", show_alert=True)
        return
    try:
        ton_amount = float(p["ton_price"])
        if not wallet or ton_amount <= 0:
            raise ValueError
    except (TypeError, ValueError):
        await call.answer("لم يضبط المالك سعر TON أو عنوان المحفظة لهذا المنتج.", show_alert=True)
        return
    order_id = create_order(call.from_user.id, product_id, "ton", f"{ton_amount:.9f}", "awaiting_ton")
    await call.message.answer(
        f"💎 طلب دفع TON\nرقم الطلب: {order_id}\nالمبلغ: {ton_amount:.9f} TON\n\n"
        f"عنوان المحفظة: `{wallet}`\n\n"
        f"أرسل المبلغ أعلاه إلى العنوان، واكتب رقم الطلب **{order_id}** في خانة Comment / Memo للتحويل.\n"
        "سيتم التحقق تلقائياً من الشبكة عند وصول التحويل. لا ترسل إلى عنوان مختلف.",
        parse_mode="Markdown"
    )
    await call.answer("تم إنشاء طلب TON.")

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
    await publish_paid_proof(order_id, "نجوم تيليجرام", f"{payment.total_amount} نجمة")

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

# ------------------------- TON automatic payment verification -------------------------
def toncenter_transactions(address):
    query = urllib.parse.urlencode({"address": address, "limit": 100, "archival": "true"})
    url = "https://toncenter.com/api/v2/getTransactions?" + query.replace("+", "%20")
    headers = {"X-API-Key": TONCENTER_API_KEY} if TONCENTER_API_KEY else {}
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))

async def check_ton_payments():
    while True:
        try:
            wallet = get_setting("ton_wallet", "").strip()
            if wallet and TONCENTER_API_KEY:
                with db() as con:
                    pending = con.execute(
                        "SELECT id,user_id,amount FROM orders WHERE method='ton' AND status='awaiting_ton'"
                    ).f
