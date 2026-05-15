"""
bodhai_bot_premium.py
BodhAI Premium Telegram Bot (Blue Theme + Typing + Memory + Markdown + Admin + Multi-model)
"""

import os
import json
import threading
import time
import io
from typing import List, Dict
from dotenv import load_dotenv
from asyncio import sleep as aio_sleep # Import for sleeping in async functions

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InputFile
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

# Optional GenAI SDK (Gemini)
try:
    from google import genai
    GENAI_AVAILABLE = True
except Exception:
    genai = None
    GENAI_AVAILABLE = False

# -------------- CONFIG & ENV --------------
load_dotenv()
TOKEN = os.environ.get("TELEGRAM_TOKENS")
GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY")
ADMIN_ID = os.environ.get("ADMIN_ID")
if ADMIN_ID:
    try:
        ADMIN_ID = int(ADMIN_ID)
    except Exception:
        ADMIN_ID = None

if not TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN missing. Set it in .env before running.")

# -------------- PERSISTED DATA --------------
MEMORY_FILE = "memory.json"
SETTINGS_FILE = "settings.json"
MEMORY_LIMIT = 12  # number of turns saved per user (User + AI = 2 turns)
_lock = threading.Lock()

# Data structures
USER_CONVERSATIONS: Dict[str, List[str]] = {}       # uid -> ["User: ...", "AI: ..."]
USER_SETTINGS: Dict[str, Dict] = {}                 # uid -> {"memory_on": True, "model": "flash"}
USER_RATELOGS: Dict[str, List[float]] = {}          # uid -> [timestamps]

def _atomic_load(file_path: str, default):
    try:
        if os.path.exists(file_path):
            with open(file_path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        print(f"Failed to load {file_path}:", e)
    return default

def _atomic_save(file_path: str, data):
    try:
        with _lock:
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Failed to save {file_path}:", e)

# load persisted state
USER_CONVERSATIONS = _atomic_load(MEMORY_FILE, {})
USER_SETTINGS = _atomic_load(SETTINGS_FILE, {})

def save_all():
    _atomic_save(MEMORY_FILE, USER_CONVERSATIONS)
    _atomic_save(SETTINGS_FILE, USER_SETTINGS)

# -------------- HELPERS: Memory & Settings --------------
def ensure_user_settings(uid: int) -> dict:
    key = str(uid)
    if key not in USER_SETTINGS:
        # Default model set to 'flash'
        USER_SETTINGS[key] = {"memory_on": True, "model": "flash"}
        save_all()
    return USER_SETTINGS[key]

def add_turn(uid: int, role: str, text: str):
    """Adds a conversation turn (User or AI) to memory."""
    key = str(uid)
    USER_CONVERSATIONS.setdefault(key, [])
    USER_CONVERSATIONS[key].append(f"{role}: {text}")
    # preserve last N turns
    if len(USER_CONVERSATIONS[key]) > MEMORY_LIMIT:
        USER_CONVERSATIONS[key] = USER_CONVERSATIONS[key][-MEMORY_LIMIT:]
    save_all()

def get_history(uid: int) -> List[str]:
    return USER_CONVERSATIONS.get(str(uid), [])

def clear_history(uid: int):
    USER_CONVERSATIONS.pop(str(uid), None)
    save_all()

def get_model_for(uid: int) -> str:
    return ensure_user_settings(uid).get("model", "flash")

def toggle_memory(uid: int, mode: bool = None):
    settings = ensure_user_settings(uid)
    if mode is None:
        settings["memory_on"] = not settings.get("memory_on", True)
    else:
        settings["memory_on"] = bool(mode)
    save_all()
    return settings["memory_on"]

def set_model(uid: int, model_name: str):
    settings = ensure_user_settings(uid)
    settings["model"] = model_name
    save_all()

# -------------- RATE LIMIT: simple sliding window --------------
MAX_REQUESTS = 20
WINDOW_SECONDS = 60

def is_rate_limited(uid: int) -> bool:
    now = time.time()
    logs = USER_RATELOGS.setdefault(str(uid), [])
    # keep only recent
    window_start = now - WINDOW_SECONDS
    logs = [t for t in logs if t >= window_start]
    USER_RATELOGS[str(uid)] = logs
    if len(logs) >= MAX_REQUESTS:
        return True
    logs.append(now)
    return False

# -------------- UI / THEME --------------
BLUE = "🔵"
BOT_NAME = "BodhAI"

def main_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🚀 Features", callback_data="features"),
         InlineKeyboardButton("📜 Commands", callback_data="commands")],
        [InlineKeyboardButton("🌐 Platform Directory", callback_data="website_dir")],
        [InlineKeyboardButton("🧠 Memory", callback_data="memory_view")]
    ])

def quick_reply_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("🚀 Features"), KeyboardButton("📜 Commands")],
        [KeyboardButton("🧠 Conversation History"), KeyboardButton("❓ Ask AI")]
    ], resize_keyboard=True)

def card(title: str, body: str) -> str:
    return f"<b>{BLUE} {title}</b>\n━━━━━━━━━━━━━━\n{body}"

def features_text():
    body = ("<b>• AI-Powered Assessment:</b> adaptive MCQs & AI-generated questions.\n"
            "<b>• Coding Playground:</b> auto-graded challenges and instant feedback.\n"
            "<b>• Adaptive Learning:</b> personalized roadmaps using AI insights.\n"
            "<b>• Real-time Analytics:</b> Firebase tracking and admin dashboards.\n"
            "<b>• Modular Platform:</b> multiple subdomains for launch, docs, status, beta.")
    return card("BodhAI Features & Vision", body)

def commands_text():
    # UPDATED: Replaced 'nano' with 'pro' in command usage
    body = ("/start — Welcome\n"
            "/help — Quick help\n"
            "/features — Show features\n"
            "/website — Platform directory\n"
            "/commands — Show commands\n"
            "/memory — View conversation history\n"
            "/clear_memory — Clear conversation history\n"
            "/memory_on | /memory_off — Toggle memory\n"
            "/model <flash|pro|free> — Switch AI model\n" # FIX: 'nano' to 'pro'
            "/export_memory — (admin) export all memories\n"
            "Type '/' to quickly see this list.")
    return card("Commands", body)

def website_text():
    body = ("• <a href='https://coming.bodhai.pages.dev/'>Coming (Landing)</a>\n"
            "• <a href='https://launch.bodhai.pages.dev/'>Launch</a>\n"
            "• <a href='https://update.bodhai.pages.dev/'>Updates</a>\n"
            "• <a href='https://docs.bodhai.pages.dev/'>Docs</a>\n"
            "• <a href='https://status.bodhai.pages.dev/'>Status</a>\n"
            "• <a href='https://beta.bodhai.pages.dev/'>Beta</a>\n")
    return card("Platform Directory", body)

# -------------- AI: GenAI wrapper with context & markdown handling --------------
def call_gemini_with_context(history: List[str], prompt: str, model_key: str = "flash") -> str:
    """
    Calls Google Gemini with history for context.
    """
    if not GENAI_AVAILABLE:
        return "❌ AI engine not available. Install google-genai and configure GOOGLE_API_KEY."

    # Model mapping (FIXED)
    model_name = {
        "flash": "gemini-2.5-flash",
        "pro": "gemini-2.5-pro", # Used to be 'nano'
        "free": "gemini-2.5-flash"  # fallback
    }.get(model_key, "gemini-2.5-flash")

    try:
        client = genai.Client()
        # Build context prompt
        context_text = "\n".join(history + [f"User: {prompt}"])
        
        
        response = client.models.generate_content(
            model=model_name,
            contents=context_text
        )
        # Extract text in robust way
        text = getattr(response, "text", None)
        if text:
            return text.strip()
        # Fallback for structured response if text is empty
        return str(response) 
        
    except Exception as e:
        print("Gemini error:", e)
        return "❌ AI error: failed to generate a reply. Try again later."

# -------------- STREAMED-TYPING SIMULATION --------------
# Removed complex, continuous typing loop. Using simpler, more stable method.
async def simulated_typing_and_send(update: Update, context: ContextTypes.DEFAULT_TYPE, reply_text: str, parse_mode=ParseMode.MARKDOWN):
    """
    Simulates typing by sending ChatAction.TYPING once and waiting proportional to text length, 
    then sends the final message.
    """
    chat_id = update.effective_chat.id
    
    # 1. Send Typing Action
    try:
        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    except Exception:
        pass # non-critical

    # 2. Sleep proportional to length to simulate generation time
    # Max sleep 3.5s
    approx_time = min(3.5, max(0.8, len(reply_text) / 120.0))
    await aio_sleep(approx_time) 

    # 3. Send the final reply
    try:
        await update.message.reply_text(reply_text, parse_mode=parse_mode)
    except Exception:
        # Fallback: send plain text if parse fails (e.g., bad Markdown)
        await update.message.reply_text(reply_text)


# -------------- HANDLERS: Commands & Text --------------

# Helper to maintain consistent function name mapping with the new add_turn
def add_conversation_turn(uid: int, role: str, text: str):
    add_turn(uid, role, text)

def get_conversation_history(uid: int) -> List[str]:
    return get_history(uid)

def clear_memory(uid: int):
    clear_history(uid)


async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    ensure_user_settings(uid)
    add_conversation_turn(uid, "System", "/start")
    
    text = (f"<b>🔷 Welcome to {BOT_NAME} Assistant</b>\n\n"
            "Your AI companion for learning, quizzes, and coding.\n\n"
            "Tap the menu below to start or type a question.\n"
            f"{BLUE} Tip: send '/' to see commands quickly.")
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard())


async def help_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    add_conversation_turn(update.effective_user.id, "System", "/help")
    msg = ("<b>ℹ️ Help & Shortcuts</b>\n\n"
           "• Use buttons or keyboard to navigate quickly.\n"
           "• Tap '❓ Ask AI' and type your question.\n"
           "• Use /memory to view your conversation history.\n")
    await update.message.reply_text(msg, parse_mode=ParseMode.HTML, reply_markup=quick_reply_keyboard())


async def features_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    add_conversation_turn(update.effective_user.id, "System", "/features")
    await update.message.reply_text(features_text(), parse_mode=ParseMode.HTML)


async def website_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    add_conversation_turn(update.effective_user.id, "System", "/website")
    await update.message.reply_text(website_text(), parse_mode=ParseMode.HTML, disable_web_page_preview=True, reply_markup=main_menu_keyboard())


async def commands_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    add_conversation_turn(update.effective_user.id, "System", "/commands")
    await update.message.reply_text(commands_text(), parse_mode=ParseMode.HTML)


async def memory_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    history = get_conversation_history(uid)
    add_conversation_turn(uid, "System", "/memory")
    
    if not history:
        await update.message.reply_text("🧠 Conversation history is empty. Chat with me and I will save the last turns.")
        return
        
    msg = "<b>🧠 Recent Conversation History</b>\n\n" + "\n".join([f"{i+1}. {m}" for i, m in enumerate(history)])
    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)


async def clear_memory_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    clear_history(uid)
    add_conversation_turn(uid, "System", "/clear_memory")
    await update.message.reply_text("✅ Your conversation history has been cleared.")


async def memory_on_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    new = toggle_memory(uid, True)
    add_conversation_turn(uid, "System", "/memory_on")
    await update.message.reply_text(f"🧠 Memory turned ON: {new}")


async def memory_off_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    new = toggle_memory(uid, False)
    add_conversation_turn(uid, "System", "/memory_off")
    await update.message.reply_text(f"🧠 Memory turned OFF: {not new}")


async def model_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    args = context.args
    
    if not GENAI_AVAILABLE:
        await update.message.reply_text("❌ Gemini is not installed/configured, model switching is disabled.")
        return
        
    valid_models = ("flash", "pro", "free") # 'pro' replaces 'nano'
    
    if not args:
        await update.message.reply_text(f"Current model: {get_model_for(uid)}\nUsage: /model flash|pro|free (pro is slower/smarter)")
        return
        
    choice = args[0].lower()
    if choice not in valid_models:
        await update.message.reply_text(f"Invalid model. Choose from: {', '.join(valid_models)}")
        return
    
    set_model(uid, choice)
    add_conversation_turn(uid, "System", f"/model {choice}")
    await update.message.reply_text(f"✅ AI Model set to: {choice}")


# Admin commands
def is_admin(user_id: int) -> bool:
    if ADMIN_ID and user_id == ADMIN_ID:
        return True
    return False

async def export_memory_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await update.message.reply_text("Unauthorized. Admins only.")
        return
    
    # Dump memory into a file and send
    bio = io.BytesIO()
    bio.write(json.dumps(USER_CONVERSATIONS, ensure_ascii=False, indent=2).encode("utf-8"))
    bio.seek(0)
    
    await context.bot.send_document(chat_id=update.effective_chat.id, 
                                    document=InputFile(bio, filename=f"all_memory_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"))
    bio.close()
    await update.message.reply_text("✅ Memory exported successfully.")

async def stats_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await update.message.reply_text("Unauthorized. Admins only.")
        return
    
    total_users = len(USER_CONVERSATIONS)
    # Estimate total requests in the current window across all users
    total_requests_window = sum(len(logs) for logs in USER_RATELOGS.values())
    
    await update.message.reply_text(
        f"<b>📊 Bot Statistics</b>\n\n"
        f"{BLUE} Users with memory: {total_users}\n"
        f"{BLUE} Live requests (last {WINDOW_SECONDS}s): {total_requests_window}",
        parse_mode=ParseMode.HTML
    )

async def set_admin_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global ADMIN_ID
    uid = update.effective_user.id
    
    # Only the current admin can change the admin ID
    if not is_admin(uid):
        await update.message.reply_text("Unauthorized. Only the current admin can set a new admin.")
        return
        
    if not context.args:
        await update.message.reply_text("Usage: /set_admin <numeric_user_id>")
        return
        
    try:
        new_admin = int(context.args[0])
        ADMIN_ID = new_admin
        # Note: In a production app, ADMIN_ID should be saved to a database/settings file, 
        # not just a global variable.
        await update.message.reply_text(f"✅ Global Admin ID set to: <code>{new_admin}</code>. (This is temporary until next restart unless set in .env)", 
                                        parse_mode=ParseMode.HTML)
    except Exception:
        await update.message.reply_text("Invalid user id.")

# Inline button callbacks
async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    data = query.data

    if data == "features":
        await query.edit_message_text(features_text(), parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard())
    elif data == "commands":
        await query.edit_message_text(commands_text(), parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard())
    elif data == "website_dir":
        await query.edit_message_text(website_text(), parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard(), disable_web_page_preview=True)
    elif data == "memory_view":
        history = get_conversation_history(uid)
        
        if not history:
            await query.edit_message_text("🧠 Conversation history is empty. Start chatting to save turns!", reply_markup=main_menu_keyboard())
        else:
            text = "<b>🧠 Recent Conversation History</b>\n\n" + "\n".join([f"{i+1}. {m}" for i, m in enumerate(history)])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard())

# Core text handler: rate-limits, quick buttons, context, AI call, memory
async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    text = update.message.text.strip()
    
    # Check rate limit
    if is_rate_limited(uid):
        await update.message.reply_text("⚠️ You're sending messages too quickly. Please wait a moment.")
        return

    # quick keyboard mapping
    if text == "/":
        await update.message.reply_text(commands_text(), parse_mode=ParseMode.HTML, reply_markup=quick_reply_keyboard())
        return
    if text == "🚀 Features":
        await features_handler(update, context)
        return
    if text == "📜 Commands":
        await commands_handler(update, context)
        return
    if text == "🧠 Conversation History":
        await memory_handler(update, context)
        return
    if text == "❓ Ask AI":
        await update.message.reply_text("✍️ Please type your question and I'll answer.")
        return

    # Get settings
    settings = ensure_user_settings(uid)
    
    # Save user message to conversation memory if memory enabled
    if settings.get("memory_on", True):
        add_conversation_turn(uid, "User", text)

    # Typing simulation
    # Determine model and history
    model_key = settings.get("model", "flash")
    history = get_conversation_history(uid) if settings.get("memory_on", True) else []

    # Call AI
    ai_reply = call_gemini_with_context(history, text, model_key)

    # Save AI reply to memory if enabled
    if settings.get("memory_on", True):
        add_conversation_turn(uid, "AI", ai_reply)

    # Render AI reply
    # We assume the AI reply is Markdown compatible (standard for Gemini)
    await simulated_typing_and_send(update, context, ai_reply, parse_mode=ParseMode.MARKDOWN)


# -------------- BOT START --------------
def main():
    app = ApplicationBuilder().token(TOKEN).build()

    # Command handlers
    app.add_handler(CommandHandler("start", start_handler))
    app.add_handler(CommandHandler("help", help_handler))
    app.add_handler(CommandHandler("features", features_handler))
    app.add_handler(CommandHandler("website", website_handler))
    app.add_handler(CommandHandler("commands", commands_handler))
    app.add_handler(CommandHandler("memory", memory_handler))
    app.add_handler(CommandHandler("clear_memory", clear_memory_handler))
    app.add_handler(CommandHandler("memory_on", memory_on_handler))
    app.add_handler(CommandHandler("memory_off", memory_off_handler))
    app.add_handler(CommandHandler("model", model_handler))
    
    # Admin handlers
    app.add_handler(CommandHandler("export_memory", export_memory_handler))
    app.add_handler(CommandHandler("stats", stats_handler))
    app.add_handler(CommandHandler("set_admin", set_admin_handler))

    # Callback handler
    app.add_handler(CallbackQueryHandler(callback_handler))

    # All non-command messages
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), text_handler))

    print("🔵 BodhAI Premium Bot running...")
    app.run_polling()

if __name__ == "__main__":
    main()