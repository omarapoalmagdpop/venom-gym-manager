"""
backup.py — النسخ الاحتياطي والاستعادة
"""
import shutil, sqlite3
import customtkinter as ctk
from tkinter import filedialog, messagebox
from pathlib import Path
from datetime import datetime
from constants import BACKUP_DIR, MAX_BACKUPS, DB_FILE

def _ensure_backup_dir():
    BACKUP_DIR.mkdir(exist_ok=True)

def do_auto_backup() -> str | None:
    """
    ينفذ نسخة احتياطية تلقائية عند بدء البرنامج.
    يحذف النسخ الأقدم من MAX_BACKUPS.
    يرجع مسار النسخة الجديدة أو None لو فشل.
    """
    try:
        if not Path(DB_FILE).exists():
            return None
        _ensure_backup_dir()
        ts   = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        dest = BACKUP_DIR / f"backup_{ts}.db"
        shutil.copy2(DB_FILE, dest)

        # احذف الزيادة عن MAX_BACKUPS (الأقدم أولاً)
        backups = sorted(BACKUP_DIR.glob("backup_*.db"))
        for old in backups[:-MAX_BACKUPS]:
            old.unlink(missing_ok=True)

        # المزامنة السحابية تلقائياً
        try:
            conn = sqlite3.connect(DB_FILE)
            c = conn.cursor()
            c.execute("SELECT value FROM settings WHERE key='cloud_backup_path'")
            row = c.fetchone()
            conn.close()

            if row and row[0]:
                cloud_folder = Path(row[0])
                if cloud_folder.exists():
                    cloud_dest = cloud_folder / f"auto_backup_{ts}.db"
                    shutil.copy2(DB_FILE, cloud_dest)

                    # حفظ نسخة ثابتة بدون تاريخ لتسهيل الاسترجاع المباشر
                    cloud_latest = cloud_folder / "gym_manager.db"
                    shutil.copy2(DB_FILE, cloud_latest)

                    # حذف النسخ القديمة في مجلد السحابة للحفاظ على المساحة
                    cloud_backups = sorted(cloud_folder.glob("auto_backup_*.db"))
                    for old_cloud in cloud_backups[:-MAX_BACKUPS]:
                        old_cloud.unlink(missing_ok=True)
        except Exception as cloud_err:
            print(f"[Cloud Backup Sync Error] {cloud_err}")

        return str(dest)
    except Exception as e:
        print(f"[Backup Error] {e}")
        return None

def do_manual_backup(dest_folder: str) -> tuple[bool, str]:
    """نسخة احتياطية يدوية في مجلد يختاره المالك."""
    try:
        if not Path(DB_FILE).exists():
            return False, "ملف قاعدة البيانات غير موجود"
        ts   = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        dest = Path(dest_folder) / f"omar_gym_backup_{ts}.db"
        shutil.copy2(DB_FILE, dest)
        return True, str(dest)
    except Exception as e:
        return False, str(e)

def get_backup_list() -> list[dict]:
    """قائمة بكل النسخ الاحتياطية المحفوظة."""
    _ensure_backup_dir()
    backups = []
    for f in sorted(BACKUP_DIR.glob("backup_*.db"), reverse=True):
        size_kb = f.stat().st_size / 1024
        backups.append({"name": f.name, "path": str(f),
                         "size": f"{size_kb:.1f} KB",
                         "mtime": datetime.fromtimestamp(f.stat().st_mtime)
                                           .strftime("%Y-%m-%d  %H:%M")})
    return backups

def do_restore(backup_path: str) -> tuple[bool, str]:
    """استعادة نسخة احتياطية (تستبدل قاعدة البيانات الحالية)."""
    try:
        if not Path(backup_path).exists():
            return False, "ملف النسخة غير موجود"
        # احفظ نسخة من الحالية قبل الاستعادة
        ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        if Path(DB_FILE).exists():
            shutil.copy2(DB_FILE, BACKUP_DIR / f"before_restore_{ts}.db")
        shutil.copy2(backup_path, DB_FILE)
        return True, "تمت الاستعادة — أعد تشغيل البرنامج"
    except Exception as e:
        return False, str(e)


# ─── FIRST-RUN SETUP DIALOG ───────────────────────────────────────────────────