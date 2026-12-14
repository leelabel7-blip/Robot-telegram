import sqlite3
import os
import datetime
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

if not TOKEN:
    print("Error: BOT_TOKEN not found in .env")
    exit(1)

# --- وب‌سرور کوچک برای Render ---
class DummyHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running")
    def log_message(self, format, *args):
        pass

def run_dummy_server():
    port = int(os.environ.get("PORT", 8080))
    HTTPServer(("0.0.0.0", port), DummyHandler).serve_forever()

# --- دیتابیس ---
def init_db():
    connection = sqlite3.connect("orders.db")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            description TEXT,
            phone TEXT,
            status TEXT DEFAULT 'در انتظار',
            created_at TEXT
        )
    """)
    try:
        connection.execute("ALTER TABLE orders ADD COLUMN status TEXT DEFAULT 'در انتظار'")
    except sqlite3.OperationalError:
        pass
    connection.commit()
    connection.close()

def save_order(user_id, username, description, phone):
    connection = sqlite3.connect("orders.db")
    connection.execute("""
        INSERT INTO orders (user_id, username, description, phone, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (user_id, username, description, phone, datetime.datetime.now().isoformat(timespec="seconds")))
    connection.commit()
    connection.close()

def main_menu():
    keyboard = [
        [KeyboardButton("سفارش تدوین ویدیو 🎬")],
        [KeyboardButton("دریافت خدمات هوش مصنوعی 🤖")],
        [KeyboardButton("درآمد/پرداخت 💰")],
        [KeyboardButton("تماس با پشتیبانی 📞")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("سلام! به ربات خوش آمدید.", reply_markup=main_menu())

async def my_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"شناسه کاربری شما:\n{update.effective_user.id}")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message.text
    user = update.effective_user

    if message == "❌ لغو سفارش":
        context.user_data.clear()
        await update.message.reply_text("سفارش لغو شد.", reply_markup=main_menu())
        return

    if message == "سفارش تدوین ویدیو 🎬":
        context.user_data["step"] = "description"
        await update.message.reply_text("توضیحات سفارش را وارد کنید:", reply_markup=ReplyKeyboardMarkup([["❌ لغو سفارش"]], resize_keyboard=True))
        return

    if context.user_data.get("step") == "description":
        context.user_data["description"] = message
        context.user_data["step"] = "phone"
        await update.message.reply_text("شماره تماس خود را وارد کنید:")
        return

    if context.user_data.get("step") == "phone":
        phone = message.strip()
        if len(phone) < 7:
            await update.message.reply_text("شماره نامعتبر است. دوباره وارد کنید:")
            return

        description = context.user_data.get("description")
        save_order(user.id, user.username or "ناشناس", description, phone)
        
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID, 
                text=f"🔔 سفارش جدید!\n👤 مشتری: {user.username or 'ناشناس'}\n🎬 توضیحات: {description}\n📞 تماس: {phone}",
                parse_mode="Markdown"
            )
        except Exception as e:
            print(f"Error sending to admin: {e}")

        await update.message.reply_text(f"✅ سفارش ثبت شد!\nتوضیحات: {description}\nتماس: {phone}", reply_markup=main_menu())
        context.user_data.clear()
        return

    if message == "دریافت خدمات هوش مصنوعی 🤖":
        answer = "به زودی..."
    elif message == "درآمد/پرداخت 💰":
        answer = "به زودی..."
    elif message == "تماس با پشتیبانی 📞":
        answer = "برای پشتیبانی در تماس باشید."
    else:
        answer = "لطفاً از منو انتخاب کنید."
    
    await update.message.reply_text(answer, reply_markup=main_menu())

async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("⛔ دسترسی غیرمجاز.")
        return

    connection = sqlite3.connect("orders.db")
    orders = connection.execute("SELECT id, description, phone, created_at, status FROM orders ORDER BY id DESC LIMIT 5").fetchall()
    connection.close()

    if not orders:
        await update.message.reply_text("📭 سفارشی ثبت نشده است.")
        return

    await update.message.reply_text("📋 **راهنما:** برای پاسخ به هر سفارش، از دستور زیر استفاده کنید:\n`/reply [شماره سفارش] [متن پیام]`", parse_mode="Markdown")

    for order in orders:
        order_id, desc, phone, created_at, status = order
        text = f"🆔 سفارش: {order_id}\n📝 توضیحات: {desc}\n📞 تماس: {phone}\n📌 وضعیت: **{status}**"
        keyboard = [[
            InlineKeyboardButton("در حال انجام ⏳", callback_data=f"status_{order_id}_در حال انجام"),
            InlineKeyboardButton("انجام شد ✅", callback_data=f"status_{order_id}_انجام شد")
        ]]
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

async def handle_status_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    data = query.data.split("_")
    order_id = data[1]
    new_status = data[2]

    connection = sqlite3.connect("orders.db")
    connection.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, order_id))
    connection.commit()
    connection.close()

    lines = query.message.text.split("\n")
    new_lines = [line for line in lines if not line.startswith("📌 وضعیت:")]
    new_text = "\n".join(new_lines) + f"\n📌 وضعیت: **{new_status}**"
    
    await query.edit_message_text(text=new_text, reply_markup=query.message.reply_markup, parse_mode="Markdown")

async def reply_to_customer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    if len(context.args) < 2:
        await update.message.reply_text("❌ فرمت اشتباه است!\nاستفاده: `/reply [شماره سفارش] [متن پیام]`", parse_mode="Markdown")
        return

    order_id = context.args[0]
    reply_text = " ".join(context.args[1:])

    connection = sqlite3.connect("orders.db")
    result = connection.execute("SELECT user_id FROM orders WHERE id = ?", (order_id,)).fetchone()
    connection.close()

    if not result:
        await update.message.reply_text(f"❌ سفارشی با شماره {order_id} پیدا نشد.")
        return

    customer_id = int(result[0])
    print(f"Attempting to send message to user_id: {customer_id}")

    try:
        await context.bot.send_message(
            chat_id=customer_id,
            text=f"📩 **پیام از پشتیبانی (سفارش {order_id}):**\n\n{reply_text}",
            parse_mode="Markdown"
        )
        await update.message.reply_text(f"✅ پیام شما برای مشتری سفارش {order_id} ارسال شد.")
    except Exception as e:
        print(f"Telegram Error: {e}")
        await update.message.reply_text(f"⚠️ خطای تلگرام در ارسال پیام:\n`{e}`", parse_mode="Markdown")

if __name__ == "__main__":
    init_db()
    threading.Thread(target=run_dummy_server, daemon=True).start()
    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("myid", my_id))
    app.add_handler(CommandHandler("reply", reply_to_customer))
    app.add_handler(CallbackQueryHandler(handle_status_update))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("Bot is running...")
    app.run_polling()
