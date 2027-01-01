import os, threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters

SUPPORT = "https://t.me/username"
balances = {}

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *a): pass

threading.Thread(target=lambda: HTTPServer(("0.0.0.0", int(os.getenv("PORT", 10000))), H).serve_forever(), daemon=True).start()

def menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛍️ المنتجات", callback_data="products"), InlineKeyboardButton("⭐ شحن نجوم + TON", callback_data="charge")],
        [InlineKeyboardButton("💳 شحن الرصيد", callback_data="topup"), InlineKeyboardButton("💸 تحويل رصيد", callback_data="transfer")],
        [InlineKeyboardButton("💰 رصيدي", callback_data="balance"), InlineKeyboardButton("👤 حسابي", callback_data="account")],
        [InlineKeyboardButton("🛠️ الدعم الفني", url=SUPPORT)],
    ])

def back():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="home")]])

async def start(update: Update, context):
    await update.message.reply_text(f"أهلاً فيك {update.effective_user.first_name} 👋\n\nاختر من القائمة:", reply_markup=menu())

async def buttons(update: Update, context):
    q = update.callback_query
    await q.answer()
    u = q.from_user
    bal = balances.get(u.id, 0.00)

    if q.data == "home":
        context.user_data.clear()
        await q.edit_message_text("اختر من القائمة:", reply_markup=menu())
    elif q.data == "products":
        await q.edit_message_text("🛍️ المنتجات\n━━━━━━━━━━━━━━━━━━\n\n😴 لا يوجد منتجات في هذا القسم الآن", reply_markup=back())
    elif q.data == "charge":
        await q.edit_message_text("⭐ شحن نجوم + TON\n━━━━━━━━━━━━━━━━━━\n\nاختر نوع الشحن:", reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("⭐ نجوم", callback_data="topup_stars"), InlineKeyboardButton("💎 TON", callback_data="topup_crypto")],
            [InlineKeyboardButton("🔙 رجوع", callback_data="home")]]))
    elif q.data == "topup":
        await q.edit_message_text("💳 شحن الرصيد\n━━━━━━━━━━━━━━━━━━\n\nاختر طريقة الدفع:", reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("⭐ دفع نجوم", callback_data="topup_stars"), InlineKeyboardButton("$ دفع اسيا", callback_data="topup_usdt")],
            [InlineKeyboardButton("💎 دفع عملات رقمية", callback_data="topup_crypto")],
            [InlineKeyboardButton("🔙 رجوع", callback_data="home")]]))
    elif q.data in ("topup_stars", "topup_usdt", "topup_crypto"):
        context.user_data["awaiting"] = q.data
        await q.edit_message_text("أرسل المبلغ المراد شحنه:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ إلغاء", callback_data="home")]]))
    elif q.data == "transfer":
        context.user_data["awaiting"] = "transfer_id"
        await q.edit_message_text(f"💸 تحويل رصيد بين المستخدمين\n━━━━━━━━━━━━━━━━━━\n\n💰 رصيدك الحالي: {bal:.2f}\n💱 عمولة التحويل: 0.01 رصيد\n\nأرسل الآن آيدي المستخدم المراد التحويل إليه:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ إلغاء", callback_data="home")]]))
    elif q.data == "balance":
        await q.edit_message_text(f"💰 رصيدك الحالي: {bal:.2f}$", reply_markup=back())
    elif q.data == "account":
        await q.edit_message_text(f"👤 حسابي\n━━━━━━━━━━━━━━━━━━\n\nالاسم: {u.first_name}\nالآيدي: {u.id}\nالرصيد: {bal:.2f}$", reply_markup=back())

async def messages(update: Update, context):
    mode = context.user_data.get("awaiting")
    if not mode:
        return
    text = update.message.text.strip()
    if mode == "transfer_id":
        context.user_data["transfer_to"] = text
        context.user_data["awaiting"] = "transfer_amount"
        await update.message.reply_text("أرسل المبلغ المراد تحويله:")
    elif mode == "transfer_amount":
        context.user_data.clear()
        await update.message.reply_text(f"✅ تم استلام طلب تحويل {text} رصيد إلى {context.user_data.get('transfer_to','')}", reply_markup=menu())
    else:
        context.user_data.clear()
        await update.message.reply_text(f"✅ تم استلام طلب شحن بمبلغ {text}\nتواصل مع الدعم الفني لإتمام الدفع.", reply_markup=menu())

app = Application.builder().token(os.getenv("BOT_TOKEN")).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CallbackQueryHandler(buttons))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, messages))
app.run_polling()
