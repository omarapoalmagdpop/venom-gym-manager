"""
permissions.py - نظام الصلاحيات (Role-Based Access Control)
"""
import json
import hashlib
import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox
from constants import *

ALL_PERMISSIONS = [
    "can_add_member",
    "can_edit_member",
    "can_delete_member",
    "can_renew",
    "can_checkin",
    "can_add_payment",
    "can_open_shift",
    "can_close_shift",
    "can_export_reports",
    "can_add_physio",
    "can_send_whatsapp",
    "can_view_owner_stats",
    "can_manage_staff",
    "can_edit_packages",
    "can_edit_renewal_date",
    "can_edit_renewal_amount",
]

PERMISSION_LABELS = {
    "can_add_member":       "إضافة عضو جديد",
    "can_edit_member":      "تعديل بيانات العضو",
    "can_delete_member":    "حذف عضو",
    "can_renew":            "تجديد اشتراك",
    "can_checkin":          "تسجيل حضور (QR/باركود)",
    "can_add_payment":      "إضافة دفعات / سداد ديون",
    "can_open_shift":       "فتح وردية",
    "can_close_shift":      "إغلاق وردية",
    "can_export_reports":   "تصدير تقارير Excel/PDF",
    "can_add_physio":       "إضافة مريض علاج طبيعي",
    "can_send_whatsapp":    "إرسال واتساب",
    "can_view_owner_stats": "رؤية إحصاءيات المالك",
    "can_manage_staff":     "إدارة موظفين وصلاحيات",
    "can_edit_packages":    "تعديل الباقات والأسعار",
    "can_edit_renewal_date": "تعديل تاريخ بدء التجديد",
    "can_edit_renewal_amount": "تعديل خصم/سعر التجديد",
}

ROLE_DEFAULTS = {
    "owner": {p: True for p in ALL_PERMISSIONS},
    "manager": {
        "can_add_member": True, "can_edit_member": True, "can_delete_member": True,
        "can_renew": True, "can_checkin": True, "can_add_payment": True,
        "can_open_shift": True, "can_close_shift": True, "can_export_reports": True,
        "can_add_physio": True, "can_send_whatsapp": True, "can_view_owner_stats": True,
        "can_manage_staff": False, "can_edit_packages": True,
        "can_edit_renewal_date": True, "can_edit_renewal_amount": True,
    },
    "supervisor": {
        "can_add_member": True, "can_edit_member": True, "can_delete_member": False,
        "can_renew": True, "can_checkin": True, "can_add_payment": True,
        "can_open_shift": True, "can_close_shift": True, "can_export_reports": True,
        "can_add_physio": True, "can_send_whatsapp": True, "can_view_owner_stats": False,
        "can_manage_staff": False, "can_edit_packages": False,
        "can_edit_renewal_date": False, "can_edit_renewal_amount": False,
    },
    "receptionist": {
        "can_add_member": True, "can_edit_member": True, "can_delete_member": False,
        "can_renew": True, "can_checkin": True, "can_add_payment": True,
        "can_open_shift": True, "can_close_shift": True, "can_export_reports": False,
        "can_add_physio": False, "can_send_whatsapp": False, "can_view_owner_stats": False,
        "can_manage_staff": False, "can_edit_packages": False,
        "can_edit_renewal_date": False, "can_edit_renewal_amount": False,
    },
}

ROLE_LABELS = {
    "owner":        "مالك",
    "manager":      "مدير",
    "supervisor":   "مشرف",
    "receptionist": "استقبال",
}

ROLE_ICONS = {
    "owner":        "👑",
    "manager":      "🗂",
    "supervisor":   "👁",
    "receptionist": "🧑‍💼",
}


def get_role_label(role):
    icon = ROLE_ICONS.get(role, "⚙")
    label = ROLE_LABELS.get(role, role)
    return f"{icon} {label}"


def get_effective_permissions(staff_name):
    try:
        from database import get_staff_permissions
        return get_staff_permissions(staff_name)
    except Exception:
        return dict(ROLE_DEFAULTS["receptionist"])


def has_permission(app, perm):
    if getattr(app, "current_role", None) == "owner":
        return True
    perms = getattr(app, "current_permissions", {})
    return bool(perms.get(perm, False))


class PermissionEscalationDialog(ctk.CTkToplevel):
    def __init__(self, parent, app, required_perm, on_granted):
        super().__init__(parent)
        self.app = app
        self.required_perm = required_perm
        self.on_granted = on_granted
        self.result = False

        self.title("طلب صلاحية")
        self.geometry("460x400")
        self.resizable(False, False)
        self.configure(fg_color=BG_DEEP)
        self.grab_set()
        self.focus_set()

        # Header
        hdr = ctk.CTkFrame(self, fg_color=BG_PANEL, corner_radius=0,
                            border_width=1, border_color=BORDER, height=62)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="🔐  تفويض صلاحية",
                     font=FA_LG, text_color=GOLD).pack(side="right", padx=16, pady=14)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24, pady=14)

        perm_label = PERMISSION_LABELS.get(required_perm, required_perm)
        info = ctk.CTkFrame(body, fg_color=BG_CARD, corner_radius=10,
                             border_width=1, border_color=BORDER)
        info.pack(fill="x", pady=(0, 14))
        ctk.CTkLabel(info, text=f"العملية المطلوبة:", font=FA_SM,
                     text_color=TEXT_DIM).pack(anchor="e", padx=14, pady=(10, 0))
        ctk.CTkLabel(info, text=f"  {perm_label}  ", font=FA_LG,
                     text_color=ORANGE).pack(anchor="e", padx=14, pady=(0, 10))

        ctk.CTkLabel(body, text="اسم الشخص المخوّل:", font=FA,
                     text_color=TEXT_DIM).pack(anchor="e")
        self._auth_var = ctk.StringVar()
        authorized = self._get_authorized_staff()
        self._combo = ctk.CTkComboBox(
            body, values=authorized if authorized else ["لا يوجد"],
            variable=self._auth_var,
            font=FA, fg_color=BG_CARD, border_color=BORDER,
            button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
            width=400, height=42, justify="right")
        if authorized:
            self._auth_var.set(authorized[0])
        self._combo.pack(fill="x", pady=(4, 14))

        ctk.CTkLabel(body, text="كلمة المرور / PIN:", font=FA,
                     text_color=TEXT_DIM).pack(anchor="e")
        self._pass_entry = ctk.CTkEntry(
            body, show="●", font=FA_XL, height=50,
            fg_color=BG_CARD, border_color=BORDER,
            justify="center", placeholder_text="● ● ● ●")
        self._pass_entry.pack(fill="x", pady=(4, 0))
        self._pass_entry.bind("<Return>", lambda e: self._verify())

        self._err = ctk.CTkLabel(body, text="", font=FA_SM, text_color=RED)
        self._err.pack(pady=(6, 0))

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.pack(fill="x", pady=(10, 0))
        ctk.CTkButton(btns, text="إلغاء", font=FA,
                      fg_color="transparent", hover_color=BG_CARD,
                      text_color=TEXT_DIM, border_width=1, border_color=BORDER,
                      corner_radius=10, height=44,
                      command=self.destroy).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ctk.CTkButton(btns, text="✅  تفويض والمتابعة", font=FA_LG,
                      fg_color=NEON_DIM, hover_color="#256b0a",
                      text_color=BG_DEEP, corner_radius=10, height=44,
                      command=self._verify).pack(side="right", fill="x", expand=True, padx=(4, 0))

        if not authorized:
            self._combo.configure(state="disabled")
            self._pass_entry.configure(state="disabled")
            self._err.configure(text="⚠ لا يوجد موظف عنده هذه الصلاحية")
        else:
            self._pass_entry.focus()

    def _get_authorized_staff(self):
        try:
            from database import get_db
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT name, role, permissions FROM staff")
            rows = c.fetchall()
            conn.close()
            result = []
            for name, role, perms_json in rows:
                if name == self.app.current_staff:
                    continue
                if perms_json:
                    try:
                        perms = json.loads(perms_json)
                        if perms.get(self.required_perm, False):
                            result.append(name)
                            continue
                    except Exception:
                        pass
                role_perms = ROLE_DEFAULTS.get(role or "receptionist", {})
                if role_perms.get(self.required_perm, False):
                    result.append(name)
            return ["المالك"] + result
        except Exception:
            return ["المالك"]

    def _verify(self):
        name = self._auth_var.get()
        pwd = self._pass_entry.get().strip()
        if not pwd:
            self._err.configure(text="⚠ أدخل كلمة المرور")
            return
        ph = hashlib.sha256(pwd.encode()).hexdigest()
        if name == "المالك":
            from auth import verify_owner_pass
            if verify_owner_pass(pwd):
                self._grant()
            else:
                self._err.configure(text="❌ كلمة المرور خاطئة")
                self._pass_entry.delete(0, "end")
            return
        try:
            from database import get_db
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT pin FROM staff WHERE name=?", (name,))
            row = c.fetchone()
            conn.close()
            if row and row[0] == ph:
                self._grant()
            else:
                self._err.configure(text="❌ كلمة المرور خاطئة")
                self._pass_entry.delete(0, "end")
        except Exception as e:
            self._err.configure(text=f"⚠ خطأ: {e}")

    def _grant(self):
        self.result = True
        self.destroy()
        if self.on_granted:
            self.on_granted()


def require_permission(app, perm, on_granted, parent=None):
    if has_permission(app, perm):
        on_granted()
        return
    win = parent or app
    dlg = PermissionEscalationDialog(win, app, perm, on_granted)
    app.wait_window(dlg)
