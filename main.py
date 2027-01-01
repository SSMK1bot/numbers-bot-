
import os
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from decimal import Decimal, InvalidOperation

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters
)

SUPPORT = "https://t.me/username"

balances = {}
pending_requests = {}


# SERVER
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


threading.Thread(
    target=lambda: HTTPServer(
        ("0.0.0.0", int(os.getenv("PORT", 10000))), H
    ).serve_forever(),
    daemon=True
).start()


# MAIN MENU
def menu():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📱 الأرقام", callback_data="numbers"),
            InlineKeyboardButton("📢 القنوات", callback_data="channels")
        ],
        [
            InlineKeyboardButton("⭐ شحن نجوم + TON", callback_data="charge")
        ],
        [
            InlineKeyboardButton("💳 شحن الرصيد", callback_data="topup"),
            InlineKeyboardButton("💸 تحويل رصيد", callback_data="transfer")
        ],
        [
            InlineKeyboardButton("💰 رصيدي", callback_data="balance"),
            InlineKeyboardButton("👤 حسابي", callback_data="account")
        ],
        [
            InlineKeyboardButton("📋 الشروط", callback_data="rules")
        ],
        [
            InlineKeyboardButton("🛠️ الدعم الفني", url=SUPPORT)
        ]
    ])


def back():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 رجوع", callback_data="home")]
    ])


# NUMBERS CATEGORIES
def numbers_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🟡 حسابات قديمة", callback_data="number_old")],
        [InlineKeyboardButton("🟢 حسابات جديدة", callback_data="number_new")],
        [InlineKeyboardButton("⭐ حسابات مميزة", callback_data="number_special")],
        [InlineKeyboardButton("⚫ ملكيات قديمة", callback_data="number_ownership")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="home")]
    ])


# CHANNEL CATEGORIES
def channels_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🟡 قنوات قديمة", callback_data="channel_old")],
        [InlineKeyboardButton("🟢 قنوات جديدة", callback_data="channel_new")],
        [InlineKeyboardButton("⭐ قنوات مميزة", callback_data="channel_special")],
        [InlineKeyboardButton("✅ قنوات موثقة", callback_data="channel_verified")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="home")]
    ])


# PAYMENT MENU
def payment_menu():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💵 دفع آسيا", callback_data="pay_asia"),
            InlineKeyboardButton("⭐ دفع نجوم", callback_data="pay_stars")
        ],
        [
            InlineKeyboardButton("💎 عملات رقمية", callback_data="pay_crypto")
        ],
        [
            InlineKeyboardButton("🔙 رجوع", callback_data="home")
        ]
    ])


# START
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user

    balances.setdefault(u.id, Decimal("0.00"))

    await update.message.reply_text(
        f"🌟 أهلاً بك {u.first_name}\n\n"
        f"🆔 معرفك: {u.id}\n"
        f"💰 رصيدك: {balances[u.id]:.2f}$\n\n"
        "اختر من القائمة:",
        reply_markup=menu()
    )


# BUTTONS
async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    u = q.from_user
    balances.setdefault(u.id, Decimal("0.00"))
    bal = balances[u.id]

    data = q.data

    if data == "home":
        context.user_data.clear()
        await q.edit_message_text(
            "🌟 القائمة الرئيسية\n\nاختر القسم المطلوب:",
            reply_markup=menu()
        )

    elif data == "numbers":
        await q.edit_message_text(
            "📱 قسم الأرقام\n━━━━━━━━━━━━━━\n\nاختر القسم:",
            reply_markup=numbers_menu()
        )

    elif data == "channels":
        await q.edit_message_text(
            "📢 قسم القنوات\n━━━━━━━━━━━━━━\n\nاختر القسم:",
            reply_markup=channels_menu()
        )

    elif data.startswith("number_"):
        names = {
            "number_old": "🟡 حسابات قديمة",
            "number_new": "🟢 حسابات جديدة",
            "number_special": "⭐ حسابات مميزة",
            "number_ownership": "⚫ ملكيات قديمة"
        }

        await q.edit_message_text(
            f"{names[data]}\n━━━━━━━━━━━━━━\n\n"
            "لا توجد منتجات متاحة حالياً.",
            reply_markup=back()
        )

    elif data.startswith("channel_"):
        names = {
            "channel_old": "🟡 قنوات قديمة",
            "channel_new": "🟢 قنوات جديدة",
            "channel_special": "⭐ قنوات مميزة",
            "channel_verified": "✅ قنوات موثقة"
        }

        await q.edit_message_text(
            f"{names[data]}\n━━━━━━━━━━━━━━\n\n"
            "لا توجد منتجات متاحة حالياً.",
            reply_markup=back()
        )

    elif data in ("charge", "topup"):
        await q.edit_message_text(
            "💳 شحن الرصيد\n\nاختر طريقة الدفع:",
            reply_markup=payment_menu()
        )

    elif data in ("pay_asia", "pay_stars", "pay_crypto"):
        context.user_data["awaiting"] = data

        methods = {
            "pay_asia": "💵 دفع آسيا",
            "pay_stars": "⭐ دفع نجوم",
            "pay_crypto": "💎 عملات رقمية"
        }

        await q.edit_message_text(
            f"{methods[data]}\n\nأرسل المبلغ المطلوب:",
            reply_markup=back()
        )

    elif data == "transfer":
        context.user_data.clear()
        context.user_data["awaiting"] = "transfer_id"

        await q.edit_message_text(
            "💸 تحويل رصيد بين المستخدمين\n"
            "━━━━━━━━━━━━━━\n\n"
            f"💰 رصيدك الحالي: {bal:.2f}$\n"
            "💱 العمولة: 0.01$\n\n"
            "أرسل آيدي المستلم:",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ إلغاء", callback_data="home")]
            ])
        )

    elif data == "balance":
        await q.edit_message_text(
            f"💰 رصيدك الحالي: {bal:.2f}$",
            reply_markup=back()
        )

    elif data == "account":
        await q.edit_message_text(
            "👤 حسابي\n━━━━━━━━━━━━━━\n\n"
            f"الاسم: {u.first_name}\n"
            f"الآيدي: {u.id}\n"
            f"الرصيد: {bal:.2f}$",
            reply_markup=back()
        )

    elif data == "rules":
        await q.edit_message_text(
            "📋 شروط الاستخدام\n\n"
            "1- الالتزام بالقوانين.\n"
            "2- عدم استخدام الخدمات بشكل مخالف.\n"
            "3- التواصل مع الدعم عند وجود مشكلة.\n"
            "4- عدم مشاركة بياناتك الخاصة.",
            reply_markup=back()
        )


# MESSAGES
async def messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mode = context.user_data.get("awaiting")

    if not mode:
        return

    value = update.message.text.strip()
    uid = update.effective_user.id

    if mode == "transfer_id":
        if not value.isdigit():
            await update.message.reply_text("❌ أرسل آيدي صحيح.")
            return

        if int(value) == uid:
            await update.message.reply_text("❌ لا يمكنك تحويل الرصيد لنفسك.")
            return

        context.user_data["transfer_to"] = value
        context.user_data["awaiting"] = "transfer_amount"

        await update.message.reply_text("💰 أرسل مبلغ التحويل:")

    elif mode == "transfer_amount":
        try:
            amount = Decimal(value)
            if not amount.is_finite() or amount <= 0:
                raise InvalidOperation
        except InvalidOperation:
            await update.message.reply_text("❌ المبلغ غير صحيح.")
            return

        if amount < 5:
            await update.message.reply_text("❌ الحد الأدنى للتحويل 5$.")
            return

        if balances.get(uid, Decimal("0")) < amount + Decimal("0.01"):
            await update.message.reply_text("❌ رصيدك غير كافٍ.")
            return

        recipient = context.user_data["transfer_to"]
        context.user_data.clear()

        await update.message.reply_text(
            "✅ تم استلام طلب التحويل للمراجعة.\n\n"
            f"🆔 المستلم: {recipient}\n"
            f"💰 المبلغ: {amount:.2f}$\n"
            "💱 العمولة: 0.01$",
            reply_markup=menu()
        )

    elif mode in ("pay_asia", "pay_stars", "pay_crypto"):
        try:
            amount = Decimal(value)
            if not amount.is_finite() or amount <= 0:
                raise InvalidOperation
        except InvalidOperation:
            await update.message.reply_text("❌ أدخل مبلغاً صحيحاً.")
            return

        context.user_data.clear()

        await update.message.reply_text(
            "✅ تم استلام طلب الشحن.\n\n"
            f"💰 المبلغ: {amount}\n"
            "🛠️ يرجى التواصل مع الدعم لإتمام الدفع.",
            reply_markup=menu()
        )


# APPLICATION
token = os.getenv("BOT_TOKEN")

if not token:
    raise RuntimeError("BOT_TOKEN غير موجود في إعدادات البيئة")

app = Application.builder().token(token).build()

app.add_handler(CommandHandler("start", start))
app.add_handler(CallbackQueryHandler(buttons))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, messages))

app.run_polling()
