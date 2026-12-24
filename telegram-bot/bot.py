#!/usr/bin/env python3
"""BC_Staff — official Telegram staff/menu bot for BC Entretenimento Otaku."""

from __future__ import annotations

import logging
import os

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

SITE_URL = os.getenv("SITE_URL", "https://bcentretenimentootaku.com.br").rstrip("/")
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
ABOUT_URL = f"{SITE_URL}/sobre/"
ARTICLES_URL = f"{SITE_URL}/artigos/"

WELCOME = (
    "🍥 <b>Olá! Eu sou a BC_Staff.</b>\n\n"
    "Sou a assistente oficial do BC Entretenimento Otaku. "
    "Estou aqui para ajudar você a conhecer o projeto e encontrar nossos conteúdos.\n\n"
    "Escolha uma opção no menu abaixo:"
)

HELP_TEXT = (
    "🛟 <b>Central de ajuda — BC_Staff</b>\n\n"
    "Use os botões do menu para navegar:\n"
    "🌐 <b>Acessar o site:</b> abre a página principal do BC Entretenimento Otaku.\n"
    "✨ <b>Conheça o projeto:</b> apresenta a proposta e a história do projeto.\n"
    "📰 <b>Últimos Artigos:</b> abre o acervo de artigos e análises.\n\n"
    "Se algum link não abrir, tente novamente ou acesse diretamente: "
    f'<a href="{SITE_URL}">{SITE_URL}</a>'
)


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🌐 Acessar o site", url=SITE_URL)],
        [InlineKeyboardButton("✨ Conheça o projeto", url=ABOUT_URL)],
        [InlineKeyboardButton("📰 Últimos Artigos", url=ARTICLES_URL)],
        [InlineKeyboardButton("🛟 Ajuda", callback_data="help")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        WELCOME,
        parse_mode="HTML",
        reply_markup=main_menu(),
        disable_web_page_preview=True,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        HELP_TEXT,
        parse_mode="HTML",
        reply_markup=main_menu(),
        disable_web_page_preview=True,
    )


async def help_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    await query.message.reply_text(
        HELP_TEXT,
        parse_mode="HTML",
        reply_markup=main_menu(),
        disable_web_page_preview=True,
    )


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("ajuda", help_command))
    application.add_handler(CallbackQueryHandler(help_button, pattern="^help$"))
    logging.info("BC_Staff iniciado.")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
