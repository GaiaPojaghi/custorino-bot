import asyncio
import datetime
import logging
import os
import sys
from pathlib import Path
from typing import Dict, Any
from zoneinfo import ZoneInfo

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import config
from cus_client import CusTorinoClient
from scheduler_manager import BookingScheduler

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger("CusTorinoBot")

cus_client = CusTorinoClient(
    username=config.CUS_USERNAME,
    password=config.CUS_PASSWORD,
    headless=config.HEADLESS
)

telegram_app = None
scheduler = None

# In-memory user state for conversation flow
user_states: Dict[int, Dict[str, Any]] = {}

# Orari ufficiali Palestra Free Fitness - Sala Pesi Braccini (CUS Torino)
# Lunedì - Venerdì: 4 turni da 1h30m
SLOTS_WEEKDAY = [
    "14:00 - 15:30",
    "15:30 - 17:00",
    "17:00 - 18:30",
    "18:30 - 20:00"
]

# Sabato: 4 turni da 1h30m
SLOTS_SATURDAY = [
    "10:00 - 11:30",
    "11:30 - 13:00",
    "13:00 - 14:30",
    "14:30 - 16:00"
]

def get_slots_for_day(day_idx: int) -> list:
    if day_idx == 5:  # Sabato
        return SLOTS_SATURDAY
    return SLOTS_WEEKDAY

async def send_booking_notification(
    target_date: datetime.date,
    target_time: str,
    chat_id: int,
    wait_until_midnight: bool = False
):
    """
    Called by the scheduler when booking trigger fires.
    """
    logger.info(f"Esecuzione prenotazione programmata per {target_date} alle {target_time} (chat_id: {chat_id})")
    
    if telegram_app and chat_id:
        try:
            await telegram_app.bot.send_message(
                chat_id=chat_id,
                text=f"⚡ *Avvio procedura di prenotazione!*\n"
                     f"📍 *Palestra Free Fitness Sala Braccini*\n"
                     f"📅 Data: *{target_date.strftime('%d/%m/%Y')}* ({config.DAYS_IT.get(target_date.weekday())})\n"
                     f"⏰ Ora: *{target_time}*\n"
                     f"⏳ Login effettuato, invio richiesta a mezzanotte in punto...",
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"Errore invio messaggio avvio: {e}")

    result = await cus_client.execute_booking(
        target_date=target_date,
        target_time=target_time,
        wait_until_midnight=wait_until_midnight,
        screenshot_dir=str(config.SCREENSHOTS_DIR)
    )

    if telegram_app and chat_id:
        try:
            screenshot_path = result.get("screenshot")
            msg_text = ""
            if result.get("success"):
                msg_text = (
                    f"🎉 *PRENOTAZIONE CONFERMATA CON SUCCESSO!*\n\n"
                    f"🏋️ *Palestra Free Fitness - Sala Braccini*\n"
                    f"📅 *Giorno:* {target_date.strftime('%d/%m/%Y')} ({config.DAYS_IT.get(target_date.weekday())})\n"
                    f"⏰ *Orario:* {target_time}\n"
                    f"👤 *Utente:* {config.CUS_USERNAME}\n\n"
                    f"In allegato trovi lo screenshot della schermata CUS Torino."
                )
            elif result.get("needs_certificate"):
                msg_text = (
                    f"⚠️ *PRENOTAZIONE BLOCCATA DAL CUS TORINO*\n\n"
                    f"Il portale ha rifiutato la prenotazione per il seguente motivo:\n"
                    f"📄 *Certificato Medico non ancora convalidato dalla segreteria CUS!*\n\n"
                    f"Non appena la segreteria del CUS validerà il certificato caricato in Area Riservata, "
                    f"le prenotazioni saranno sbloccate automaticamente."
                )
            else:
                err_details = result.get("error", "Slot non disponibile o errore pagina")
                msg_text = (
                    f"❌ *Esito Prenotazione:* Non riuscita\n\n"
                    f"Dettagli: {err_details}\n"
                    f"Data richiesta: {target_date.strftime('%d/%m/%Y')} {target_time}\n\n"
                    f"Verifica lo screenshot allegato."
                )

            if screenshot_path and os.path.exists(screenshot_path):
                with open(screenshot_path, "rb") as photo:
                    await telegram_app.bot.send_photo(
                        chat_id=chat_id,
                        photo=photo,
                        caption=msg_text,
                        parse_mode="Markdown"
                    )
            else:
                await telegram_app.bot.send_message(
                    chat_id=chat_id,
                    text=msg_text,
                    parse_mode="Markdown"
                )
        except Exception as e:
            logger.error(f"Errore invio notifica Telegram: {e}")

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    first_name = update.effective_user.first_name or "Studente"
    
    welcome_text = (
        f"👋 Ciao *{first_name}*!\n\n"
        f"🤖 Sono il tuo assistente automatico per la prenotazione della **Palestra Free Fitness - Sala Braccini** (CUS Torino).\n\n"
        f"📌 *Come funziona:*\n"
        f"• Seleziona giorno e ora in cui desideri andare in palestra.\n"
        f"• Sapendo che i posti escono **48 ore prima a mezzanotte**, il bot scatterà esattamente alle **00:00:00** del giorno di apertura (es. sessione di Mercoledì ➡️ prenotazione Lunedì alle 00:00:00).\n"
        f"• A mezzanotte riceverai la notifica e lo **screenshot** della prenotazione confermata!\n\n"
        f"👤 *Account configurato:* `{config.CUS_USERNAME}`\n\n"
        f"Scegli un'opzione qui sotto:"
    )

    keyboard = [
        [
            InlineKeyboardButton("📅 Prenota Slot Settimanale", callback_data="menu_book_weekly"),
            InlineKeyboardButton("⚡ Prenota Una Volta", callback_data="menu_book_once")
        ],
        [
            InlineKeyboardButton("📊 Stato Account & Certificato", callback_data="menu_status"),
            InlineKeyboardButton("📋 Mie Prenotazioni CUS", callback_data="menu_reservations")
        ],
        [
            InlineKeyboardButton("❌ I Miei Promemoria / Cancella", callback_data="menu_list_jobs"),
            InlineKeyboardButton("🧪 Test Immediato", callback_data="menu_test_now")
        ]
    ]

    await update.message.reply_text(
        welcome_text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown"
    )

async def prenota_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_day_selection(update, is_weekly=True)

async def show_day_selection(update_or_query, is_weekly: bool = True):
    if hasattr(update_or_query, "from_user") and update_or_query.from_user:
        user_id = update_or_query.from_user.id
    elif hasattr(update_or_query, "effective_user") and update_or_query.effective_user:
        user_id = update_or_query.effective_user.id
    else:
        user_id = 0

    user_states[user_id] = {"mode": "weekly" if is_weekly else "one_off"}

    title = (
        "📅 *Seleziona il giorno della settimana* in cui vuoi allenarti:\n"
        "_(La prenotazione avverrà automaticamente 48h prima a mezzanotte spaccata)_"
    )

    # Days keyboard (Mon to Sat - Gym Braccini Free Fitness is Mon-Sat)
    keyboard = [
        [
            InlineKeyboardButton("Lunedì", callback_data="day_0"),
            InlineKeyboardButton("Martedì", callback_data="day_1"),
            InlineKeyboardButton("Mercoledì", callback_data="day_2"),
        ],
        [
            InlineKeyboardButton("Giovedì", callback_data="day_3"),
            InlineKeyboardButton("Venerdì", callback_data="day_4"),
            InlineKeyboardButton("Sabato", callback_data="day_5"),
        ],
        [
            InlineKeyboardButton("🔙 Indietro", callback_data="menu_back_home")
        ]
    ]

    if hasattr(update_or_query, "message") and update_or_query.message:
        await update_or_query.message.reply_text(
            title,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )
    elif hasattr(update_or_query, "edit_message_text"):
        await update_or_query.edit_message_text(
            title,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

async def show_hour_selection(query, day_idx: int):
    day_name = config.DAYS_IT.get(day_idx, "")
    
    # Timing calculation: e.g. for Mercoledì -> notte tra Lunedì e Martedì alle 00:00:00
    prewarm_day_idx = (day_idx - 2) % 7
    opening_day_idx = (day_idx - 1) % 7
    prewarm_day_name = config.DAYS_IT.get(prewarm_day_idx, "")
    opening_day_name = config.DAYS_IT.get(opening_day_idx, "")

    text = (
        f"🏋️ *Palestra Free Fitness - Sala Pesi Braccini*\n"
        f"📅 Giorno scelto: *{day_name}*\n"
        f"⏰ La prenotazione scatterà: *nella notte tra {prewarm_day_name} e {opening_day_name} alle 00:00:00* in punto.\n\n"
        f"Seleziona lo slot orario desiderato:"
    )

    slots = get_slots_for_day(day_idx)
    keyboard = []
    for s in slots:
        keyboard.append([InlineKeyboardButton(f"🕒 {s}", callback_data=f"hour_{s}")])
    
    keyboard.append([InlineKeyboardButton("🔙 Cambia Giorno", callback_data="menu_book_weekly")])

    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown"
    )

async def handle_callback_query(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user_id = query.from_user.id
    chat_id = query.message.chat_id

    if data == "menu_back_home":
        # Re-render home
        keyboard = [
            [
                InlineKeyboardButton("📅 Prenota Slot Settimanale", callback_data="menu_book_weekly"),
                InlineKeyboardButton("⚡ Prenota Una Volta", callback_data="menu_book_once")
            ],
            [
                InlineKeyboardButton("📊 Stato Account & Certificato", callback_data="menu_status"),
                InlineKeyboardButton("📋 Mie Prenotazioni CUS", callback_data="menu_reservations")
            ],
            [
                InlineKeyboardButton("❌ I Miei Promemoria / Cancella", callback_data="menu_list_jobs"),
                InlineKeyboardButton("🧪 Test Immediato", callback_data="menu_test_now")
            ]
        ]
        await query.edit_message_text(
            f"🏠 *Menu Principale*\nAccount collegato: `{config.CUS_USERNAME}`",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

    elif data == "menu_book_weekly":
        await show_day_selection(query, is_weekly=True)

    elif data == "menu_book_once":
        await show_day_selection(query, is_weekly=False)

    elif data.startswith("day_"):
        day_idx = int(data.split("_")[1])
        if user_id not in user_states:
            user_states[user_id] = {}
        user_states[user_id]["target_day"] = day_idx
        await show_hour_selection(query, day_idx)

    elif data.startswith("hour_"):
        hour_str = data[5:]
        state = user_states.get(user_id, {})
        target_day = state.get("target_day", 0)
        mode = state.get("mode", "weekly")
        day_name = config.DAYS_IT.get(target_day, "")

        prewarm_day_idx = (target_day - 2) % 7
        opening_day_idx = (target_day - 1) % 7
        prewarm_day_name = config.DAYS_IT.get(prewarm_day_idx, "")
        opening_day_name = config.DAYS_IT.get(opening_day_idx, "")

        if mode == "weekly":
            job = scheduler.add_weekly_job(target_day, hour_str, chat_id)
            confirmation_text = (
                f"✅ *SLOT SETTIMANALE ATTIVATO!*\n\n"
                f"🏋️ *Impianto:* Palestra Free Fitness Sala Braccini\n"
                f"📅 *Giorno sessione:* Ogni *{day_name}*\n"
                f"⏰ *Orario:* *{hour_str}*\n\n"
                f"🌙 *Orario esatto di prenotazione:*\n"
                f"Il bot si collegherà in anticipo alle **23:58:30** per effettuare il login con calma, e **a mezzanotte in punto (00:00:00)** "
                f"nella notte tra {prewarm_day_name} e {opening_day_name} invierà la prenotazione all'istante!\n\n"
                f"Riceverai notifica e screenshot non appena la prenotazione sarà completata."
            )
        else:
            # One-off: calculate next occurrence of that day
            today = datetime.datetime.now(ZoneInfo("Europe/Rome")).date()
            days_ahead = (target_day - today.weekday()) % 7
            if days_ahead <= 0:
                days_ahead += 7
            target_date = today + datetime.timedelta(days=days_ahead)
            job = scheduler.add_one_off_job(target_date, hour_str, chat_id)
            confirmation_text = (
                f"✅ *PRENOTAZIONE SINGOLA PROGRAMMATA!*\n\n"
                f"🏋️ *Impianto:* Palestra Free Fitness Sala Braccini\n"
                f"📅 *Data:* *{target_date.strftime('%d/%m/%Y')}* ({day_name})\n"
                f"⏰ *Orario:* *{hour_str}*\n\n"
                f"🌙 *Prenotazione:* nella notte tra {prewarm_day_name} e {opening_day_name} alle 00:00:00.\n"
                f"Riceverai notifica e screenshot a prenotazione avvenuta."
            )

        keyboard = [
            [InlineKeyboardButton("📋 I Miei Slot Attivi", callback_data="menu_list_jobs")],
            [InlineKeyboardButton("🏠 Torna al Menu", callback_data="menu_back_home")]
        ]
        await query.edit_message_text(
            confirmation_text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

    elif data == "menu_status":
        await query.edit_message_text(
            "⏳ *Interrogazione portale CUS Torino in corso...*\nControllo credenziali e certificato medico...",
            parse_mode="Markdown"
        )
        status_data = await cus_client.get_status_overview()
        if not status_data.get("success"):
            status_text = (
                f"❌ *Errore di accesso al CUS Torino:*\n"
                f"{status_data.get('error')}\n\n"
                f"Verifica le credenziali in `.env`."
            )
        else:
            cert_res = status_data.get("certificate", {})
            cert_status = cert_res.get("raw_summary", "Non trovato")
            sub_date = cert_res.get("submission_date", "N/D")
            icon = "✅" if cert_res.get("is_validated") else "⏳"

            status_text = (
                f"📊 *STATO ACCOUNT CUS TORINO*\n\n"
                f"👤 *Email:* `{config.CUS_USERNAME}`\n"
                f"🪪 *CUS Card:* Attiva (Convenzione PoliTO)\n\n"
                f"🏥 *Certificato Medico:* {icon} *{cert_status}*\n"
                f"📅 *Data caricamento:* {sub_date}\n\n"
            )
            if not cert_res.get("is_validated"):
                status_text += (
                    f"⚠️ *Nota:* Il certificato è stato caricato ma attende la validazione "
                    f"manuale da parte degli uffici CUS Torino. Non appena convalidato, "
                    f"il bot potrà finalizzare le prenotazioni."
                )

        keyboard = [[InlineKeyboardButton("🔙 Torna al Menu", callback_data="menu_back_home")]]
        await query.edit_message_text(
            status_text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

    elif data == "menu_reservations":
        await query.edit_message_text("⏳ Recupero prenotazioni attive da CUS Torino...", parse_mode="Markdown")
        res = await cus_client.get_reservations_list()

        if not res:
            res_text = "Nessuna prenotazione attiva trovata sul portale CUS Torino."
        else:
            res_text = "\n\n".join([f"• {r}" for r in res])

        text = f"📋 *LE TUE PRENOTAZIONI ATTIVE:*\n\n{res_text}"
        keyboard = [[InlineKeyboardButton("🔙 Torna al Menu", callback_data="menu_back_home")]]
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

    elif data == "menu_list_jobs":
        jobs = scheduler.list_jobs()
        if not jobs:
            text = "ℹ️ Non hai nessun promemoria di prenotazione attivo."
            keyboard = [
                [InlineKeyboardButton("➕ Aggiungi Prenotazione", callback_data="menu_book_weekly")],
                [InlineKeyboardButton("🏠 Menu Principale", callback_data="menu_back_home")]
            ]
        else:
            text = "📋 *LE TUE PRENOTAZIONI PROGRAMMATE:*\n\n"
            keyboard = []
            for j in jobs:
                j_id = j.get("job_id")
                j_type = "Ricorrente" if j.get("type") == "weekly" else "Singola"
                j_day = j.get("target_day_name", "")
                j_time = j.get("target_time", "")
                text += f"• *{j_type}:* {j_day} alle {j_time}\n"
                keyboard.append([InlineKeyboardButton(f"❌ Cancella {j_day} {j_time}", callback_data=f"del_{j_id}")])
            keyboard.append([InlineKeyboardButton("🏠 Menu Principale", callback_data="menu_back_home")])

        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

    elif data.startswith("del_"):
        job_id = data.replace("del_", "")
        scheduler.remove_job(job_id)
        keyboard = [
            [InlineKeyboardButton("📋 Visualizza Rimanenti", callback_data="menu_list_jobs")],
            [InlineKeyboardButton("🏠 Menu Principale", callback_data="menu_back_home")]
        ]
        await query.edit_message_text(
            "🗑️ Prenotazione rimossa con successo!",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

    elif data == "menu_test_now":
        await query.edit_message_text(
            "🧪 *Avvio Test Immediato...*\nSto eseguendo un tentativo di accesso e lettura slot...",
            parse_mode="Markdown"
        )
        # Execute test immediately for tomorrow's date
        test_date = datetime.datetime.now(ZoneInfo("Europe/Rome")).date() + datetime.timedelta(days=1)
        res = await cus_client.execute_booking(
            target_date=test_date,
            target_time="17:00 - 18:30",
            wait_until_midnight=False,
            screenshot_dir=str(config.SCREENSHOTS_DIR)
        )
        
        screenshot_path = res.get("screenshot")
        msg = f"🧪 *Risultato Test:*\n{res.get('message', res.get('error'))}"
        if res.get("needs_certificate"):
            msg += "\n\n⚠️ Il portale richiede la validazione del certificato medico."

        keyboard = [[InlineKeyboardButton("🏠 Menu Principale", callback_data="menu_back_home")]]
        if screenshot_path and os.path.exists(screenshot_path):
            with open(screenshot_path, "rb") as p:
                await query.message.reply_photo(
                    photo=p,
                    caption=msg,
                    reply_markup=InlineKeyboardMarkup(keyboard),
                    parse_mode="Markdown"
                )
        else:
            await query.edit_message_text(
                msg,
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode="Markdown"
            )

async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await update.message.reply_text("⏳ Verifica stato in corso...")
    status_data = await cus_client.get_status_overview()
    if not status_data.get("success"):
        await msg.edit_text(f"❌ Errore login: {status_data.get('error')}")
        return
    cert_res = status_data.get("certificate", {})
    status = cert_res.get("raw_summary", "Non trovato")
    sub_date = cert_res.get("submission_date", "N/D")
    icon = "✅" if cert_res.get("is_validated") else "⏳"
    
    await msg.edit_text(
        f"📊 *STATO ACCOUNT CUS TORINO*\n\n"
        f"👤 *Email:* `{config.CUS_USERNAME}`\n"
        f"🪪 *CUS Card:* Attiva\n"
        f"🏥 *Certificato Medico:* {icon} *{status}*\n"
        f"📅 *Caricato il:* {sub_date}\n\n"
        f"Programma settimanale attivo con {len(scheduler.list_jobs())} slot programmati.",
        parse_mode="Markdown"
    )

async def test_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await update.message.reply_text("🧪 *Avvio Test Immediato...*\nSto eseguendo l'accesso e la cattura della schermata CUS...", parse_mode="Markdown")
    test_date = datetime.date.today() + datetime.timedelta(days=1)
    res = await cus_client.execute_booking(
        target_date=test_date,
        target_time="17:00 - 18:30",
        wait_until_midnight=False,
        screenshot_dir=str(config.SCREENSHOTS_DIR)
    )
    screenshot_path = res.get("screenshot")
    text_res = f"🧪 *Risultato Test:*\n{res.get('message', res.get('error'))}"
    if res.get("needs_certificate"):
        text_res += "\n\n⚠️ Il portale richiede la validazione del certificato medico da parte della segreteria CUS per aprire il calendario slot."

    if screenshot_path and os.path.exists(screenshot_path):
        with open(screenshot_path, "rb") as p:
            await update.message.reply_photo(photo=p, caption=text_res, parse_mode="Markdown")
    else:
        await msg.edit_text(text_res, parse_mode="Markdown")

async def post_init(app):
    global scheduler
    if not scheduler.scheduler.running:
        scheduler.scheduler.start()
        logger.info("Scheduler avviato con successo all'interno dell'event loop di Telegram.")

def main():
    global telegram_app, scheduler

    # Initialize Scheduler
    scheduler = BookingScheduler(execute_callback=send_booking_notification)

    if not config.TELEGRAM_BOT_TOKEN:
        print("\n" + "="*60)
        print("ATTENZIONE: TELEGRAM_BOT_TOKEN non è ancora configurato in .env!")
        print("Crea il tuo bot su Telegram parlando con @BotFather e inserisci il token.")
        print("="*60 + "\n")

    # Initialize Telegram Application
    if config.TELEGRAM_BOT_TOKEN:
        telegram_app = (
            ApplicationBuilder()
            .token(config.TELEGRAM_BOT_TOKEN)
            .post_init(post_init)
            .build()
        )

        telegram_app.add_handler(CommandHandler("start", start_command))
        telegram_app.add_handler(CommandHandler("prenota", prenota_command))
        telegram_app.add_handler(CommandHandler("stato", status_command))
        telegram_app.add_handler(CommandHandler("test", test_command))
        telegram_app.add_handler(CallbackQueryHandler(handle_callback_query))

        logger.info("Bot Telegram avviato e in ascolto...")
        telegram_app.run_polling()
    else:
        logger.warning("Bot non avviato: manca TELEGRAM_BOT_TOKEN in .env.")

if __name__ == "__main__":
    main()
