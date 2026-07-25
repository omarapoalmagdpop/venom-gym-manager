"""
notifications.py — إشعارات انتهاء الاشتراكات
"""
import sqlite3
import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox
from datetime import date, timedelta
from database import get_db
from constants import *

# ─── NOTIFICATION SYSTEM ──────────────────────────────────────────────────────

def get_expiring_members(days: int = 7) -> list[dict]:
    """
    يجيب المشتركين اللي هينتهي اشتراكهم خلال `days` يوم أو انتهى فعلاً.
    """
    conn = get_db()
    c = conn.cursor()
    today   = date.today()
    soon    = today + timedelta(days=days)
    expired = today - timedelta(days=1)
    c.execute("""
        SELECT name, mobile, end_date,
               CAST(julianday(end_date) - julianday('now','localtime') AS INTEGER) AS days_left
        FROM members
        WHERE end_date IS NOT NULL
          AND end_date >= ?
          AND end_date <= ?
          AND (freeze_date IS NULL OR freeze_date = '')
        ORDER BY end_date
    """, (expired.isoformat(), soon.isoformat()))
    result = [dict(r) for r in c.fetchall()]
    return result


class ExpiryNotificationWindow(ctk.CTkToplevel):
    """
    نافذة إشعار تظهر تلقائياً عند بدء البرنامج
    إذا وُجد مشتركون اشتراكاتهم ستنتهي قريباً.
    """
    def __init__(self, parent, members: list[dict]):
        super().__init__(parent)
        self.title("🔔 تنبيه — اشتراكات منتهية أو قاربت")
        self.geometry("520x480")
        self.resizable(False, True)
        self.configure(fg_color=BG_DEEP)
        self.grab_set()
        self.lift()
        self.focus()

        # ── Header ──
        hdr = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=0)
        hdr.pack(fill="x")
        ctk.CTkLabel(hdr, text="🔔  تنبيه اشتراكات",
                      font=FA_XL, text_color=ORANGE).pack(side="right", padx=20, pady=14)
        ctk.CTkLabel(hdr, text=f"{len(members)} مشترك يحتاج تجديد",
                      font=FA_SM, text_color=TEXT_DIM).pack(side="left", padx=20)

        # ── List ──
        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=12, pady=(8,0))

        for m in members:
            days_left = m["days_left"]
            if days_left < 0:
                badge_text  = "منتهي"
                badge_color = RED
                badge_bg    = RED_DIM
            elif days_left == 0:
                badge_text  = "اليوم!"
                badge_color = RED
                badge_bg    = RED_DIM
            elif days_left <= 3:
                badge_text  = f"{days_left} أيام"
                badge_color = ORANGE
                badge_bg    = "#3A2000"
            else:
                badge_text  = f"{days_left} أيام"
                badge_color = GOLD
                badge_bg    = "#2A1A00"

            row = ctk.CTkFrame(scroll, fg_color=BG_CARD, corner_radius=10,
                                border_width=1,
                                border_color=RED if days_left <= 0 else BORDER)
            row.pack(fill="x", pady=4)

            # Badge
            ctk.CTkLabel(row, text=badge_text,
                          font=("Cairo", 11, "bold"),
                          fg_color=badge_bg, text_color=badge_color,
                          corner_radius=6, width=60).pack(side="left", padx=10, pady=12)

            # Info
            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="right", padx=12, pady=8, fill="x", expand=True)
            ctk.CTkLabel(info, text=m["name"], font=FA,
                          text_color="#ccc").pack(anchor="e")
            ctk.CTkLabel(info, text=f"📱 {m['mobile'] or '—'}  |  📅 {m['end_date']}",
                          font=FA_SM, text_color=TEXT_DIM).pack(anchor="e")

        # ── Footer ──
        foot = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=0)
        foot.pack(fill="x", side="bottom")
        ctk.CTkButton(foot, text="✅  فهمت، متابعة",
                       font=FA_LG, fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color=BG_DEEP, corner_radius=10, height=44,
                       command=self.destroy).pack(fill="x", padx=20, pady=12)



# ── Barcode / Attendance — PIL loaded lazily ──────────────────────────────────
Image = ImageDraw = ImageFont = ImageTk = None   # set by _ensure_pil()