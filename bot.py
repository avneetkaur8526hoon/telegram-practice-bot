# bot.py
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes
import sqlite3
from datetime import datetime, timedelta
import asyncio
from collections import defaultdict
from datetime import date, timedelta

# ====== REPLACE THIS WITH YOUR NEW BOT TOKEN ======
TOKEN = "8531160551:AAHMsEKq85dFLvAUlc7l-QfT54jCGNKzmA4"

# Fixed subjects
SUBJECTS = ["physics", "chemistry", "biology"]

# ====== DATABASE SETUP ======
conn = sqlite3.connect("practice.db", check_same_thread=False)
cur = conn.cursor()

cur.execute("""
CREATE TABLE IF NOT EXISTS logs (
    user_id INTEGER,
    username TEXT,
    subject TEXT,
    questions INTEGER,
    date TEXT
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS streaks (
    user_id INTEGER PRIMARY KEY,
    current_streak INTEGER,
    last_log_date TEXT
)
""")
conn.commit()

# ====== HELPER FUNCTIONS ======
def today():
    return datetime.now().strftime("%Y-%m-%d")

def week_start():
    return (datetime.now() - timedelta(days=datetime.now().weekday())).strftime("%Y-%m-%d")

# ====== COMMANDS ======
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Practice Bot is now ACTIVE ✅\nLog your work. Track consistency.\nUse /help to see commands."
    )
    print(f"Start triggered by {update.effective_user.username}")

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Simple version first, no DB
    await update.message.reply_text(
        "/log <subject> <questions> - Log your practice\n"
        "/me - Check your stats and streak\n"
        "/leaderboard today - Today's leaderboard\n"
        "/leaderboard week - Weekly leaderboard\n"
        "/weekly_summary - Weekly summary"
    )
    print(f"Help triggered by {update.effective_user.username}")

# -------- /log command --------
async def log(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) != 2:
        await update.message.reply_text(
            "Incorrect format.\nUse: /log physics 50"
        )
        return

    subject = context.args[0].lower()
    try:
        questions = int(context.args[1])
    except ValueError:
        await update.message.reply_text("Number of questions must be an integer.")
        return


    user = update.effective_user

    # Async-safe DB insert
    def db_log():
        cur.execute(
            "INSERT INTO logs VALUES (?, ?, ?, ?, ?)",
            (user.id, user.username, subject, questions, today())
        )

        # Streak logic
        cur.execute("SELECT current_streak, last_log_date FROM streaks WHERE user_id=?", (user.id,))
        row = cur.fetchone()
        if row:
            streak, last_date = row
            yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
            if last_date == today():
                pass
            elif last_date == yesterday:
                streak += 1
            else:
                streak = 1
            cur.execute(
                "UPDATE streaks SET current_streak=?, last_log_date=? WHERE user_id=?",
                (streak, today(), user.id)
            )
        else:
            cur.execute(
                "INSERT INTO streaks VALUES (?, ?, ?)",
                (user.id, 1, today())
            )
        conn.commit()

        return True

    await asyncio.get_running_loop().run_in_executor(None, db_log)
    await update.message.reply_text(
        f"Logged: {subject.capitalize()} – {questions} questions ✅\nConsistency > Motivation."
    )
    print(f"{user.username} logged {questions} questions in {subject}")

# -------- /undo command (delete last log) --------
async def undo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    def db_undo():
        # last log nikalo
        cur.execute("""
            SELECT rowid, subject, questions, date
            FROM logs
            WHERE user_id=?
            ORDER BY rowid DESC
            LIMIT 1
        """, (user.id,))

        row = cur.fetchone()

        if not row:
            return None

        rowid, subject, questions, log_date = row

        # delete last log
        cur.execute("DELETE FROM logs WHERE rowid=?", (rowid,))
        conn.commit()

        return subject, questions, log_date

    result = await asyncio.get_running_loop().run_in_executor(None, db_undo)

    if not result:
        await update.message.reply_text("Nothing to undo. Start working first.")
        return

    subject, questions, log_date = result

    await update.message.reply_text(
        f"❌ Last entry removed:\n"
        f"{subject.capitalize()} – {questions} questions ({log_date})\n"
        f"Accuracy matters."
    )


# -------- /me command --------
async def me(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    def db_stats():
        cur.execute("""
        SELECT subject, SUM(questions) FROM logs
        WHERE user_id=?
        GROUP BY subject
        """, (user.id,))
        rows = cur.fetchall()

        cur.execute("SELECT current_streak FROM streaks WHERE user_id=?", (user.id,))
        streak_row = cur.fetchone()
        streak = streak_row[0] if streak_row else 0

        return rows, streak

    rows, streak = await asyncio.get_running_loop().run_in_executor(None, db_stats)

    total = 0
    msg = "📊 Your Stats 📊\n"
    for r in rows:
        msg += f"{r[0].capitalize()}: {r[1]} questions\n"
        total += r[1]
    msg += f"Total: {total}\nCurrent Streak: {streak} days\nDiscipline > Motivation."

    await update.message.reply_text(msg)
    print(f"{user.username} checked stats")

# -------- /leaderboard command --------
# -------- /leaderboard command (DAILY & WEEKLY SEPARATE) --------
async def leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if not context.args:
        await update.message.reply_text("Use: /leaderboard today OR /leaderboard week")
        return

    mode = context.args[0].lower()

    def db_leaderboard():
        if mode == "today":
            date_filter = today()
            title = "🔥 DAILY LEADERBOARD (Today) 🔥"
            cur.execute("""
                SELECT username, subject, SUM(questions)
                FROM logs
                WHERE date = ?
                GROUP BY user_id, subject
            """, (date_filter,))

        elif mode == "week":
            ws = week_start()
            title = "🔥 WEEKLY LEADERBOARD (Mon–Sun) 🔥"
            cur.execute("""
                SELECT username, subject, SUM(questions)
                FROM logs
                WHERE date >= ?
                GROUP BY user_id, subject
            """, (ws,))

        else:
            return None, "Invalid"

        rows = cur.fetchall()
        return rows, title

    rows, title = await asyncio.get_running_loop().run_in_executor(None, db_leaderboard)

    if not rows:
        await update.message.reply_text("No data. No work done.")
        return

    users = defaultdict(lambda: {
        "physics": 0,
        "chemistry": 0,
        "biology": 0
    })

    for username, subject, total in rows:
        if subject in users[username]:
            users[username][subject] = total

    sorted_users = sorted(
        users.items(),
        key=lambda x: sum(x[1].values()),
        reverse=True
    )

    msg = f"{title}\n\n"

    for i, (username, subjects) in enumerate(sorted_users[:7], start=1):
        total = sum(subjects.values())
        msg += (
            f"{i}. 👤 {username}\n"
            f"   Physics: {subjects['physics']}\n"
            f"   Chemistry: {subjects['chemistry']}\n"
            f"   Biology: {subjects['biology']}\n"
            f"   Total: {total}\n\n"
        )

    await update.message.reply_text(msg)
      

# -------- /weekly_summary command --------
async def weekly_summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
    def db_summary():
        ws = week_start()
        cur.execute("""
        SELECT username, SUM(questions) FROM logs
        WHERE date>=?
        GROUP BY user_id
        ORDER BY SUM(questions) DESC
        """, (ws,))
        rows = cur.fetchall()

        total_questions = sum(r[1] for r in rows)

        # Longest streak
        cur.execute("SELECT user_id, current_streak FROM streaks ORDER BY current_streak DESC LIMIT 1")
        streak_row = cur.fetchone()
        longest_user = ""
        streak_count = 0
        if streak_row:
            streak_count = streak_row[1]
            cur.execute("SELECT username FROM logs WHERE user_id=? LIMIT 1", (streak_row[0],))
            res = cur.fetchone()
            if res:
                longest_user = res[0]

        return rows, total_questions, longest_user, streak_count

    rows, total_questions, longest_user, streak_count = await asyncio.get_running_loop().run_in_executor(None, db_summary)

    if not rows:
        await update.message.reply_text("No data this week.")
        return

    msg = f"📅 Weekly Summary 📅\nTotal Questions: {total_questions}\nTop 5:\n"
    for i, r in enumerate(rows[:5], start=1):
        msg += f"{i}. {r[0]} – {r[1]}\n"
    msg += f"Longest Streak: {longest_user} – {streak_count} days"

    await update.message.reply_text(msg)
    print(f"Weekly summary checked by {update.effective_user.username}")

# ====== BOT INITIALIZATION ======
app = ApplicationBuilder().token(TOKEN).build()

# Register commands
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("help", help_cmd))
app.add_handler(CommandHandler("log", log))
app.add_handler(CommandHandler("me", me))
app.add_handler(CommandHandler("leaderboard", leaderboard))
app.add_handler(CommandHandler("weekly_summary", weekly_summary))
app.add_handler(CommandHandler("undo", undo))


print("Bot is running...")
app.run_polling()
