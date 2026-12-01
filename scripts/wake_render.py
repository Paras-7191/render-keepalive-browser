import json
import os
import sys
import time
import urllib.request
from playwright.sync_api import sync_playwright

HEALTH_URL = os.getenv("HEALTH_URL", "https://winlicense-backend.onrender.com/health").strip()
TIMEOUT_MS = int(os.getenv("TIMEOUT_MS", "150000"))
POLL_INTERVAL_SEC = int(os.getenv("POLL_INTERVAL_SEC", "10"))
NOTIFY_ON_SUCCESS = os.getenv("NOTIFY_ON_SUCCESS", "true").strip().lower() == "true"
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def send_telegram(message: str) -> None:
    if not BOT_TOKEN or not CHAT_ID:
        print("Telegram secrets not configured; skipping notification.")
        return

    try:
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
    except Exception as exc:
        print(f"Warning: Failed to send Telegram notification: {exc}", file=sys.stderr)


def main() -> int:
    start = time.monotonic()
    deadline = start + (TIMEOUT_MS / 1000.0)
    attempt = 0
    last_status = 0
    last_body = ""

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
            page.set_default_timeout(30000)

            while True:
                attempt += 1
                remaining_ms = max(5000, int((deadline - time.monotonic()) * 1000))
                nav_timeout = min(30000, remaining_ms)

                response = page.goto(HEALTH_URL, wait_until="domcontentloaded", timeout=nav_timeout)
                last_status = response.status if response else 0
                last_body = (page.inner_text("body") or "").strip()
                short_body = last_body[:200].replace("\n", " ")
                elapsed = round(time.monotonic() - start, 2)

                print(f"Attempt {attempt} ({elapsed}s): status={last_status}, body={short_body}")

                upper_body = last_body.upper()
                is_waking = (
                    last_status in (429, 502, 503)
                    or "SERVICE WAKING UP" in upper_body
                    or "INCOMING HTTP REQUEST DETECTED" in upper_body
                )

                if last_status == 200 and not is_waking:
                    browser.close()
                    if NOTIFY_ON_SUCCESS:
                        send_telegram(
                            f"[Render OK]\nURL: {HEALTH_URL}\nStatus: 200\nAttempts: {attempt}\nTime: {elapsed}s"
                        )
                    return 0

                if not is_waking or (time.monotonic() + POLL_INTERVAL_SEC) >= deadline:
                    break

                time.sleep(POLL_INTERVAL_SEC)

            browser.close()

        elapsed = round(time.monotonic() - start, 2)
        fail_msg = (
            f"[Render FAILED]\nURL: {HEALTH_URL}\nStatus: {last_status}\n"
            f"Attempts: {attempt}\nTime: {elapsed}s\nBody: {last_body[:200]}"
        )
        print(fail_msg, file=sys.stderr)
        send_telegram(fail_msg)
        return 1

    except Exception as exc:
        elapsed = round(time.monotonic() - start, 2)
        err_text = f"[Render ERROR]\nURL: {HEALTH_URL}\nTime: {elapsed}s\nError: {exc}"
        print(err_text, file=sys.stderr)
        send_telegram(err_text)
        return 1


if __name__ == "__main__":
    sys.exit(main())
