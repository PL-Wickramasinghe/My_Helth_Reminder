import logging
import sqlite3
import datetime
import pytz
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes, ConversationHandler

# 1. Logging
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# 2. Database එක සැකසීම
def init_db():
    conn = sqlite3.connect('health_bot.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS reminders
                 (user_id INTEGER, med_name TEXT, time TEXT, duration INTEGER)''')
    conn.commit()
    conn.close()

# පියවරයන් (States)
NAME, TIME, DURATION = range(3)

# --- Functions ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("➕ බෙහෙතක් එක් කරන්න", callback_data='add')],
        [InlineKeyboardButton("📋 මගේ ලැයිස්තුව", callback_data='list')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    msg = "⚕️ **ආයුබෝවන්! ඔබේ සෞඛ්‍ය සහකරු ක්‍රියාත්මකයි.**\n\nබෙහෙතක් ඇතුළත් කිරීමට පහත බොත්තම ඔබන්න."
    
    if update.message:
        await update.message.reply_text(msg, reply_markup=reply_markup, parse_mode='Markdown')
    else:
        await update.callback_query.edit_message_text(msg, reply_markup=reply_markup, parse_mode='Markdown')
    return ConversationHandler.END

async def add_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data='start_over')]]
    await query.edit_message_text("💊 බෙහෙතේ නම සඳහන් කරන්න:", reply_markup=InlineKeyboardMarkup(keyboard))
    return NAME

async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['name'] = update.message.text
    keyboard = [
        [InlineKeyboardButton("⬅️ Back", callback_data='add')],
        [InlineKeyboardButton("❌ Cancel", callback_data='start_over')]
    ]
    await update.message.reply_text(
        "⏰ වෙලාව සඳහන් කරන්න (උදා: 08:30 හෝ 21.15):", 
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return TIME

async def get_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw_time = update.message.text.replace('.', ':').replace(' ', '').strip()
    try:
        valid_time = datetime.datetime.strptime(raw_time, "%H:%M")
        context.user_data['time'] = valid_time.strftime("%H:%M")
        
        keyboard = [
            [InlineKeyboardButton("දින 3", callback_data='dur_3'), InlineKeyboardButton("දින 5", callback_data='dur_5')],
            [InlineKeyboardButton("මාස 1 (දින 30)", callback_data='dur_30')],
            [InlineKeyboardButton("⬅️ Back", callback_data='back_to_name')]
        ]
        await update.message.reply_text(
            "📅 කොපමණ කාලයක් මේ බෙහෙත ගන්නවාද?", 
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return DURATION
    except ValueError:
        await update.message.reply_text("❌ වැරදි වෙලාවක්! කරුණාකර '08:30' හෝ '20:15' ලෙස නැවත ඇතුළත් කරන්න:")
        return TIME

async def send_reminder(context: ContextTypes.DEFAULT_TYPE):
    job = context.job
    await context.bot.send_message(
        chat_id=job.chat_id, 
        text=f"🔔 💊 **මතක් කිරීම!**\n\nදැන් ඔබේ **{job.data}** බෙහෙත ගන්න වෙලාව හරි.",
        parse_mode='Markdown'
    )

async def save_med(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    # Back button එකක්ද බැලීම
    if query.data == 'back_to_name':
        await query.edit_message_text("💊 බෙහෙතේ නම සඳහන් කරන්න:")
        return NAME

    # දත්ත ලබා ගැනීම
    duration = int(query.data.split('_')[1])
    user_id = query.from_user.id
    name = context.user_data.get('name', 'බෙහෙත')
    time_str = context.user_data.get('time', '00:00')

    # Reminder Schedule කිරීම
    s_time = datetime.datetime.strptime(time_str, "%H:%M")
    tz = pytz.timezone('Asia/Colombo')
    job_name = f"{user_id}_{name}_{time_str}"
    
    # Duplicate jobs අයින් කිරීම
    for job in context.job_queue.get_jobs_by_name(job_name):
        job.schedule_removal()

    context.job_queue.run_daily(
        send_reminder, 
        time=datetime.time(hour=s_time.hour, minute=s_time.minute, tzinfo=tz),
        data=name, chat_id=user_id, name=job_name
    )

    # Database save
    conn = sqlite3.connect('health_bot.db')
    c = conn.cursor()
    c.execute("INSERT INTO reminders (user_id, med_name, time, duration) VALUES (?, ?, ?, ?)", (user_id, name, time_str, duration))
    conn.commit()
    conn.close()

    # ✅ අවසාන Greeting Message එක
    greeting = (
        f"✅ **සියල්ල සූදානම්!**\n\n"
        f"මම ඔබේ **{name}** බෙහෙත දිනපතාම **{time_str}** ට මතක් කරන්නම්. "
        f"මෙය දින {duration} ක් යනතුරු ක්‍රියාත්මක වේ.\n\n"
        f"ඔබට ඉක්මන් සුවය පතමි! 🙏✨"
    )
    
    await query.edit_message_text(greeting, parse_mode='Markdown')
    return ConversationHandler.END

async def view_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    conn = sqlite3.connect('health_bot.db')
    c = conn.cursor()
    c.execute("SELECT med_name, time FROM reminders WHERE user_id=?", (query.from_user.id,))
    rows = c.fetchall()
    conn.close()

    msg = "📋 **ඔබේ බෙහෙත් ලැයිස්තුව:**\n" + ("\n".join([f"💊 {r[0]} - {r[1]}" for r in rows]) if rows else "\nතවමත් බෙහෙත් ඇතුළත් කර නැත.")
    await query.edit_message_text(msg, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data='start_over')]]), parse_mode='Markdown')

def main():
    init_db()
    TOKEN = "7822919752:AAEDnjfFaRycp-7wI7MlqP8Oh3ZueZA7U0E" # <--- අනිවාර්යයෙන්ම ටෝකන් එක දාන්න
    
    app = Application.builder().token(TOKEN).build()

    conv_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(add_start, pattern='^add$')],
        states={
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
            TIME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_time)],
            DURATION: [CallbackQueryHandler(save_med, pattern='^(dur_|back_to_name)')],
        },
        fallbacks=[CallbackQueryHandler(start, pattern='^start_over$')],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(conv_handler)
    app.add_handler(CallbackQueryHandler(view_list, pattern='^list$'))
    app.add_handler(CallbackQueryHandler(start, pattern='^start_over$'))
    app.add_handler(CallbackQueryHandler(add_start, pattern='^add$'))

    print("--- Health Bot සාර්ථකව පණ ගැන්වුණා! ---")
    app.run_polling()

if __name__ == '__main__':
    main()