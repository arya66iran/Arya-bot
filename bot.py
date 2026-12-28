import json
import os
import urllib.parse
import urllib.request
from pathlib import Path
from datetime import datetime, timezone, timedelta

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    raise SystemExit("Missing TELEGRAM_BOT_TOKEN secret")

API = f"https://api.telegram.org/bot{TOKEN}"
CHANNEL = os.environ.get("TARGET_CHANNEL", "@games_shots")
ADMIN_IDS = {x.strip() for x in os.environ.get("ADMIN_IDS", "").split(",") if x.strip()}
OFFSET_FILE = Path("offset.json")
STATE_FILE = Path("state.json")


def api(method, data=None):
    body = urllib.parse.urlencode(data or {}).encode()
    req = urllib.request.Request(f"{API}/{method}", data=body)
    with urllib.request.urlopen(req, timeout=40) as response:
        result = json.loads(response.read().decode())
    if not result.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {result}")
    return result.get("result")


def send(chat_id, text, reply_markup=None):
    data = {"chat_id": chat_id, "text": text}
    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
    return api("sendMessage", data)


def send_photo(chat_id, file_id, caption, reply_markup=None):
    data = {"chat_id": chat_id, "photo": file_id, "caption": caption}
    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
    return api("sendPhoto", data)


def week_key(day=None):
    day = day or datetime.now(timezone.utc).date()
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def load_state():
    if not STATE_FILE.exists():
        return {"submissions": {}, "votes": {}, "last_announced_week": ""}
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    state.setdefault("submissions", {})
    state.setdefault("votes", {})
    state.setdefault("last_announced_week", "")
    return state


def is_admin(user_id):
    return str(user_id) in ADMIN_IDS


def publish_submission(state, submission_id):
    item = state["submissions"].get(submission_id)
    if not item or item.get("status") != "pending":
        return False
    caption = (
        f"📸 شات شماره {submission_id}\n"
        f"شرکت‌کننده: {item.get('username') or 'بدون نام کاربری'}\n\n"
        "برای رأی دادن، دکمه زیر را بزنید. هر نفر در هر هفته فقط یک رأی دارد؛ "
        "رأی قبلی با انتخاب عکس دیگر جابه‌جا می‌شود."
    )
    keyboard = {"inline_keyboard": [[{"text": "🗳 رأی به این شات", "callback_data": f"vote:{submission_id}"}]]}
    message = send_photo(CHANNEL, item["file_id"], caption, keyboard)
    item["status"] = "published"
    item["channel_message_id"] = message["message_id"]
    item["week"] = week_key()
    return True


def handle_message(message, state):
    chat_id = message.get("chat", {}).get("id")
    user = message.get("from", {})
    user_id = user.get("id")
    text = (message.get("text") or "").strip()

    if not chat_id or not user_id:
        return

    if text in ("/start", "/help"):
        send(chat_id,
             "به PicWar خوش آمدی! 📸\n"
             "عکست را همین‌جا ارسال کن تا برای مسابقه بررسی شود.\n"
             "عکس‌های تأییدشده در کانال @games_shots منتشر می‌شوند و اعضا رأی می‌دهند.\n"
             "هر هفته یک شات برتر انتخاب می‌شود.\n\n"
             "برای دیدن شناسه عددی تلگرامت: /id")
        return

    if text == "/id":
        send(chat_id, f"شناسه تلگرام شما: {user_id}")
        return

    if text == "/pending":
        if not is_admin(user_id):
            send(chat_id, "این دستور فقط برای مدیر مسابقه است.")
            return
        pending = [(sid, item) for sid, item in state["submissions"].items()
                   if item.get("status") == "pending"]
        if not pending:
            send(chat_id, "عکس تأییدنشده‌ای وجود ندارد.")
            return
        for sid, item in pending[:20]:
            caption = f"درخواست {sid}\nاز: {item.get('username') or item.get('user_id')}\n{item.get('caption', '')}"
            keyboard = {"inline_keyboard": [[
                {"text": "تأیید و انتشار", "callback_data": f"approve:{sid}"},
                {"text": "رد", "callback_data": f"reject:{sid}"}
            ]]}
            send_photo(chat_id, item["file_id"], caption[:1000], keyboard)
        return

    if text.startswith("/"):
        send(chat_id, "برای شرکت در مسابقه، عکس را به‌صورت تصویر ارسال کن. /help")
        return

    photos = message.get("photo") or []
    if photos:
        current_week = week_key()
        # One submission per person per week keeps the contest fair and manageable.
        already = any(
            str(item.get("user_id")) == str(user_id)
            and item.get("week_submitted") == current_week
            and item.get("status") != "rejected"
            for item in state["submissions"].values()
        )
        if already:
            send(chat_id, "این هفته قبلاً یک عکس فرستاده‌ای. هفته بعد می‌توانی عکس جدید بفرستی.")
            return
        submission_id = str(max([int(x) for x in state["submissions"].keys()] + [0]) + 1)
        state["submissions"][submission_id] = {
            "file_id": photos[-1]["file_id"],
            "user_id": user_id,
            "username": ("@" + user.get("username")) if user.get("username") else "",
            "caption": message.get("caption", ""),
            "status": "pending",
            "week_submitted": current_week,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        send(chat_id, "عکست دریافت شد و در انتظار تأیید مدیر مسابقه است. پس از تأیید در کانال منتشر می‌شود.")
        return

    send(chat_id, "برای شرکت در PicWar یک عکس ارسال کن. /help")


def handle_callback(query, state):
    data = query.get("data", "")
    user = query.get("from", {})
    user_id = user.get("id")
    query_id = query.get("id")
    message = query.get("message", {})
    chat_id = message.get("chat", {}).get("id")

    if data.startswith("approve:") or data.startswith("reject:"):
        if not is_admin(user_id):
            api("answerCallbackQuery", {"callback_query_id": query_id, "text": "فقط مدیر مسابقه می‌تواند این کار را انجام دهد.", "show_alert": "true"})
            return
        action, submission_id = data.split(":", 1)
        item = state["submissions"].get(submission_id)
        if not item or item.get("status") != "pending":
            api("answerCallbackQuery", {"callback_query_id": query_id, "text": "این درخواست قبلاً بررسی شده است."})
            return
        if action == "approve":
            publish_submission(state, submission_id)
            api("answerCallbackQuery", {"callback_query_id": query_id, "text": "عکس در کانال منتشر شد."})
            if chat_id:
                send(chat_id, f"درخواست {submission_id} تأیید و منتشر شد.")
        else:
            item["status"] = "rejected"
            api("answerCallbackQuery", {"callback_query_id": query_id, "text": "عکس رد شد."})
            if chat_id:
                send(chat_id, f"درخواست {submission_id} رد شد.")
        return

    if data.startswith("vote:"):
        submission_id = data.split(":", 1)[1]
        item = state["submissions"].get(submission_id)
        if not item or item.get("status") != "published":
            api("answerCallbackQuery", {"callback_query_id": query_id, "text": "این شات در دسترس نیست.", "show_alert": "true"})
            return
        wk = item.get("week") or week_key()
        if wk != week_key():
            api("answerCallbackQuery", {"callback_query_id": query_id, "text": "مهلت رأی‌گیری این شات تمام شده است.", "show_alert": "true"})
            return
        votes = state["votes"].setdefault(wk, {})
        previous = votes.get(str(user_id))
        votes[str(user_id)] = submission_id
        message_text = "رأی شما ثبت شد."
        if previous == submission_id:
            message_text = "رأی شما برای همین شات ثبت شده است."
        elif previous:
            message_text = "رأی شما به شات جدید منتقل شد."
        api("answerCallbackQuery", {"callback_query_id": query_id, "text": message_text})


def announce_previous_week(state):
    today = datetime.now(timezone.utc).date()
    current = week_key(today)
    previous = week_key(today - timedelta(days=7))
    if state.get("last_announced_week") == previous or current == previous:
        return
    candidates = [
        (sid, item) for sid, item in state["submissions"].items()
        if item.get("status") == "published" and item.get("week") == previous
    ]
    if candidates:
        counts = {}
        for voter, sid in state["votes"].get(previous, {}).items():
            counts[sid] = counts.get(sid, 0) + 1
        highest = max((counts.get(sid, 0) for sid, _ in candidates), default=0)
        winners = [(sid, item) for sid, item in candidates if counts.get(sid, 0) == highest]
        if highest == 0:
            send(CHANNEL, f"🏁 مسابقه هفته {previous} تمام شد؛ رأیی ثبت نشد.")
        elif len(winners) == 1:
            sid, winner = winners[0]
            send_photo(CHANNEL, winner["file_id"],
                       f"🏆 شات برتر هفته {previous}\n"
                       f"شماره شات: {sid}\n"
                       f"تعداد رأی: {highest}\n\nتبریک به برنده!")
        else:
            send(CHANNEL, f"🏆 مسابقه هفته {previous} با تساوی به پایان رسید. تعداد رأی برترین شات‌ها: {highest}")
    else:
        send(CHANNEL, f"🏁 مسابقه هفته {previous} برگزار نشد؛ عکسی برای داوری ثبت نشده بود.")
    state["last_announced_week"] = previous


def main():
    offset = int(OFFSET_FILE.read_text().strip()) if OFFSET_FILE.exists() else 0
    state = load_state()
    announce_previous_week(state)
    updates = api("getUpdates", {
        "offset": offset,
        "timeout": 0,
        "allowed_updates": json.dumps(["message", "callback_query"])
    })
    next_offset = offset
    for update in updates or []:
        next_offset = max(next_offset, update["update_id"] + 1)
        if "message" in update:
            handle_message(update["message"], state)
        elif "callback_query" in update:
            handle_callback(update["callback_query"], state)
    OFFSET_FILE.write_text(str(next_offset) + "\n")
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
