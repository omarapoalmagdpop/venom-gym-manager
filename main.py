"""
main.py — نقطة الدخول الرئيسية للبرنامج
شغّل: python main.py
"""
import sys
import os

# إضافة مجلد src لمسار البحث عن الموديلات والملفات البرمجية
_root_dir = os.path.dirname(os.path.abspath(__file__))
_src_dir = os.path.join(_root_dir, "src")
if os.path.exists(_src_dir) and _src_dir not in sys.path:
    sys.path.insert(0, _src_dir)
import logging
import logging.handlers
from pathlib import Path


# ── Professional Logging Setup ──────────────────────────────────────────────────
LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

LOG_FILE       = LOG_DIR / "gym_manager.log"
ERROR_LOG_FILE = LOG_DIR / "gym_errors.log"

# Main logger — captures INFO+ events with rotation (max 2MB × 3 backups)
_main_handler = logging.handlers.RotatingFileHandler(
    LOG_FILE, maxBytes=2*1024*1024, backupCount=3, encoding="utf-8")
_main_handler.setLevel(logging.INFO)
_main_handler.setFormatter(logging.Formatter(
    "%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"))

# Error-only handler — separate file for critical issues
_error_handler = logging.FileHandler(ERROR_LOG_FILE, encoding="utf-8")
_error_handler.setLevel(logging.ERROR)
_error_handler.setFormatter(logging.Formatter(
    "%(asctime)s [%(levelname)s] %(message)s"))

# Console output
_console_handler = logging.StreamHandler(sys.stdout)
_console_handler.setLevel(logging.WARNING)

# Configure root + app logger
logging.basicConfig(level=logging.INFO, handlers=[
    _main_handler, _error_handler, _console_handler
])
logger = logging.getLogger("GymManager")
logger.setLevel(logging.INFO)

def handle_exception(exc_type, exc_value, exc_tb):
    """Catch any uncaught exception, log it, show user-friendly message."""
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_tb)
        return
    logging.critical("Uncaught exception", exc_info=(exc_type, exc_value, exc_tb))
    try:
        from tkinter import messagebox
        messagebox.showerror(
            "خطأ غير متوقع",
            f"حدث خطأ في البرنامج:\n{exc_value}\n\n"
            f"تم حفظ التفاصيل في: {LOG_FILE.absolute()}"
        )
    except Exception:
        pass

sys.excepthook = handle_exception

# ── Start WhatsApp Silent Bridge in background ────────────────────────────────
def _start_wa_bridge_async():
    """تشغيل جسر الواتساب في خيط منفصل لعدم إبطاء إقلاع البرنامج."""
    try:
        from wa_bridge_manager import start_bridge
        start_bridge()
    except Exception as e:
        logger.warning(f"WA Bridge could not start: {e}")

# ── Start app ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import threading
    # تشغيل الجسر في الخلفية بدون انتظار (لا يبطئ إقلاع الواجهة)
    threading.Thread(target=_start_wa_bridge_async, daemon=True).start()

    try:
        from models import GymApp
        app = GymApp()
        app.mainloop()
    except Exception as e:
        logging.critical("Failed to start app", exc_info=True)
        raise
    finally:
        # إيقاف جسر الواتساب عند إغلاق البرنامج بشكل نظيف
        try:
            from wa_bridge_manager import stop_bridge
            stop_bridge()
        except Exception:
            pass
        try:
            from database import get_db
            conn = get_db()
            if hasattr(conn, "real_close"):
                conn.real_close()
        except Exception:
            pass
