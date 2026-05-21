"""
Batch Screenshot Supervisor
============================
Monitors the Batch Auto process via Playwright and automatically recovers
from browser crashes / OOM.

Uses a persistent profile for Cesium 3D tile cache (fast restarts).
Progress is persisted via a JSON backup file (immune to profile corruption).

Restart triggers:
  A. Hard crash     — page.on("crash") or chrome-error:// URL.
  B. OOM detected   — heap > 3800 MB AND progress stalled > 3 min.
                      Both conditions must be true simultaneously.
  C. General stall  — progress not advancing for 10 min (fallback).
  D. Watchdog       — main loop blocked > 3 min (Chrome frozen, kills it).

Nothing else triggers a restart.

Usage:
    python batch_supervisor.py Houston_Building_folder/part_03
    python batch_supervisor.py Houston_Building_folder
"""

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
import threading
import urllib.request
from playwright.sync_api import sync_playwright

# -- Configuration -----------------------------------------------------------
APP_SCRIPT = "app_CN_no_batch_screenshot.py"
HOST = "127.0.0.1"
PORT = 5000
URL = f"http://{HOST}:{PORT}"

POLL_INTERVAL = 30          # seconds between health checks
RESTART_DELAY = 8           # seconds to wait before relaunching browser
PAGE_LOAD_WAIT = 8          # seconds to wait after page load
PROGRESS_READ_TIMEOUT = 10_000  # ms for inner_text — failure is fine
GC_INTERVAL = 5             # trigger CDP GC every N polls
CLOSE_TIMEOUT = 20          # seconds to wait for context.close()
STALL_TIMEOUT = 180         # 3 min — general fallback stall
OOM_HEAP_MB = 3600          # heap threshold for OOM detection
OOM_STALL_SECS = 90         # 90s stall + high heap = OOM restart
WATCHDOG_TIMEOUT = 180      # 3 min — kill Chrome if main loop stuck

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
USER_DATA_DIR = os.path.join(SCRIPT_DIR, ".pw_profile")
BACKUP_FILE = os.path.join(SCRIPT_DIR, ".batch_progress_backup.json")
DEFAULT_OUTPUT_SUBDIR = "screenshots"
CURRENT_OUTPUT_SUBDIR = DEFAULT_OUTPUT_SUBDIR

# Regex to extract completed count: "5 / 758 Processing: ..." → 5
_PROGRESS_RE = re.compile(r"^(\d+)\s*/\s*\d+")


# -- Helpers -----------------------------------------------------------------
def log(msg: str):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex((HOST, port)) == 0


def ensure_flask(folder: str) -> subprocess.Popen | None:
    if port_in_use(PORT):
        log(f"Flask already running on port {PORT}")
        return None
    log(f"Starting {APP_SCRIPT} ...")
    proc = subprocess.Popen(
        [sys.executable, APP_SCRIPT],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(30):
        if port_in_use(PORT):
            log(f"Flask is up (pid {proc.pid})")
            return proc
        time.sleep(1)
    log("ERROR: Flask did not start within 30 s")
    proc.kill()
    sys.exit(1)


def restart_flask(flask_proc: subprocess.Popen | None) -> subprocess.Popen | None:
    """Ensure Flask is running; restart if needed."""
    try:
        if flask_proc and flask_proc.poll() is None:
            flask_proc.terminate()
    except Exception:
        pass
    return ensure_flask("")


def parse_completed(text: str | None) -> int | None:
    """Extract the completed count from progress text, or None."""
    if not text:
        return None
    m = _PROGRESS_RE.match(text.strip())
    return int(m.group(1)) if m else None


def read_progress(page) -> str | None:
    try:
        return page.inner_text("#batchProgressText", timeout=PROGRESS_READ_TIMEOUT)
    except Exception:
        return None


def _part_output_subdir(folder: str) -> str:
    name = os.path.basename(folder).lower()
    m = re.search(r"part[_-]?(\d+)", name)
    if not m:
        return DEFAULT_OUTPUT_SUBDIR
    num = int(m.group(1))
    return f"screenshots_{num:02d}"


def _output_dir_for_folder(folder: str) -> str:
    return os.path.join(SCRIPT_DIR, _part_output_subdir(folder))


def _done_marker_path(folder: str) -> str:
    return os.path.join(_output_dir_for_folder(folder), "_DONE.txt")


def _mark_folder_done(folder: str):
    out_dir = _output_dir_for_folder(folder)
    os.makedirs(out_dir, exist_ok=True)
    with open(_done_marker_path(folder), "w", encoding="utf-8") as f:
        f.write(f"done: {folder}\n")


def _set_app_output_dir(subdir: str) -> bool:
    global CURRENT_OUTPUT_SUBDIR
    try:
        url = f"{URL}/set_output_dir"
        data = json.dumps({"name": subdir}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status == 200:
                CURRENT_OUTPUT_SUBDIR = subdir
                return True
    except Exception:
        pass
    return False


def read_screenshot_activity(folder: str) -> tuple[int, float]:
    """Return (count, latest_mtime) for screenshots in output dir."""
    out_dir = _output_dir_for_folder(folder)
    if not os.path.isdir(out_dir):
        return 0, 0.0
    count = 0
    latest_mtime = 0.0
    for entry in os.scandir(out_dir):
        if not entry.is_file():
            continue
        name = entry.name.lower()
        if not (name.endswith(".jpg") or name.endswith(".jpeg") or name.endswith(".png") or name.endswith(".webp")):
            continue
        count += 1
        try:
            mtime = entry.stat().st_mtime
            if mtime > latest_mtime:
                latest_mtime = mtime
        except Exception:
            pass
    return count, latest_mtime


# -- Hard crash detection (immediate restart) --------------------------------
def check_hard_crash(page, crashed_flag: bool) -> str | None:
    """Return reason string if a definitive hard crash occurred, else None.

    Only two signals — actual renderer crash:
      - page.on("crash") event fired
      - chrome-error:// URL (Aw, Snap!)
    """
    try:
        if crashed_flag:
            return "crash event (renderer killed)"

        try:
            url = page.url
            if url.startswith("chrome-error://"):
                return f"chrome-error:// ({url})"
            if "chromewebdata" in url.lower():
                return f"chromewebdata URL ({url})"
        except Exception:
            pass
    except Exception:
        pass
    return None


# -- CDP helpers (called on main thread — safe with Playwright greenlets) ----
# IMPORTANT: These must run on the main thread. Playwright sync API uses
# greenlets internally — CDP calls from other threads cause greenlet errors.

def try_gc_via_cdp(page):
    try:
        cdp = page.context.new_cdp_session(page)
        cdp.send("HeapProfiler.collectGarbage")
        cdp.detach()
    except Exception:
        pass


def check_heap_via_cdp(page) -> tuple[float, float]:
    try:
        cdp = page.context.new_cdp_session(page)
        cdp.send("Performance.enable")
        result = cdp.send("Performance.getMetrics")
        cdp.send("Performance.disable")
        cdp.detach()
        used = total = 0
        for m in result.get("metrics", []):
            if m["name"] == "JSHeapUsedSize":
                used = m["value"]
            elif m["name"] == "JSHeapTotalSize":
                total = m["value"]
        return used / 1024 / 1024, total / 1024 / 1024
    except Exception:
        return 0, 0


# -- Watchdog ----------------------------------------------------------------
# Runs in a separate thread. Does NOT call any Playwright API (safe).
# Only tracks heartbeat timestamps and calls taskkill if the main loop
# appears stuck (e.g., a CDP call hanging because Chrome is frozen).

class Watchdog:
    def __init__(self, timeout: int = WATCHDOG_TIMEOUT):
        self.timeout = timeout
        self.last_heartbeat = time.time()
        self.chrome_killed = False
        self._restarted = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.last_heartbeat = time.time()
        self.chrome_killed = False
        self._thread.start()

    def heartbeat(self):
        self.last_heartbeat = time.time()

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.wait(15):  # check every 15 s
            elapsed = time.time() - self.last_heartbeat
            if elapsed > self.timeout:
                log(f"WATCHDOG: main loop stuck {elapsed:.0f}s — killing Chrome")
                _force_kill_chrome()
                self.chrome_killed = True
                if not self._restarted:
                    self._restarted = True
                    try:
                        log("WATCHDOG: spawning fresh supervisor process")
                        subprocess.Popen(
                            [sys.executable, os.path.abspath(__file__), *sys.argv[1:]],
                            cwd=SCRIPT_DIR,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                    except Exception:
                        pass
                    os._exit(1)
                self.last_heartbeat = time.time()  # prevent repeated kills


# -- Force-kill browser ------------------------------------------------------
def _force_kill_chrome():
    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", "chrome.exe"],
            capture_output=True, timeout=10,
        )
        log("Force-killed Chrome via taskkill")
    except Exception:
        pass


def close_browser_with_timeout(ctx, timeout: int = CLOSE_TIMEOUT):
    if ctx is None:
        return
    done = threading.Event()

    def _close():
        try:
            ctx.close()
        except Exception:
            pass
        finally:
            done.set()

    t = threading.Thread(target=_close, daemon=True)
    t.start()
    if done.wait(timeout):
        log("Browser closed normally")
    else:
        log(f"context.close() hung {timeout}s — force-killing Chrome")
        _force_kill_chrome()
        done.wait(10)


# -- localStorage backup / restore ------------------------------------------
def backup_localstorage(page, folder: str):
    try:
        key = "batch_done_" + folder
        count = page.evaluate(
            f"JSON.parse(localStorage.getItem({json.dumps(key)}) || '[]').length"
        )
        if count == 0:
            return

        old_count = _read_backup_count()
        if count <= old_count:
            return

        data = page.evaluate(
            f"localStorage.getItem({json.dumps(key)})"
        )
        if data:
            with open(BACKUP_FILE, "w", encoding="utf-8") as f:
                json.dump({"key": key, "value": data}, f)
            log(f"Backup: {old_count} -> {count}")
    except Exception as exc:
        log(f"[backup] failed: {exc}")


def _read_backup_count() -> int:
    if not os.path.exists(BACKUP_FILE):
        return 0
    try:
        with open(BACKUP_FILE, "r", encoding="utf-8") as f:
            return len(json.loads(json.load(f).get("value", "[]")))
    except Exception:
        return 0


def restore_localstorage(page, folder: str):
    key = "batch_done_" + folder
    try:
        browser_count = page.evaluate(
            f"JSON.parse(localStorage.getItem({json.dumps(key)}) || '[]').length"
        )
    except Exception:
        browser_count = 0

    backup_count = 0
    backup_value = None
    if os.path.exists(BACKUP_FILE):
        try:
            with open(BACKUP_FILE, "r", encoding="utf-8") as f:
                backup = json.load(f)
            if backup.get("key") == key and backup.get("value"):
                backup_value = backup["value"]
                backup_count = len(json.loads(backup_value))
        except Exception:
            pass

    if backup_count > browser_count:
        try:
            page.evaluate(
                f"localStorage.setItem({json.dumps(key)}, {json.dumps(backup_value)})"
            )
            log(f"Restored {backup_count} from backup (browser had {browser_count})")
        except Exception as exc:
            log(f"Could not restore backup: {exc}")
    else:
        log(f"Browser has {browser_count} completed (backup {backup_count})")


def clear_localstorage_for_folder(page, folder: str):
    """Remove batch progress records for the folder to reduce browser state."""
    try:
        raw_key = "batch_done_" + folder
        norm_key = "batch_done_" + folder.replace("\\", "/")
        page.evaluate(
            f"""
            localStorage.removeItem({json.dumps(raw_key)});
            localStorage.removeItem({json.dumps(norm_key)});
            """
        )
        log(f"Cleared localStorage progress for {folder}")
    except Exception as exc:
        log(f"[clear] failed: {exc}")


def navigate_and_start(page, folder: str, watchdog=None) -> bool:
    try:
        log(f"Loading {URL}")
        page.goto(URL, wait_until="networkidle", timeout=60_000)
        time.sleep(PAGE_LOAD_WAIT)
        if watchdog:
            watchdog.heartbeat()
        restore_localstorage(page, folder)
        page.fill("#geojsonFolderPath", folder)
        log(f"Folder set to: {folder}")
        page.click("#batchAuto")
        log("Clicked Batch Auto ...")
        for _ in range(60):
            if watchdog:
                watchdog.heartbeat()
            txt = read_progress(page)
            if txt and txt != "--":
                log(f"Batch started: {txt}")
                return True
            time.sleep(2)
        log("WARNING: batch may not have started")
        return True
    except Exception as exc:
        log(f"Failed to start batch: {exc}")
        return False


# -- Main loop ---------------------------------------------------------------
def run(folder: str):
    if os.path.exists(_done_marker_path(folder)):
        log(f"Skip (done): {folder}")
        return
    flask_proc = ensure_flask(folder)
    pw = sync_playwright().start()

    context = None
    page = None
    watchdog = Watchdog(WATCHDOG_TIMEOUT)
    watchdog.start()

    def open_browser():
        nonlocal context, page
        log("Launching browser ...")
        context = pw.chromium.launch_persistent_context(
            USER_DATA_DIR,
            channel="chrome",
            headless=False,
            args=[
                "--disable-dev-shm-usage",
                "--ignore-gpu-blocklist",
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
                "--js-flags=--max-old-space-size=4096 --expose-gc",
                "--disable-breakpad",
            ],
            viewport={"width": 1600, "height": 1000},
        )
        page = context.pages[0] if context.pages else context.new_page()

    def close_browser():
        nonlocal context, page
        close_browser_with_timeout(context)
        context = None
        page = None

    def restart_browser(reason: str):
        log(f">>> RESTART (reason: {reason})")
        watchdog.heartbeat()
        close_browser()
        watchdog.heartbeat()
        log(f"Waiting {RESTART_DELAY}s ...")
        time.sleep(RESTART_DELAY)
        watchdog.heartbeat()
        open_browser()
        watchdog.heartbeat()

    try:
        open_browser()

        crashed = False

        def on_crash():
            nonlocal crashed
            crashed = True
            log("PAGE CRASH event (renderer killed)")

        while True:
            # -- Start batch -------------------------------------------------
            crashed = False
            watchdog.chrome_killed = False
            if page:
                try:
                    page.on("crash", on_crash)
                except Exception:
                    pass

            watchdog.heartbeat()
            subdir = _part_output_subdir(folder)
            if not _set_app_output_dir(subdir):
                log(f"WARNING: failed to set output dir: {subdir}")
            if not navigate_and_start(page, folder, watchdog):
                # If Flask died, restart it and retry once
                if not port_in_use(PORT):
                    log("Flask not reachable, restarting...")
                    flask_proc = restart_flask(flask_proc)
                    if navigate_and_start(page, folder, watchdog):
                        # proceed to monitor loop
                        pass
                    else:
                        restart_browser("navigate_and_start failed")
                        continue
                else:
                    restart_browser("navigate_and_start failed")
                    continue

            # -- Monitor loop ------------------------------------------------
            poll_count = 0
            last_completed = -1       # last observed completed count
            last_advance_time = time.time()  # last time completed count grew
            last_screenshot_time = time.time()  # last time a screenshot file changed
            last_log_text = ""

            peak_heap_mb = 0.0
            last_ss_count, last_ss_mtime = read_screenshot_activity(folder)

            while True:
                watchdog.heartbeat()
                time.sleep(POLL_INTERVAL)
                poll_count += 1

                # --- Watchdog check (Chrome was force-killed) ---------------
                if watchdog.chrome_killed:
                    reason = "watchdog: Chrome frozen (main loop was blocked)"
                    watchdog.chrome_killed = False
                    log(f"WATCHDOG TRIGGERED: {reason}")
                    break

                # Periodic GC + heap reading (main thread — no greenlet errors)
                if poll_count % GC_INTERVAL == 0:
                    try_gc_via_cdp(page)
                    used_mb, total_mb = check_heap_via_cdp(page)
                    if total_mb > 0:
                        if used_mb > peak_heap_mb:
                            peak_heap_mb = used_mb
                        log(f"[heap] {used_mb:.0f} / {total_mb:.0f} MB")

                # --- Watchdog check after CDP (may have hung + killed) ------
                if watchdog.chrome_killed:
                    reason = "watchdog: Chrome frozen during CDP call"
                    watchdog.chrome_killed = False
                    log(f"WATCHDOG TRIGGERED: {reason}")
                    break

                # --- Trigger A: hard crash (immediate) ----------------------
                reason = check_hard_crash(page, crashed)
                if reason:
                    log(f"HARD CRASH: {reason}")
                    break

                # --- Read progress text -------------------------------------
                text = read_progress(page)
                if text is None:
                    # Can't read — page busy or frozen. NOT a restart trigger.
                    pass
                else:
                    # Log progress changes
                    if text != last_log_text:
                        last_log_text = text
                        log(text)

                    # Parse completed count
                    completed = parse_completed(text)
                    if completed is not None and completed > last_completed:
                        last_completed = completed
                        last_advance_time = time.time()

                    # Backup when progress advances
                    backup_localstorage(page, folder)

                    # Check completion
                    if "All completed" in text:
                        log("Batch finished! Exiting.")
                        _mark_folder_done(folder)
                        clear_localstorage_for_folder(page, folder)
                        close_browser()
                        watchdog.stop()
                        pw.stop()
                        if flask_proc:
                            flask_proc.terminate()
                        if os.path.exists(BACKUP_FILE):
                            os.remove(BACKUP_FILE)
                        return

                # --- Screenshot activity check (treat as progress) ----------
                ss_count, ss_mtime = read_screenshot_activity(folder)
                if ss_count > last_ss_count or ss_mtime > last_ss_mtime:
                    last_ss_count, last_ss_mtime = ss_count, ss_mtime
                    last_screenshot_time = time.time()

                # --- Trigger B: OOM = peak heap was high + stall (fast) -----
                stall_secs = time.time() - max(last_advance_time, last_screenshot_time)
                if peak_heap_mb > OOM_HEAP_MB and stall_secs > OOM_STALL_SECS:
                    reason = (
                        f"OOM: peak heap {peak_heap_mb:.0f} MB + "
                        f"stall {stall_secs:.0f}s"
                    )
                    log(f"OOM DETECTED: {reason}")
                    break

                # --- Trigger C: general stall (slow fallback) ---------------
                if stall_secs > STALL_TIMEOUT:
                    reason = (
                        f"progress stalled {stall_secs:.0f}s "
                        f"(completed stuck at {last_completed})"
                    )
                    log(f"STALL DETECTED: {reason}")
                    break

            # -- Recovery ----------------------------------------------------
            if not watchdog.chrome_killed:
                backup_localstorage(page, folder)
            crashed = False
            restart_browser(reason)
            continue

    except KeyboardInterrupt:
        print("\n[supervisor] Interrupted by user.")
    finally:
        watchdog.stop()
        close_browser()
        try:
            pw.stop()
        except Exception:
            pass
        if flask_proc:
            flask_proc.terminate()
            log("Flask process terminated.")
        log("Done.")


# -- Entry point -------------------------------------------------------------
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Supervise batch screenshot processing with auto-recovery"
    )
    parser.add_argument(
        "folder",
        help="Folder path. Can be a single part folder or a root folder "
             "containing part_* subfolders (e.g. Houston_Building_folder).",
    )
    args = parser.parse_args()

    folder_arg = args.folder.replace("\\", "/").rstrip("/")
    root_full = os.path.join(SCRIPT_DIR, folder_arg)
    if os.path.isdir(root_full):
        subfolders = sorted(
            d for d in os.listdir(root_full)
            if os.path.isdir(os.path.join(root_full, d)) and d.lower().startswith("part_")
        )
        if subfolders:
            for d in subfolders:
                rel = f"{folder_arg}/{d}"
                run(rel)
            sys.exit(0)
    run(folder_arg)
