"""Sends today's blackout schedule to Telegram. Run daily by .github/workflows/notify.yml.

    TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... python3 notify.py
    python3 notify.py --dry-run     # print the message instead of sending it
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

API_URL = "https://modiriattolid.goped.ir:8090/Api/GetSchedule_Web"
AUTH_TOKEN = "7f3c2a91-6d84-4b17-a5e9-2c0f8d6b31a4"  # public token the official site sends
BILL_ID = "6420389414329"
HEADERS = {
    "auth-token": AUTH_TOKEN,
    "accept": "application/json",
    "origin": "https://modiriattolid.goped.ir",
    "referer": "https://modiriattolid.goped.ir/",
    "user-agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/158.0.0.0 Safari/537.36",
}

# Iran dropped DST in 2022, so a fixed offset is exact.
TEHRAN = timezone(timedelta(hours=3, minutes=30))
MONTHS = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
          "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")
WEEKDAYS = ("دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه")


def fa(s) -> str:
    return str(s).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def jalali(d: date) -> str:
    gy, gm, gd = d.year, d.month, d.day
    g_d_m = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = gy + 1 if gm > 2 else gy
    days = (355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100
            + (gy2 + 399) // 400 + gd + g_d_m[gm - 1])
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return fa(f"{WEEKDAYS[d.weekday()]} {jd} {MONTHS[jm - 1]} {jy}")


def window(start, end):
    if not start or not end:
        return None
    return fa(f"{start[:5]} تا {end[:5]}")  # "15:00:00" -> "15:00"


def fetch_blackouts():
    url = f"{API_URL}?{urllib.parse.urlencode({'BillId': BILL_ID})}"
    last_error = None
    for attempt in range(1, 4):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=60) as r:
                body = json.load(r)
            if body.get("Code") != 1 or not body.get("Result"):
                raise RuntimeError(f"API Code={body.get('Code')} {body.get('Description')}")
            return body["Result"].get("Blackouts") or []
        except Exception as e:  # network, HTTP, JSON or API-level error
            last_error = e
            print(f"fetch attempt {attempt} failed: {e}", file=sys.stderr)
            if attempt < 3:
                time.sleep(30 * attempt)
    raise RuntimeError(f"fetch failed after 3 attempts: {last_error}")


def build_message(blackouts, today: date) -> str:
    head = f"⚡️ برق امروز · {jalali(today)}"
    entry = next((b for b in blackouts if b.get("Date") == today.isoformat()), None)
    if entry is None:
        return f"{head}\n⚪️ برنامه امروز هنوز اعلام نشده"
    cut = window(entry.get("From"), entry.get("To"))
    reserves = [w for w in (window(entry.get("Reserve1From"), entry.get("Reserve1To")),
                            window(entry.get("Reserve2From"), entry.get("Reserve2To"))) if w]
    line = f"🔴 قطعی: {cut}" if cut else "🟢 امروز قطعی ندارد"
    return f"{head}\n{line}\nاحتمالی: {'، '.join(reserves) or 'ندارد'}"


def send(text: str):
    token, chat_id = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if not body.get("ok"):
        raise RuntimeError(f"telegram: {body}")


def main():
    dry_run = "--dry-run" in sys.argv[1:]
    if not dry_run:
        missing = [n for n in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID") if not os.environ.get(n)]
        if missing:
            sys.exit(f"missing env vars: {', '.join(missing)}")
    deliver = print if dry_run else send

    today = datetime.now(TEHRAN).date()
    try:
        blackouts = fetch_blackouts()
    except Exception as e:
        print(e, file=sys.stderr)
        deliver(f"⚠️ دریافت برنامه خاموشی برق {jalali(today)} ناموفق بود.")
        sys.exit(1)
    deliver(build_message(blackouts, today))


if __name__ == "__main__":
    main()
