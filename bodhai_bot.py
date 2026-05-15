import os
import json
import threading
from typing import List, Dict
from dotenv import load_dotenv

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton,
)
from telegram.constants import ParseMode, ChatAction
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
    CallbackQueryHandler,
)

# Optional: Google GenAI SDK (Gemini). Ensure installed and GOOGLE_API_KEY set.
try:
    from google import genai
    GENAI_AVAILABLE = True
except Exception:
    genai = None
    GENAI_AVAILABLE = False

# ---------------- ENVIRONMENT ---------------- #
load_dotenv()
TOKEN = os.environ.get("TELEGRAM_TOKEN")
# GOOGLE_API_KEY is read by genai.Client() if set in env

# ---------------- MEMORY (persisted) ---------------- #
MEMORY_FILE = "memory.json"
# Limit for conversation history (N turns)
CONVERSATION_LIMIT_PER_USER = 10 
_memory_lock = threading.Lock()
# Stores conversation turns: List[f"User: {message}" | f"AI: {response}"]
USER_CONVERSATION: Dict[str, List[str]] = {} 

def load_memory():
    global USER_CONVERSATION
    try:
        if os.path.exists(MEMORY_FILE):
            with open(MEMORY_FILE, "r", encoding="utf-8") as f:
                USER_CONVERSATION = json.load(f)
        else:
            USER_CONVERSATION = {}
    except Exception as e:
        print("Failed to load memory:", e)
        USER_CONVERSATION = {}

def save_memory():
    try:
        with _memory_lock:
            with open(MEMORY_FILE, "w", encoding="utf-8") as f:
                json.dump(USER_CONVERSATION, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("Failed to save memory:", e)

def add_conversation_turn(user_id: int, role: str, message: str):
    """Saves a conversation turn (User or AI) to memory."""
    uid = str(user_id)
    with _memory_lock:
        USER_CONVERSATION.setdefault(uid, [])
        USER_CONVERSATION[uid].append(f"{role}: {message}")
        # keep only last N turns
        if len(USER_CONVERSATION[uid]) > CONVERSATION_LIMIT_PER_USER:
            USER_CONVERSATION[uid] = USER_CONVERSATION[uid][-CONVERSATION_LIMIT_PER_USER :]
    save_memory()

def get_conversation_history(user_id: int) -> List[str]:
    return USER_CONVERSATION.get(str(user_id), [])

def clear_memory(user_id: int):
    uid = str(user_id)
    with _memory_lock:
        if uid in USER_CONVERSATION:
            USER_CONVERSATION.pop(uid)
    save_memory()

# load memory at startup
load_memory()

# ---------------- UI / THEME ---------------- #
BLUE_BULLET = "🔵"
BOT_NAME = "BodhAI"

def main_menu_keyboard():
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🚀 Features", callback_data="features"),
             InlineKeyboardButton("📜 Commands", callback_data="commands")],
            [InlineKeyboardButton("🌐 Platform Directory", callback_data="website_directory")],
            [InlineKeyboardButton("🧠 Memory", callback_data="memory_info")]
        ]
    )

def quick_reply_keyboard():
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton("🚀 Features"), KeyboardButton("📜 Commands")],
            [KeyboardButton("🧠 Conversation History"), KeyboardButton("❓ Ask AI")]
        ],
        resize_keyboard=True,
        one_time_keyboard=False,
    )

def card_html(title: str, body: str) -> str:
    header = f"<b>{BLUE_BULLET} {title}</b>\n"
    separator = "━━━━━━━━━━━━━━\n"
    return header + separator + body

def features_text() -> str:
    # UPDATED CONTENT based on the detailed description
    body = (
        "<b>• AI-Powered Assessment:</b> Smart MCQs, Adaptive Quizzes & AI-generated questions.\n"
        "<b>• Coding Automation:</b> Auto-graded coding challenges for rapid evaluation.\n"
        "<b>• Adaptive Learning:</b> AI-driven personalized learning roadmaps.\n"
        "<b>• Real-time Monitoring:</b> Integrated admin dashboards and Firebase analytics.\n"
        "<b>• Modular Ecosystem:</b> Built on multiple dedicated subdomains for scale and transparency."
    )
    return card_html("BodhAI Core Features & Vision", body)

def commands_text() -> str:
    # UPDATED CONTENT
    body = (
        "/start — Welcome screen\n"
        "/help — Help & quick shortcuts\n"
        "/features — Show core features & vision\n"
        "/website — Show the full platform directory\n"
        "/commands — Show commands\n"
        "/memory — Show your saved conversation history\n"
        "/clear_memory — Clear your conversation history\n"
        "Type '/' (single slash) to view commands quickly."
    )
    return card_html("Commands", body)

def website_directory_text() -> str:
    # UPDATED CONTENT: Detailed subdomain list
    body = (
        "<b>BodhAI's Modular Ecosystem:</b>\n\n"
        "• <a href='https://bodhai.pages.dev/'>🏠 Main Site</a>: Home, onboarding, and key features.\n"
        "• <a href='https://launch.bodhai.pages.dev/'>🚀 Launch Portal</a>: Official announcements (e.g., v1.2.0).\n"
        "• <a href='https://update.bodhai.pages.dev/'>🛠 Changelog</a>: Day-to-day fixes, enhancements, and patches.\n"
        "• <a href='https://docs.bodhai.pages.dev/'>📘 Documentation</a>: Full API, setup, and usage guides.\n"
        "• <a href='https://status.bodhai.pages.dev/'>📊 System Status</a>: Real-time service health and uptime.\n"
        "• <a href='https://beta.bodhai.pages.dev/'>🧪 Beta Zone</a>: Early access to new features and test builds.\n"
        "• <a href='https://coming.bodhai.pages.dev/'>🔮 Coming Soon</a>: Public roadmap and future developments.\n"
        "\n*Community Forum, Support Center, and Installation Guide are coming soon.*"
    )
    # Trigger image for the complex structure
    return card_html("BodhAI Platform Directory", body) + ""

# ---------------- AI (Gemini) ---------------- #
def call_gemini_ai(conversation_history: List[str], current_prompt: str) -> str:
    """
    Calls Google Gemini (via genai SDK) using the default 'gemini-2.5-flash' model
    and includes conversation history for context.
    """
    if not GENAI_AVAILABLE:
        return "❌ Gemini SDK not installed or unavailable on this machine."
    try:
        client = genai.Client() 
        
        # Prepend history to the prompt for context
        full_prompt = "\n".join(conversation_history + [f"User: {current_prompt}"])
        
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=full_prompt
        )
        return response.text.strip()
        
    except Exception as e:
        print("Gemini call error:", e)
        return "❌ AI error: could not generate response. Try again later."

# ---------------- HANDLERS ---------------- #

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    welcome = (
        f"<b>🔷 Welcome to {BOT_NAME} Assistant</b>\n\n"
        "Your AI companion for learning, quizzes, and coding.\n\n"
        "Tap the menu below to get started or type a question.\n"
        f"{BLUE_BULLET} Pro tip: type '/' to view commands quickly."
    )
    add_conversation_turn(update.effective_user.id, "System", "/start")
    await update.message.reply_text(
        welcome,
        parse_mode=ParseMode.HTML,
        reply_markup=main_menu_keyboard(),
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_msg = (
        "<b>ℹ️ Help & Shortcuts</b>\n\n"
        "Use the buttons or keyboard to navigate quickly.\n"
        "• Tap '❓ Ask AI' and type your question.\n"
        "• Use /memory to view your recent conversation history.\n"
    )
    await update.message.reply_text(
        help_msg,
        parse_mode=ParseMode.HTML,
        reply_markup=quick_reply_keyboard(),
    )

async def features_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(features_text(), parse_mode=ParseMode.HTML)

async def website_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        website_directory_text(),
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
        reply_markup=main_menu_keyboard(),
    )

async def commands_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(commands_text(), parse_mode=ParseMode.HTML)

async def memory_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    history = get_conversation_history(uid)
    
    if not history:
        await update.message.reply_text("🧠 Conversation history is empty. Start chatting to save turns!")
        return
        
    msg = "<b>🧠 Recent Conversation History</b>\n\n"
    for i, m in enumerate(history, 1):
        msg += f"{i}. {m}\n"
        
    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)

async def clear_memory_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    clear_memory(uid)
    await update.message.reply_text("✅ Your conversation history has been cleared.")

# Callback query handler for inline buttons
async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    uid = query.from_user.id

    if data == "features":
        await query.edit_message_text(features_text(), parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard())
    elif data == "commands":
        await query.edit_message_text(commands_text(), parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard())
    elif data == "website_directory":
        await query.edit_message_text(website_directory_text(), parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard(), disable_web_page_preview=True)
    elif data == "memory_info":
        history = get_conversation_history(uid)
        
        if not history:
            await query.edit_message_text("🧠 Conversation history is empty. Start chatting to save turns!", reply_markup=main_menu_keyboard())
        else:
            text = "<b>🧠 Recent Conversation History</b>\n\n" + "\n".join([f"{i+1}. {m}" for i, m in enumerate(history)])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard())

# Main text handler — quick buttons + AI + "/" handling
async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text.strip()
    uid = update.effective_user.id

    # Handle literal "/" request to show commands
    if user_text == "/":
        await update.message.reply_text(commands_text(), parse_mode=ParseMode.HTML, reply_markup=quick_reply_keyboard())
        return

    # Quick reply keyboard mappings
    if user_text == "🚀 Features":
        await features_command(update, context)
        return
    if user_text == "📜 Commands":
        await commands_command(update, context)
        return
    if user_text == "🧠 Conversation History":
        await memory_command(update, context)
        return
    if user_text == "❓ Ask AI":
        await update.message.reply_text("✍️ Send your question and I'll answer using BodhAI AI.")
        return

    # --- AI CONVERSATION FLOW ---
    history = get_conversation_history(uid)
    
    # Typing animation
    try:
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
    except Exception:
        pass 

    # Call AI with full context
    ai_response = call_gemini_ai(history, user_text)

    # Save the full exchange to persistent memory
    add_conversation_turn(uid, "User", user_text)
    add_conversation_turn(uid, "AI", ai_response)

    await update.message.reply_text(ai_response, parse_mode=ParseMode.HTML)

# ---------------- STARTUP ---------------- #
def main():
    if not TOKEN:
        raise RuntimeError("error:system: TELEGRAM_Bot @B0Ai_bot")

    app = ApplicationBuilder().token(TOKEN).build()
    
    # Register handlers
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("features", features_command))
    app.add_handler(CommandHandler("website", website_command))
    app.add_handler(CommandHandler("commands", commands_command))
    app.add_handler(CommandHandler("memory", memory_command))
    app.add_handler(CommandHandler("clear_memory", clear_memory_command))

    app.add_handler(CallbackQueryHandler(callback_handler))

    # All non-command text goes to text_handler
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), text_handler))

    print("🔵 BodhAI Bot (Blue Theme + Typing + Memory) is running...")
    app.run_polling()

if __name__ == "__main__":
    main()