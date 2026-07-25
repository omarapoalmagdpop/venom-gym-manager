import os
import hashlib
import winreg
# wmi imported lazily in get_hwid() to avoid 250ms+ startup penalty
import customtkinter as ctk
import datetime
from tkinter import messagebox

TRIAL_DAYS = 14

# ─── Registry paths (HKLM first, HKCU fallback) ──────────────────────────────
_REG_PATH = r"SOFTWARE\VenomGymSystem"

def _reg_get(key: str, default=None):
    """اقرأ من HKLM أولاً، ثم HKCU."""
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            hk = winreg.OpenKey(hive, _REG_PATH, 0, winreg.KEY_READ)
            val, _ = winreg.QueryValueEx(hk, key)
            winreg.CloseKey(hk)
            return val
        except Exception:
            pass
    return default

def _reg_set(key: str, value: str):
    """اكتب في HKLM (يحتاج admin)، fallback لـ HKCU."""
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            hk = winreg.CreateKey(hive, _REG_PATH)
            winreg.SetValueEx(hk, key, 0, winreg.REG_SZ, str(value))
            winreg.CloseKey(hk)
            return
        except Exception:
            continue

# ─── Obfuscated secret (لا يظهر كـ plain text في الكود) ───────────────────────
def _get_secret():
    """ولّد الـ salt بشكل ديناميكي بدل ما يكون plain string."""
    parts = [
        chr(86), chr(69), chr(78), chr(79), chr(77),  # VENOM
        chr(95), chr(71), chr(89), chr(77),             # _GYM
        chr(95), chr(80), chr(82), chr(79),             # _PRO
        chr(95), chr(50), chr(48), chr(50), chr(54),    # _2026
    ]
    base = "".join(parts)
    return hashlib.sha512((base + "SYSTEM_SALT_Z5P_2026_SECURE").encode()).hexdigest()

# ─── Integrity check (anti-tampering) ─────────────────────────────────────────
def _make_integrity(days_used: int, hwid: str) -> str:
    """ولّد hash سرّي مبني على عدد الأيام والـ HWID — لو حد غيّر DaysUsed في Registry نكتشفه."""
    raw = f"INTEGRITY_{hwid}_{days_used}_VENOM_CHECK"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]

def _verify_integrity(days_used: int, hwid: str) -> bool:
    """تأكد إن القيم في Registry مش متلاعب بيها."""
    stored = _reg_get("IntegrityHash", "")
    expected = _make_integrity(days_used, hwid)
    return stored == expected

# ─── Hardware ID ──────────────────────────────────────────────────────────────
_cached_hwid = None

def get_hwid() -> str:
    """HWID مبني على Motherboard + BIOS. Cached after first call."""
    global _cached_hwid
    if _cached_hwid is not None:
        return _cached_hwid
    try:
        import wmi  # lazy — avoids 250ms+ COM startup on every import
        c = wmi.WMI()
        board_id = c.Win32_BaseBoard()[0].SerialNumber.strip()
        bios_id  = c.Win32_BIOS()[0].SerialNumber.strip()
        raw_id   = f"{board_id}-{bios_id}"
        _cached_hwid = hashlib.sha256(raw_id.encode()).hexdigest()[:16].upper()
    except Exception:
        import uuid
        _cached_hwid = hashlib.sha256(str(uuid.getnode()).encode()).hexdigest()[:16].upper()
    return _cached_hwid

def generate_key_for_hwid(hwid: str) -> str:
    """ولّد مفتاح تفعيل خاص بالـ HWID."""
    return hashlib.sha256((hwid + _get_secret()).encode()).hexdigest()[:20].upper()

# ─── Trial (Registry + Integrity) ─────────────────────────────────────────────
def check_trial_status():
    """
    يعدّ أيام الاستخدام الفعلي مع حماية ضد التلاعب:
    1. لو مسح الـ Registry → يسترجع البيانات من قاعدة البيانات (وليس trial جديد)
    2. لو غيّر DaysUsed يدوياً → IntegrityHash مش هتتوافق → EXPIRED
    3. لو عمل user جديد → HKLM بيمنع (لو admin)
    """
    hwid      = get_hwid()
    today_str = datetime.date.today().isoformat()
    
    # قراءة القيم من الـ Registry
    last_day  = _reg_get("LastLaunchDay", "")
    days_used = int(_reg_get("DaysUsed", "0"))
    has_ever_run = _reg_get("SystemInit", "") == "1"

    # قراءة القيم الاحتياطية من قاعدة البيانات لمنع التلاعب بحذف الـ Registry
    db_has_run = False
    db_days_used = 0
    db_last_day = ""
    db_integrity = ""
    try:
        from database import get_setting, set_setting
        db_has_run = get_setting("SystemInit", "") == "1"
        db_days_used = int(get_setting("DaysUsed", "0"))
        db_last_day = get_setting("LastLaunchDay", "")
        db_integrity = get_setting("IntegrityHash", "")
    except Exception:
        pass

    # مزامنة واسترجاع البيانات في حالة حذف الـ Registry أو قاعدة البيانات
    if has_ever_run or db_has_run:
        # إذا تم حذف قيم الـ Registry ولكنها موجودة في قاعدة البيانات
        if not has_ever_run and db_has_run:
            has_ever_run = True
            days_used = db_days_used
            last_day = db_last_day
            _reg_set("SystemInit", "1")
            _reg_set("InstallHWID", hwid)
            _reg_set("DaysUsed", str(days_used))
            _reg_set("LastLaunchDay", last_day)
            _reg_set("IntegrityHash", db_integrity)
        # إذا تم حذف قيم قاعدة البيانات ولكنها موجودة في الـ Registry
        elif has_ever_run and not db_has_run:
            try:
                set_setting("SystemInit", "1")
                set_setting("DaysUsed", str(days_used))
                set_setting("LastLaunchDay", last_day)
                set_setting("IntegrityHash", _reg_get("IntegrityHash", ""))
            except Exception:
                pass

    # أول مرة يشتغل على الجهاز ده (لا يوجد سجل في الـ Registry ولا قاعدة البيانات)
    if not has_ever_run:
        _reg_set("SystemInit", "1")
        _reg_set("InstallHWID", hwid)
        days_used = 1
        _reg_set("DaysUsed", "1")
        _reg_set("LastLaunchDay", today_str)
        integrity = _make_integrity(1, hwid)
        _reg_set("IntegrityHash", integrity)
        
        # حفظ في قاعدة البيانات أيضاً
        try:
            from database import set_setting
            set_setting("SystemInit", "1")
            set_setting("DaysUsed", "1")
            set_setting("LastLaunchDay", today_str)
            set_setting("IntegrityHash", integrity)
        except Exception:
            pass
            
        return True, TRIAL_DAYS - 1

    # تحقق من الـ integrity — لو حد عبث بالقيم
    if days_used > 0 and not _verify_integrity(days_used, hwid):
        return False, 0

    # تحقق من التلاعب بتوقيت الساعة (إرجاع تاريخ النظام للخلف)
    if last_day and today_str < last_day:
        return False, 0

    # لو اليوم جديد → زوّد عداد الأيام
    if today_str != last_day:
        days_used += 1
        integrity = _make_integrity(days_used, hwid)
        
        _reg_set("LastLaunchDay", today_str)
        _reg_set("DaysUsed", str(days_used))
        _reg_set("IntegrityHash", integrity)
        
        # تحديث قاعدة البيانات
        try:
            from database import set_setting
            set_setting("LastLaunchDay", today_str)
            set_setting("DaysUsed", str(days_used))
            set_setting("IntegrityHash", integrity)
        except Exception:
            pass

    remaining = TRIAL_DAYS - days_used
    if remaining <= 0:
        return False, 0
    return True, remaining

# ─── Activation check ─────────────────────────────────────────────────────────
def verify_activation():
    """ACTIVATED / TRIAL / EXPIRED"""
    hwid         = get_hwid()
    saved_key    = _reg_get("ActivationKey", "")
    
    # محاولة استرجاع المفتاح من قاعدة البيانات لو تم حذف الـ Registry
    if not saved_key:
        try:
            from database import get_setting
            saved_key = get_setting("ActivationKey", "")
            if saved_key:
                # إعادة كتابته في الـ Registry للسرعة والمزامنة
                _reg_set("ActivationKey", saved_key)
        except Exception:
            pass
            
    expected_key = generate_key_for_hwid(hwid)

    if saved_key == expected_key:
        # تأكيد حفظ المفتاح في قاعدة البيانات أيضاً للمزامنة المستمرة
        try:
            from database import get_setting, set_setting
            if get_setting("ActivationKey", "") != saved_key:
                set_setting("ActivationKey", saved_key)
        except Exception:
            pass
        return "ACTIVATED", 0

    is_valid, days_left = check_trial_status()
    if is_valid:
        return "TRIAL", days_left

    return "EXPIRED", 0

# ─── Activation Screen ────────────────────────────────────────────────────────
class ActivationScreen(ctk.CTkToplevel):
    def __init__(self, parent, on_success):
        super().__init__(parent)
        self.on_success = on_success
        self.title("تفعيل نظام Venom System")
        self.geometry("500x440")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.hwid = get_hwid()
        self._build_ui()

    def _build_ui(self):
        ctk.CTkLabel(self, text="🛡️ نظام حماية Venom System",
                     font=("Arial", 22, "bold"), text_color="#FF3333").pack(pady=(20, 6))

        ctk.CTkLabel(self,
                     text="انتهت الفترة التجريبية المجانية (14 يوم)!\n"
                          "للاستمرار، يرجى التواصل مع المطور للحصول على مفتاح التفعيل.",
                     font=("Arial", 13), text_color="#FF9900",
                     justify="center").pack(pady=4)

        ctk.CTkLabel(self, text="أرسل هذا الكود للمطور:",
                     font=("Arial", 13, "bold")).pack(pady=(18, 4))

        hwid_e = ctk.CTkEntry(self, font=("Arial", 16, "bold"),
                               justify="center", width=320)
        hwid_e.insert(0, self.hwid)
        hwid_e.configure(state="readonly")
        hwid_e.pack(pady=4)

        ctk.CTkButton(self, text="📋  نسخ الكود", font=("Arial", 12),
                      fg_color="#1a1a2e", hover_color="#2a2a4e",
                      text_color="#aaa", width=140, height=30,
                      command=lambda: (self.clipboard_clear(),
                                       self.clipboard_append(self.hwid))
                      ).pack(pady=(0, 14))

        ctk.CTkLabel(self, text="أدخل مفتاح التفعيل:",
                     font=("Arial", 13, "bold")).pack(pady=(4, 4))

        self.key_entry = ctk.CTkEntry(self, font=("Arial", 16, "bold"),
                                       justify="center", width=320)
        self.key_entry.pack(pady=4)
        self.key_entry.bind("<Return>", lambda e: self._activate())

        self.err_lbl = ctk.CTkLabel(self, text="", text_color="red",
                                     font=("Arial", 12))
        self.err_lbl.pack(pady=4)

        ctk.CTkButton(self, text="✅  تفعيل البرنامج",
                      font=("Arial", 16, "bold"),
                      fg_color="#256b0a", hover_color="#1a4a07",
                      width=240, height=46,
                      command=self._activate).pack(pady=10)

    def _activate(self):
        entered = self.key_entry.get().strip().upper()
        if entered == generate_key_for_hwid(self.hwid):
            _reg_set("ActivationKey", entered)
            self.err_lbl.configure(
                text="✅ تم التفعيل بنجاح! جاري تحميل النظام...",
                text_color="#39FF14")
            self.after(2000, self._success)
        else:
            self.err_lbl.configure(text="❌ مفتاح التفعيل غير صحيح!", text_color="red")

    def _success(self):
        self.destroy()
        self.on_success()

    def _on_close(self):
        import sys
        sys.exit(0)
