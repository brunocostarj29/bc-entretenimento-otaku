#!/usr/bin/env python3
"""Telegram bot for BC Entretenimento Otaku article discovery and opt-in updates."""

from __future__ import annotations

import html
from contextlib import closing
import logging
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

SITE_URL = os.getenv("SITE_URL", "https://bcentretenimentootaku.com.br").rstrip("/")
WP_API_URL = os.getenv(
    "WP_API_URL",
    "https://public-api.wordpress.com/wp/v2/sites/bcentretenimentootakubr.wordpress.com/posts",
)
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
ADMIN_IDS = {
    int(value.strip())
    for value in os.getenv("ADMIN_IDS", "").split(",")
    if value.strip().isdigit()
}
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", "data/subscribers.sqlite3"))
POLL_INTERVAL = max(5, int(os.getenv("POLL_INTERVAL_MINUTES", "10")))
logger = logging.getLogger("bc_telegram_bot")

WELCOME = (
    "🍥 <b>Bem-vindo ao BC Entretenimento Otaku!</b>\n\n"
    "Aqui você acompanha novidades, análises e artigos sobre o universo dos animes. "
    "Use os botões para explorar o site e encontrar as publicações mais recentes."
)


def db() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with closing(db()) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS subscribers (
                chat_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sent_posts (
                post_id INTEGER PRIMARY KEY,
                sent_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)


def subscribe_user(update: Update) -> None:
    user = update.effective_user
    chat = update.effective_chat
    now = datetime.now(timezone.utc).isoformat()
    with closing(db()) as conn, conn:
        conn.execute(
            """INSERT INTO subscribers
               (chat_id, username, first_name, active, created_at, updated_at)
               VALUES (?, ?, ?, 1, ?, ?)
               ON CONFLICT(chat_id) DO UPDATE SET
                 username=excluded.username,
                 first_name=excluded.first_name,
                 active=1,
                 updated_at=excluded.updated_at""",
            (chat.id, user.username if user else None,
             user.first_name if user else None, now, now),
        )


def unsubscribe_chat(chat_id: int) -> None:
    with closing(db()) as conn, conn:
        conn.execute(
            "UPDATE subscribers SET active=0, updated_at=? WHERE chat_id=?",
            (datetime.now(timezone.utc).isoformat(), chat_id),
        )


def active_chat_ids() -> list[int]:
    with closing(db()) as conn, conn:
        return [row["chat_id"] for row in conn.execute(
            "SELECT chat_id FROM subscribers WHERE active=1"
        )]


def menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🌐 Acessar o site", url=SITE_URL)],
        [
            InlineKeyboardButton("📰 Últimos artigos", callback_data="latest"),
            InlineKeyboardButton("🔔 Receber novidades", callback_data="subscribe"),
        ],
        [InlineKeyboardButton("ℹ️ Ajuda", callback_data="help")],
    ])


async def fetch_posts(limit: int = 5, after: str | None = None) -> list[dict]:
    params = {"per_page": min(limit, 20), "orderby": "date", "order": "desc", "_embed": "1"}
    if after:
        params["after"] = after
    async with httpx.AsyncClient(timeout=25, follow_redirects=True) as client:
        response = await client.get(WP_API_URL, params=params)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("A API do WordPress não retornou uma lista de artigos.")
    return [post for post in payload if isinstance(post, dict) and post.get("status") == "publish"]


def clean_text(value: str) -> str:
    # WordPress returns HTML; Telegram HTML mode handles the final escaping.
    from bs4 import BeautifulSoup
    return " ".join(BeautifulSoup(value or "", "html.parser").get_text(" ", strip=True).split())


def article_url(post: dict) -> str:
    slug = str(post.get("slug", "")).strip("/")
    return f"{SITE_URL}/artigos/{slug}/" if slug else SITE_URL


def article_cover(post: dict) -> str | None:
    slug = str(post.get("slug", "")).strip("/")
    if not slug:
        return None
    return f"{SITE_URL}/assets/images/covers/{slug}.png"


def article_message(post: dict) -> str:
    title = html.escape(clean_text(post.get("title", {}).get("rendered", "Novo artigo")))
    excerpt = clean_text(post.get("excerpt", {}).get("rendered", ""))
    excerpt = html.escape(excerpt[:420] + ("…" if len(excerpt) > 420 else ""))
    return f"✨ <b>Novo artigo no site!</b>\n\n<b>{title}</b>\n\n{excerpt}\n\n👇 <a href=\"{html.escape(article_url(post), quote=True)}\">Leia o artigo completo</a>"


async def send_article(bot, chat_id: int, post: dict) -> None:
    caption = article_message(post)
    cover = article_cover(post)
    try:
        if cover:
            try:
                await bot.send_photo(
                    chat_id=chat_id,
                    photo=cover,
                    caption=caption,
                    parse_mode=ParseMode.HTML,
                )
                return
            except Exception:
                logger.warning("Capa indisponível para o artigo %s; enviando texto.", post.get("slug"))
        await bot.send_message(
            chat_id=chat_id,
            text=caption,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=False,
        )
    except Exception:
        logger.exception("Falha ao enviar artigo para chat %s", chat_id)
        raise


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    subscribe_user(update)
    await update.effective_message.reply_text(
        WELCOME + "\n\nVocê está inscrito para receber avisos de novos artigos. "
        "Para parar, envie /parar.",
        parse_mode=ParseMode.HTML,
        reply_markup=menu(),
        disable_web_page_preview=True,
    )


async def parar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    unsubscribe_chat(update.effective_chat.id)
    await update.effective_message.reply_text(
        "🔕 Você não receberá mais avisos automáticos. "
        "Quando quiser voltar, envie /start."
    )


async def latest(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    try:
        posts = await fetch_posts(5)
        if not posts:
            await message.reply_text("Ainda não encontrei artigos publicados.")
            return
        for post in reversed(posts):
            await send_article(context.bot, update.effective_chat.id, post)
    except Exception:
        logger.exception("Não foi possível carregar os artigos")
        await message.reply_text("Não consegui carregar os artigos agora. Tente novamente em alguns minutos.")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "🤖 <b>Comandos disponíveis</b>\n"
        "/start — abrir o menu e receber novidades\n"
        "/ultimos — ver os artigos mais recentes\n"
        "/parar — cancelar avisos automáticos\n"
        "/ajuda — mostrar esta ajuda",
        parse_mode=ParseMode.HTML,
        reply_markup=menu(),
    )


async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if query.data == "subscribe":
        subscribe_user(update)
        await query.message.reply_text("🔔 Inscrição ativada! Enviarei uma mensagem quando um novo artigo for publicado. Para cancelar, use /parar.")
    elif query.data == "latest":
        await latest(update, context)
    elif query.data == "help":
        await help_command(update, context)


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user.id not in ADMIN_IDS:
        return
    with closing(db()) as conn, conn:
        total = conn.execute("SELECT COUNT(*) FROM subscribers WHERE active=1").fetchone()[0]
    await update.effective_message.reply_text(f"👥 Inscritos ativos: {total}")


async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user.id not in ADMIN_IDS:
        return
    message = " ".join(context.args).strip()
    if not message:
        await update.effective_message.reply_text("Uso: /divulgar sua mensagem aqui")
        return
    sent = 0
    failed = 0
    for chat_id in active_chat_ids():
        try:
            await context.bot.send_message(
                chat_id=chat_id,
                text=message,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=False,
            )
            sent += 1
        except Exception:
            failed += 1
            logger.exception("Falha no disparo para %s", chat_id)
    await update.effective_message.reply_text(f"Divulgação concluída. Enviadas: {sent}. Falhas: {failed}.")


async def publish_new_posts(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Poll WordPress and send each newly published article once."""
    try:
        posts = await fetch_posts(20)
        with closing(db()) as conn, conn:
            baseline = conn.execute(
                "SELECT value FROM settings WHERE key='initial_baseline_done'"
            ).fetchone()
            if not baseline:
                now = datetime.now(timezone.utc).isoformat()
                conn.executemany(
                    "INSERT OR IGNORE INTO sent_posts(post_id, sent_at) VALUES (?, ?)",
                    [(int(post["id"]), now) for post in posts],
                )
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES ('initial_baseline_done', '1')"
                )
                logger.info("Primeira verificação: %s artigos existentes registrados sem disparo.", len(posts))
                return
        for post in reversed(posts):
            post_id = int(post["id"])
            with closing(db()) as conn, conn:
                already_sent = conn.execute(
                    "SELECT 1 FROM sent_posts WHERE post_id=?", (post_id,)
                ).fetchone()
            if already_sent:
                continue

            # Record only after at least one delivery attempt; avoids repeat storms.
            for chat_id in active_chat_ids():
                try:
                    await send_article(context.bot, chat_id, post)
                except Exception:
                    continue

            with closing(db()) as conn, conn:
                conn.execute(
                    "INSERT OR IGNORE INTO sent_posts(post_id, sent_at) VALUES (?, ?)",
                    (post_id, datetime.now(timezone.utc).isoformat()),
                )
            logger.info("Artigo processado: %s", post.get("slug"))
    except Exception:
        logger.exception("Erro na verificação automática do WordPress")


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    init_db()
    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("parar", parar))
    application.add_handler(CommandHandler("ultimos", latest))
    application.add_handler(CommandHandler("ajuda", help_command))
    application.add_handler(CommandHandler("stats", stats))
    application.add_handler(CommandHandler("divulgar", broadcast))
    application.add_handler(CallbackQueryHandler(buttons))
    application.job_queue.run_repeating(
        publish_new_posts,
        interval=POLL_INTERVAL * 60,
        first=20,
        name="wordpress-publisher",
    )
    logger.info("Bot iniciado; consulta WordPress a cada %s minutos.", POLL_INTERVAL)
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
