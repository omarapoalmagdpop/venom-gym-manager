"""
auth.py — الأمان: تشفير كلمة المرور، بيانات الجيم، إعداد أول تشغيل
"""
import sqlite3
import hashlib
import shutil
import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox
from pathlib import Path
from datetime import datetime
from database import get_db
from constants import *

def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()

def get_owner_pass_hash() -> str | None:
    """Return stored owner password hash, or None if not set yet."""
    conn = get_db(); c = conn.cursor()
    c.execute("SELECT value FROM settings WHERE key='owner_pass_hash'")
    row = c.fetchone(); conn.close()
    return row[0] if row else None

def set_owner_pass_hash(new_hash: str):
    conn = get_db(); c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('owner_pass_hash',?)",
              (new_hash,))
    conn.commit(); conn.close()

def verify_owner_pass(entered: str) -> bool:
    stored = get_owner_pass_hash()
    if stored is None:
        return False
    return _hash(entered) == stored


# ─── GYM INFO HELPERS ─────────────────────────────────────────────────────────
GYM_INFO_DEFAULTS = {
    "gym_name":    "Omar Gym Manager System",
    "gym_address": "",
    "gym_phone":   "",
    "gym_slogan":  "شكراً لثقتكم — نتمنى لكم أطيب الأوقات",
}

def get_gym_info() -> dict:
    conn = get_db(); c = conn.cursor()
    c.execute("SELECT key, value FROM settings WHERE key LIKE 'gym_%'")
    rows = dict(c.fetchall()); conn.close()
    info = dict(GYM_INFO_DEFAULTS)
    info.update(rows)
    return info

def save_gym_info(name: str, address: str, phone: str, slogan: str):
    conn = get_db(); c = conn.cursor()
    for key, val in [("gym_name", name), ("gym_address", address),
                     ("gym_phone", phone), ("gym_slogan", slogan)]:
        c.execute("INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)", (key, val))
    conn.commit(); conn.close()


# ─── BACKUP SYSTEM ────────────────────────────────────────────────────────────
DB_FILE    = "gym_manager.db"
BACKUP_DIR = Path("backups")
MAX_BACKUPS = 7   # نحتفظ بآخر 7 نسخ فقط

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
class FirstRunSetup(ctk.CTkToplevel):
    """
    يظهر مرة واحدة فقط عند أول تشغيل للبرنامج.
    يطلب من المالك تحديد كلمة مرور قوية.
    """
    def __init__(self, parent):
        super().__init__(parent)
        self.title("إعداد أولي — كلمة مرور المالك")
        self.geometry("460x380")
        self.resizable(False, False)
        self.configure(fg_color=BG_DEEP)
        self.grab_set()         # تمنع التفاعل مع النافذة الأم
        self.protocol("WM_DELETE_WINDOW", lambda: None)  # تمنع الإغلاق بالـ X
        self.result = False

        ctk.CTkLabel(self, text="👑  إعداد أولي", font=FA_XL,
                      text_color=GOLD).pack(pady=(28,4))
        ctk.CTkLabel(self,
                      text="أول تشغيل للبرنامج\nحدد كلمة مرور المالك الآن",
                      font=FA, text_color=TEXT_DIM, justify="center").pack(pady=(0,20))

        card = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=BORDER)
        card.pack(fill="x", padx=30)

        ctk.CTkLabel(card, text="كلمة المرور الجديدة", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(14,0))
        self.p1 = ctk.CTkEntry(card, show="●", font=FA, height=42,
                                fg_color=BG_PANEL, border_color=BORDER,
                                justify="center", placeholder_text="أدخل كلمة مرور قوية")
        self.p1.pack(fill="x", padx=16, pady=(4,0))

        ctk.CTkLabel(card, text="تأكيد كلمة المرور", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(10,0))
        self.p2 = ctk.CTkEntry(card, show="●", font=FA, height=42,
                                fg_color=BG_PANEL, border_color=BORDER,
                                justify="center", placeholder_text="أعد كتابة كلمة المرور")
        self.p2.pack(fill="x", padx=16, pady=(4,14))

        self.err = ctk.CTkLabel(self, text="", font=FA_SM, text_color=RED)
        self.err.pack(pady=(8,0))

        ctk.CTkButton(self, text="💾  حفظ وبدء البرنامج", font=FA_LG,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color=BG_DEEP, corner_radius=12, height=46,
                       command=self._save).pack(fill="x", padx=30, pady=(10,0))

        self.p1.focus()
        self.p2.bind("<Return>", lambda e: self._save())

    def _save(self):
        p1 = self.p1.get().strip()
        p2 = self.p2.get().strip()
        if len(p1) < 6:
            self.err.configure(text="⚠  كلمة المرور لازم تكون 6 أحرف على الأقل"); return
        if p1 != p2:
            self.err.configure(text="❌  كلمتا المرور غير متطابقتين"); return
        set_owner_pass_hash(_hash(p1))
        self.result = True
        self.destroy()