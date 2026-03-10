import imaplib
import email
import asyncio
import os
import json
import hashlib
import logging
from datetime import datetime, timedelta
from email.header import decode_header
import httpx

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_IDS = [
    int(os.environ["CHAT_ID_1"]),
    int(os.environ["CHAT_ID_2"]),
]
CHECK_INTERVAL = int(os.environ.get("CHECK_INTERVAL", "300"))
IMAP_SERVER = os.environ["IMAP_SERVER"]
IMAP_PORT = int(os.environ.get("IMAP_PORT", "993"))
EMAIL_USER = os.environ["EMAIL_USER"]
EMAIL_PASS = os.environ["EMAIL_PASS"]

seen_emails: set = set()
STATE_FILE = "/tmp/seen_emails.json"

def load_state():
    global seen_emails
    try:
        with open(STATE_FILE, "r") as f:
            seen_emails = set(json.load(f))
        logger.info(f"Loaded {len(seen_emails)} seen emails")
    except:
        seen_emails = set()

def save_state():
    with open(STATE_FILE, "w") as f:
        json.dump(list(seen_emails)[-1000:], f)

async def send_telegram(text: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    async with httpx.AsyncClient() as client:
        for chat_id in CHAT_IDS:
            try:
                await client.post(url, json={
                    "chat_id": chat_id,
                    "text": text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True
                })
            except Exception as e:
                logger.error(f"Telegram error: {e}")

def decode_str(s):
    if s is None:
        return ""
    decoded = decode_header(s)
    result = ""
    for part, enc in decoded:
        if isinstance(part, bytes):
            result += part.decode(enc or "utf-8", errors="ignore")
        else:
            result += str(part)
    return result

def check_emails():
    new_emails = []
    mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
    mail.login(EMAIL_USER, EMAIL_PASS)
    mail.select("INBOX")

    since_date = (datetime.now() - timedelta(hours=24)).strftime("%d-%b-%Y")
    _, messages = mail.search(None, f'(FROM "facebook" SINCE {since_date})')
    email_ids = messages[0].split()
    logger.info(f"Found {len(email_ids)} Facebook emails in last 24h")

    for eid in email_ids:
        _, msg_data = mail.fetch(eid, "(RFC822)")
        msg = email.message_from_bytes(msg_data[0][1])

        msg_id = decode_str(msg.get("Message-ID", "")) or hashlib.md5(str(eid).encode()).hexdigest()
        if msg_id in seen_emails:
            continue

        seen_emails.add(msg_id)
        subject = decode_str(msg.get("Subject", "Brak tematu"))

        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    body = part.get_payload(decode=True).decode("utf-8", errors="ignore")
                    break
        else:
            body = msg.get_payload(decode=True).decode("utf-8", errors="ignore")

        new_emails.append({
            "subject": subject,
            "body": body.strip()[:300]
        })

    mail.logout()
    return new_emails

async def run():
    load_state()
    await send_telegram("✅ <b>Beauty Rise Email Monitor uruchomiony</b>\nMonitoruję skrzynkę pod kątem powiadomień z Facebooka co 5 minut.")

    first_run = True
    while True:
        try:
            logger.info(f"Checking at {datetime.now().strftime('%H:%M:%S')}")
            new_emails = check_emails()

            if first_run:
                save_state()
                first_run = False
                logger.info(f"Seeded {len(new_emails)} existing emails")
            elif new_emails:
                for e in new_emails:
                    await send_telegram(
                        f"📧 <b>Nowy post na grupie FB</b>\n\n"
                        f"📌 {e['subject']}\n\n"
                        f"{e['body']}"
                    )
                    await asyncio.sleep(1)
                save_state()
            else:
                logger.info("No new emails")

        except Exception as e:
            logger.error(f"Error: {e}")
            await send_telegram(f"⚠️ Błąd: {str(e)[:200]}")

        await asyncio.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    asyncio.run(run())
