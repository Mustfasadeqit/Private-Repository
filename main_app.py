import os
import sqlite3
import logging
import io
import pandas as pd
from dotenv import load_dotenv
from threading import Thread
from flask import Flask, render_template, request, send_file
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
import tweepy
from instagrapi import Client

# تحميل الإعدادات
load_dotenv()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
X_BEARER_TOKEN = os.getenv("X_BEARER_TOKEN")
INSTA_USER = os.getenv("INSTA_USER")
INSTA_PASS = os.getenv("INSTA_PASS")

# --- إعداد قاعدة البيانات ---
def init_db():
    with sqlite3.connect('monitoring_bot.db') as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS last_ids (platform TEXT PRIMARY KEY, last_id TEXT)')
        conn.execute('''CREATE TABLE IF NOT EXISTS posts_archive 
                      (id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT, link TEXT, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)''')

def save_post(platform, link, post_id):
    with sqlite3.connect('monitoring_bot.db') as conn:
        conn.execute("INSERT INTO posts_archive (platform, link) VALUES (?, ?)", (platform, link))
        conn.execute("INSERT OR REPLACE INTO last_ids VALUES (?, ?)", (platform, post_id))

def get_last_id(platform):
    with sqlite3.connect('monitoring_bot.db') as conn:
        res = conn.execute("SELECT last_id FROM last_ids WHERE platform=?", (platform,)).fetchone()
        return res[0] if res else None

# --- تطبيق Flask (لوحة التحكم) ---
app = Flask(__name__)

@app.route('/')
def index():
    q = request.args.get('q', '')
    p = request.args.get('platform', 'all')
    conn = sqlite3.connect('monitoring_bot.db')
    conn.row_factory = sqlite3.Row
    query = "SELECT * FROM posts_archive WHERE 1=1"
    params = []
    if q:
        query += " AND link LIKE ?"
        params.append(f'%{q}%')
    if p != 'all':
        query += " AND platform = ?"
        params.append(p)
    query += " ORDER BY timestamp DESC"
    posts = conn.execute(query, params).fetchall()
    status = conn.execute("SELECT MAX(timestamp) FROM posts_archive").fetchone()[0]
    conn.close()
    return render_template('index.html', posts=posts, search_query=q, current_platform=p, status=status)

@app.route('/export')
def export():
    conn = sqlite3.connect('monitoring_bot.db')
    df = pd.read_sql_query("SELECT * FROM posts_archive", conn)
    conn.close()
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False)
    output.seek(0)
    return send_file(output, download_name="archive.xlsx", as_attachment=True)

# --- منطق البوت (Telegram) ---
async def monitor_task(context: ContextTypes.DEFAULT_TYPE):
    # مثال لفحص X
    try:
        client = tweepy.Client(bearer_token=X_BEARER_TOKEN)
        # استبدل بـ ID الحساب المطلوب
        tweets = client.get_users_tweets(id="12", max_results=5) 
        if tweets.data:
            latest = tweets.data[0]
            if str(latest.id) != get_last_id('x'):
                link = f"https://twitter.com/user/status/{latest.id}"
                await context.bot.send_message(context.job.chat_id, f"🐦 X جديد: {link}")
                save_post('x', link, str(latest.id))
    except Exception as e: logging.error(f"X Error: {e}")

async def start(update, context):
    await update.message.reply_text("تم التفعيل! استخدم /run للمراقبة.")

async def run_bot(update, context):
    context.job_queue.run_repeating(monitor_task, interval=900, first=10, chat_id=update.effective_chat.id)
    await update.message.reply_text("✅ بدأت المراقبة.")

def run_flask():
    app.run(host='0.0.0.0', port=5000, use_reloader=False)

if __name__ == '__main__':
    init_db()
    # تشغيل Flask في خيط منفصل
    Thread(target=run_flask).start()
    # تشغيل البوت
    application = Application.builder().token(TELEGRAM_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("run", run_bot))
    application.run_polling()
