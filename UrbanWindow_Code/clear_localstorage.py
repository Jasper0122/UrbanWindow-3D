from playwright.sync_api import sync_playwright
import os

URL = "http://127.0.0.1:5000"
USER_DATA_DIR = os.path.join(r"d:\Houston_WV", ".pw_profile")


def main():
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            USER_DATA_DIR, channel="chrome", headless=True
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(URL, wait_until="networkidle", timeout=60000)
        removed = page.evaluate(
            """
            (() => {
              const keys = Object.keys(localStorage).filter(k => k.startsWith("batch_done_"));
              keys.forEach(k => localStorage.removeItem(k));
              return keys;
            })()
            """
        )
        ctx.close()
    print("removed", len(removed))
    print("keys", removed)


if __name__ == "__main__":
    main()
