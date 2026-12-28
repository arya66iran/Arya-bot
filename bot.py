import json
import os
import secrets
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


def answer_callback(query_id, text, alert=False):
    api("answerCallbackQuery", {
        "callback_query_id": query_id,
        "text": text,
        "show_alert": "true" if alert else "false"
    })


def week_key(day=None):
    day = day or datetime.now(timezone.utc).date()
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def load_state():
    if not STATE_FILE.exists():
        return {"submissions": {}, "votes": {}, "last_announced_week": "",
                "weekly_results": {}, "users": {}}
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    state.setdefault("submissions", {})
    state.setdefault("votes", {})
    state.setdefault("last_announced_week", "")
    state.setdefault("weekly_results", {})
    state.setdefault("users", {})
    state.setdefault("vote_events", [])
    state.setdefault("fraud_alerts", [])
    state.setdefault("topic_poll_week", "")
    state.setdefault("raffle_results", {})
    return state


def save_user(state, user):
    uid = str(user.get("id", ""))
    if not uid:
        return
    profile = state["users"].setdefault(uid, {
        "username": "", "first_name": "", "joined_at": datetime.now(timezone.utc).isoformat()
    })
    profile["username"] = user.get("username", profile.get("username", ""))
    profile["first_name"] = user.get("first_name", profile.get("first_name", ""))


def is_admin(user_id):
    return str(user_id) in ADMIN_IDS


def user_label(user_id, state):
    profile = state["users"].get(str(user_id), {})
    username = profile.get("username")
    if username:
        return "@" + username
    return profile.get("first_name") or ("کاربر " + str(user_id)[-4:])


def submissions_for_user(state, user_id):
    return [x for x in state["submissions"].values()
            if str(x.get("user_id")) == str(user_id)]


def vote_counts(state, wk=None):
    wk = wk or week_key()
    counts = {}
    for sid in state["votes"].get(wk, {}).values():
        counts[sid] = counts.get(sid, 0) + 1
    return counts


def published_this_week(state):
    wk = week_key()
    return [(sid, item) for sid, item in state["submissions"].items()
            if item.get("status") == "published" and item.get("week") == wk]


def photo_caption(state, submission_id):
    item = state["submissions"].get(submission_id, {})
    wk = item.get("week") or week_key()
    entries = [(sid, data) for sid, data in state["submissions"].items()
               if data.get("status") == "published" and data.get("week") == wk]
    entries.sort(key=lambda pair: int(pair[0]) if str(pair[0]).isdigit() else str(pair[0]))
    position = next((index for index, pair in enumerate(entries, 1)
                     if pair[0] == submission_id), len(entries) or 1)
    total = len(entries) or 1
    counts = vote_counts(state, wk)
    score = counts.get(submission_id, 0)
    player = user_label(item.get("user_id"), state) if item.get("user_id") is not None else "نامشخص"

    raw = (item.get("caption") or "").strip()
    game_name = "ثبت نشده"
    description = "ثبت نشده"
    other_lines = []
    for line in raw.splitlines():
        stripped = line.strip()
        lower = stripped.lower()
        if lower.startswith("نام بازی:") or lower.startswith("بازی:"):
            game_name = stripped.split(":", 1)[1].strip() or "ثبت نشده"
        elif lower.startswith("description:") or lower.startswith("توضیحات:"):
            description = stripped.split(":", 1)[1].strip() or "ثبت نشده"
        elif stripped:
            other_lines.append(stripped)
    if description == "ثبت نشده" and other_lines:
        description = " ".join(other_lines)
    description = description[:550]

    return (
        f"📸 شات {position} از {total}\n"
        f"👤 بازیکن: {player}\n"
        f"🏆 امتیاز: {score}\n"
        f"🎮 نام بازی: {game_name}\n"
        f"📝 Description: {description}"
    )


def vote_keyboard(state, submission_id):
    wk = state["submissions"].get(submission_id, {}).get("week") or week_key()
    count = vote_counts(state, wk).get(submission_id, 0)
    return {"inline_keyboard": [[
        {"text": f"🗳 رأی دادن | {count}", "callback_data": f"vote:{submission_id}"}
    ]]}


def refresh_vote_post(state, submission_id):
    item = state["submissions"].get(submission_id)
    if not item or not item.get("channel_message_id"):
        return
    try:
        api("editMessageCaption", {
            "chat_id": CHANNEL,
            "message_id": item["channel_message_id"],
            "caption": photo_caption(state, submission_id),
            "reply_markup": json.dumps(vote_keyboard(state, submission_id), ensure_ascii=False)
        })
    except Exception:
        pass


def publish_submission(state, submission_id):
    item = state["submissions"].get(submission_id)
    if not item or item.get("status") != "approved":
        return False
    wk = week_key()
    item["week"] = wk
    item["status"] = "published"
    caption = photo_caption(state, submission_id)
    keyboard = vote_keyboard(state, submission_id)
    message = send_photo(CHANNEL, item["file_id"], caption, keyboard)
    item["channel_message_id"] = message["message_id"]
    # Keep every post's "X of Y" label accurate as the weekly gallery grows.
    for sid, published_item in state["submissions"].items():
        if published_item.get("status") == "published" and published_item.get("week") == wk:
            refresh_vote_post(state, sid)
    return True


def profile_text(state, user_id):
    entries = submissions_for_user(state, user_id)
    approved = [x for x in entries if x.get("status") == "published"]
    wins = sum(1 for result in state["weekly_results"].values()
               if str(user_id) in [str(x) for x in result.get("winner_user_ids", [])])
    total_votes = 0
    for wk, votes in state["votes"].items():
        total_votes += sum(1 for sid in votes.values()
                           if sid in state["submissions"]
                           and str(state["submissions"][sid].get("user_id")) == str(user_id))
    return (
        "👤 پروفایل شما\n"
        f"نام: {user_label(user_id, state)}\n"
        f"عکس‌های ارسال‌شده: {len(entries)}\n"
        f"عکس‌های منتشرشده: {len(approved)}\n"
        f"رأی‌های دریافت‌شده: {total_votes}\n"
        f"قهرمانی هفتگی: {wins}"
    )


def leaderboard_text(state):
    stats = {}
    for uid, profile in state["users"].items():
        stats[uid] = {"published": 0, "votes": 0, "wins": 0, "name": user_label(uid, state)}
    for item in state["submissions"].values():
        if item.get("status") == "published":
            uid = str(item.get("user_id"))
            stats.setdefault(uid, {"published": 0, "votes": 0, "wins": 0, "name": user_label(uid, state)})
            stats[uid]["published"] += 1
    for wk, votes in state["votes"].items():
        for sid in votes.values():
            item = state["submissions"].get(sid)
            if item:
                uid = str(item.get("user_id"))
                stats.setdefault(uid, {"published": 0, "votes": 0, "wins": 0, "name": user_label(uid, state)})
                stats[uid]["votes"] += 1
    for result in state["weekly_results"].values():
        for uid in result.get("winner_user_ids", []):
            uid = str(uid)
            stats.setdefault(uid, {"published": 0, "votes": 0, "wins": 0, "name": user_label(uid, state)})
            stats[uid]["wins"] += 1
    ordered = sorted(stats.items(), key=lambda pair: (
        pair[1]["wins"], pair[1]["votes"], pair[1]["published"]), reverse=True)
    if not ordered:
        return "🏆 هنوز رتبه‌بندی‌ای وجود ندارد."
    lines = ["🏆 جدول رتبه‌بندی PicWar", ""]
    for index, (_, item) in enumerate(ordered[:10], 1):
        lines.append(f"{index}. {item['name']} — {item['wins']} قهرمانی | {item['votes']} رأی | {item['published']} شات")
    return "\n".join(lines)


def contest_text(state):
    wk = week_key()
    entries = published_this_week(state)
    counts = vote_counts(state, wk)
    lines = [f"📊 آمار مسابقه {wk}", f"شات‌های منتشرشده: {len(entries)}",
             f"کل رأی‌ها: {sum(counts.values())}", ""]
    if entries:
        for sid, item in sorted(entries, key=lambda pair: counts.get(pair[0], 0), reverse=True):
            lines.append(f"شات {sid}: {counts.get(sid, 0)} رأی")
    else:
        lines.append("هنوز شاتی برای این هفته منتشر نشده است.")
    return "\n".join(lines)


def history_text(state):
    results = state["weekly_results"]
    if not results:
        return "📚 هنوز نتیجه‌ای در آرشیو ثبت نشده است."
    lines = ["📚 آرشیو برندگان PicWar", ""]
    for wk in sorted(results.keys(), reverse=True)[:12]:
        result = results[wk]
        ids = result.get("winner_user_ids", [])
        if not ids:
            lines.append(f"{wk}: بدون برنده")
        else:
            names = "، ".join(user_label(uid, state) for uid in ids)
            lines.append(f"{wk}: {names} — {result.get('votes', 0)} رأی")
    return "\n".join(lines)



def trend_text(state, submission_id=None):
    wk = week_key()
    entries = dict(published_this_week(state))
    if submission_id:
        if submission_id not in entries:
            return "این شات در مسابقه هفته جاری منتشر نشده است."
        title = f"روند رأی شات {submission_id}"
    else:
        title = "روند رأی‌های مسابقه این هفته"
    buckets = [0] * 7
    for event in state.get("vote_events", []):
        if event.get("week") != wk:
            continue
        if submission_id and event.get("submission_id") != submission_id:
            continue
        try:
            day = datetime.fromisoformat(event["at"]).astimezone(timezone.utc).weekday()
            buckets[day] += 1
        except Exception:
            continue
    if not any(buckets):
        return title + "\nهنوز داده کافی برای نمودار وجود ندارد. از این هفته رأی‌ها به‌تدریج ثبت می‌شوند."
    labels = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه"]
    maximum = max(buckets) or 1
    lines = [title, ""]
    for label, count in zip(labels, buckets):
        bar = "▰" * max(1, round(count / maximum * 10)) if count else "·"
        lines.append(f"{label}: {bar} {count}")
    lines.append(f"مجموع رأی‌های ثبت‌شده در نمودار: {sum(buckets)}")
    if not state.get("vote_events"):
        lines.append("توجه: رأی‌های قدیمی‌تر از فعال‌شدن این قابلیت در نمودار نیستند.")
    return "\n".join(lines)


def send_weekly_topic_poll(state):
    wk = week_key()
    if state.get("topic_poll_week") == wk:
        return
    options = ["طبیعت و منظره", "گیمینگ و بازی‌ها", "پرتره و چهره", "عکاسی شبانه", "معماری و شهر", "آزاد"]
    api("sendPoll", {
        "chat_id": CHANNEL,
        "question": "موضوع مسابقه بعدی PicWar چه باشد؟",
        "options": json.dumps(options, ensure_ascii=False),
        "is_anonymous": "true",
        "allows_multiple_answers": "false",
        "open_period": 86400
    })
    state["topic_poll_week"] = wk


def alert_suspicious_votes(state, submission_id):
    now = datetime.now(timezone.utc)
    recent = 0
    for event in state.get("vote_events", []):
        if event.get("week") != week_key() or event.get("submission_id") != submission_id:
            continue
        try:
            at = datetime.fromisoformat(event["at"])
            if (now - at).total_seconds() <= 600:
                recent += 1
        except Exception:
            continue
    alert_key = f"{week_key()}:{submission_id}"
    if recent >= 8 and alert_key not in state["fraud_alerts"]:
        state["fraud_alerts"].append(alert_key)
        warning = (
            f"⚠️ فعالیت رأی‌گیری غیرعادی\nشات: {submission_id}\n"
            f"{recent} رأی در حدود ۱۰ دقیقه ثبت شده است. این فقط یک هشدار آماری است و تقلب را اثبات نمی‌کند."
        )
        for admin_id in ADMIN_IDS:
            try:
                send(admin_id, warning)
            except Exception:
                pass


def raffle_current_week(state):
    wk = week_key()
    if wk in state["raffle_results"]:
        uid = state["raffle_results"][wk]
        return f"قرعه‌کشی این هفته قبلاً انجام شده است. برنده: {user_label(uid, state)}"
    eligible = sorted(set(
        str(item.get("user_id")) for _, item in published_this_week(state)
        if item.get("user_id") is not None
    ))
    if not eligible:
        return "هنوز شرکت‌کننده واجد شرایطی برای قرعه‌کشی این هفته وجود ندارد."
    winner_id = secrets.choice(eligible)
    state["raffle_results"][wk] = winner_id
    result = f"🎁 برنده قرعه‌کشی PicWar هفته {wk}: {user_label(winner_id, state)}"
    return result


def admin_panel(chat_id):
    keyboard = {"inline_keyboard": [
        [{"text": "📥 عکس‌های در انتظار", "callback_data": "admin:pending"}],
        [{"text": "📊 آمار مسابقه", "callback_data": "admin:stats"},
         {"text": "🏆 رتبه‌بندی", "callback_data": "admin:top"}],
        [{"text": "📚 آرشیو برندگان", "callback_data": "admin:history"}],
        [{"text": "📈 روند رأی‌ها", "callback_data": "admin:trend"},
         {"text": "🎁 قرعه‌کشی", "callback_data": "admin:raffle"}],
        [{"text": "📢 اعلام نتیجه هفته", "callback_data": "admin:announce"}]
    ]}
    send(chat_id, "🛠 پنل مدیریت PicWar", keyboard)


def show_pending(chat_id, state):
    pending = [(sid, item) for sid, item in state["submissions"].items()
               if item.get("status") == "pending"]
    if not pending:
        send(chat_id, "عکس تأییدنشده‌ای وجود ندارد.")
        return
    for sid, item in pending[:20]:
        caption = (f"درخواست {sid}\nاز: {item.get('username') or item.get('user_id')}\n"
                   f"{item.get('caption', '')}")[:1000]
        keyboard = {"inline_keyboard": [[
            {"text": "✅ تأیید (بدون انتشار)", "callback_data": f"approve:{sid}"},
            {"text": "❌ رد", "callback_data": f"reject:{sid}"}
        ]]}
        send_photo(chat_id, item["file_id"], caption, keyboard)


def announce_week(state, wk):
    if wk in state["weekly_results"]:
        return "نتیجه این هفته قبلاً اعلام شده است."
    candidates = [(sid, item) for sid, item in state["submissions"].items()
                  if item.get("status") == "published" and item.get("week") == wk]
    if not candidates:
        state["last_announced_week"] = wk
        state["weekly_results"][wk] = {"winner_user_ids": [], "winner_submission_ids": [], "votes": 0}
        return "برای این هفته شات منتشرشده‌ای وجود ندارد؛ پیامی در کانال ارسال نشد."
    counts = vote_counts(state, wk)
    highest = max((counts.get(sid, 0) for sid, _ in candidates), default=0)
    winners = [(sid, item) for sid, item in candidates if counts.get(sid, 0) == highest]
    winner_ids = list(dict.fromkeys(str(item.get("user_id")) for _, item in winners))
    state["weekly_results"][wk] = {
        "winner_user_ids": winner_ids,
        "winner_submission_ids": [sid for sid, _ in winners],
        "votes": highest
    }
    state["last_announced_week"] = wk
    return f"نتیجه هفته {wk} محاسبه و در آمار داخلی ثبت شد؛ برای انتشار در کانال باید جداگانه دستور انتشار بدهی."


def handle_message(message, state):
    chat_id = message.get("chat", {}).get("id")
    user = message.get("from", {})
    user_id = user.get("id")
    text = (message.get("text") or "").strip()
    if not chat_id or not user_id:
        return
    save_user(state, user)

    if text in ("/start", "/help"):
        send(chat_id,
             "به PicWar خوش آمدی! 📸\n"
             "عکست را همین‌جا ارسال کن تا برای مسابقه بررسی شود.\n"
             "عکس پس از تأیید مدیر فقط با دستور دستی مدیر در کانال @games_shots منتشر می‌شود.\n"
             "برای نمایش نام بازی و توضیحات، هنگام ارسال عکس این قالب را در کپشن بنویس:\n"
             "نام بازی: نام بازی\nDescription: توضیحات عکس\n\n"
             "دستورها:\n/me پروفایل و آمار من\n/top جدول رتبه‌بندی\n/stats آمار مسابقه جاری\n/trend نمودار روند رأی‌ها\n/id شناسه تلگرام\n/publish شناسه عکس (فقط مدیر؛ انتشار دستی در کانال)")
        return
    if text == "/id":
        send(chat_id, f"شناسه تلگرام شما: {user_id}")
        return
    if text == "/me":
        send(chat_id, profile_text(state, user_id))
        return
    if text == "/top":
        send(chat_id, leaderboard_text(state))
        return
    if text == "/stats":
        send(chat_id, contest_text(state))
        return
    if text == "/history":
        send(chat_id, history_text(state))
        return
    if text.startswith("/trend"):
        parts = text.split(maxsplit=1)
        send(chat_id, trend_text(state, parts[1] if len(parts) > 1 else None))
        return
    if text == "/admin":
        if is_admin(user_id):
            admin_panel(chat_id)
        else:
            send(chat_id, "این دستور فقط برای مدیر مسابقه است.")
        return
    if text == "/pending":
        if is_admin(user_id):
            show_pending(chat_id, state)
        else:
            send(chat_id, "این دستور فقط برای مدیر مسابقه است.")
        return
    if text.startswith("/publish"):
        if not is_admin(user_id):
            send(chat_id, "این دستور فقط برای مدیر مسابقه است.")
            return
        parts = text.split(maxsplit=1)
        if len(parts) != 2 or not parts[1].isdigit():
            send(chat_id, "برای انتشار دستی، شناسه عکس را وارد کن؛ مثال: /publish 12")
            return
        submission_id = parts[1]
        if publish_submission(state, submission_id):
            send(chat_id, f"عکس شماره {submission_id} با دستور شما در کانال منتشر شد.")
        else:
            item = state["submissions"].get(submission_id)
            if item and item.get("status") == "published":
                send(chat_id, "این عکس قبلاً منتشر شده است.")
            else:
                send(chat_id, "این شناسه وجود ندارد یا عکس هنوز تأیید نشده است.")
        return
    if text == "/announce":
        if is_admin(user_id):
            send(chat_id, announce_week(state, week_key()))
        else:
            send(chat_id, "این دستور فقط برای مدیر مسابقه است.")
        return
    if text == "/raffle":
        if is_admin(user_id):
            send(chat_id, raffle_current_week(state))
        else:
            send(chat_id, "این دستور فقط برای مدیر مسابقه است.")
        return
    if text.startswith("/"):
        send(chat_id, "دستور شناخته نشد. /help")
        return

    photos = message.get("photo") or []
    if photos:
        file_unique_id = photos[-1].get("file_unique_id")
        if file_unique_id:
            duplicate_id = next((sid for sid, item in state["submissions"].items()
                                 if item.get("file_unique_id") == file_unique_id), None)
            if duplicate_id:
                send(chat_id, f"این عکس قبلاً با شماره {duplicate_id} در ربات ثبت شده است؛ لطفاً عکس دیگری بفرست.")
                return
        current_week = week_key()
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
            "file_id": photos[-1]["file_id"], "file_unique_id": file_unique_id,
            "user_id": user_id,
            "username": ("@" + user.get("username")) if user.get("username") else "",
            "caption": message.get("caption", ""), "status": "pending",
            "week_submitted": current_week,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        send(chat_id, "عکست دریافت شد و در انتظار تأیید مدیر مسابقه است.")
        return
    send(chat_id, "برای شرکت در PicWar یک عکس ارسال کن. /help")


def handle_callback(query, state):
    data = query.get("data", "")
    user = query.get("from", {})
    user_id = user.get("id")
    query_id = query.get("id")
    message = query.get("message", {})
    chat_id = message.get("chat", {}).get("id")
    save_user(state, user)

    if data.startswith("admin:"):
        if not is_admin(user_id):
            answer_callback(query_id, "فقط مدیر مسابقه دسترسی دارد.", True)
            return
        action = data.split(":", 1)[1]
        answer_callback(query_id, "انجام شد.")
        if action == "pending":
            show_pending(chat_id, state)
        elif action == "stats":
            send(chat_id, contest_text(state))
        elif action == "top":
            send(chat_id, leaderboard_text(state))
        elif action == "history":
            send(chat_id, history_text(state))
        elif action == "trend":
            send(chat_id, trend_text(state))
        elif action == "raffle":
            send(chat_id, raffle_current_week(state))
        elif action == "announce":
            send(chat_id, announce_week(state, week_key()))
        return

    if data.startswith("approve:") or data.startswith("reject:"):
        if not is_admin(user_id):
            answer_callback(query_id, "فقط مدیر مسابقه می‌تواند این کار را انجام دهد.", True)
            return
        action, submission_id = data.split(":", 1)
        item = state["submissions"].get(submission_id)
        if not item or item.get("status") != "pending":
            answer_callback(query_id, "این درخواست قبلاً بررسی شده است.")
            return
        if action == "approve":
            item["status"] = "approved"
            answer_callback(query_id, "عکس تأیید شد؛ هنوز در کانال منتشر نشده است.")
            if chat_id:
                send(chat_id, f"درخواست {submission_id} تأیید شد. برای انتشار در کانال دستور /publish {submission_id} را بفرست.")
        else:
            item["status"] = "rejected"
            answer_callback(query_id, "عکس رد شد.")
            if chat_id:
                send(chat_id, f"درخواست {submission_id} رد شد.")
        return

    if data.startswith("vote:"):
        submission_id = data.split(":", 1)[1]
        item = state["submissions"].get(submission_id)
        if not item or item.get("status") != "published":
            answer_callback(query_id, "این شات در دسترس نیست.", True)
            return
        wk = item.get("week") or week_key()
        if wk != week_key() or wk in state["weekly_results"]:
            answer_callback(query_id, "مهلت رأی‌گیری این شات تمام شده است.", True)
            return
        if str(item.get("user_id")) == str(user_id):
            answer_callback(query_id, "نمی‌توانی به عکس خودت رأی بدهی.", True)
            return
        votes = state["votes"].setdefault(wk, {})
        previous = votes.get(str(user_id))
        votes[str(user_id)] = submission_id
        refresh_vote_post(state, submission_id)
        if previous and previous != submission_id:
            refresh_vote_post(state, previous)
        if previous == submission_id:
            answer_callback(query_id, "رأی شما برای همین شات ثبت شده است.")
        elif previous:
            answer_callback(query_id, "رأی شما به شات جدید منتقل شد.")
        else:
            answer_callback(query_id, "رأی شما ثبت شد.")
        if previous != submission_id:
            state["vote_events"].append({
                "week": wk,
                "submission_id": submission_id,
                "user_id": str(user_id),
                "at": datetime.now(timezone.utc).isoformat()
            })
            state["vote_events"] = state["vote_events"][-5000:]
            alert_suspicious_votes(state, submission_id)


def announce_previous_week(state):
    today = datetime.now(timezone.utc).date()
    current = week_key(today)
    previous = week_key(today - timedelta(days=7))
    if state.get("last_announced_week") == previous or current == previous:
        return
    announce_week(state, previous)


def main():
    offset = int(OFFSET_FILE.read_text().strip()) if OFFSET_FILE.exists() else 0
    state = load_state()
    updates = api("getUpdates", {
        "offset": offset, "timeout": 0,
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
