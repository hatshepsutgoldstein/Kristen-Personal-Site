"""
Telegram bot interface for the job application agent.

Send a job URL in chat → agent applies and replies with results.

Setup:
  1. Message @BotFather on Telegram → /newbot → copy the token
  2. Get your Telegram user ID: message @userinfobot → copy the ID
  3. Set environment variables:
       TELEGRAM_BOT_TOKEN=your_bot_token
       TELEGRAM_ALLOWED_USER_ID=your_numeric_user_id
       ANTHROPIC_API_KEY=your_anthropic_key
  4. python bot.py

Commands:
  /apply <url>    Apply for a job
  /dryrun <url>   Analyze + cover letter only, no submission
  /list           Show past applications
  /help           Show this message
"""

import asyncio
import logging
import os
import sys

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from agent import run_agent
from profile import PROFILE

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Auth guard — only respond to the configured user ID
# ---------------------------------------------------------------------------

def get_allowed_user_id() -> int | None:
    raw = os.environ.get("TELEGRAM_ALLOWED_USER_ID")
    return int(raw) if raw else None


def is_authorized(update: Update) -> bool:
    allowed = get_allowed_user_id()
    if allowed is None:
        return True  # no restriction set — allow everyone (not recommended)
    return update.effective_user.id == allowed


async def refuse(update: Update) -> None:
    await update.message.reply_text("Sorry, you're not authorized to use this bot.")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def escape_md(text: str) -> str:
    """Escape Telegram MarkdownV2 special chars."""
    for ch in r"\_*[]()~`>#+-=|{}.!":
        text = text.replace(ch, f"\\{ch}")
    return text


async def send_long(update: Update, text: str) -> None:
    """Send a message, splitting into chunks if needed (Telegram limit: 4096 chars)."""
    limit = 4000
    for i in range(0, len(text), limit):
        await update.message.reply_text(text[i : i + limit])


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------

async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_authorized(update):
        return await refuse(update)

    text = (
        f"Job Application Agent for {PROFILE['name']}\n\n"
        "Commands:\n"
        "  /apply <url>    Apply for the job at this URL\n"
        "  /dryrun <url>   Analyze + cover letter only (no submission)\n"
        "  /list           Show past applications\n"
        "  /help           Show this message\n\n"
        "You can also just paste a URL and I'll apply automatically."
    )
    await update.message.reply_text(text)


async def cmd_apply(update: Update, context: ContextTypes.DEFAULT_TYPE, dry_run: bool = False) -> None:
    if not is_authorized(update):
        return await refuse(update)

    args = context.args
    if not args:
        await update.message.reply_text(
            "Please provide a job URL.\nExample: /apply https://jobs.lever.co/company/job-id"
        )
        return

    job_url = args[0].strip()
    mode = "DRY RUN — analyzing" if dry_run else "Applying for"
    await update.message.reply_text(f"Starting... {mode}:\n{job_url}\n\nThis may take a few minutes.")

    try:
        result = await run_agent(job_url, dry_run=dry_run)
        if result:
            await send_long(update, result)
        else:
            await update.message.reply_text("Agent finished but returned no result. Check server logs.")
    except Exception as e:
        logger.exception("Agent error")
        await update.message.reply_text(f"Error running agent:\n{e}")


async def cmd_dryrun(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await cmd_apply(update, context, dry_run=True)


async def cmd_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_authorized(update):
        return await refuse(update)

    from pathlib import Path
    import json

    log_file = Path(__file__).parent / "applications.json"
    if not log_file.exists():
        await update.message.reply_text("No applications logged yet.")
        return

    with open(log_file) as f:
        entries = json.load(f)

    if not entries:
        await update.message.reply_text("No applications logged yet.")
        return

    lines = [f"Past Applications ({len(entries)} total)\n"]
    for e in reversed(entries[-10:]):  # show last 10, newest first
        dr = " [dry run]" if e.get("dry_run") else ""
        lines.append(f"#{e['id']}{dr} — {e['timestamp'][:10]}\n{e['job_url']}\n")

    await send_long(update, "\n".join(lines))


async def handle_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle plain URL messages — treat as /apply."""
    if not is_authorized(update):
        return await refuse(update)

    text = (update.message.text or "").strip()
    if text.startswith("http://") or text.startswith("https://"):
        context.args = [text]
        await cmd_apply(update, context, dry_run=False)
    else:
        await update.message.reply_text(
            "Send a job URL to apply, or use /help to see commands."
        )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("Error: TELEGRAM_BOT_TOKEN environment variable not set.")
        sys.exit(1)

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Error: ANTHROPIC_API_KEY environment variable not set.")
        sys.exit(1)

    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("start", cmd_help))
    app.add_handler(CommandHandler("apply", cmd_apply))
    app.add_handler(CommandHandler("dryrun", cmd_dryrun))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_url))

    logger.info("Bot started. Waiting for messages...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
