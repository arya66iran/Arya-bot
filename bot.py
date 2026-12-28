import json
import os
import urllib.parse
import urllib.request
from pathlib import Path
from datetime import datetime, timezone

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    raise SystemExit("Missing TELEGRAM_BOT_TOKEN secret")
API = f"https://api.telegram.org/bot{TOKEN}"
STATE = Path("offset.json")

def call(method, data=None):
    body = urllib.parse.urlencode(data or {}).encode()
    req = urllib.request.Request(f"{API}/{method}", data=body)
    with urllib.request.urlopen(req, timeout=30) as response:
        result = json.loads(response.read().decode())
    if not result.get("ok"):
        raise RuntimeError(result)
    return result

def send(chat_id, text):
    call("sendMessage", {"chat_id": chat_id, "text": text})

def main():
    offset = int(STATE.read_text().strip()) if STATE.exists() else 0
    updates = call("getUpdates", {"offset": offset, "timeout": 0, "allowed_updates": '["message"]'})
    next_offset = offset
    for update in updates.get("result", []):
        next_offset = max(next_offset, update["update_id"] + 1)
        message = update.get("message", {})
        chat = message.get("chat", {}).get("id")
        text = (message.get("text") or "").strip()
        if not chat:
            continue
        if text in ("/start", "/help"):
            send(chat, "سلام! من Arya Bot هستم.\nدستورها:\n/time - زمان UTC\n/help - راهنما")
        elif text == "/time":
            now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            send(chat, "زمان UTC: " + now)
        else:
            send(chat, "پیامت دریافت شد. برای راهنما /help را بفرست.")
    STATE.write_text(str(next_offset) + "\n")

if __name__ == "__main__":
    main()
