import os
import requests
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters
from dotenv import load_dotenv

# Load environment variables
load_dotenv()
TOKEN = os.environ.get("TELEGRAM_TOKEN")
GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY")

# ---------------- COMMAND HANDLERS ---------------- #

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    welcome_text = (
        "👋 Hello! I am **BodhAI Bot** 🤖\n"
        "I can help you explore BodhAI features and answer questions.\n\n"
        "Type /help to see all commands."
    )
    await update.message.reply_text(welcome_text)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = (
        "📜 *Available Commands:*\n"
        "/start - Welcome message\n"
        "/help - List commands\n"
        "/features - BodhAI key features\n"
        "/website - Visit BodhAI website\n"
        "Or just ask me anything and I’ll try to answer!"
    )
    await update.message.reply_text(help_text)

async def features(update: Update, context: ContextTypes.DEFAULT_TYPE):
    features_text = (
        "🚀 *BodhAI Features:*\n"
        "1. Smart MCQs and quizzes\n"
        "2. Coding challenges and auto-grading\n"
        "3. Personalized learning roadmap\n"
        "4. Firebase-based tracking & analytics\n"
        "5. Leaderboards and progress tracking\n"
    )
    await update.message.reply_text(features_text)

async def website(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🌐 Visit BodhAI here: https://coming.bodhai.pages.dev/")

# ---------------- AI RESPONSE HANDLER ---------------- #
def ask_google_ai(question: str) -> str:
    """
    Example API call to Google AI or search API.
    Replace `url` with the actual endpoint you are using.
    """
    url = f"https://api.example.com/ask?key={GOOGLE_API_KEY}&q={question}"
    try:
        response = requests.get(url)
        if response.status_code == 200:
            return response.json().get("answer", "Sorry, I couldn't find an answer.")
        else:
            return "Error contacting AI API."
    except Exception as e:
        return f"Exception occurred: {str(e)}"

async def ai_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text
    answer = ask_google_ai(user_text)
    await update.message.reply_text(answer)

# ---------------- MAIN ---------------- #
def main():
    import asyncio
    app = ApplicationBuilder().token(TOKEN).build()

    # Command handlers
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("features", features))
    app.add_handler(CommandHandler("website", website))

    # AI handler for all other messages
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), ai_reply))

    print("BodhAI Bot is running...")
    asyncio.run(app.run_polling())

if __name__ == "__main__":
    main()
