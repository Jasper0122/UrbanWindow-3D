from playwright.sync_api import sync_playwright
import os
import sys

URL = "http://127.0.0.1:5000"
USER_DATA_DIR = os.path.join(r"d:\Houston_WV", ".pw_profile")


def main():
    if len(sys.argv) < 2:
        print("Usage: python clear_localstorage_part.py <folder>")
        sys.exit(1)
    folder = sys.argv[1].replace("\\", "/").rstrip("/")
    keys = [
        f"batch_done_{folder}",
        f"batch_done_{folder.replace('/', '//')}",
    ]
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            USER_DATA_DIR, channel="chrome", headless=True
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(URL, wait_until="networkidle", timeout=60000)
        removed = page.evaluate(
            """
            (keys) => {
              const removed = [];
              for (const k of keys) {
                if (localStorage.getItem(k) !== null) {
                  localStorage.removeItem(k);
                  removed.push(k);
                }
              }
              return removed;
            }
            """,
            keys,
        )
        ctx.close()
    print("removed", removed)


if __name__ == "__main__":
    main()
