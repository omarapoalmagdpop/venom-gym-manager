"""
whatsapp.py — إرسال رسائل واتساب
"""
import re, sqlite3, webbrowser, urllib.parse
import customtkinter as ctk
from tkinter import messagebox
from datetime import date, timedelta
from database import get_db, _now, get_setting
from auth import get_gym_info
from constants import *
import urllib.request
import json

# ─── WHATSAPP SYSTEM ──────────────────────────────────────────────────────────

WA_TEMPLATES = {
    "expiry_3":  "مرحباً {name} 👋\nنذكرك أن اشتراكك في {gym} سينتهي خلال 3 أيام بتاريخ {date}.\nنتمنى تجديده قريباً 💪",
    "expiry_7":  "مرحباً {name} 👋\nاشتراكك في {gym} سينتهي خلال 7 أيام بتاريخ {date}.\nلا تفوّت الاستمرار معنا 🏋",
    "expired":   "مرحباً {name} 👋\nاشتراكك في {gym} قد انتهى بتاريخ {date}.\nنسعد بعودتك — تواصل معنا للتجديد 💪",
    "debt":      "مرحباً {name} 👋\nنذكرك بوجود مبلغ متبقي بقيمة {debt} ج.م في {gym}.\nنرجو التسوية في أقرب وقت 🙏",
}

def _wa_link(mobile: str, message: str) -> str:
    """Build a wa.me link that opens WhatsApp with a pre-filled message."""
    num = re.sub(r"[^\d+]", "", mobile)
    if num.startswith("0") and not num.startswith("00"):
        num = "+2" + num
    elif num.startswith("00"):
        num = "+" + num[2:]
    elif not num.startswith("+"):
        num = "+" + num
    encoded = urllib.parse.quote(message)
    return f"https://wa.me/{num}?text={encoded}"

def send_whatsapp(mobile: str, message: str, file_path: str = None) -> tuple[bool, str]:
    """
    إرسال رسالة واتساب.
    الأولوية:
      1. الجسر الصامت (Silent Bridge) — صامت 100% بدون فتح أي نافذة
      2. Meta Cloud API             — إذا كان مُعدَّاً في الإعدادات
      3. تطبيق واتساب الديسكتوب   — الطريقة القديمة (حل احتياطي أخير)
    يُرجع (True/False, رسالة_توضيحية).
    """
    if not mobile or not mobile.strip():
        return False, "رقم الموبايل غير موجود"

    num = re.sub(r"[^\d]", "", mobile)
    if num.startswith("0") and not num.startswith("00"):
        num = "2" + num

    # ── 1. الجسر الصامت (الأفضل) ─────────────────────────────────────────────
    try:
        from wa_bridge_manager import send_silent, is_ready as bridge_ready
        if bridge_ready():
            ok, info = send_silent(mobile.strip(), message, file_path)
            if ok:
                return True, f"✅ [صامت] {info}"
    except ImportError:
        pass  #  المدير غير موجود — نكمل للطرق الأخرى

    # ── 2. Meta Cloud API ─────────────────────────────────────────────────────
    token    = get_setting("wa_api_token")
    phone_id = get_setting("wa_phone_id")

    if token and phone_id:
        try:
            url = f"https://graph.facebook.com/v17.0/{phone_id}/messages"
            payload = json.dumps({
                "messaging_product": "whatsapp",
                "recipient_type":    "individual",
                "to":                num,
                "type":              "text",
                "text":              {"preview_url": False, "body": message}
            }).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers={
                "Authorization": f"Bearer {token}",
                "Content-Type":  "application/json"
            })
            def _send():
                try:
                    with urllib.request.urlopen(req, timeout=10) as response:
                        pass
                except Exception as e:
                    import logging
                    logging.error(f"WhatsApp API Error: {e}")
            
            import threading
            threading.Thread(target=_send, daemon=True).start()
            return True, f"جاري الإرسال عبر API للرقم {mobile}"
        except Exception as e:
            import logging
            logging.error(f"WhatsApp API Setup Error: {e}")

    # ── 3. تطبيق الواتساب الديسكتوب (حل احتياطي أخير) ───────────────────────
    import os, urllib.parse, time, threading

    encoded       = urllib.parse.quote(message)
    desktop_opened = False

    try:
        clean_num   = num.replace("+", "")
        desktop_url = f"whatsapp://send?phone={clean_num}&text={encoded}"
        os.startfile(desktop_url)
        desktop_opened = True
    except Exception:
        try:
            webbrowser.open(_wa_link(mobile.strip(), message))
        except Exception as e:
            return False, str(e)

    def _auto_send():
        try:
            import win32gui, win32con, win32com.client
        except ImportError:
            return
        time.sleep(3.0)
        hwnd = None
        def _cb(h, _):
            nonlocal hwnd
            if win32gui.IsWindowVisible(h) and "whatsapp" in win32gui.GetWindowText(h).lower():
                hwnd = h; return False
            return True
        try:
            win32gui.EnumWindows(_cb, None)
            if hwnd:
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
                time.sleep(0.3)
                win32com.client.Dispatch("WScript.Shell").SendKeys("{ENTER}")
        except Exception:
            pass

    threading.Thread(target=_auto_send, daemon=True).start()

    if desktop_opened:
        return True, f"تم فتح تطبيق واتساب للرقم {mobile}"
    return True, f"تم فتح واتساب ويب للرقم {mobile}"

def get_members_needing_whatsapp(days_ahead: int = 7) -> list[dict]:
    """
    يجلب جميع المشتركين الذين لديهم رقم هاتف (مفيد لإرسال عروض لكل الناس).
    """
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT id, name, mobile, end_date, remaining_debt,
               CAST(julianday(end_date) - julianday('now','localtime') AS INTEGER) AS days_left
        FROM   members
        WHERE  mobile IS NOT NULL AND mobile != ''
        ORDER  BY end_date DESC LIMIT 2000
    """)
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


# ══════════════════════════════════════════════════════════════════════════════
#  الفلترة الذكية — 4 فئات بسلوك المشترك (مثل نظام عزم)
# ══════════════════════════════════════════════════════════════════════════════

def get_lapsed_members(days_absent: int = 7) -> list[dict]:
    """
    🔴 فئة الانقطاع — أعضاء اشتراكهم نشط لكن لم يحضروا منذ `days_absent` أيام.
    هؤلاء يحتاجون متابعة تحفيزية لإعادة النشاط.
    """
    conn = get_db()
    c = conn.cursor()
    today = date.today()
    cutoff = (today - timedelta(days=days_absent)).isoformat()
    c.execute("""
        SELECT m.id, m.name, m.mobile, m.end_date, m.remaining_debt,
               CAST(julianday(m.end_date) - julianday('now','localtime') AS INTEGER) AS days_left,
               MAX(a.check_in) AS last_visit,
               CAST(julianday('now') - julianday(MAX(a.check_in)) AS INTEGER) AS absent_days
        FROM   members m
        LEFT JOIN attendance a ON a.member_id = m.id AND a.status = 'success'
        WHERE  m.mobile IS NOT NULL AND m.mobile != ''
          AND  (m.freeze_date IS NULL OR m.freeze_date = '')
          AND  m.end_date >= ?
        GROUP BY m.id
        HAVING (last_visit IS NULL OR last_visit < ?)
        ORDER  BY absent_days DESC
        LIMIT  300
    """, (today.isoformat(), cutoff))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def get_renewal_due_members(days_ahead: int = 5) -> list[dict]:
    """
    🟡 فئة التجديد الوشيك — اشتراك ينتهي خلال `days_ahead` أيام.
    تذكير بالتجديد قبل الانقطاع.
    """
    conn = get_db()
    c = conn.cursor()
    today = date.today()
    soon  = (today + timedelta(days=days_ahead)).isoformat()
    c.execute("""
        SELECT id, name, mobile, end_date, remaining_debt,
               CAST(julianday(end_date) - julianday('now','localtime') AS INTEGER) AS days_left
        FROM   members
        WHERE  mobile IS NOT NULL AND mobile != ''
          AND  (freeze_date IS NULL OR freeze_date = '')
          AND  end_date IS NOT NULL
          AND  date(end_date) BETWEEN ? AND ?
        ORDER  BY end_date ASC
        LIMIT  300
    """, (today.isoformat(), soon))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def get_winback_members(max_days_expired: int = 30) -> list[dict]:
    """
    🔵 فئة الاسترجاع — اشتراك انتهى منذ 4 إلى `max_days_expired` يوماً.
    نافذة ذهبية لاسترجاع العميل قبل أن يذهب لمنافس.
    """
    conn = get_db()
    c = conn.cursor()
    today    = date.today()
    from_    = (today - timedelta(days=max_days_expired)).isoformat()
    to_      = (today - timedelta(days=4)).isoformat()          # من 4 أيام فأكثر
    c.execute("""
        SELECT id, name, mobile, end_date, remaining_debt,
               CAST(julianday(end_date) - julianday('now','localtime') AS INTEGER) AS days_left
        FROM   members
        WHERE  mobile IS NOT NULL AND mobile != ''
          AND  (freeze_date IS NULL OR freeze_date = '')
          AND  end_date IS NOT NULL
          AND  date(end_date) BETWEEN ? AND ?
        ORDER  BY end_date DESC
        LIMIT  300
    """, (from_, to_))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def get_debt_members() -> list[dict]:
    """
    💳 فئة الديون — أعضاء لديهم مبلغ متبقي غير مسدد بصرف النظر عن حالة الاشتراك.
    """
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT id, name, mobile, end_date, remaining_debt,
               CAST(julianday(end_date) - julianday('now','localtime') AS INTEGER) AS days_left
        FROM   members
        WHERE  mobile IS NOT NULL AND mobile != ''
          AND  COALESCE(remaining_debt, 0) > 0
        ORDER  BY remaining_debt DESC
        LIMIT  300
    """)
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows

def record_wa_sent(member_id: int, mobile: str, msg_type: str, staff: str):
    """Log every WhatsApp send to audit_log."""
    conn = get_db(); c = conn.cursor()
    c.execute("""INSERT INTO audit_log (timestamp, staff_name, action, target, details)
                 VALUES (?,?,?,?,?)""",
              (_now(), staff or "system",
               "إرسال واتساب", f"ID={member_id}",
               f"النوع: {msg_type} | الموبايل: {mobile}"))
    conn.commit(); conn.close()