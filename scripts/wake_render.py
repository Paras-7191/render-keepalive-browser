import json
import os
import sys
import time
import urllib.request
from playwright.sync_api import sync_playwright

HEALTH_URL = os.getenv("HEALTH_URL", "https://winlicense-backend.onrender.com/health").strip()
TIMEOUT_MS = int(os.getenv("TIMEOUT_MS", "90000"))
NOTIFY_ON_SUCCESS = os.getenv("NOTIFY_ON_SUCCESS", "true").strip().lower() == "true"
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def send_telegram(message: str) -> None:
    if not BOT_TOKEN or not CHAT_ID:
        print("Telegram secrets not configured; skipping notification.")
        return

    api_url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = json.dumps({"chat_id": CHAT_ID, "text": message}).encode("utf-8")
    req = urllib.request.Request(
        api_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        resp.read()


def main() -> int:
    start = time.monotonic()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1366, "height": 768},
            )
            page = context.new_page()
            page.set_default_timeout(TIMEOUT_MS)

            response = page.goto(HEALTH_URL, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
            status = response.status if response else 0
            body = (page.inner_text("body") or "").strip()[:200]
            browser.close()

        elapsed = round(time.monotonic() - start, 2)
        print(f"Result: status={status}, elapsed={elapsed}s, body={body}")

        if status == 200:
            if NOTIFY_ON_SUCCESS:
                send_telegram(
                    f"[Render OK]\nURL: {HEALTH_URL}\nStatus: {status}\nTime: {elapsed}s"
                )
            return 0

        send_telegram(
            f"[Render FAILED]\nURL: {HEALTH_URL}\nStatus: {status}\nTime: {elapsed}s\nBody: {body}"
        )
        return 1

    except Exception as exc:
        elapsed = round(time.monotonic() - start, 2)
        err_text = f"[Render ERROR]\nURL: {HEALTH_URL}\nTime: {elapsed}s\nError: {exc}"
        print(err_text, file=sys.stderr)
        send_telegram(err_text)
        return 1


if __name__ == "__main__":
    sys.exit(main())