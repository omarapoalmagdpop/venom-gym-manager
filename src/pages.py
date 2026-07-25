"""
pages.py — صفحات الموظف: تسجيل الدخول، الداشبورد، الجيم، المشتركين، العلاج، المخزون، إلخ
"""
import sqlite3, threading, re, hashlib
import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox, ttk, filedialog
from datetime import datetime, date, timedelta
from constants import *
from database import get_db, _now, _is_active, _days_left, _init_ttk_styles, get_setting
from auth import get_gym_info, verify_owner_pass
from whatsapp import send_whatsapp

class LoginScreen:
    def __init__(self, app: GymApp):
        self.app = app
        outer = ctk.CTkFrame(app, fg_color=BG_DEEP)
        outer.pack(fill="both", expand=True)
        card = ctk.CTkFrame(outer, fg_color=BG_PANEL,
                            corner_radius=22,
                            border_width=1, border_color=NEON_DIM,
                            width=430, height=540)
        card.place(relx=0.5, rely=0.5, anchor="center")
        card.pack_propagate(False)
        ctk.CTkLabel(card, text="💪", font=("Arial", 54)).pack(pady=(26,0))
        ctk.CTkLabel(card, text="OMAR GYM MANAGER SYSTEM",
                      font=("Courier New", 16, "bold"),
                      text_color=NEON).pack()
        ctk.CTkLabel(card, text="نظام إدارة جيم عمر  v4.0",
                      font=FA_LG, text_color=TEXT_DIM).pack(pady=(0,20))
        ctk.CTkLabel(card, text="اختر الموظف", font=FA, text_color=TEXT_DIM).pack()
        self.sv = ctk.StringVar()
        names = app.get_all_staff()
        self.cb = ctk.CTkComboBox(card, values=names, variable=self.sv,
                                    font=FA, fg_color=BG_CARD,
                                    border_color=BORDER, button_color=NEON_DIM,
                                    dropdown_fg_color=BG_CARD,
                                    width=300, height=42, justify="right",
                                    text_color=("#111111", "#ffffff"), dropdown_text_color=("#111111", "#ffffff"))
        if names: self.sv.set(names[0])
        self.cb.pack(pady=(4,14))
        ctk.CTkLabel(card, text="الرقم السري", font=FA, text_color=TEXT_DIM).pack()
        self.pe = ctk.CTkEntry(card, show="●", width=300, height=46,
                                font=FA_XL, fg_color=BG_CARD,
                                border_color=BORDER, text_color=("#111111", "#ffffff"),
                                justify="center", placeholder_text="● ● ● ●")
        self.pe.pack(pady=(4,18))
        self.pe.bind("<Return>", lambda e: self._login())
        ctk.CTkButton(card, text="🔓  دخول  →", font=FA_LG,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color=BG_DEEP, corner_radius=12,
                       width=300, height=50, command=self._login).pack(pady=(0,10))
        ctk.CTkButton(card, text="🔐  لوحة المالك", font=FA_SM,
                       fg_color="transparent", hover_color="#150505",
                       text_color=TEXT_DIM, border_width=1,
                       border_color="#333", corner_radius=10,
                       width=300, height=36, command=self._owner).pack()
        self.err = ctk.CTkLabel(card, text="", font=FA_SM, text_color=RED)
        self.err.pack(pady=8)
    def _login(self):
        n = self.sv.get().strip(); p = self.pe.get().strip()
        if not n or not p:
            self.err.configure(text="⚠ أدخل الاسم والرقم السري"); return
        ph = hashlib.sha256(p.encode()).hexdigest()
        if not self.app.login(n, ph):
            self.err.configure(text="❌ بيانات خاطئة")
            self.pe.delete(0,"end")
    def _owner(self):
        d = ctk.CTkInputDialog(title="المالك", text="كلمة مرور المالك:")
        r = d.get_input()
        if r is not None and verify_owner_pass(r.strip()):
            self.app._show_owner()
        elif r is not None:
            messagebox.showerror("خطأ", "كلمة المرور غير صحيحة")

# ─── MAIN APPLICATION CONTROLLER ──────────────────────────────────────────────
# ─── MAIN APPLICATION CONTROLLER (Optimized with Page Caching) ──────────────
class MainAppController:
    PAGES = [
        ("📊", "الرئيسية",       "dashboard"),
        ("🏋", "الجيم",          "gym"),
        ("👥", "المشتركين",      "members"),
        ("⏰", "منتهي اشتراكهم", "expired"),
        ("💳", "الديون",         "debts"),
        ("🏥", "العلاج",         "physio"),
        ("🧖", "الخدمات/الجلسات", "sauna"),
        ("📦", "الباقات",        "packages"),
        ("🛒", "المخزون والبيع", "pos"),
        ("💸", "المصروفات",      "expenses"),
        ("📄", "تقارير Excel & PDF", "reports_page"),
    ]
    def __init__(self, app: GymApp):
        self.app = app
        app.dashboard = self
        self._active = "dashboard"
        # Page cache: يحتفظ بكل صفحة تم بناؤها مرة واحدة
        self._page_cache = {}
        self._page_frames = {}  # لتخزين frame كل صفحة
        # Top bar
        self._build_topbar()
        # Body = sidebar + content
        body = ctk.CTkFrame(app, fg_color=BG_DEEP)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        self._build_sidebar(body)
        # Content area - يحتوي على كل الصفحات، واحدة فوق الأخرى
        self.content_frame = ctk.CTkFrame(body, fg_color=BG_DEEP)
        self.content_frame.grid(row=0, column=1, sticky="nsew", padx=(0,8), pady=8)
        # تحميل الصفحة الأولى فقط في البداية
        self.switch_page(self._page_class("dashboard"))
    # ── TOP BAR (بدون تغيير) ──────────────────────────────────────────────
    def _build_topbar(self):
        tb = ctk.CTkFrame(self.app, fg_color=BG_PANEL, height=58,
                           corner_radius=0, border_width=1, border_color=BORDER)
        tb.pack(fill="x")
        tb.pack_propagate(False)
        # Notification bell
        self._bell_btn = ctk.CTkButton(
            tb, text="🔔", font=("Arial", 18),
            fg_color="transparent", hover_color=BG_CARD,
            text_color=TEXT_DIM, width=44, height=44,
            corner_radius=8, command=self._show_expiry_popup)
        self._bell_btn.pack(side="left", padx=(4, 0), pady=10)
        self._bell_count = ctk.CTkLabel(
            tb, text="", font=("Cairo", 10, "bold"),
            text_color=BG_DEEP, fg_color=RED,
            corner_radius=8, width=20)
        self._bell_count.pack(side="left", pady=10)
        # جلب عدد المنتهيين في الخلفية
        def run_check():
            from notifications import get_expiring_members
            return get_expiring_members(7)
        self.app.run_async(
            run_check,
            self._update_bell)
        # Barcode Check-in button
        ctk.CTkButton(
            tb, text="📷  تسجيل الحضور", font=FA,
            fg_color=CYAN, hover_color="#00b8cc",
            text_color=BG_DEEP, corner_radius=8,
            height=38, width=150,
            command=self._open_checkin).pack(side="left", padx=(12, 0), pady=10)
        # Customer Display button
        ctk.CTkButton(
            tb, text="🖥  شاشة العملاء", font=FA,
            fg_color=PURPLE, hover_color="#8033ff",
            text_color="#ffffff", corner_radius=8,
            height=38, width=130,
            command=self._open_customer_display).pack(side="left", padx=(12, 0), pady=10)
        # Staff
        sf = ctk.CTkFrame(tb, fg_color="transparent")
        sf.pack(side="right", padx=16, pady=8)
        ctk.CTkLabel(sf, text="👤", font=("Arial",18)).pack(side="right")
        ctk.CTkLabel(sf, text=self.app.current_staff, font=FA_LG,
                      text_color=NEON).pack(side="right", padx=(4,0))
        # Shift totals
        mid = ctk.CTkFrame(tb, fg_color="transparent")
        mid.pack(side="right", padx=20, pady=8)
        for lbl_text, icon, var, color in [
            ("الجيم", "🏋", "gym", NEON),
            ("العلاج", "🏥", "physio", CYAN),
            ("المبيعات", "🛒", "pos", PURPLE),
        ]:
            fr = ctk.CTkFrame(mid, fg_color=BG_CARD2 if "gym" in lbl_text else BG_CARD,
                              corner_radius=8, border_width=1, border_color=color)
            fr.pack(side="right", padx=4)
            ctk.CTkLabel(fr, text=f"{icon} {lbl_text}", font=FA_SM,
                          text_color=TEXT_DIM).pack(side="right", padx=(10,4))
            lbl = ctk.CTkLabel(fr, text="0 ج.م", font=("Cairo",14,"bold"), text_color=color)
            lbl.pack(side="right", padx=(4,10))
            setattr(self, f"{var}_lbl", lbl)
        # End shift
        ctk.CTkButton(tb, text="⏹  إنهاء الوردية", font=FA,
                       fg_color="transparent", hover_color=RED_DIM,
                       text_color=RED, border_width=1, border_color=RED,
                       corner_radius=10, width=160, height=38,
                       command=self._end_shift
                       ).pack(side="left", padx=16, pady=10)
    def refresh_topbar(self):
        self.gym_lbl.configure(text=f"{self.app.shift_gym:.0f} ج.م")
        self.physio_lbl.configure(text=f"{self.app.shift_physio:.0f} ج.م")
        self.pos_lbl.configure(text=f"{self.app.shift_pos:.0f} ج.م")
    def _update_bell(self, members: list):
        """تحديث بادج الجرس بعدد المشتركين المنتهيين."""
        self._expiring_members = members
        if members:
            self._bell_btn.configure(text_color=ORANGE)
            self._bell_count.configure(text=f" {len(members)} ")
        else:
            self._bell_btn.configure(text_color=TEXT_DIM)
            self._bell_count.configure(text="")
    def _show_expiry_popup(self):
        members = getattr(self, "_expiring_members", [])
        if not members:
            messagebox.showinfo("🔔", "لا توجد اشتراكات ستنتهي خلال 7 أيام ✅")
        else:
            from notifications import ExpiryNotificationWindow
            ExpiryNotificationWindow(self.app, members)
    def _open_checkin(self):
        from permissions import require_permission
        def proceed():
            # منع فتح النافذة مرتين
            win = getattr(self, "_checkin_win", None)
            if win and win.winfo_exists():
                win.lift(); win.focus()
                return
            from reports import BarcodeCheckinWindow
            self._checkin_win = BarcodeCheckinWindow(self.app)
        require_permission(self.app, "can_checkin", proceed)
    def _open_customer_display(self):
        # Import CustomerFacingWindow lazily
        from customer_display import CustomerFacingWindow
        win = getattr(self.app, "customer_display", None)
        if win and win.winfo_exists():
            win.lift(); win.focus()
            return
        self.app.customer_display = CustomerFacingWindow(self.app)
    def _end_shift(self):
        from permissions import require_permission
        def proceed():
            # ── PIN Confirmation ──
            pin_dialog = ctk.CTkInputDialog(title="تأكيد", text="أدخل الرقم السري لإنهاء الوردية:")
            pin = pin_dialog.get_input()
            if not pin:
                return
            ph = hashlib.sha256(pin.strip().encode()).hexdigest()
            if not self.app.verify_staff_pin(self.app.current_staff, ph):
                messagebox.showerror("خطأ", "الرقم السري غير صحيح!")
                return
            total = self.app.shift_gym + self.app.shift_physio + self.app.shift_pos
            if messagebox.askyesno("إنهاء الوردية",
                                    f"تأكيد إنهاء الوردية؟\n"
                                    f"الإجمالي: {total:.0f} ج.م"):
                self.app.end_shift()
        require_permission(self.app, "can_close_shift", proceed)
    # ── SIDEBAR (بدون تغيير) ───────────────────────────────────────────────
    def _build_sidebar(self, parent):
        sb = ctk.CTkFrame(parent, fg_color=BG_SIDEBAR, width=140,
                           corner_radius=0, border_width=1, border_color=BORDER)
        sb.grid(row=0, column=0, sticky="nsew", padx=(8,0), pady=8)
        sb.grid_propagate(False)
        sb.rowconfigure(0, weight=1)
        sb.columnconfigure(0, weight=1)
        # Scrollable area for nav buttons — prevents cut-off on small screens
        nav_scroll = ctk.CTkScrollableFrame(sb, fg_color="transparent",
                                             scrollbar_button_color=BORDER,
                                             scrollbar_button_hover_color=NEON_DIM,
                                             corner_radius=0)
        nav_scroll.grid(row=0, column=0, sticky="nsew")
        self._sb_btns = {}
        for icon, label, key in self.PAGES:
            btn_fr = ctk.CTkFrame(nav_scroll, fg_color="transparent")
            btn_fr.pack(fill="x", pady=(6 if key != "dashboard" else 8, 0), padx=6)
            btn = ctk.CTkButton(btn_fr, text=f"{icon}\n{label}",
                                 font=("Cairo", 11, "bold"),
                                 fg_color=NEON_DIM if key == self._active else "transparent",
                                 hover_color="#1a4a0a",
                                 text_color="#000" if key == self._active else TEXT_MID,
                                 corner_radius=10, height=64,
                                 command=lambda k=key: self.switch_page(self._page_class(k)))
            btn.pack(fill="x")
            self._sb_btns[key] = btn
        # Theme toggle button — above Owner
        from constants import get_current_theme
        is_light = get_current_theme() == "light"
        theme_icon = "☀" if is_light else "🌙"
        theme_label = "داكن" if is_light else "فاتح"
        ctk.CTkButton(sb, text=f"{theme_icon}\n{theme_label}",
                       font=("Cairo", 11),
                       fg_color="transparent", hover_color="#2a2a3a" if not is_light else "#c0c5d0",
                       text_color=GOLD if not is_light else "#555",
                       corner_radius=10, height=50,
                       command=self._toggle_theme
                       ).grid(row=1, column=0, sticky="ew",
                              padx=6, pady=(0, 4))
        # Owner button pinned at bottom — outside the scroll area
        ctk.CTkButton(sb, text="👑\nالمالك", font=("Cairo", 11),
                       fg_color="transparent", hover_color="#1a1a00",
                       text_color=GOLD, corner_radius=10, height=56,
                       command=self._owner_access
                       ).grid(row=2, column=0, sticky="ew",
                              padx=6, pady=(0, 12))
    def _page_class(self, key):
        return {
            "dashboard": DashboardPage,
            "gym":       GymPage,
            "members":   MembersPage,
            "expired":   ExpiredMembersPage,
            "debts":     DebtsPage,
            "physio":    PhysioPage,
            "sauna":     ServicesPage,
            "packages":  PackagesPage,
            "pos":       InventoryPOSPage,
            "expenses":  ExpensesPage,
            "reports_page": ReportsExportPage,
        }[key]
    def _owner_access(self):
        d = ctk.CTkInputDialog(title="المالك", text="كلمة مرور المالك:")
        r = d.get_input()
        if r is not None and verify_owner_pass(r.strip()):
            self.app._show_owner()
        elif r is not None:
            messagebox.showerror("خطأ", "كلمة المرور غير صحيحة")
    def _toggle_theme(self):
        """Toggle between dark and light theme, rebuild the entire UI."""
        from constants import get_current_theme, apply_theme
        from database import set_setting, _init_ttk_styles
        current = get_current_theme()
        new_theme = "light" if current == "dark" else "dark"
        # Save preference
        set_setting("app_theme", new_theme)
        # Apply globally
        apply_theme(new_theme)
        # Update TTK Treeview styles
        _init_ttk_styles()
        # Rebuild the entire app UI
        for w in self.app.winfo_children():
            w.destroy()
        self.app.configure(fg_color=BG_DEEP)
        self._page_cache.clear()
        self._page_frames.clear()
        # Re-initialize controller (rebuilds topbar + sidebar + default page)
        MainAppController(self.app)
    # ── التبديل بين الصفحات (Optimized - مع التحميل المسبق الذكي) ─────
    def switch_page(self, PageClass, *args, **kwargs):
        """Switch to a page using caching for instant navigation."""
        # تحديث أزرار القائمة الجانبية بالشكل النشط
        page_key = None
        for key, cls in {"dashboard": DashboardPage, "gym": GymPage,
                         "members": MembersPage, "expired": ExpiredMembersPage,
                         "debts": DebtsPage, "physio": PhysioPage,
                         "sauna": ServicesPage,
                         "packages": PackagesPage, "pos": InventoryPOSPage,
                         "expenses": ExpensesPage, "reports_page": ReportsExportPage}.items():
            if PageClass == cls:
                page_key = key
                break
        if page_key:
            self._active = page_key
            for k, btn in self._sb_btns.items():
                if k == page_key:
                    btn.configure(fg_color=NEON_DIM, text_color="#000")
                else:
                    btn.configure(fg_color="transparent", text_color=TEXT_MID)
        # إخفاء جميع الصفحات أولاً (سريع جداً)
        for key, frame in self._page_frames.items():
            if frame.winfo_exists():
                frame.grid_remove()  # يخفي فقط، لا يحذف من الذاكرة
        # لو الصفحة موجودة في الكاش، نظهرها بس
        if page_key in self._page_cache:
            cached_frame = self._page_frames.get(page_key)
            if cached_frame and cached_frame.winfo_exists():
                # تحديث البيانات أولاً وهي مخفية لمنع تشتت الواجهة والـ flicker
                self._refresh_cached_page(page_key)
                # ثم إظهار الصفحة كاملة دفعة واحدة
                cached_frame.grid(row=0, column=0, sticky="nsew")
                return
        # لو مش موجودة، نبنيها لأول مرة
        # ننشئ frame جديد للصفحة (ولكن لا نضعه في grid حالاً لمنع التبعثر والـ flicker أثناء البناء)
        page_frame = ctk.CTkFrame(self.content_frame, fg_color=BG_DEEP)
        # نخلي content_frame يتمدد مع الصفحة
        self.content_frame.grid_rowconfigure(0, weight=1)
        self.content_frame.grid_columnconfigure(0, weight=1)
        # نبني الصفحة جوه frame وهو غير مرئي بعد
        page_instance = PageClass(page_frame, self.app, *args, **kwargs)
        # بعد اكتمال البناء تماماً، نضع الصفحة في الـ grid لتظهر دفعة واحدة!
        page_frame.grid(row=0, column=0, sticky="nsew")
        # نخزن في الكاش
        self._page_cache[page_key] = page_instance
        self._page_frames[page_key] = page_frame
    def _refresh_cached_page(self, page_key):
        """تحديث بيانات الصفحة المخزنة بدون إعادة بنائها."""
        page = self._page_cache.get(page_key)
        if not page:
            return
        # استدعاء دوال التحديث الخاصة بكل صفحة إذا كانت موجودة
        if hasattr(page, '_refresh_data'):
            page._refresh_data()
        # تحديثات خاصة بأنواع الصفحات
        elif page_key == "members" and hasattr(page, '_load'):
            page._load()
        elif page_key == "expired" and hasattr(page, '_load'):
            page._load()
        elif page_key == "packages" and hasattr(page, '_load_packages'):
            page._load_packages()
        elif page_key == "pos" and hasattr(page, '_load_inventory'):
            page._load_inventory()
        elif page_key == "expenses" and hasattr(page, '_load_expenses'):
            page._load_expenses()
        elif page_key == "dashboard" and hasattr(page, '_refresh_log'):
            page._refresh_log()
        elif page_key == "gym":
            if hasattr(page, '_refresh_pkgs'):
                page._refresh_pkgs()
            if hasattr(page, '_refresh_log'):
                page._refresh_log()
        elif page_key == "physio" and hasattr(page, '_load_patients'):
            page._load_patients()

# ═══════════════════════════════════════════════════════
#  PAGE — Dashboard (الرئيسية)
# ═══════════════════════════════════════════════════════
class DashboardPage:
    def __init__(self, parent, app: GymApp):
        self.app = app
        self.parent = parent
        self.CLR_NEON     = NEON
        self.CLR_CYAN     = CYAN
        self.CLR_PURPLE   = PURPLE
        self.CLR_RED      = RED
        self.CLR_GOLD     = GOLD
        self.CLR_BORDER   = BORDER
        self.CLR_TEXT_DIM = TEXT_DIM
        
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=0)  # stats bar
        parent.rowconfigure(1, weight=0)  # chart
        parent.rowconfigure(2, weight=1)  # lower cards
        
        # ── Stats bar ──────────────────────────────────────────────────────
        self.stats_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.stats_frame.grid(row=0, column=0, sticky="ew", pady=(0, 8), padx=4)
        
        # ── Revenue Chart ──────────────────────────────────────────────────
        chart_card = ctk.CTkFrame(parent, fg_color=BG_CARD,
                                   corner_radius=18, border_width=1,
                                   border_color=BORDER)
        chart_card.grid(row=1, column=0, sticky="ew", padx=4, pady=(0, 8))
        
        hdr = ctk.CTkFrame(chart_card, fg_color="transparent")
        hdr.pack(fill="x", pady=(10, 2))
        
        ctk.CTkLabel(hdr, text="📊  تحليل إيرادات آخر 7 أيام",
                      font=("Cairo", 15, "bold"),
                      text_color=NEON).pack(side="right", padx=16)
                      
        self._chart_legend(hdr)
        self._chart_canvas = tk.Canvas(chart_card,
                                        bg=BG_CARD, height=150,
                                        highlightthickness=0)
        self._chart_canvas.pack(fill="x", padx=16, pady=(0, 14))
        self._chart_canvas.bind("<Configure>", lambda e: self._draw_chart())
        
        # ── Lower cards ───────────────────────────────────────────────────
        lower = ctk.CTkFrame(parent, fg_color="transparent")
        lower.grid(row=2, column=0, sticky="nsew")
        lower.columnconfigure(0, weight=1)
        lower.columnconfigure(1, weight=1)
        lower.columnconfigure(2, weight=1)
        lower.rowconfigure(0, weight=1)
        
        self._recent_log(lower, 0)
        self._low_stock(lower, 1)
        self._expiry_card(lower, 2)
        
        self._chart_data = []
        self._load_stats()

    def _add_hover_effect(self, widget, active_bg, normal_bg, active_border, normal_border):
        def on_enter(e):
            widget.configure(fg_color=active_bg, border_color=active_border)
        def on_leave(e):
            widget.configure(fg_color=normal_bg, border_color=normal_border)
        
        widget.bind("<Enter>", on_enter)
        widget.bind("<Leave>", on_leave)
        for child in widget.winfo_children():
            child.bind("<Enter>", on_enter)
            child.bind("<Leave>", on_leave)
            for grand_child in child.winfo_children():
                grand_child.bind("<Enter>", on_enter)
                grand_child.bind("<Leave>", on_leave)

    def _chart_legend(self, parent):
        leg = ctk.CTkFrame(parent, fg_color="transparent")
        leg.pack(side="left", padx=16)
        for color, label in [(self.CLR_NEON, "جيم"),
                               (self.CLR_CYAN, "علاج"),
                               (self.CLR_PURPLE, "مبيعات")]:
            dot = ctk.CTkFrame(leg, fg_color=color, width=10, height=10, corner_radius=5)
            dot.pack(side="left", padx=(6, 2))
            ctk.CTkLabel(leg, text=label, font=("Cairo", 11, "bold"),
                          text_color=TEXT_MID).pack(side="left", padx=(0, 10))

    def _load_stats(self):
        today = datetime.now().strftime("%Y-%m-%d")
        for w in self.stats_frame.winfo_children(): w.destroy()
        loading = ctk.CTkLabel(self.stats_frame, text="⏳ جاري تحميل الإحصائيات الفورية...",
                                font=("Cairo", 13), text_color=TEXT_DIM)
        loading.pack(pady=25)
        
        def _fetch():
            conn = get_db(); c = conn.cursor()
            c.execute("""SELECT
                COALESCE(SUM(CASE WHEN section='gym'    THEN amount ELSE 0 END),0),
                COALESCE(SUM(CASE WHEN section='physio' THEN amount ELSE 0 END),0),
                COALESCE(SUM(CASE WHEN section='pos'    THEN amount ELSE 0 END),0)
                FROM transactions WHERE date(timestamp)=?""", (today,))
            gym_t, phy_t, pos_t = c.fetchone()
            c.execute("SELECT COUNT(*) FROM members WHERE section='gym'")
            mem_count = c.fetchone()[0]
            c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE date(date)=?", (today,))
            exp_today = c.fetchone()[0]
            
            d_start = (date.today() - timedelta(days=6)).isoformat()
            c.execute("""SELECT date(timestamp) AS d,
                COALESCE(SUM(CASE WHEN section='gym'    THEN amount ELSE 0 END),0),
                COALESCE(SUM(CASE WHEN section='physio' THEN amount ELSE 0 END),0),
                COALESCE(SUM(CASE WHEN section='pos'    THEN amount ELSE 0 END),0)
                FROM transactions
                WHERE date(timestamp) >= ?
                GROUP BY date(timestamp)
                ORDER BY d""", (d_start,))
            day_map = {}
            for row in c.fetchall():
                day_map[row[0]] = (row[1], row[2], row[3])
            
            chart = []
            for i in range(6, -1, -1):
                d = (date.today() - timedelta(days=i))
                d_str = d.isoformat()
                g, p, s = day_map.get(d_str, (0, 0, 0))
                day_label = ["الأحد","الإثنين","الثلاثاء","الأربعاء","الخميس","الجمعة","السبت"][d.weekday() % 7]
                chart.append({"day": day_label, "date": d_str,
                               "gym": g, "physio": p, "pos": s,
                               "total": g+p+s})
            return {"gym": gym_t or 0, "physio": phy_t or 0,
                    "pos": pos_t or 0, "members": mem_count,
                    "expenses": exp_today, "chart": chart}
                    
        def _on_result(data):
            if loading.winfo_exists(): loading.destroy()
            self._build_stats_ui(self.stats_frame, data)
            self._chart_data = data["chart"]
            self._draw_chart()
        self.app.run_async(_fetch, _on_result)

    def _draw_chart(self):
        cv = self._chart_canvas
        cv.delete("all")
        if getattr(self, "_chart_data", None) is None or not self._chart_data:
            return
        W  = cv.winfo_width()  or 600
        H  = cv.winfo_height() or 150
        PAD_L, PAD_R = 54, 20
        PAD_T, PAD_B = 14, 32
        chart_w = W - PAD_L - PAD_R
        chart_h = H - PAD_T - PAD_B
        
        max_val = max((d["total"] for d in self._chart_data), default=1) or 1
        n = len(self._chart_data)
        group_w = chart_w / n
        
        # Grid lines
        for step in [0.25, 0.5, 0.75, 1.0]:
            y = PAD_T + chart_h * (1 - step)
            cv.create_line(PAD_L, y, W - PAD_R, y,
                           fill=BORDER, width=1, dash=(3, 5))
            lbl = f"{int(max_val * step / 1000)}k" if max_val >= 1000                   else str(int(max_val * step))
            cv.create_text(PAD_L - 8, y, text=lbl,
                           fill=TEXT_MID, font=("Consolas", 8), anchor="e")
                           
        colors = [self.CLR_NEON, self.CLR_CYAN, self.CLR_PURPLE]
        keys   = ["gym", "physio", "pos"]
        
        for i, d in enumerate(self._chart_data):
            x_center = PAD_L + i * group_w + group_w / 2
            offsets = [-12, 0, 12]
            
            for j, (key, color) in enumerate(zip(keys, colors)):
                val = d[key]
                if val <= 0:
                    continue
                bh  = (val / max_val) * chart_h
                x_pos = x_center + offsets[j]
                y_base = PAD_T + chart_h - 4
                y_val  = y_base - bh
                
                # Minimum height for visible pill
                if y_val > y_base - 4:
                    y_val = y_base - 4
                    
                # Dynamic modern rounded pill column
                cv.create_line(x_pos, y_base, x_pos, y_val,
                               fill=color, width=7, capstyle="round")
                               
            # Day label
            is_today = d["date"] == date.today().isoformat()
            short_day = d["day"][:6]
            cv.create_text(x_center, H - PAD_B + 14,
                           text=short_day,
                           fill=NEON if is_today else TEXT_MID,
                           font=("Cairo", 9, "bold" if is_today else "normal"),
                           anchor="center")
                           
            # Total label on top of columns
            if d["total"] > 0:
                tot_h = (d["total"] / max_val) * chart_h
                cv.create_text(x_center,
                               PAD_T + chart_h - tot_h - 8,
                               text=str(int(d["total"])),
                               fill=GOLD,
                               font=("Cairo", 8, "bold"),
                               anchor="center")

    def _build_stats_ui(self, parent, data):
        stats = [
            ("🏋 إيرادات الجيم", f"{data['gym']:.0f} ج.م", self.CLR_NEON, "💪"),
            ("🏥 إيرادات العلاج", f"{data['physio']:.0f} ج.م", self.CLR_CYAN, "🩺"),
            ("🛒 مبيعات اليوم", f"{data['pos']:.0f} ج.م", self.CLR_PURPLE, "🛍"),
            ("💸 مصروفات اليوم", f"{data['expenses']:.0f} ج.م", self.CLR_RED, "📉"),
            ("👥 المشتركين", f"{data['members']} عضو", self.CLR_GOLD, "👥"),
        ]
        n = len(stats)
        parent.columnconfigure(tuple(range(n)), weight=1)
        for i, (label, value, color, emoji) in enumerate(stats):
            box = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
            box.grid(row=0, column=i, padx=5, pady=8, sticky="nsew")
            
            badge = ctk.CTkFrame(box, fg_color=BG_CARD2, width=34, height=34, corner_radius=17)
            badge.pack(pady=(12, 4))
            badge.pack_propagate(False)
            ctk.CTkLabel(badge, text=emoji, font=("Cairo", 15)).place(relx=0.5, rely=0.5, anchor="center")
            
            ctk.CTkLabel(box, text=value, font=("Cairo", 17, "bold"), text_color=color).pack(pady=2)
            ctk.CTkLabel(box, text=label, font=("Cairo", 11), text_color=TEXT_DIM).pack(pady=(0, 10))
            
            self._add_hover_effect(box, BG_CARD2, BG_CARD, color, BORDER)

    def _recent_log(self, parent, col):
        card = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=16, border_width=1, border_color=BORDER)
        card.grid(row=0, column=col, sticky="nsew", padx=4, pady=4)
        
        ctk.CTkLabel(card, text="📋 المعاملات الأخيرة", font=("Cairo", 14, "bold"), text_color=self.CLR_NEON).pack(pady=(12, 6))
        
        self._log_scroll = ctk.CTkScrollableFrame(card, fg_color="transparent")
        self._log_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 10))
        self._refresh_log()
        self._add_hover_effect(card, BG_CARD, BG_CARD, self.CLR_NEON, BORDER)

    def _refresh_log(self):
        for w in self._log_scroll.winfo_children(): w.destroy()
        today = datetime.now().strftime("%Y-%m-%d")
        rows = self.app.get_transactions(date_f=today, staff_f="الكل", section_f="الكل")
        if not rows:
            ctk.CTkLabel(self._log_scroll, text="لا توجد أي معاملات اليوم بعد", font=("Cairo", 11), text_color=TEXT_DIM).pack(pady=25)
            return
            
        for row in rows[:15]:
            ts, t_type, amount, staff, m_name, m_mob, sec, pm = row
            r_fr = ctk.CTkFrame(self._log_scroll, fg_color=BG_CARD2, corner_radius=8, border_width=1, border_color=BORDER)
            r_fr.pack(fill="x", pady=3, padx=2)
            
            sec_color = {"gym": self.CLR_NEON, "physio": self.CLR_CYAN, "pos": self.CLR_PURPLE}.get(sec, TEXT_DIM)
            
            indicator = ctk.CTkFrame(r_fr, fg_color=sec_color, width=4, height=32, corner_radius=2)
            indicator.pack(side="left")
            
            ctk.CTkLabel(r_fr, text=f"+{amount:.0f} ج.م", font=("Cairo", 11, "bold"), text_color=sec_color).pack(side="left", padx=10)
            ctk.CTkLabel(r_fr, text=ts[11:16], font=("Consolas", 10), text_color=TEXT_DIM).pack(side="left")
            
            ctk.CTkLabel(r_fr, text=m_name if m_name != "—" else staff, font=("Cairo", 11, "bold"), text_color=TEXT_MID).pack(side="right", padx=10)
            ctk.CTkLabel(r_fr, text=f"{t_type} ({pm})", font=("Cairo", 10), text_color=TEXT_DIM).pack(side="right", padx=2)

    def _low_stock(self, parent, col):
        card = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=16, border_width=1, border_color=BORDER)
        card.grid(row=0, column=col, sticky="nsew", padx=4, pady=4)
        
        ctk.CTkLabel(card, text="⚠ نواقص المخزون (<10)", font=("Cairo", 14, "bold"), text_color=ORANGE).pack(pady=(12, 6))
        
        sc = ctk.CTkScrollableFrame(card, fg_color="transparent")
        sc.pack(fill="both", expand=True, padx=8, pady=(0, 10))
        
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT name,stock FROM inventory WHERE stock<10 ORDER BY stock ASC")
        items = c.fetchall(); conn.close()
        
        if not items:
            ctk.CTkLabel(sc, text="كل الأصناف متوفرة بالمخازن ✅", font=("Cairo", 11), text_color=TEXT_DIM).pack(pady=25)
        else:
            for name, stock in items:
                fr = ctk.CTkFrame(sc, fg_color=BG_CARD2, corner_radius=8, border_width=1, border_color=RED)
                fr.pack(fill="x", pady=3, padx=2)
                
                indicator = ctk.CTkFrame(fr, fg_color=RED, width=4, height=32, corner_radius=2)
                indicator.pack(side="left")
                
                ctk.CTkLabel(fr, text=f"{stock} قطع", font=("Cairo", 11, "bold"), text_color=RED).pack(side="left", padx=10)
                ctk.CTkLabel(fr, text=name, font=("Cairo", 11, "bold"), text_color=TEXT_MID).pack(side="right", padx=10)
                
        self._add_hover_effect(card, BG_CARD, BG_CARD, ORANGE, BORDER)

    def _expiry_card(self, parent, col):
        card = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=16, border_width=1, border_color=ORANGE)
        card.grid(row=0, column=col, sticky="nsew", padx=4, pady=4)
        
        ctk.CTkLabel(card, text="🔔 اشتراكات تنتهي قريباً", font=("Cairo", 14, "bold"), text_color=ORANGE).pack(pady=(12, 6))
        
        self._expiry_scroll = ctk.CTkScrollableFrame(card, fg_color="transparent")
        self._expiry_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 10))
        
        ctk.CTkLabel(self._expiry_scroll, text="⏳ جاري التحميل...", font=("Cairo", 11), text_color=TEXT_DIM).pack(pady=25)
        
        def _fetch():
            from notifications import get_expiring_members
            return get_expiring_members(days=7)
            
        def _show(members):
            for w in self._expiry_scroll.winfo_children(): w.destroy()
            if not members:
                ctk.CTkLabel(self._expiry_scroll,
                              text="لا توجد اشتراكات ستنتهي\nخلال 7 أيام ✅",
                              font=("Cairo", 11), text_color=TEXT_DIM,
                              justify="center").pack(pady=25)
                return
            for m in members:
                days_left = m["days_left"]
                color = RED if days_left <= 0 else ORANGE if days_left <= 3 else GOLD
                border = RED if days_left <= 0 else ORANGE
                
                row = ctk.CTkFrame(self._expiry_scroll, fg_color=BG_CARD2, corner_radius=8, border_width=1, border_color=border)
                row.pack(fill="x", pady=3, padx=2)
                
                indicator = ctk.CTkFrame(row, fg_color=color, width=4, height=32, corner_radius=2)
                indicator.pack(side="left")
                
                badge = "منتهي" if days_left < 0 else ("اليوم" if days_left == 0 else f"{days_left} يوم")
                ctk.CTkLabel(row, text=badge, font=("Cairo", 10, "bold"), text_color=color, width=42).pack(side="left", padx=10)
                ctk.CTkLabel(row, text=m["name"], font=("Cairo", 11, "bold"), text_color=TEXT_MID).pack(side="right", padx=10)
                
        self.app.run_async(_fetch, _show)
        self._add_hover_effect(card, BG_CARD, BG_CARD, ORANGE, BORDER)
#  PAGE — الجيم والباقات
# ═══════════════════════════════════════════════════════
class GymPage:
    def __init__(self, parent, app: GymApp):
        self.app = app
        parent.columnconfigure(0, weight=2)
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(0, weight=1)
        left = ctk.CTkFrame(parent, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        left.rowconfigure(2, weight=1)
        left.columnconfigure(0, weight=1)
        right = ctk.CTkFrame(parent, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)
        self._session_btn(left)
        self._mem_cards(left)
        self._pkg_list(left)
        self._create_pkg(right)
        self._today_log(right)
    def _session_btn(self, p):
        card = ctk.CTkFrame(p, fg_color=BG_CARD2, corner_radius=16,
                             border_width=2, border_color=NEON)
        card.grid(row=0, column=0, sticky="ew", pady=(0,10))
        price = get_setting("session_price", "35")
        ctk.CTkButton(card, text=f"⚡  تسجيل حصة  —  {price} ج.م",
                       font=("Cairo",22,"bold"),
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=12, height=68,
                       command=self._open_session
                       ).pack(fill="x", padx=16, pady=16)
    def _open_session(self):
        SessionPopup(self.app)
        self.app.after(100, self._refresh_log)
    def _mem_cards(self, p):
        fr = ctk.CTkFrame(p, fg_color="transparent")
        fr.grid(row=1, column=0, sticky="ew", pady=(0,10))
        fr.columnconfigure(0, weight=1); fr.columnconfigure(1, weight=1)
        self._mem_card(fr, "اشتراك شهري عادي",    350, BORDER,   0, False)
        self._mem_card(fr, "شهري + كارديو 🔥",     450, NEON_DIM, 1, True)
    def _mem_card(self, p, name, price, bc, col, best):
        card = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=14,
                             border_width=2 if best else 1, border_color=bc)
        card.grid(row=0, column=col, sticky="ew", padx=(0,5) if col==0 else (5,0))
        if best:
            ctk.CTkLabel(card, text="⭐ الأكثر مبيعاً",
                          font=("Cairo",10,"bold"),
                          fg_color=NEON_DIM, text_color="#000",
                          corner_radius=6).pack(pady=(8,0))
        ctk.CTkLabel(card, text=name, font=FA,
                      text_color="#ddd").pack(pady=(8 if not best else 4,2))
        ctk.CTkLabel(card, text=f"{price:.0f} ج.م",
                      font=("Cairo",22,"bold"),
                      text_color=NEON if best else "#aaa").pack(pady=(0,4))
        ctk.CTkButton(card, text="تسجيل اشتراك ✓", font=FA,
                       fg_color=NEON_DIM if best else "#1a1a30",
                       hover_color="#256b0a" if best else "#2a2a45",
                       text_color="#000" if best else NEON,
                       corner_radius=8, height=34,
                       command=lambda n=name, pr=price: self._open_sub(n, pr)
                       ).pack(fill="x", padx=12, pady=(0,12))
    def _open_sub(self, t_type, amount):
        from permissions import require_permission
        def proceed():
            MemberRegPopup(self.app, t_type, amount,
                            on_done=self._refresh_log)
        require_permission(self.app, "can_add_member", proceed)
    def _pkg_list(self, p):
        card = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=BORDER)
        card.grid(row=2, column=0, sticky="nsew")
        ctk.CTkLabel(card, text="📦  الباقات المتاحة",
                      font=FA_LG, text_color=NEON).pack(pady=(12,6), anchor="e", padx=14)
        self._pkg_scroll = ctk.CTkScrollableFrame(card, fg_color="transparent")
        self._pkg_scroll.pack(fill="both", expand=True, padx=8, pady=(0,8))
        self._refresh_pkgs()
    def _refresh_pkgs(self):
        for w in self._pkg_scroll.winfo_children(): w.destroy()
        for pkg_id, name, price, dur in self.app.get_packages():
            row = ctk.CTkFrame(self._pkg_scroll, fg_color=BG_PANEL,
                                corner_radius=8, border_width=1, border_color=BORDER)
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=f"{price:.0f} ج.م",
                          font=("Cairo",13,"bold"), text_color=NEON
                          ).pack(side="left", padx=10)
            ctk.CTkLabel(row, text=f"{dur}يوم", font=FA_SM,
                          text_color=TEXT_DIM).pack(side="left")
            ctk.CTkLabel(row, text=name, font=FA,
                          text_color="#ccc").pack(side="right", padx=12)
            ctk.CTkButton(row, text="تسجيل", font=FA_SM,
                           fg_color=NEON_DIM, hover_color="#256b0a",
                           text_color="#000", corner_radius=6, width=70, height=28,
                           command=lambda n=name, p=price: self._open_sub(n, p)
                           ).pack(side="left", padx=4)
    def _create_pkg(self, p):
        card = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=NEON_DIM)
        card.grid(row=0, column=0, sticky="ew", pady=(0,10))
        ctk.CTkLabel(card, text="➕  إنشاء باقة جديدة",
                      font=FA_LG, text_color=NEON).pack(pady=(12,8))
        ctk.CTkLabel(card, text="اسم الباقة", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=14)
        self.pn = ctk.CTkEntry(card, placeholder_text="مثال: باقة VIP",
                                font=FA, fg_color=BG_PANEL, border_color=BORDER,
                                justify="right", height=38,
                                     text_color="#ffffff")
        self.pn.pack(fill="x", padx=14, pady=(2,8))
        fr = ctk.CTkFrame(card, fg_color="transparent")
        fr.pack(fill="x", padx=14, pady=(0,4))
        cl = ctk.CTkFrame(fr, fg_color="transparent")
        cl.pack(side="left", fill="x", expand=True, padx=(0,4))
        ctk.CTkLabel(cl, text="السعر ج.م", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e")
        self.pp = ctk.CTkEntry(cl, placeholder_text="0", font=FA,
                                fg_color=BG_PANEL, border_color=BORDER,
                                justify="center", height=38,
                                     text_color="#ffffff")
        self.pp.pack(fill="x", pady=(2,0))
        cr = ctk.CTkFrame(fr, fg_color="transparent")
        cr.pack(side="right", fill="x", expand=True, padx=(4,0))
        ctk.CTkLabel(cr, text="المدة يوم", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e")
        self.pd = ctk.CTkEntry(cr, placeholder_text="30", font=FA,
                                fg_color=BG_PANEL, border_color=BORDER,
                                justify="center", height=38,
                                     text_color="#ffffff")
        self.pd.pack(fill="x", pady=(2,0))
        ctk.CTkButton(card, text="💾  حفظ الباقة", font=FA,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=10, height=40,
                       command=self._save_pkg
                       ).pack(fill="x", padx=14, pady=(10,14))
    def _save_pkg(self):
        name = self.pn.get().strip()
        try:
            price = float(self.pp.get().strip())
            dur   = int(self.pd.get().strip() or "30")
        except ValueError:
            messagebox.showerror("خطأ", "السعر أو المدة غير صحيح"); return
        if not name:
            messagebox.showwarning("تنبيه", "أدخل اسم الباقة"); return
        self.app.save_package(name, price, dur)
        self.pn.delete(0,"end"); self.pp.delete(0,"end"); self.pd.delete(0,"end")
        self._refresh_pkgs()

    def _today_log(self, p):
        card = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=BORDER)
        card.grid(row=1, column=0, sticky="nsew")
        ctk.CTkLabel(card, text="📜  اشتراكات اليوم للجيم",
                      font=FA_LG, text_color=NEON).pack(pady=(12,6), anchor="e", padx=14)
        self._log_scroll = ctk.CTkScrollableFrame(card, fg_color="transparent")
        self._log_scroll.pack(fill="both", expand=True, padx=8, pady=(0,8))
        self._refresh_log()

    def _refresh_log(self):
        for w in self._log_scroll.winfo_children(): w.destroy()
        today = datetime.now().strftime("%Y-%m-%d")
        rows = self.app.get_transactions(date_f=today,
                                          staff_f=self.app.current_staff,
                                          section_f="gym")
        if not rows:
            ctk.CTkLabel(self._log_scroll, text="لا توجد معاملات اليوم",
                          font=FA_SM, text_color=TEXT_DIM).pack(pady=20)
            return
        for ts, t_type, amount, staff, m_name, m_mob, sec, pm in rows:
            row = ctk.CTkFrame(self._log_scroll, fg_color=BG_PANEL,
                                corner_radius=6, border_width=1, border_color=BORDER)
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=f"+{amount:.0f}",
                          font=("Cairo",12,"bold"), text_color=NEON
                          ).pack(side="left", padx=8)
            ctk.CTkLabel(row, text=ts[11:16], font=MONO,
                          text_color=TEXT_DIM).pack(side="left")
            if m_name and m_name != "—":
                ctk.CTkLabel(row, text=m_name, font=FA_SM,
                              text_color=CYAN).pack(side="right", padx=6)
            ctk.CTkLabel(row, text=f"{t_type} ({pm})", font=FA_SM,
                          text_color="#bbb").pack(side="right", padx=4)

# ═══════════════════════════════════════════════════════
#  PAGE — منتهي اشتراكهم (للموظف)
# ═══════════════════════════════════════════════════════
class ExpiredMembersPage:
    """
    صفحة مستقلة في قايمة الموظف تعرض كل المشتركين
    اللي انتهى اشتراكهم — مع زر تجديد سريع لكل واحد.
    """
    def __init__(self, parent, app: GymApp):
        self.app    = app
        self.parent = parent
        self._load_id = 0
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        # ── Header ──────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14,
                            border_width=1, border_color=RED_DIM)
        hdr.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        
        ctk.CTkLabel(hdr, text="⏰  منتهي الاشتراك",
                      font=FA_XL, text_color=RED).pack(side="right", padx=20, pady=14)
        
        # Search Entry in the header
        self._search_var = ctk.StringVar()
        self._search_var.trace_add("write", lambda *args: self._on_search_changed())
        self._search_ent = ctk.CTkEntry(hdr, placeholder_text="🔍 بحث باسم العضو أو الموبايل...", font=FA,
                                         fg_color=BG_PANEL, border_color=BORDER,
                                         justify="right", height=34, width=220,
                                         text_color="#ffffff", textvariable=self._search_var)
        self._search_ent.pack(side="right", padx=(0, 20))

        self._count_lbl = ctk.CTkLabel(hdr, text="",
                                        font=FA, text_color=ORANGE)
        self._count_lbl.pack(side="left", padx=16)
        
        ctk.CTkButton(hdr, text="🔄  تحديث", font=FA_SM,
                       fg_color=RED_DIM, hover_color="#5a0a0a",
                       text_color=RED, corner_radius=8, height=34, width=90,
                       command=self._load).pack(side="left", padx=8)
                       
        # ── Scrollable list ──────────────────────────────────────────────────
        self._scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        self._scroll.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 14))
        self._scroll.columnconfigure(0, weight=1)
        app.register_page("expired", self)
        self._load()

    def _on_search_changed(self):
        if hasattr(self, "_search_timer") and self._search_timer:
            self.parent.after_cancel(self._search_timer)
        self._search_timer = self.parent.after(250, self._load)

    def _load(self):
        self._load_id += 1
        current_load_id = self._load_id
        search_txt = self._search_var.get().strip() if hasattr(self, "_search_var") else ""

        for w in self._scroll.winfo_children():
            w.destroy()

        loading_lbl = ctk.CTkLabel(self._scroll, text="⏳ جاري تحميل الأعضاء المنتهين...", font=FA_LG, text_color=TEXT_DIM)
        loading_lbl.pack(pady=40)

        def _fetch():
            conn = get_db()
            c = conn.cursor()
            today_str = datetime.now().strftime("%Y-%m-%d")
            if search_txt:
                q = f"%{search_txt}%"
                c.execute("""
                    SELECT id, name, mobile, end_date,
                           remaining_debt,
                           CAST(julianday('now') - julianday(end_date) AS INTEGER) AS days_expired
                    FROM   members
                    WHERE  end_date IS NOT NULL
                    AND    end_date != ''
                    AND    end_date < ?
                    AND    (freeze_date IS NULL OR freeze_date = '')
                    AND    (name LIKE ? OR mobile LIKE ?)
                    ORDER  BY end_date ASC
                """, (today_str, q, q))
            else:
                c.execute("""
                    SELECT id, name, mobile, end_date,
                           remaining_debt,
                           CAST(julianday('now') - julianday(end_date) AS INTEGER) AS days_expired
                    FROM   members
                    WHERE  end_date IS NOT NULL
                    AND    end_date != ''
                    AND    end_date < ?
                    AND    (freeze_date IS NULL OR freeze_date = '')
                    ORDER  BY end_date ASC
                """, (today_str,))
            rows = c.fetchall()
            conn.close()
            return rows

        def _on_fetched(rows):
            if not self._scroll.winfo_exists():
                return
            if self._load_id != current_load_id:
                return

            loading_lbl.destroy()

            # ── Empty state ──────────────────────────────────────────────────────
            if not rows:
                self._count_lbl.configure(text="لا يوجد منتهيين")
                empty = ctk.CTkFrame(self._scroll, fg_color=BG_CARD,
                                      corner_radius=14, border_width=1,
                                      border_color=NEON_DIM)
                empty.pack(fill="x", pady=30, padx=10)
                ctk.CTkLabel(empty, text="✅", font=("Arial", 52)).pack(pady=(20, 4))
                ctk.CTkLabel(empty, text="جميع الاشتراكات سارية المفعول",
                               font=FA_LG, text_color=NEON).pack()
                ctk.CTkLabel(empty, text="لا يوجد أي عضو منتهي الاشتراك حالياً",
                               font=FA_SM, text_color=TEXT_DIM).pack(pady=(2, 20))
                return

            self._count_lbl.configure(text=f"إجمالي: {len(rows)} عضو منتهي")
            self._all_rows = rows
            self._render_idx = 0
            self._render_next_chunk()

        self.app.run_async(_fetch, _on_fetched)

    def _render_next_chunk(self):
        chunk_size = 30
        rows = self._all_rows
        start_idx = self._render_idx
        end_idx = min(start_idx + chunk_size, len(rows))

        if hasattr(self, "_load_more_btn") and self._load_more_btn.winfo_exists():
            self._load_more_btn.destroy()

        for i in range(start_idx, end_idx):
            row = rows[i]
            days_exp = row["days_expired"] or 0
            debt     = float(row["remaining_debt"] or 0.0)
            has_debt = debt > 0.0

            # لون الكارت حسب قِدَم الانتهاء
            if days_exp <= 7:
                border_c = ORANGE
            elif days_exp <= 30:
                border_c = RED
            else:
                border_c = "#FF0000"

            card = ctk.CTkFrame(self._scroll, fg_color=BG_CARD,
                                 corner_radius=12, border_width=1,
                                 border_color=border_c)
            card.pack(fill="x", padx=6, pady=4)
            card.columnconfigure(1, weight=1)

            # Badge أيام الانتهاء
            badge_txt = f"منذ\n{days_exp}ي" if days_exp > 0 else "اليوم"
            ctk.CTkLabel(card, text=badge_txt,
                          font=("Cairo", 11, "bold"),
                          text_color=border_c,
                          fg_color=RED_DIM,
                          corner_radius=8,
                          width=54, height=48).grid(
                          row=0, column=0, rowspan=2,
                          padx=(10, 0), pady=10, sticky="ns")

            # اسم العضو
            ctk.CTkLabel(card, text=row["name"],
                          font=FA_LG, text_color="#ccc",
                          anchor="e").grid(row=0, column=1, sticky="e",
                                           padx=10, pady=(10, 0))

            # تفاصيل
            detail = f"📱 {row['mobile'] or '—'}   |   📅 انتهى: {row['end_date'][:10]}"
            if has_debt:
                detail += f"   |   💳 دين: {debt:.0f} ج.م"
            ctk.CTkLabel(card, text=detail, font=FA_SM,
                          text_color=ORANGE if has_debt else TEXT_DIM,
                          anchor="e").grid(row=1, column=1, sticky="e",
                                            padx=10, pady=(0, 10))

            # زر تجديد سريع
            btns = ctk.CTkFrame(card, fg_color="transparent")
            btns.grid(row=0, column=2, rowspan=2, padx=10, pady=10)
            ctk.CTkButton(btns, text="🔄\nتجديد",
                           font=FA_SM,
                           fg_color=NEON_DIM, hover_color="#256b0a",
                           text_color="#000", corner_radius=8,
                           width=70, height=44,
                           command=lambda mid=row["id"], n=row["name"],
                                          ed=row["end_date"]:
                               RenewDialog(self.app, mid, n, ed,
                                           on_done=self._load)
                           ).pack(pady=(0, 4))
            if has_debt:
                ctk.CTkButton(btns, text="💳\nسداد",
                               font=FA_SM,
                               fg_color="#3a0a00", hover_color="#5a1000",
                               text_color=ORANGE, corner_radius=8,
                               width=70, height=44,
                               command=lambda mid=row["id"], n=row["name"]:
                                   PayDebtDialog(self.app, mid, n,
                                                 on_done=self._load)
                               ).pack()

        self._render_idx = end_idx

        if end_idx < len(rows):
            self._load_more_btn = ctk.CTkButton(self._scroll, text="➕ عرض المزيد من الأعضاء...",
                                                 font=FA, fg_color=BG_PANEL, hover_color=BG_CARD,
                                                 text_color=NEON, corner_radius=10, height=44,
                                                 command=self._render_next_chunk)
            self._load_more_btn.pack(fill="x", padx=6, pady=12)
# ═══════════════════════════════════════════════════════
#  PAGE — الديون
# ═══════════════════════════════════════════════════════
class DebtsPage:
    """صفحة مخصصة لكل المشتركين أصحاب الديون — مرتبة من الأكبر للأصغر."""
    def __init__(self, parent, app: GymApp):
        self.app    = app
        self.parent = parent
        self._load_id = 0
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        # ── Header ──────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14,
                            border_width=1, border_color=RED_DIM)
        hdr.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        hdr.columnconfigure(1, weight=1)
        ctk.CTkLabel(hdr, text="💳  الديون",
                      font=FA_XL, text_color=ORANGE).grid(
                      row=0, column=2, padx=20, pady=14, sticky="e")
        self._total_lbl = ctk.CTkLabel(hdr, text="",
                                        font=("Cairo", 14, "bold"),
                                        text_color=RED)
        self._total_lbl.grid(row=0, column=0, padx=16, sticky="w")
        btn_frame = ctk.CTkFrame(hdr, fg_color="transparent")
        btn_frame.grid(row=0, column=1, sticky="w")
        ctk.CTkButton(btn_frame, text="🔄  تحديث", font=FA_SM,
                       fg_color=RED_DIM, hover_color="#5a0a0a",
                       text_color=RED, corner_radius=8,
                       height=34, width=90,
                       command=self._load).pack(side="left", padx=4)
        ctk.CTkButton(btn_frame, text="📊  Excel", font=FA_SM,
                       fg_color="#1d6f42", hover_color="#155531",
                       text_color="white", corner_radius=8,
                       height=34, width=80,
                       command=self._export_excel).pack(side="left", padx=4)
        ctk.CTkButton(btn_frame, text="📄  PDF", font=FA_SM,
                       fg_color="#e32636", hover_color="#b31e2b",
                       text_color="white", corner_radius=8,
                       height=34, width=80,
                       command=self._export_pdf).pack(side="left", padx=4)
        # ── Scrollable list ──────────────────────────────────────────────────
        self._scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        self._scroll.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 14))
        self._scroll.columnconfigure(0, weight=1)
        app.register_page("debts", self)
        self._load()

    def _export_excel(self):
        try:
            fp = filedialog.asksaveasfilename(defaultextension=".xlsx",
                                               filetypes=[("Excel", "*.xlsx")],
                                               initialfile="تقرير_الديون.xlsx")
            if fp:
                from reports import export_debt_excel
                export_debt_excel(fp)
                messagebox.showinfo("نجاح", "تم التصدير إلى Excel بنجاح!")
        except Exception as e:
            messagebox.showerror("خطأ", f"فشل التصدير:\n{e}")

    def _export_pdf(self):
        try:
            fp = filedialog.asksaveasfilename(defaultextension=".pdf",
                                               filetypes=[("PDF", "*.pdf")],
                                               initialfile="تقرير_الديون.pdf")
            if fp:
                from reports import export_debt_pdf
                export_debt_pdf(fp)
                messagebox.showinfo("نجاح", "تم التصدير إلى PDF بنجاح!")
        except Exception as e:
            messagebox.showerror("خطأ", f"فشل التصدير:\n{e}")

    def _load(self):
        self._load_id += 1
        current_load_id = self._load_id

        for w in self._scroll.winfo_children():
            w.destroy()

        loading_lbl = ctk.CTkLabel(self._scroll, text="⏳ جاري تحميل أعضاء الديون...", font=FA_LG, text_color=TEXT_DIM)
        loading_lbl.pack(pady=40)

        def _fetch():
            conn = get_db()
            c = conn.cursor()
            c.execute("""
                SELECT id, name, mobile, end_date,
                       remaining_debt, total_price, amount_paid
                FROM   members
                WHERE  remaining_debt > 0
                ORDER  BY remaining_debt DESC
            """)
            rows = c.fetchall()
            total_debt = c.execute(
                "SELECT COALESCE(SUM(remaining_debt),0) FROM members WHERE remaining_debt>0"
            ).fetchone()[0]
            conn.close()
            return rows, total_debt

        def _on_fetched(data):
            if not self._scroll.winfo_exists():
                return
            if self._load_id != current_load_id:
                return

            loading_lbl.destroy()
            rows, total_debt = data

            self._total_lbl.configure(
                text=f"إجمالي الديون: {total_debt:,.0f} ج.م — {len(rows)} عضو")

            # ── Empty state ──────────────────────────────────────────────────────
            if not rows:
                empty = ctk.CTkFrame(self._scroll, fg_color=BG_CARD,
                                      corner_radius=14, border_width=1,
                                      border_color=NEON_DIM)
                empty.pack(fill="x", pady=30, padx=10)
                ctk.CTkLabel(empty, text="✅", font=("Arial", 52)).pack(pady=(20, 4))
                ctk.CTkLabel(empty, text="لا توجد ديون مستحقة",
                               font=FA_LG, text_color=NEON).pack()
                ctk.CTkLabel(empty, text="كل المشتركين سدّدوا مستحقاتهم كاملاً",
                               font=FA_SM, text_color=TEXT_DIM).pack(pady=(2, 20))
                return

            chunk_size = 30

            def load_chunk(start_idx):
                if not self._scroll.winfo_exists():
                    return
                if self._load_id != current_load_id:
                    return
                end_idx = min(start_idx + chunk_size, len(rows))
                for i in range(start_idx, end_idx):
                    row = rows[i]
                    debt      = float(row["remaining_debt"] or 0.0)
                    total     = float(row["total_price"] or 0)
                    paid      = float(row["amount_paid"]  or 0)
                    pct       = (paid / total * 100) if total > 0 else 0
                    end_str   = row["end_date"]

                    # Color by debt size
                    if debt >= 500:   border_c = RED;    badge_c = RED_DIM
                    elif debt >= 200: border_c = ORANGE; badge_c = "#3a2000"
                    else:             border_c = GOLD;   badge_c = "#2a1a00"

                    card = ctk.CTkFrame(self._scroll, fg_color=BG_CARD,
                                         corner_radius=12, border_width=1,
                                         border_color=border_c)
                    card.pack(fill="x", padx=6, pady=4)
                    card.columnconfigure(1, weight=1)

                    # Debt badge
                    ctk.CTkLabel(card,
                                  text=f"{debt:,.0f}\nج.م",
                                  font=("Cairo", 12, "bold"),
                                  text_color=border_c,
                                  fg_color=badge_c,
                                  corner_radius=8,
                                  width=64, height=52).grid(
                                  row=0, column=0, rowspan=2,
                                  padx=(10, 0), pady=10, sticky="ns")

                    # Member info
                    ctk.CTkLabel(card, text=f"#{i+1}  {row['name']}",
                                  font=FA_LG, text_color="#ffffff",
                                  anchor="e").grid(row=0, column=1, sticky="e",
                                                   padx=10, pady=(10, 0))

                    detail = (f"📱 {row['mobile'] or '—'}   |   "
                              f"💰 السعر: {total:,.0f}   |   "
                              f"✅ دفع: {paid:,.0f} ({pct:.0f}%)")
                    if end_str:
                        try:
                            days_left = (datetime.strptime(end_str[:10], "%Y-%m-%d").date()
                                         - date.today()).days
                            exp_txt = (f"   |   ⏰ ينتهي بعد {days_left} يوم"
                                       if days_left >= 0
                                       else f"   |   ❌ منتهي منذ {abs(days_left)} يوم")
                            detail += exp_txt
                        except Exception:
                            pass

                    ctk.CTkLabel(card, text=detail, font=FA_SM,
                                  text_color="#aaaacc",
                                  anchor="e").grid(row=1, column=1, sticky="e",
                                                    padx=10, pady=(0, 10))

                    # Pay debt button
                    ctk.CTkButton(card, text="💳\nسداد",
                                   font=FA_SM,
                                   fg_color="#3a0a00", hover_color="#5a1000",
                                   text_color=ORANGE, corner_radius=8,
                                   width=70, height=52,
                                   command=lambda mid=row["id"], n=row["name"]:
                                       PayDebtDialog(self.app, mid, n,
                                                     on_done=self._load)
                                   ).grid(row=0, column=2, rowspan=2,
                                          padx=10, pady=10)

                if end_idx < len(rows):
                    self.app.after(5, lambda: load_chunk(end_idx))

            load_chunk(0)

        self.app.run_async(_fetch, _on_fetched)

# ═══════════════════════════════════════════════════════
#  PAGE — المشتركين
# ═══════════════════════════════════════════════════════
class MembersPage:
    def __init__(self, parent, app: GymApp):
        self.app = app
        app.register_page("members", self)
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        # Search bar & Toolbar
        search_fr = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12,
                                   border_width=1, border_color=BORDER)
        search_fr.grid(row=0, column=0, sticky="ew", pady=(0,8))
        top_row = ctk.CTkFrame(search_fr, fg_color="transparent")
        top_row.pack(fill="x", padx=14, pady=(10, 5))
        bottom_row = ctk.CTkFrame(search_fr, fg_color="transparent")
        bottom_row.pack(fill="x", padx=14, pady=(0, 10))
        # --- Top Row: Search & Legend ---
        ctk.CTkLabel(top_row, text="🔍  بحث:", font=FA_LG,
                      text_color=NEON).pack(side="right", padx=8)
        self._search_timer = None
        self._load_id = 0
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", self._on_search_changed)
        ctk.CTkEntry(top_row, textvariable=self.search_var,
                      placeholder_text="الاسم أو الموبايل...",
                      font=FA, fg_color=BG_PANEL, border_color=NEON_DIM,
                      text_color="#fff", justify="right", height=42
                      ).pack(side="right", fill="x", expand=True, padx=4)
        leg = ctk.CTkFrame(top_row, fg_color="transparent")
        leg.pack(side="left", padx=8)
        ctk.CTkLabel(leg, text="■ نشط", text_color=NEON, font=("Arial",14)).pack(side="right", padx=(8,0))
        ctk.CTkLabel(leg, text="■ مجمد", text_color=CYAN, font=("Arial",14)).pack(side="right", padx=(8,0))
        ctk.CTkLabel(leg, text="■ منتهي", text_color=RED, font=("Arial",14)).pack(side="right", padx=(8,0))
        # --- Bottom Row: Action Buttons ---
        ctk.CTkButton(bottom_row, text="⏸ تجميد / ▶ فك التجميد",
                       font=FA_SM, fg_color=ORANGE, hover_color="#994400",
                       text_color="#000", corner_radius=8, width=140, height=38,
                       command=self._freeze_unfreeze).pack(side="right", padx=4)
        ctk.CTkButton(bottom_row, text="🔄  تجديد",
                       font=FA_SM, fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=8, width=110, height=38,
                       command=self._renew_selected).pack(side="right", padx=4)
        ctk.CTkButton(bottom_row, text="💳  سداد دين",
                       font=FA_SM, fg_color="#3a0a00", hover_color="#5a1000",
                       text_color=ORANGE, corner_radius=8, width=110, height=38,
                       command=self._pay_debt).pack(side="right", padx=4)
        ctk.CTkButton(bottom_row, text="👤  بروفايل",
                       font=FA_SM, fg_color="#001a35", hover_color="#00294d",
                       text_color=CYAN, corner_radius=8, width=110, height=38,
                       command=self._open_profile).pack(side="right", padx=4)
        ctk.CTkButton(bottom_row, text="📄  ملف PDF",
                       font=FA_SM, fg_color="#2a0050", hover_color="#3d0070",
                       text_color="#cc88ff", corner_radius=8, width=110, height=38,
                       command=self._export_member_pdf).pack(side="right", padx=4)
        ctk.CTkButton(bottom_row, text="🔖  باركود",
                       font=FA_SM, fg_color="#003a4a", hover_color="#005a6e",
                       text_color=CYAN, corner_radius=8, width=100, height=38,
                       command=self._show_barcode).pack(side="right", padx=4)
        ctk.CTkButton(bottom_row, text="📸  صورة",
                       font=FA_SM, fg_color="#1a1a00", hover_color="#2a2a00",
                       text_color=GOLD, corner_radius=8, width=90, height=38,
                       command=self._manage_photo).pack(side="right", padx=4)
        ctk.CTkButton(bottom_row, text="📱  إرسال QR",
                       font=FA_SM, fg_color="#002d2d", hover_color="#004d4d",
                       text_color=CYAN, corner_radius=8, width=110, height=38,
                       command=self._send_member_qr).pack(side="right", padx=4)
        ctk.CTkButton(bottom_row, text="🗑  حذف",
                       font=FA_SM, fg_color=RED_DIM, hover_color="#5a0a0a",
                       text_color="#fff", corner_radius=8, width=100, height=38,
                       command=self._delete_selected).pack(side="left", padx=4)
        # Table
        tbl = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12,
                             border_width=1, border_color=BORDER)
        tbl.grid(row=1, column=0, sticky="nsew")
        self._build_table(tbl)
        self._load()

    def _build_table(self, parent):
        cols = ("ID", "الاسم", "الموبايل", "السن", "الهدف", "تاريخ البدء",
                "تاريخ الانتهاء", "الأيام المتبقية", "الزيارات المتبقية", "الحالة", "المدفوع", "الباقي/دين", "تاريخ التجميد", "الموظف")
        self.tree = ttk.Treeview(parent, columns=cols, show="headings",
                                   style="Mem.Treeview")
        widths = {"ID": 40, "الاسم": 130, "الموبايل": 110, "السن": 50, "الهدف": 110,
                  "تاريخ البدء": 100, "تاريخ الانتهاء": 110, "الأيام المتبقية": 90,
                  "الزيارات المتبقية": 110,
                  "الحالة": 70, "المدفوع": 80, "الباقي/دين": 85, "تاريخ التجميد": 100, "الموظف": 90}
        for col in cols:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=widths[col], anchor="center")
        self.tree.tag_configure("active",  foreground="#2ed573")
        self.tree.tag_configure("frozen",  foreground="#54a0ff")
        self.tree.tag_configure("expired", foreground="#ff6b6b")
        self.tree.tag_configure("debt",    foreground="#ffa502")
        sc_y = ttk.Scrollbar(parent, orient="vertical",   command=self.tree.yview)
        sc_x = ttk.Scrollbar(parent, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sc_y.set, xscrollcommand=sc_x.set)
        sc_y.pack(side="right",  fill="y",  pady=(8,0), padx=(0,6))
        sc_x.pack(side="bottom", fill="x",  padx=10,   pady=(0,6))
        self.tree.pack(side="left", fill="both", expand=True, padx=(10,0), pady=(8,0))

    def _on_search_changed(self, *args):
        if self._search_timer is not None:
            try:
                self.app.after_cancel(self._search_timer)
            except Exception:
                pass
        self._search_timer = self.app.after(250, self._load)

    def _load(self):
        q = self.search_var.get().strip() if hasattr(self, "search_var") else ""
        
        self._load_id += 1
        current_load_id = self._load_id
        
        def _fetch():
            return self.app.get_members(search=q, section="gym")
            
        def _on_fetched(rows):
            if not self.tree.winfo_exists():
                return
            if self._load_id != current_load_id:
                return
            for i in self.tree.get_children():
                self.tree.delete(i)
                
            chunk_size = 100
            
            def load_chunk(start_idx):
                if not self.tree.winfo_exists():
                    return
                if self._load_id != current_load_id:
                    return
                    
                end_idx = min(start_idx + chunk_size, len(rows))
                for idx in range(start_idx, end_idx):
                    row = rows[idx]
                    mid, name, mobile, age, goal, start, end, total, fdate, fremain, debt, sess_rem, points, trainer_id, creator = row
                    active   = _is_active(end, fdate)
                    days     = _days_left(end, fdate, fremain)
                    has_debt = float(debt or 0) > 0
                    if fdate:  # If frozen
                        tag = "frozen"; status = "مجمد"
                        days_str = f"{days} يوم" if days is not None else "—"
                    elif active is True:
                        tag = "debt" if has_debt else "active"
                        status = "نشط"; days_str = f"+{days} يوم" if days is not None else "—"
                    elif active is False:
                        tag = "expired"; status = "منتهي"
                        days_str = f"{days} يوم" if days is not None else "منتهي"
                    else:
                        tag = "active"; status = "—"; days_str = "—"
                    debt_str = f"{float(debt):.0f} ج.م" if has_debt else "—"
                    sess_str = str(sess_rem) if (sess_rem and sess_rem > 0) else "مفتوح"
                    
                    self.tree.insert("", "end", values=(
                        mid, name, mobile or "—", age or "—", goal or "—",
                        start[:10] if start else "—",
                        end[:10] if end else "—",
                        days_str,
                        sess_str,
                        status,
                        f"{total:.0f} ج.م",
                        debt_str,
                        fdate[:10] if fdate else "—",
                        creator or "—"
                    ), tags=(tag,))
                    
                if end_idx < len(rows):
                    self.app.after(10, lambda: load_chunk(end_idx))
                    
            load_chunk(0)

        self.app.run_async(_fetch, _on_fetched)
    def _pay_debt(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر مشتركاً أولاً"); return
        vals     = self.tree.item(sel[0])["values"]
        mid      = int(vals[0])
        name     = vals[1]
        debt     = self.app.get_member_debt(mid)
        if debt <= 0:
            messagebox.showinfo("✅", f"العضو '{name}' ليس عليه أي دين"); return
        from permissions import require_permission
        def proceed():
            PayDebtDialog(self.app, mid, name, on_done=self._load)
        require_permission(self.app, "can_add_payment", proceed)
    def _manage_photo(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر مشتركاً أولاً"); return
        vals = self.tree.item(sel[0])["values"]
        mid  = int(vals[0])
        name = vals[1]
        from permissions import require_permission
        def proceed():
            from reports import MemberPhotoDialog
            MemberPhotoDialog(self.app, mid, name)
        require_permission(self.app, "can_edit_member", proceed)
    def _open_profile(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر مشتركاً أولاً"); return
        mid = int(self.tree.item(sel[0])["values"][0])
        from reports import MemberProfileDialog
        MemberProfileDialog(self.app, mid, self.app)
    def _export_member_pdf(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر مشتركاً من الجدول أولاً"); return
        vals   = self.tree.item(sel[0])["values"]
        mid    = int(vals[0])
        name   = vals[1]
        from permissions import require_permission
        def proceed():
            from reports import _ensure_pdf, export_member_pdf
            if not _ensure_pdf():
                messagebox.showerror("خطأ", "مكتبة reportlab غير مثبتة\nشغّل: pip install reportlab")
                return
            path = filedialog.asksaveasfilename(
                title="حفظ ملف العضو PDF",
                defaultextension=".pdf",
                initialfile=f"member_{mid}_{name}.pdf",
                filetypes=[("PDF", "*.pdf")])
            if not path: return
            def _do():
                export_member_pdf(mid, path)
                return path
            def _done(p):
                messagebox.showinfo("✅  تم", f"تم حفظ ملف العضو في:\n{p}")
            def _err(e):
                messagebox.showerror("خطأ", f"فشل التصدير:\n{e}")
            self.app.run_async(_do, _done, _err)
        require_permission(self.app, "can_export_reports", proceed)
    def _show_barcode(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر مشتركاً من الجدول أولاً"); return
        vals = self.tree.item(sel[0])["values"]
        mid  = int(vals[0])
        name = vals[1]
        from reports import _ensure_pil, BarcodePrintDialog
        if not _ensure_pil():
            messagebox.showerror("خطأ", "مكتبة Pillow غير مثبتة\nشغّل: pip install pillow")
            return
        BarcodePrintDialog(self.app, mid, name)
    def _renew_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر مشتركاً من الجدول أولاً"); return
        vals = self.tree.item(sel[0])["values"]
        mid  = int(vals[0])
        name = vals[1]
        end  = vals[6]   # تاريخ الانتهاء الحالي
        from permissions import require_permission
        def proceed():
            RenewDialog(self.app, mid, name, end, on_done=self._load)
        require_permission(self.app, "can_renew", proceed)
    def _delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر مشتركاً من الجدول أولاً"); return
        vals = self.tree.item(sel[0])["values"]
        mid  = int(vals[0])
        name = vals[1]
        from permissions import require_permission
        def proceed():
            if not messagebox.askyesno("حذف عضو", f"هل تريد حذف '{name}' نهائياً؟\nلا يمكن التراجع عن هذا الإجراء."):
                return
            conn = get_db(); c = conn.cursor()
            c.execute("DELETE FROM members WHERE id=?", (mid,))
            conn.commit(); conn.close()
            self.app._audit("حذف عضو", f"ID={mid} | {name}", "حُذف نهائياً")
            # Delete cached barcode PNG so recycled ID gets a fresh one
            from reports import BARCODES_DIR
            old_png = BARCODES_DIR / f"member_{mid:06d}.png"
            try:
                old_png.unlink(missing_ok=True)
            except Exception:
                pass
            messagebox.showinfo("✅", f"تم حذف '{name}'")
            self._load()
        require_permission(self.app, "can_delete_member", proceed)
    def _send_member_qr(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر مشتركاً أولاً"); return
        vals = self.tree.item(sel[0])["values"]
        mid  = int(vals[0])
        name = vals[1]
        mobile = vals[2]
        if not mobile or mobile == "—":
            messagebox.showerror("خطأ", "هذا العضو ليس لديه رقم موبايل مسجل!"); return
        from permissions import require_permission
        def proceed():
            conn = get_db(); c = conn.cursor()
            c.execute("SELECT card_code FROM members WHERE id=?", (mid,))
            row = c.fetchone()
            conn.close()
            card_code = row[0] if row else ""
            def _send():
                try:
                    from reports import generate_member_qr
                    from whatsapp import send_whatsapp
                    qr_path = generate_member_qr(mid, card_code)
                    from auth import get_gym_info
                    gym_name = get_gym_info().get("gym_name", "الجيم")
                    msg = f"أهلاً بك كابتن {name} في {gym_name} 💪\nمرفق كارت الدخول الخاص بك (QR Code) لتسجيل الحضور."
                    ok, info = send_whatsapp(mobile, msg, file_path=str(qr_path))
                    if ok:
                        messagebox.showinfo("✅ تم الإرسال", f"تم إرسال كارت الـ QR للعضو '{name}' بنجاح!\n{info}")
                    else:
                        messagebox.showerror("❌ فشل الإرسال", f"تعذر إرسال الـ QR:\n{info}")
                except Exception as e:
                    messagebox.showerror("خطأ", f"حدث خطأ أثناء توليد أو إرسال الـ QR:\n{e}")
            import threading
            threading.Thread(target=_send, daemon=True).start()
        require_permission(self.app, "can_send_whatsapp", proceed)
    def _freeze_unfreeze(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر مشتركاً من الجدول"); return
        vals = self.tree.item(sel[0])["values"]
        if not vals: return
        mid = int(vals[0])
        from permissions import require_permission
        def proceed():
            conn = get_db(); c = conn.cursor()
            c.execute("SELECT freeze_date FROM members WHERE id=?", (mid,))
            row = c.fetchone(); conn.close()
            if not row: return
            frozen = row[0]
            if frozen:  # currently frozen, offer unfreeze
                if messagebox.askyesno("فك التجميد", "فك تجميد العضوية واستئناف المدة؟"):
                    if self.app.unfreeze_member(mid):
                        messagebox.showinfo("✅", "تم فك التجميد")
                    else:
                        messagebox.showerror("خطأ", "تعذر فك التجميد")
            else:  # active or expired, offer freeze
                if messagebox.askyesno("تجميد", "تجميد العضوية (سيتم حفظ الأيام المتبقية)؟"):
                    if self.app.freeze_member(mid):
                        messagebox.showinfo("✅", "تم التجميد")
                    else:
                        messagebox.showerror("خطأ", "تعذر التجميد")
            self._load()
        require_permission(self.app, "can_edit_member", proceed)

# ═══════════════════════════════════════════════════════
#  DIALOG — تجديد الاشتراك السريع
# ═══════════════════════════════════════════════════════
# ═══════════════════════════════════════════════════════
#  DIALOG — سداد دين
# ═══════════════════════════════════════════════════════
class PayDebtDialog(ctk.CTkToplevel):
    def __init__(self, app: GymApp, member_id: int,
                 member_name: str, on_done=None):
        super().__init__(app)
        self.app       = app
        self.member_id = member_id
        self.on_done   = on_done
        self.title(f"💳  سداد دين — {member_name}")
        self.geometry("400x420")
        self.resizable(False, False)
        self.configure(fg_color=BG_DEEP)
        self.grab_set(); self.lift(); self.focus()
        ctk.CTkLabel(self, text="💳  سداد دين",
                      font=FA_XL, text_color=ORANGE).pack(pady=(22, 4))
        ctk.CTkLabel(self, text=member_name,
                      font=FA_LG, text_color=GOLD).pack()
        # Fetch current debt
        debt = app.get_member_debt(member_id)
        self._debt_lbl = ctk.CTkLabel(
            self, text=f"المتبقي: {debt:.0f} ج.م",
            font=("Cairo", 14, "bold"), text_color=RED)
        self._debt_lbl.pack(pady=(6, 14))
        card = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=BORDER)
        card.pack(fill="x", padx=24)
        ctk.CTkLabel(card, text="المبلغ المسدد (ج.م)",
                      font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(14,0))
        self._amount = ctk.CTkEntry(card, font=FA, height=44,
                                     fg_color=BG_PANEL, border_color=BORDER,
                                     justify="center", placeholder_text="0",
                                     text_color="#ffffff")
        self._amount.pack(fill="x", padx=16, pady=(4, 0))
        ctk.CTkLabel(card, text="ملاحظة (اختياري)",
                      font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(10,0))
        self._note = ctk.CTkEntry(card, font=FA, height=38,
                                   fg_color=BG_PANEL, border_color=BORDER,
                                   justify="right", placeholder_text="مثال: دفعة ثانية",
                                     text_color="#ffffff")
        self._note.pack(fill="x", padx=16, pady=(4, 6))

        ctk.CTkLabel(card, text="طريقة الدفع",
                      font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(10,0))
        self.pm_var = ctk.StringVar(value="كاش")
        self.pm_combo = ctk.CTkComboBox(card,
                                        values=["كاش", "انستا", "محفظة", "فيزا"],
                                        variable=self.pm_var,
                                        font=FA, fg_color=BG_PANEL, border_color=BORDER,
                                        button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
                                        height=38, justify="right",
                                        text_color="#ffffff", dropdown_text_color="#ffffff")
        self.pm_combo.pack(fill="x", padx=16, pady=(4, 14))

        self._err = ctk.CTkLabel(self, text="", font=FA_SM, text_color=RED)
        self._err.pack(pady=(8, 0))
        ctk.CTkButton(self, text="💾  تسجيل الدفعة", font=FA_LG,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=10, height=46,
                       command=self._confirm).pack(fill="x", padx=24, pady=(6, 0))
        self._amount.focus()
        self._amount.bind("<Return>", lambda _: self._confirm())
    def _confirm(self):
        try:
            amount = float(self._amount.get().strip())
        except ValueError:
            self._err.configure(text="⚠  أدخل مبلغاً صحيحاً"); return
        if amount <= 0:
            self._err.configure(text="⚠  المبلغ يجب أن يكون أكبر من صفر"); return
        note = self._note.get().strip() or "سداد دين"
        payment_method = self.pm_var.get()
        ok, msg, new_debt = self.app.record_partial_payment(
            self.member_id, amount, note, payment_method=payment_method)
        if ok:
            # Print receipt
            try:
                from receipt import ReceiptPrinter
                conn3 = get_db(); c3 = conn3.cursor()
                c3.execute("SELECT name, card_code FROM members WHERE id=?", (self.member_id,))
                m_row = c3.fetchone()
                m_name = m_row["name"] if m_row else ""
                card_code = m_row["card_code"] if m_row else ""
                conn3.close()
                
                receipt_data = {
                    "title": "إيصال سداد مديونية",
                    "member_name": m_name,
                    "member_id": self.member_id,
                    "card_code": card_code,
                    "details": [
                        {"label": "المبلغ المسدد", "value": f"{amount:.0f} ج.م"},
                        {"label": "المتبقي (دين)", "value": f"{new_debt:.0f} ج.م"},
                        {"label": "طريقة الدفع", "value": payment_method},
                        {"label": "ملاحظة", "value": note}
                    ]
                }
                ReceiptPrinter.print_receipt(receipt_data)
            except Exception:
                pass

            messagebox.showinfo("✅  تم", msg)
            if self.on_done: self.on_done()
            self.app.refresh_page("debts")
            self.destroy()
        else:
            self._err.configure(text=f"❌  {msg}")

# ═══════════════════════════════════════════════════════
#  DIALOG — تجديد الاشتراك السريع
# ═══════════════════════════════════════════════════════
class RenewDialog(ctk.CTkToplevel):
    def __init__(self, app: GymApp, member_id: int, name: str,
                 current_end: str, on_done=None):
        super().__init__(app)
        self.app       = app
        self.member_id = member_id
        self.on_done   = on_done
        self.title("🔄  تجديد الاشتراك")
        self.geometry("480x680")
        self.resizable(False, False)
        self.configure(fg_color=BG_DEEP)
        self.grab_set(); self.focus_force()
        self.lift()

        # Fetch packages & trainers
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT id, name, price, duration FROM packages WHERE active = 1")
        self.pkgs = {row["name"]: (row["id"], row["price"], row["duration"]) for row in c.fetchall()}
        
        c.execute("SELECT id, name FROM trainers ORDER BY name")
        db_trainers = c.fetchall()
        self.trainers = [("بدون مدرب", None)] + [(r["name"], r["id"]) for r in db_trainers]
        self.trainer_mapping = {t[0]: t[1] for t in self.trainers}
        
        c.execute("SELECT loyalty_points, trainer_id, end_date, mobile FROM members WHERE id = ?", (self.member_id,))
        m_row = c.fetchone()
        self.current_points = m_row["loyalty_points"] if m_row else 0
        current_trainer_id = m_row["trainer_id"] if m_row else None
        db_end_date = m_row["end_date"] if m_row else None
        self.mobile = m_row["mobile"] if m_row else None
        conn.close()

        # Find default trainer
        default_trainer = "بدون مدرب"
        if current_trainer_id:
            for t_name, tid in self.trainers:
                if tid == current_trainer_id:
                    default_trainer = t_name
                    break

        # Determine logical starting date base
        today_date = date.today()
        base_start = today_date
        if db_end_date:
            try:
                parsed_end = datetime.strptime(db_end_date[:10], "%Y-%m-%d").date()
                if parsed_end > today_date:
                    base_start = parsed_end
            except Exception:
                pass

        # Check permissions
        from permissions import has_permission
        self.can_edit_date = has_permission(self.app, "can_edit_renewal_date")
        self.can_edit_amount = has_permission(self.app, "can_edit_renewal_amount")

        # ── Header ──
        ctk.CTkLabel(self, text="🔄  تجديد الاشتراك",
                      font=FA_XL, text_color=NEON).pack(pady=(16,2))
        ctk.CTkLabel(self, text=name, font=FA_LG,
                      text_color=GOLD).pack()
        ctk.CTkLabel(self,
                      text=f"تاريخ الانتهاء الحالي: {current_end}",
                      font=FA_SM, text_color=TEXT_DIM).pack(pady=(2,8))

        form = ctk.CTkScrollableFrame(self, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        form.pack(fill="both", expand=True, padx=24, pady=(0, 10))

        # ── الباقة ──
        ctk.CTkLabel(form, text="اختر الباقة", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(10,0))
        self.pkg_var = ctk.StringVar(value=list(self.pkgs.keys())[0] if self.pkgs else "")
        ctk.CTkComboBox(form,
                         values=list(self.pkgs.keys()),
                         variable=self.pkg_var,
                         font=FA, fg_color=BG_PANEL, border_color=BORDER,
                         button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
                         height=42, justify="right",
                         command=self._on_pkg_changed,
                         text_color="#ffffff", dropdown_text_color="#ffffff").pack(fill="x", padx=16, pady=(4,0))

        # ── المدرب ──
        ctk.CTkLabel(form, text="المدرب المتابع", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(10,0))
        self.trainer_var = ctk.StringVar(value=default_trainer)
        ctk.CTkComboBox(form,
                         values=[t[0] for t in self.trainers],
                         variable=self.trainer_var,
                         font=FA, fg_color=BG_PANEL, border_color=BORDER,
                         button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
                         height=42, justify="right",
                         text_color="#ffffff", dropdown_text_color="#ffffff").pack(fill="x", padx=16, pady=(4,0))

        # ── تاريخ بدء الاشتراك ──
        ctk.CTkLabel(form, text="تاريخ بدء الاشتراك (YYYY-MM-DD)", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(10,0))
        date_frame = ctk.CTkFrame(form, fg_color="transparent")
        date_frame.pack(fill="x", padx=16, pady=(4,0))
        
        self.start_date_entry = ctk.CTkEntry(date_frame, font=FA, height=42,
                                              fg_color=BG_PANEL, border_color=BORDER,
                                              justify="center", text_color="#ffffff")
        self.start_date_entry.insert(0, base_start.strftime("%Y-%m-%d"))
        self.start_date_entry.pack(side="left", fill="x", expand=True)
        self.start_date_entry.bind("<KeyRelease>", self._update_preview)
        
        # زر النتيجة (التقويم)
        self.start_date_cal_btn = ctk.CTkButton(date_frame, text="📅", font=FA, width=42, height=42,
                                                 fg_color=BG_PANEL, hover_color=BG_CARD,
                                                 border_width=1, border_color=BORDER,
                                                 command=self._choose_date)
        self.start_date_cal_btn.pack(side="right", padx=(6,0))

        if not self.can_edit_date:
            self.start_date_entry.configure(state="disabled")
            self.start_date_cal_btn.configure(state="disabled")
            self.start_date_lock_btn = ctk.CTkButton(date_frame, text="🔒", font=FA, width=42, height=42,
                                                      fg_color=BG_PANEL, hover_color=BG_CARD,
                                                      border_width=1, border_color=BORDER,
                                                      command=self._unlock_start_date)
            self.start_date_lock_btn.pack(side="right", padx=(6,0))

        # ── الخصم المالي ──
        ctk.CTkLabel(form, text="الخصم المالي (ج.م)", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(10,0))
        disc_frame = ctk.CTkFrame(form, fg_color="transparent")
        disc_frame.pack(fill="x", padx=16, pady=(4,0))
        
        self.discount_entry = ctk.CTkEntry(disc_frame, font=FA, height=42,
                                            fg_color=BG_PANEL, border_color=BORDER,
                                            justify="center", text_color="#ffffff")
        self.discount_entry.insert(0, "0")
        self.discount_entry.pack(side="left", fill="x", expand=True)
        self.discount_entry.bind("<KeyRelease>", self._update_preview)
        
        if not self.can_edit_amount:
            self.discount_entry.configure(state="disabled")
            self.discount_lock_btn = ctk.CTkButton(disc_frame, text="🔒", font=FA, width=42, height=42,
                                                    fg_color=BG_PANEL, hover_color=BG_CARD,
                                                    border_width=1, border_color=BORDER,
                                                    command=self._unlock_discount)
            self.discount_lock_btn.pack(side="right", padx=(6,0))

        # ── المبلغ المدفوع ──
        ctk.CTkLabel(form, text="المبلغ المدفوع (ج.م)", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(10,0))
        self.amount_entry = ctk.CTkEntry(form, font=FA, height=42,
                                          fg_color=BG_PANEL, border_color=BORDER,
                                          justify="center", placeholder_text="0",
                                     text_color="#ffffff")
        self.amount_entry.pack(fill="x", padx=16, pady=(4,0))
        self.amount_entry.bind("<KeyRelease>", self._update_preview)

        # Payment Method Dropdown
        ctk.CTkLabel(form, text="طريقة الدفع", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(6,0))
        self.pm_var = ctk.StringVar(value="كاش")
        self.pm_combo = ctk.CTkComboBox(form,
                                        values=["كاش", "انستا", "محفظة", "فيزا"],
                                        variable=self.pm_var,
                                        font=FA, fg_color=BG_PANEL, border_color=BORDER,
                                        button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
                                        height=42, justify="right",
                                        text_color="#ffffff", dropdown_text_color="#ffffff")
        self.pm_combo.pack(fill="x", padx=16, pady=(4,0))

        # Checkbox for sending WhatsApp renewal message
        self.send_wa_var = ctk.BooleanVar(value=True if self.mobile else False)
        self.wa_cb = None
        if self.mobile:
            self.wa_cb = ctk.CTkCheckBox(form, text="إرسال رسالة واتساب بالتجديد", font=FA_SM,
                                         variable=self.send_wa_var, text_color="#ffffff",
                                         fg_color=NEON_DIM, hover_color="#256b0a",
                                         checkmark_color="#000")
            self.wa_cb.pack(anchor="e", padx=16, pady=(10,0))

        # ── نقاط الولاء (تم إيقافها) ──
        self.redeem_var = ctk.BooleanVar(value=False)

        # ── معاينة ──
        self.preview_lbl = ctk.CTkLabel(form, text="",
                                         font=("Cairo",12,"bold"), text_color=CYAN)
        self.preview_lbl.pack(pady=(14,14))
        
        self._on_pkg_changed()

        self.err_lbl = ctk.CTkLabel(self, text="", font=FA_SM, text_color=RED)
        self.err_lbl.pack(pady=(2,2))

        ctk.CTkButton(self, text="💾  تجديد الآن", font=FA_LG,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=10, height=46,
                       command=self._confirm).pack(fill="x", padx=24, pady=(0,4))
                       
        ctk.CTkButton(self, text="إلغاء", font=FA_SM,
                       fg_color="transparent", hover_color=RED_DIM,
                       text_color=RED, border_width=1, border_color=RED_DIM,
                       corner_radius=10, height=36,
                       command=self.destroy).pack(fill="x", padx=24, pady=(0,12))

    def _choose_date(self):
        # Open a small borderless popup right under the entry
        popup = ctk.CTkToplevel(self)
        popup.overrideredirect(True)
        
        # Position popup exactly under the start_date_entry
        self.update_idletasks()
        x = self.start_date_entry.winfo_rootx()
        y = self.start_date_entry.winfo_rooty() + self.start_date_entry.winfo_height()
        popup.geometry(f"+{x}+{y}")
        popup.configure(fg_color=BG_DEEP)
        
        # Add a tkcalendar.Calendar widget inside the popup
        from tkcalendar import Calendar
        from datetime import datetime
        
        # Parse current date from entry
        current_date_str = self.start_date_entry.get().strip()
        try:
            current_date = datetime.strptime(current_date_str[:10], "%Y-%m-%d").date()
        except Exception:
            from datetime import date
            current_date = date.today()
            
        cal = Calendar(
            popup,
            selectmode="day",
            year=current_date.year,
            month=current_date.month,
            day=current_date.day,
            font=("Cairo", 10),
            background="#001a35",
            foreground="#ffffff",
            headersbackground="#00294d",
            headersforeground=CYAN,
            selectbackground=CYAN,
            selectforeground="#000000",
            bordercolor=BORDER,
            normalbackground="#001224",
            normalforeground="#ffffff",
            weekendbackground="#001224",
            weekendforeground=RED,
            othermonthbackground="#000912",
            othermonthforeground="#64748b",
            othermonthwebackground="#000912",
            othermonthweforeground=RED,
            date_pattern="yyyy-mm-dd"
        )
        cal.pack(padx=2, pady=2)
        
        def on_select(e=None):
            selected_date = cal.get_date() # Returns YYYY-MM-DD
            old_state = self.start_date_entry.cget("state")
            self.start_date_entry.configure(state="normal")
            self.start_date_entry.delete(0, "end")
            self.start_date_entry.insert(0, selected_date)
            self.start_date_entry.configure(state=old_state)
            self._update_preview()
            popup.destroy()
            
        cal.bind("<<CalendarSelected>>", on_select)
        
        # Add a close button at the bottom of the popup
        close_btn = ctk.CTkButton(
            popup, text="إغلاق", font=("Cairo", 10), height=26,
            fg_color="#3a0a00", hover_color="#5a1000", text_color=RED,
            command=popup.destroy
        )
        close_btn.pack(fill="x", padx=4, pady=4)
        
        popup.focus_set()

    def _unlock_start_date(self):
        from permissions import require_permission
        def on_granted():
            self.start_date_entry.configure(state="normal")
            if hasattr(self, "start_date_cal_btn") and self.start_date_cal_btn.winfo_exists():
                self.start_date_cal_btn.configure(state="normal")
            if hasattr(self, "start_date_lock_btn") and self.start_date_lock_btn.winfo_exists():
                self.start_date_lock_btn.configure(text="🔓", state="disabled")
            self._update_preview()
        require_permission(self.app, "can_edit_renewal_date", on_granted, parent=self)

    def _unlock_discount(self):
        from permissions import require_permission
        def on_granted():
            self.discount_entry.configure(state="normal")
            if hasattr(self, "discount_lock_btn") and self.discount_lock_btn.winfo_exists():
                self.discount_lock_btn.configure(text="🔓", state="disabled")
            self._update_preview()
        require_permission(self.app, "can_edit_renewal_amount", on_granted, parent=self)

    def _on_pkg_changed(self, *_):
        pkg_name = self.pkg_var.get()
        if not pkg_name:
            return
        pkg_id, price, duration = self.pkgs[pkg_name]
        
        # Read discount if any
        try:
            discount = float(self.discount_entry.get().strip() or 0)
        except ValueError:
            discount = 0.0
            
        due = max(price - discount, 0.0)
        self.amount_entry.delete(0, "end")
        self.amount_entry.insert(0, f"{due:.0f}")
        self._update_preview()

    def _update_preview(self, *_):
        pkg_name = self.pkg_var.get()
        if not pkg_name:
            return
        pkg_id, price, duration = self.pkgs[pkg_name]
        
        # Get discount
        try:
            discount = float(self.discount_entry.get().strip() or 0)
        except ValueError:
            discount = 0.0
            
        due = max(price - discount, 0.0)
        
        # Calculate new end date based on start date entry
        start_date_str = self.start_date_entry.get().strip()
        try:
            base = datetime.strptime(start_date_str[:10], "%Y-%m-%d").date()
            new_end = base + timedelta(days=duration)
            end_date_display = new_end.strftime("%Y-%m-%d")
        except Exception:
            end_date_display = "تاريخ غير صحيح"
            
        # Get paid amount to show remaining debt in preview
        try:
            paid = float(self.amount_entry.get().strip() or 0)
        except ValueError:
            paid = 0.0
            
        remaining_debt = max(due - paid, 0.0)
        
        self.preview_lbl.configure(
            text=f"📅 سينتهي في: {end_date_display}\n"
                 f"💰 سعر الباقة: {price:.0f} ج.م | الخصم: {discount:.0f} ج.م\n"
                 f"💳 المطلوب: {due:.0f} ج.م | المدفوع: {paid:.0f} ج.م | الدين المتبقي: {remaining_debt:.0f} ج.م"
        )

    def _confirm(self):
        try:
            amount = float(self.amount_entry.get().strip() or 0)
        except ValueError:
            self.err_lbl.configure(text="⚠  أدخل مبلغاً صحيحاً"); return
            
        try:
            discount = float(self.discount_entry.get().strip() or 0)
        except ValueError:
            self.err_lbl.configure(text="⚠  أدخل خصماً صحيحاً"); return

        pkg_name = self.pkg_var.get()
        if not pkg_name:
            self.err_lbl.configure(text="⚠ اختر باقة أولاً"); return
        pkg_id, price, duration = self.pkgs[pkg_name]
        
        trainer_name = self.trainer_var.get()
        trainer_id = self.trainer_mapping.get(trainer_name)
        
        redeem_points = 0
        start_date_str = self.start_date_entry.get().strip()
        payment_method = self.pm_var.get()
        
        ok, msg = self.app.renew_member(
            self.member_id, 
            duration, 
            amount, 
            package_id=pkg_id, 
            trainer_id=trainer_id, 
            points_to_redeem=redeem_points, 
            total_price=price,
            payment_method=payment_method,
            start_date_str=start_date_str,
            discount=discount
        )
        if ok:
            # Print receipt
            try:
                from receipt import ReceiptPrinter
                conn3 = get_db(); c3 = conn3.cursor()
                c3.execute("SELECT name, card_code, end_date, COALESCE(remaining_debt, 0) as remaining_debt FROM members WHERE id=?", (self.member_id,))
                m_row = c3.fetchone()
                m_name = m_row["name"] if m_row else ""
                card_code = m_row["card_code"] if m_row else ""
                end_date = m_row["end_date"] if m_row else ""
                remaining_debt = m_row["remaining_debt"] if m_row else 0.0
                conn3.close()
                
                receipt_data = {
                    "title": "إيصال تجديد اشتراك",
                    "member_name": m_name,
                    "member_id": self.member_id,
                    "card_code": card_code,
                    "details": [
                        {"label": "نوع الاشتراك", "value": pkg_name},
                        {"label": "سعر الباقة الأصلي", "value": f"{price:.0f} ج.م"},
                        {"label": "الخصم المالي", "value": f"{discount:.0f} ج.م"},
                        {"label": "المبلغ المطلوب", "value": f"{price - discount:.0f} ج.م"},
                        {"label": "المبلغ المدفوع", "value": f"{amount:.0f} ج.م"},
                        {"label": "المتبقي (دين)", "value": f"{remaining_debt:.0f} ج.م"},
                        {"label": "طريقة الدفع", "value": payment_method},
                        {"label": "تاريخ نهاية الاشتراك", "value": end_date[:10]}
                    ]
                }
                ReceiptPrinter.print_receipt(receipt_data)
            except Exception:
                pass

            if self.send_wa_var.get() and self.mobile:
                try:
                    gym_name = get_gym_info().get("name", "الجيم")
                    msg_text = (
                        f"مرحباً {m_name} 👋\n"
                        f"تم تجديد اشتراكك بنجاح في {gym_name}!\n"
                        f"📦 الباقة: {pkg_name}\n"
                        f"📅 الاشتراك الجديد ينتهي بتاريخ {end_date[:10]}.\n"
                        f"نتمنى لك تمريناً رائعاً 💪"
                    )
                    from whatsapp import send_whatsapp, record_wa_sent
                    send_whatsapp(self.mobile, msg_text)
                    record_wa_sent(self.member_id, self.mobile, "renewal", self.app.current_staff)
                except Exception:
                    pass

            messagebox.showinfo("✅  تم التجديد", msg)
            if self.on_done:
                self.on_done()
            self.destroy()
        else:
            self.err_lbl.configure(text=f"⚠ {msg}")


# ═══════════════════════════════════════════════════════
#  PAGE — العلاج الطبيعي
# ═══════════════════════════════════════════════════════
class PhysioPage:
    SERVICES = [
        ("🦴", "تأهيل إصابات",      NEON),
        ("💉", "إبر جافة",          CYAN),
        ("🫙", "حجامة",             PURPLE),
        ("🤲", "علاج يدوي",         ORANGE),
    ]

    def __init__(self, parent, app: GymApp):
        self.app = app
        self.selected_service = ctk.StringVar(value="تأهيل إصابات")

        parent.columnconfigure(0, weight=1)
        parent.columnconfigure(1, weight=2)
        parent.rowconfigure(0, weight=1)

        left = ctk.CTkFrame(parent, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)

        right = ctk.CTkFrame(parent, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)

        self._service_panel(left)
        self._register_form(left)
        self._patients_header(right)
        self._patients_table(right)
        self._load_patients()

    def _service_panel(self, p):
        card = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=PURPLE)
        card.grid(row=0, column=0, sticky="ew", pady=(0,10))
        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.pack(fill="x", padx=12, pady=(10,4))
        ctk.CTkLabel(hdr, text="🏥  قسم العلاج الطبيعي",
                      font=FA_LG, text_color=CYAN).pack(side="right")
        svc_fr = ctk.CTkFrame(card, fg_color="transparent")
        svc_fr.pack(fill="x", padx=10, pady=(0,12))
        for icon, name, color in self.SERVICES:
            ctk.CTkButton(svc_fr, text=f"{icon}  {name}",
                           font=("Cairo",13,"bold"),
                           fg_color=BG_PANEL,
                           hover_color="#111130",
                           text_color=color,
                           border_width=1, border_color=color,
                           corner_radius=8, height=36,
                           command=lambda n=name: self._select_svc(n)
                           ).pack(fill="x", pady=2)

    def _select_svc(self, name):
        self.selected_service.set(name)
        self.svc_lbl.configure(text=f"الخدمة: {name}")

    def _register_form(self, p):
        card = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=BORDER)
        card.grid(row=1, column=0, sticky="nsew")
        ctk.CTkLabel(card, text="➕  تسجيل مريض جديد",
                      font=FA_LG, text_color=CYAN).pack(pady=(12,4))
        self.svc_lbl = ctk.CTkLabel(card, text=f"الخدمة: {self.selected_service.get()}",
                                     font=FA_SM, text_color=PURPLE)
        self.svc_lbl.pack()
        scroll = ctk.CTkScrollableFrame(card, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=10, pady=(4,4))
        def lbl(t): ctk.CTkLabel(scroll, text=t, font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=6, pady=(6,0))
        def inp(ph, **kw):
            e = ctk.CTkEntry(scroll, placeholder_text=ph, font=FA,
                              fg_color=BG_PANEL, border_color=BORDER,
                              text_color="#fff", justify="right", height=38, **kw)
            e.pack(fill="x", padx=6, pady=(2,0)); return e
        lbl("اسم المريض  *")
        self.f_name  = inp("الاسم الكامل")
        lbl("رقم الموبايل  *")
        self.f_mob   = inp("010XXXXXXXX")
        lbl("السن")
        self.f_age   = inp("25")
        lbl("التشخيص / الحالة")
        self.f_diag  = inp("ألم أسفل الظهر")
        lbl("عدد الجلسات المطلوبة")
        self.f_sess  = inp("10")
        lbl("سعر الجلسة (ج.م)")
        self.f_price = inp("150")
        ctk.CTkButton(card, text="💾  حفظ وتسجيل",
                       font=FA_LG, fg_color="#330099",
                       hover_color="#220066", text_color="#fff",
                       corner_radius=12, height=44,
                       command=self._save_patient
                       ).pack(fill="x", padx=10, pady=(8,12))

    def _save_patient(self):
        from permissions import require_permission
        def proceed():
            name  = self.f_name.get().strip()
            mob   = self.f_mob.get().strip()
            if not name or not mob:
                messagebox.showwarning("تنبيه", "الاسم والموبايل مطلوبان"); return
            try:
                age   = int(self.f_age.get().strip() or "0")
                sess  = int(self.f_sess.get().strip() or "10")
                price = float(self.f_price.get().strip() or "150")
            except ValueError:
                messagebox.showerror("خطأ", "تحقق من الأرقام"); return
            diag  = self.f_diag.get().strip()
            svc   = self.selected_service.get()
            self.app.create_physio_patient(name, mob, age, diag, sess, price, svc)
            for e in [self.f_name, self.f_mob, self.f_age, self.f_diag, self.f_sess, self.f_price]:
                e.delete(0,"end")
            self._load_patients()
        require_permission(self.app, "can_add_physio", proceed)

    def _patients_header(self, p):
        hdr = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=12,
                            border_width=1, border_color=BORDER)
        hdr.grid(row=0, column=0, sticky="ew", pady=(0,8))
        inner = ctk.CTkFrame(hdr, fg_color="transparent")
        inner.pack(fill="x", padx=12, pady=10)
        ctk.CTkLabel(inner, text="👥  قائمة المرضى",
                      font=FA_LG, text_color=CYAN).pack(side="right")
        self.physio_search_timer = None
        self.physio_search_var = ctk.StringVar()
        self.physio_search_var.trace_add("write", self._on_physio_search_changed)
        ctk.CTkEntry(inner, textvariable=self.physio_search_var, placeholder_text="بحث بالاسم، موبايل، أو ID...", font=FA,
                      fg_color=BG_PANEL, border_color=BORDER,
                      text_color="#fff", justify="right", height=38, width=220,
                      ).pack(side="left")

    def _on_physio_search_changed(self, *args):
        if getattr(self, "physio_search_timer", None) is not None:
            try:
                self.app.after_cancel(self.physio_search_timer)
            except Exception:
                pass
        self.physio_search_timer = self.app.after(250, self._load_patients)

    def _patients_table(self, p):
        card = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=12,
                             border_width=1, border_color=BORDER)
        card.grid(row=1, column=0, sticky="nsew")
        # ── Column header row ──
        hdr = ctk.CTkFrame(card, fg_color=BG_CARD2, corner_radius=0)
        hdr.pack(fill="x", padx=6, pady=(6,0))
        for txt, w in [("الاسم",140),("الموبايل",110),("الخدمة",100),
                        ("الجلسات",80),("المتبقي",60),("",90)]:
            ctk.CTkLabel(hdr, text=txt, font=("Cairo",11,"bold"),
                          text_color=GOLD, width=w, anchor="center").pack(side="right", padx=2)
        # ── Scrollable rows ──
        self.p_scroll = ctk.CTkScrollableFrame(card, fg_color="transparent")
        self.p_scroll.pack(fill="both", expand=True, padx=6, pady=(4,6))

    def _do_session(self, pid, name, done, total):
        """Register one session directly — called by the ✅ button in each row."""
        if done >= total:
            messagebox.showwarning("انتهت الجلسات", f"انتهت جلسات {name}!"); return
        self.app.record_physio_session(pid)
        self._load_patients()

    def _load_patients(self):
        # Clear old rows
        for w in self.p_scroll.winfo_children():
            w.destroy()
        rows = self.app.get_physio_patients()
        
        # Filter if search box is used
        if hasattr(self, 'physio_search_var'):
            q = self.physio_search_var.get().strip().lower()
            if q:
                rows = [r for r in rows if q in str(r[1]).lower() or q in str(r[2]).lower() or q == str(r[0])]

        if not rows:
            ctk.CTkLabel(self.p_scroll, text="لا يوجد مرضى مسجلون",
                          font=FA, text_color=TEXT_DIM).pack(pady=30)
            return
        for pid, name, mobile, diag, svc, total, done, price, created in rows:
            remaining = total - done
            is_done = remaining == 0
            row_color = "#200820" if is_done else "#0a0a20"
            row = ctk.CTkFrame(self.p_scroll, fg_color=row_color, corner_radius=8,
                                border_width=1,
                                border_color="#6633aa" if is_done else BORDER)
            row.pack(fill="x", pady=2)

            # ✅ session button — left side
            if not is_done:
                ctk.CTkButton(row, text="✅",
                               font=("Cairo",14,"bold"),
                               fg_color=NEON_DIM, hover_color="#256b0a",
                               text_color=BG_DEEP, width=44, height=34,
                               corner_radius=8,
                               command=lambda p=pid, n=name, d=done, t=total:
                                   self._do_session(p, n, d, t)
                               ).pack(side="left", padx=(6,2), pady=4)
            else:
                ctk.CTkLabel(row, text="✔", font=("Cairo",14,"bold"),
                              text_color="#6633aa", width=44).pack(side="left", padx=(6,2), pady=4)

            # Info — right side
            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="right", fill="x", expand=True, padx=(4,10))

            top = ctk.CTkFrame(info, fg_color="transparent")
            top.pack(fill="x")
            ctk.CTkLabel(top, text=name, font=FA_LG,
                          text_color="#aa88ff" if is_done else "#88ccff",
                          anchor="e").pack(side="right")
            ctk.CTkLabel(top, text=f"{done}/{total}  جلسة",
                          font=FA_SM, text_color=GOLD,
                          anchor="w").pack(side="left")

            bot = ctk.CTkFrame(info, fg_color="transparent")
            bot.pack(fill="x")
            ctk.CTkLabel(bot, text=f"📱 {mobile}  |  {svc or '—'}",
                          font=FA_SM, text_color=TEXT_DIM,
                          anchor="e").pack(side="right")
            ctk.CTkLabel(bot, text=f"متبقي: {remaining}",
                          font=FA_SM,
                          text_color=RED if remaining == 0 else TEXT_DIM,
                          anchor="w").pack(side="left")


# ═══════════════════════════════════════════════════════


class ServicesPage:
    """إدارة الخدمات والجلسات (سونا، جاكوزي، دعوات، ملاكمة) للمشتركين."""
    def __init__(self, parent, app: GymApp):
        self.app = app
        
        # Grid layout for full content area
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        
        self.tabview = ctk.CTkTabview(parent, segmented_button_fg_color=BG_PANEL,
                                      segmented_button_selected_color=NEON_DIM,
                                      segmented_button_selected_hover_color=NEON,
                                      segmented_button_unselected_color=BG_CARD,
                                      text_color="#ffffff")
        self.tabview.pack(fill="both", expand=True, padx=16, pady=14)
        
        sauna_tab = self.tabview.add("🧖  السونا")
        jacuzzi_tab = self.tabview.add("🛁  الجاكوزي")
        invitation_tab = self.tabview.add("✉  الدعوات")
        boxing_tab = self.tabview.add("🥊  الملاكمة")
        
        self.search_e = {}
        self.member_result = {}
        self.selected_lbl = {}
        self.qty_e = {}
        self._selected_member = {}
        self.scroll_frame = {}
        
        self._setup_session_tab(sauna_tab, "sauna_sessions", "🧖", "سونا", "إضافة جلسات سونا")
        self._setup_session_tab(jacuzzi_tab, "jacuzzi_sessions", "🛁", "جاكوزي", "إضافة جلسات جاكوزي")
        self._setup_session_tab(invitation_tab, "invitation_sessions", "✉", "دعوة", "إضافة دعوات")
        self._setup_session_tab(boxing_tab, "boxing_sessions", "🥊", "ملاكمة", "إضافة حصص ملاكمة")

    def _setup_session_tab(self, tab, table_name, icon, label, audit_action):
        left = ctk.CTkFrame(tab, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER, width=340)
        left.pack(side="left", fill="y", padx=(0, 8), pady=8)
        left.pack_propagate(False)
        
        ctk.CTkLabel(left, text=f"{icon}  إدارة جلسات الـ {label}", font=FA_XL, text_color=CYAN).pack(pady=(16, 4))
        ctk.CTkFrame(left, fg_color=BORDER, height=1).pack(fill="x", padx=16, pady=6)
        
        ctk.CTkLabel(left, text="👤 البحث عن العضو:", font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(4, 0))
        se = ctk.CTkEntry(left, font=FA, height=36, fg_color=BG_PANEL, border_color=BORDER, justify="right", placeholder_text="اسم العضو أو رقم موبايل")
        se.pack(fill="x", padx=16, pady=(2, 0))
        self.search_e[table_name] = se
        
        mr = ctk.CTkScrollableFrame(left, fg_color="transparent", height=120)
        mr.pack(fill="x", padx=16, pady=4)
        self.member_result[table_name] = mr
        
        se.bind("<KeyRelease>", lambda _: self._search_members(table_name))
        
        ctk.CTkLabel(left, text="🔢 عدد الحصص المضافة:", font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(6, 0))
        qe = ctk.CTkEntry(left, font=FA, height=36, fg_color=BG_PANEL, border_color=BORDER, justify="center")
        qe.insert(0, "1")
        qe.pack(fill="x", padx=16, pady=(2, 0))
        self.qty_e[table_name] = qe
        
        self._selected_member[table_name] = None
        slbl = ctk.CTkLabel(left, text="لم يُختر عضو بعد", font=FA_SM, text_color=TEXT_DIM)
        slbl.pack(pady=8)
        self.selected_lbl[table_name] = slbl
        
        ctk.CTkButton(left, text="💾  حفظ وإضافة الحصص", font=FA, fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000", corner_radius=10, height=40,
                      command=lambda: self._add_sessions_manual(table_name, label, audit_action)).pack(fill="x", padx=16, pady=10)
                      
        right = ctk.CTkFrame(tab, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        right.pack(side="right", fill="both", expand=True, padx=(8, 0), pady=8)
        
        hdr = ctk.CTkFrame(right, fg_color="transparent")
        hdr.pack(fill="x", padx=12, pady=10)
        ctk.CTkLabel(hdr, text=f"قائمة المشتركين (الحصص المتبقية)", font=FA_LG, text_color="#ffffff").pack(side="right")
        
        ctk.CTkButton(hdr, text="🔄 تحديث القائمة", font=FA_SM, fg_color=BG_PANEL, hover_color="#2a2a3c", text_color=CYAN, width=100, height=32,
                      command=lambda: self._load_tab(table_name, icon, label)).pack(side="left")
                      
        scroll = ctk.CTkScrollableFrame(right, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.scroll_frame[table_name] = scroll
        
        self._load_tab(table_name, icon, label)

    def _load_tab(self, table_name, icon, label):
        scroll = self.scroll_frame[table_name]
        for w in scroll.winfo_children():
            w.destroy()
            
        def _fetch():
            from database import get_db
            conn = get_db()
            c = conn.cursor()
            c.execute(f"""SELECT s.id, s.member_name, s.sessions_total, s.sessions_done,
                                 s.member_id, m.mobile
                          FROM {table_name} s
                          LEFT JOIN members m ON m.id = s.member_id
                          WHERE s.sessions_done < s.sessions_total
                          ORDER BY (s.sessions_total - s.sessions_done) DESC""")
            return c.fetchall()
            
        def _populate(rows):
            if not scroll.winfo_exists():
                return
            if not rows:
                ctk.CTkLabel(scroll, text=f"لا يوجد مشتركون لديهم رصيد {label} متبقي", font=FA_SM, text_color=TEXT_DIM).pack(pady=40)
                return
                
            for row in rows:
                done      = row["sessions_done"]
                total     = row["sessions_total"]
                remaining = total - done
                pct       = done / total if total > 0 else 0
                color = NEON if remaining > 3 else ORANGE if remaining > 1 else RED
                
                card = ctk.CTkFrame(scroll, fg_color=BG_PANEL, corner_radius=10, border_width=1, border_color=BORDER)
                card.pack(fill="x", pady=4, padx=2)
                card.columnconfigure(1, weight=1)
                
                # Counter badge (sleek rectangular with status color border)
                badge = ctk.CTkFrame(card, fg_color=BG_CARD, border_width=1, border_color=color, corner_radius=8, width=58, height=46)
                badge.grid(row=0, column=0, rowspan=2, padx=10, pady=8, sticky="ns")
                badge.grid_propagate(False)
                ctk.CTkLabel(badge, text=str(remaining), font=("Cairo", 14, "bold"), text_color=color).pack(pady=(2, 0))
                ctk.CTkLabel(badge, text="متبقي", font=("Cairo", 9), text_color=TEXT_DIM).pack(pady=(0, 2))
                              
                # Member details
                ctk.CTkLabel(card, text=row["member_name"], font=FA_LG, text_color="#ffffff", anchor="e").grid(row=0, column=1, sticky="e", padx=10, pady=(6,0))
                ctk.CTkLabel(card, text=f"📱 {row['mobile'] or '—'}   |   ✅ {done}/{total} حصص مستهلكة", font=FA_SM, text_color=TEXT_DIM, anchor="e").grid(row=1, column=1, sticky="e", padx=10, pady=(0,6))
                              
                # Progress bar
                prog = ctk.CTkProgressBar(card, width=100, height=6, progress_color=color, fg_color=BORDER)
                prog.set(pct)
                prog.grid(row=0, column=2, rowspan=2, padx=12, sticky="ew")
                
                # Consume button
                ctk.CTkButton(card, text=f"✔️ {icon} تسجيل", font=FA_SM, fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000", corner_radius=8, width=80, height=36,
                               command=lambda sid=row["id"], n=row["member_name"], t=table_name, i=icon, l=label:
                                   self._use_session(t, sid, n, i, l)
                               ).grid(row=0, column=3, rowspan=2, padx=10, pady=8)

        self.app.run_async(_fetch, _populate)

    def _use_session(self, table_name, session_id, name, icon, label):
        if getattr(self, "_processing_use", False):
            return  # Ignore rapid double-clicks
        self._processing_use = True
        try:
            from database import get_db
            conn = get_db()
            c = conn.cursor()
            c.execute(f"SELECT sessions_done, sessions_total FROM {table_name} WHERE id=?", (session_id,))
            row = c.fetchone()
            if not row or row["sessions_done"] >= row["sessions_total"]:
                messagebox.showwarning("تنبيه", "لا توجد حصص متبقية!"); return
                
            c.execute(f"UPDATE {table_name} SET sessions_done=sessions_done+1 WHERE id=?", (session_id,))
            remaining = row["sessions_total"] - row["sessions_done"] - 1
            conn.commit()
            
            self._load_tab(table_name, icon, label)
            self.app.update_idletasks()
            
            if remaining == 0:
                messagebox.showinfo(f"{icon}  تم", f"تم تسجيل حصة {label} لـ {name}\n⚠ هذه كانت آخر حصة!")
            else:
                messagebox.showinfo(f"{icon}  تم", f"تم تسجيل حصة {label} لـ {name}\n📋 متبقي: {remaining} حصة")
        finally:
            self._processing_use = False

    def _search_members(self, table_name):
        if not hasattr(self, "_search_timers"):
            self._search_timers = {}
        if table_name in self._search_timers:
            try:
                self.app.after_cancel(self._search_timers[table_name])
            except Exception:
                pass

        def _do_search():
            mr = self.member_result[table_name]
            for w in mr.winfo_children(): w.destroy()
            q = self.search_e[table_name].get().strip()
            if not q: return
            from database import get_db
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT id,name,mobile FROM members WHERE name LIKE ? OR mobile LIKE ? LIMIT 8",
                      (f"%{q}%", f"%{q}%"))
            rows = c.fetchall()
            for row in rows:
                btn = ctk.CTkButton(
                    mr,
                    text=f"{row['name']} — {row['mobile'] or '—'}",
                    font=FA_SM, fg_color=BG_CARD, hover_color=NEON_DIM,
                    text_color="#ccc", corner_radius=6, height=30, anchor="e",
                    command=lambda r=row: self._select_member(table_name, r))
                btn.pack(fill="x", pady=1)

        self._search_timers[table_name] = self.app.after(250, _do_search)

    def _select_member(self, table_name, row):
        self._selected_member[table_name] = row
        self.selected_lbl[table_name].configure(text=f"✅ {row['name']}", text_color=NEON)
        for w in self.member_result[table_name].winfo_children(): w.destroy()
        self.search_e[table_name].delete(0, "end")

    def _add_sessions_manual(self, table_name, label, audit_action):
        selected = self._selected_member[table_name]
        if not selected:
            messagebox.showwarning("تنبيه", "اختر العضو أولاً"); return
        try:
            qty = max(int(self.qty_e[table_name].get().strip() or "1"), 1)
        except ValueError:
            messagebox.showerror("خطأ", "أدخل عدداً صحيحاً"); return
        mid  = selected["id"]
        name = selected["name"]
        from database import get_db
        conn = get_db()
        c = conn.cursor()
        c.execute(f"SELECT id, sessions_total FROM {table_name} WHERE member_id=?", (mid,))
        existing = c.fetchone()
        if existing:
            c.execute(f"UPDATE {table_name} SET sessions_total=sessions_total+? WHERE id=?",
                      (qty, existing["id"]))
        else:
            c.execute(f"""INSERT INTO {table_name}
                         (member_id,member_name,sessions_total,sessions_done,created_at,staff_name)
                         VALUES (?,?,?,0,?,?)""",
                      (mid, name, qty, _now(), self.app.current_staff or "system"))
        conn.commit()
        self.app._audit(audit_action, name, f"{qty} حصة")
        messagebox.showinfo("✅", f"تم إضافة {qty} حصة {label} لـ {name}")
        self._selected_member[table_name] = None
        self.selected_lbl[table_name].configure(text="لم يُختر عضو بعد", text_color=TEXT_DIM)
        self.qty_e[table_name].delete(0,"end"); self.qty_e[table_name].insert(0,"1")
        
        icon = "🧖" if table_name == "sauna_sessions" else "🛁" if table_name == "jacuzzi_sessions" else "🥊" if table_name == "boxing_sessions" else "✉"
        self._load_tab(table_name, icon, label)


# ═══════════════════════════════════════════════════════
class PackagesPage:
    def __init__(self, parent, app: GymApp):
        self.app = app
        
        # Grid layout for split view
        parent.columnconfigure(0, weight=3) # Left: package list cards
        parent.columnconfigure(1, weight=2) # Right: editor form
        parent.rowconfigure(0, weight=1)
        
        # Left Panel (All Packages list)
        left = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        
        ctk.CTkLabel(left, text="📦  جميع بااقات الاشتراك بالجيم", font=FA_XL, text_color=NEON).pack(pady=(16, 6))
        
        self.pkg_scroll = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self.pkg_scroll.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        
        # Right Panel (Add / Edit form)
        right = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        right.grid(row=0, column=1, sticky="nsew")
        
        self._form(right)
        self._load_packages()

    def _form(self, parent):
        ctk.CTkLabel(parent, text="✏️  إضافة / تعديل باقة اشتراك", font=FA_XL, text_color=CYAN).pack(pady=(16, 10))
        
        ctk.CTkLabel(parent, text="اسم الباقة:", font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=16)
        self.pname = ctk.CTkEntry(parent, placeholder_text="اسم الباقة (مثال: باقة 3 شهور)", font=FA, fg_color=BG_PANEL, border_color=BORDER, justify="right", height=38, text_color="#ffffff")
        self.pname.pack(fill="x", padx=16, pady=(2, 6))
        
        # Row with price and duration
        fr = ctk.CTkFrame(parent, fg_color="transparent")
        fr.pack(fill="x", padx=16, pady=(0, 6))
        
        cl = ctk.CTkFrame(fr, fg_color="transparent")
        cl.pack(side="left", fill="x", expand=True, padx=(0, 4))
        ctk.CTkLabel(cl, text="سعر الباقة (ج.م):", font=FA_SM, text_color=TEXT_DIM).pack(anchor="e")
        self.pprice = ctk.CTkEntry(cl, placeholder_text="0", font=FA, fg_color=BG_PANEL, border_color=BORDER, justify="center", height=38, text_color="#ffffff")
        self.pprice.pack(fill="x", pady=(2, 0))
        
        cr = ctk.CTkFrame(fr, fg_color="transparent")
        cr.pack(side="right", fill="x", expand=True, padx=(4, 0))
        ctk.CTkLabel(cr, text="المدة باليوم:", font=FA_SM, text_color=TEXT_DIM).pack(anchor="e")
        self.pdur = ctk.CTkEntry(cr, placeholder_text="30", font=FA, fg_color=BG_PANEL, border_color=BORDER, justify="center", height=38, text_color="#ffffff")
        self.pdur.pack(fill="x", pady=(2, 0))
        
        ctk.CTkFrame(parent, fg_color=BORDER, height=1).pack(fill="x", padx=16, pady=(8, 8))
        
        # Scrollable area inside form for sessions limit inputs
        sess_scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent", height=240)
        sess_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        
        # Sauna sessions field
        sauna_row = ctk.CTkFrame(sess_scroll, fg_color=BG_PANEL, corner_radius=8, border_width=1, border_color=GOLD)
        sauna_row.pack(fill="x", pady=2, padx=4)
        ctk.CTkLabel(sauna_row, text="🧖  جلسات سونا مع الباقة", font=FA_SM, text_color=GOLD).pack(side="right", padx=10, pady=6)
        self.psauna = ctk.CTkEntry(sauna_row, placeholder_text="0", font=("Cairo", 12, "bold"), fg_color=BG_CARD, border_color=GOLD, text_color="#ffffff", justify="center", height=32, width=70)
        self.psauna.insert(0, "0")
        self.psauna.pack(side="left", padx=10, pady=6)
        
        # Jacuzzi sessions field
        jacuzzi_row = ctk.CTkFrame(sess_scroll, fg_color=BG_PANEL, corner_radius=8, border_width=1, border_color=NEON_DIM)
        jacuzzi_row.pack(fill="x", pady=2, padx=4)
        ctk.CTkLabel(jacuzzi_row, text="🛁  جلسات جاكوزي مع الباقة", font=FA_SM, text_color=NEON).pack(side="right", padx=10, pady=6)
        self.pjacuzzi = ctk.CTkEntry(jacuzzi_row, placeholder_text="0", font=("Cairo", 12, "bold"), fg_color=BG_CARD, border_color=NEON_DIM, text_color="#ffffff", justify="center", height=32, width=70)
        self.pjacuzzi.insert(0, "0")
        self.pjacuzzi.pack(side="left", padx=10, pady=6)
        
        # Invitation sessions field
        invitation_row = ctk.CTkFrame(sess_scroll, fg_color=BG_PANEL, corner_radius=8, border_width=1, border_color=GOLD)
        invitation_row.pack(fill="x", pady=2, padx=4)
        ctk.CTkLabel(invitation_row, text="✉  دعوات مع الباقة", font=FA_SM, text_color=GOLD).pack(side="right", padx=10, pady=6)
        self.pinvitation = ctk.CTkEntry(invitation_row, placeholder_text="0", font=("Cairo", 12, "bold"), fg_color=BG_CARD, border_color=GOLD, text_color="#ffffff", justify="center", height=32, width=70)
        self.pinvitation.insert(0, "0")
        self.pinvitation.pack(side="left", padx=10, pady=6)
        
        # Boxing sessions field
        boxing_row = ctk.CTkFrame(sess_scroll, fg_color=BG_PANEL, corner_radius=8, border_width=1, border_color=CYAN)
        boxing_row.pack(fill="x", pady=2, padx=4)
        ctk.CTkLabel(boxing_row, text="🥊  حصص ملاكمة مع الباقة", font=FA_SM, text_color=CYAN).pack(side="right", padx=10, pady=6)
        self.pboxing = ctk.CTkEntry(boxing_row, placeholder_text="0", font=("Cairo", 12, "bold"), fg_color=BG_CARD, border_color=CYAN, text_color="#ffffff", justify="center", height=32, width=70)
        self.pboxing.insert(0, "0")
        self.pboxing.pack(side="left", padx=10, pady=6)
        
        # Sessions limit field
        sessions_row = ctk.CTkFrame(sess_scroll, fg_color=BG_PANEL, corner_radius=8, border_width=1, border_color=BORDER)
        sessions_row.pack(fill="x", pady=2, padx=4)
        ctk.CTkLabel(sessions_row, text="🔢  أقصى حد زيارات للمشترك", font=FA_SM, text_color=TEXT_DIM).pack(side="right", padx=10, pady=6)
        self.psess = ctk.CTkEntry(sessions_row, placeholder_text="0", font=("Cairo", 12, "bold"), fg_color=BG_CARD, border_color=BORDER, text_color="#ffffff", justify="center", height=32, width=70)
        self.psess.insert(0, "0")
        self.psess.pack(side="left", padx=10, pady=6)
        
        self.edit_id = None  # None means new, else id being edited
        
        # Action buttons
        btn_frame = ctk.CTkFrame(parent, fg_color="transparent")
        btn_frame.pack(fill="x", padx=16, pady=10)
        
        self.save_btn = ctk.CTkButton(btn_frame, text="💾 حفظ الباقة", font=FA, fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000", corner_radius=10, height=40, command=self._save_pkg)
        self.save_btn.pack(side="right", fill="x", expand=True, padx=(0, 4))
        
        self.cancel_btn = ctk.CTkButton(btn_frame, text="❌ إلغاء التعديل", font=FA_SM, fg_color="transparent", hover_color=RED_DIM, text_color=RED, border_width=1, border_color=RED_DIM, corner_radius=8, height=40, command=self._cancel_edit)
        self.cancel_btn.pack(side="left", fill="x", expand=True, padx=(4, 0))

    def _load_packages(self):
        for w in self.pkg_scroll.winfo_children(): w.destroy()
        
        conn = get_db(); c = conn.cursor()
        c.execute("""
            SELECT id, name, price, duration, COALESCE(sauna_sessions,0), active,
                   COALESCE(sessions_limit,0), COALESCE(jacuzzi_sessions,0),
                   COALESCE(invitation_sessions,0), COALESCE(boxing_sessions,0)
            FROM packages
            ORDER BY active DESC, id DESC
        """)
        pkgs = c.fetchall()
        conn.close()
        
        for pkg in pkgs:
            pkg_id, name, price, dur, sauna, active, sessions_limit, jacuzzi, invitation, boxing = pkg
            
            card = ctk.CTkFrame(self.pkg_scroll, fg_color=BG_PANEL, corner_radius=10, border_width=1, border_color=BORDER)
            card.pack(fill="x", pady=4, padx=2)
            card.columnconfigure(0, weight=1)
            
            # Left: Action buttons
            btn_fr = ctk.CTkFrame(card, fg_color="transparent")
            btn_fr.pack(side="left", padx=10, pady=8)
            
            ctk.CTkButton(btn_fr, text="✏️ تعديل", font=FA_SM, fg_color="#1d1d36", hover_color="#2c2c54", text_color=CYAN, corner_radius=6, width=64, height=28,
                           command=lambda id=pkg_id, n=name, pr=price, d=dur, s=sauna, j=jacuzzi, iv=invitation, b=boxing, sl=sessions_limit:
                               self._edit_pkg(id, n, pr, d, s, j, iv, b, sl)
                           ).pack(side="left", padx=2)
                           
            ctk.CTkButton(btn_fr, text="✅ نشط" if active else "❌ غير نشط", font=FA_SM, fg_color=NEON_DIM if active else RED_DIM, hover_color="#256b0a" if active else "#5a0a0a", text_color="#fff" if not active else "#000", corner_radius=6, width=74, height=28,
                           command=lambda id=pkg_id: self._toggle(id)
                           ).pack(side="left", padx=2)
                           
            # Right: Package core details
            info_fr = ctk.CTkFrame(card, fg_color="transparent")
            info_fr.pack(side="right", fill="both", expand=True, padx=12, pady=6)
            
            title_row = ctk.CTkFrame(info_fr, fg_color="transparent")
            title_row.pack(fill="x")
            
            ctk.CTkLabel(title_row, text=name, font=FA, text_color="#ffffff").pack(side="right")
            
            meta_txt = f"({price:.0f} ج.م  —  {dur} يوم)"
            ctk.CTkLabel(title_row, text=meta_txt, font=FA_SM, text_color=GOLD).pack(side="right", padx=8)
            
            # Row for session badges
            badge_row = ctk.CTkFrame(info_fr, fg_color="transparent")
            badge_row.pack(fill="x", pady=(4, 0))
            
            badges = []
            if sauna > 0: badges.append(("🧖", f"{sauna} سونا", GOLD))
            if jacuzzi > 0: badges.append(("🛁", f"{jacuzzi} جاكوزي", NEON))
            if invitation > 0: badges.append(("✉", f"{invitation} دعوة", GOLD))
            if boxing > 0: badges.append(("🥊", f"{boxing} ملاكمة", CYAN))
            if sessions_limit > 0: badges.append(("🔢", f"{sessions_limit} زيارة", TEXT_DIM))
            
            if not badges:
                ctk.CTkLabel(badge_row, text="لا توجد حصص مضافة", font=FA_SM, text_color=TEXT_DIM).pack(side="right")
            else:
                for icon, text, color in badges:
                    b_frame = ctk.CTkFrame(badge_row, fg_color=BG_CARD, corner_radius=4, height=20)
                    b_frame.pack(side="right", padx=2)
                    ctk.CTkLabel(b_frame, text=f"{icon} {text}", font=("Cairo", 10), text_color=color).pack(padx=4)

    def _edit_pkg(self, pkg_id, name, price, dur, sauna=0, jacuzzi=0, invitation=0, boxing=0, sessions_limit=0):
        self.edit_id = pkg_id
        self.pname.delete(0, "end"); self.pname.insert(0, name)
        self.pprice.delete(0, "end"); self.pprice.insert(0, str(int(price)))
        self.pdur.delete(0, "end"); self.pdur.insert(0, str(dur))
        self.psauna.delete(0, "end"); self.psauna.insert(0, str(sauna))
        self.pjacuzzi.delete(0, "end"); self.pjacuzzi.insert(0, str(jacuzzi))
        self.pinvitation.delete(0, "end"); self.pinvitation.insert(0, str(invitation))
        self.pboxing.delete(0, "end"); self.pboxing.insert(0, str(boxing))
        self.psess.delete(0, "end"); self.psess.insert(0, str(sessions_limit))
        
        self.save_btn.configure(text="💾 تحديث الباقة")

    def _cancel_edit(self):
        self.edit_id = None
        self.pname.delete(0, "end")
        self.pprice.delete(0, "end")
        self.pdur.delete(0, "end")
        self.psauna.delete(0, "end"); self.psauna.insert(0, "0")
        self.pjacuzzi.delete(0, "end"); self.pjacuzzi.insert(0, "0")
        self.pinvitation.delete(0, "end"); self.pinvitation.insert(0, "0")
        self.pboxing.delete(0, "end"); self.pboxing.insert(0, "0")
        self.psess.delete(0, "end"); self.psess.insert(0, "0")
        
        self.save_btn.configure(text="💾 حفظ الباقة")

    def _save_pkg(self):
        def proceed():
            name = self.pname.get().strip()
            if not name:
                messagebox.showwarning("تنبيه", "أدخل اسم الباقة"); return
            try:
                price  = float(self.pprice.get().strip())
                dur    = int(self.pdur.get().strip())
                sauna  = max(int(self.psauna.get().strip() or "0"), 0)
                jacuzzi = max(int(self.pjacuzzi.get().strip() or "0"), 0)
                invitation = max(int(self.pinvitation.get().strip() or "0"), 0)
                boxing = max(int(self.pboxing.get().strip() or "0"), 0)
                sessions_limit = max(int(self.psess.get().strip() or "0"), 0)
            except ValueError:
                messagebox.showerror("خطأ", "قيم رقمية صحيحة فقط"); return
                
            conn = get_db(); c = conn.cursor()
            if self.edit_id:
                c.execute("""
                    UPDATE packages
                    SET name=?, price=?, duration=?, sauna_sessions=?, jacuzzi_sessions=?,
                        invitation_sessions=?, boxing_sessions=?, sessions_limit=?
                    WHERE id=?
                """, (name, price, dur, sauna, jacuzzi, invitation, boxing, sessions_limit, self.edit_id))
                messagebox.showinfo("✅", "تم تحديث الباقة بنجاح")
            else:
                c.execute("""
                    INSERT INTO packages (name, price, duration, sauna_sessions, jacuzzi_sessions,
                                          invitation_sessions, boxing_sessions, sessions_limit)
                    VALUES (?,?,?,?,?,?,?,?)
                """, (name, price, duration_days := dur, sauna, jacuzzi, invitation, boxing, sessions_limit))
                messagebox.showinfo("✅", "تم إنشاء الباقة بنجاح")
                
            conn.commit(); conn.close()
            self._cancel_edit()
            self._load_packages()
            
        require_permission(self.app, "can_edit_packages", proceed)

    def _toggle(self, pkg_id):
        def proceed():
            self.app.toggle_package_active(pkg_id)
            self._load_packages()
        require_permission(self.app, "can_edit_packages", proceed)

# ═══════════════════════════════════════════════════════
#  PAGE — المخزون ونقطة البيع (Inventory & POS)
# ═══════════════════════════════════════════════════════
import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox, ttk
import sqlite3
import json
from datetime import datetime, date
from PIL import Image, ImageTk
from pathlib import Path

# We import constants directly
from constants import *
from database import get_db, _now
from permissions import require_permission, has_permission

class ChooseVariantDialog(ctk.CTkToplevel):
    def __init__(self, parent, app, product_id, product_name, on_select):
        super().__init__(parent)
        self.app = app
        self.on_select = on_select
        
        self.title(f"اختر المقاس واللون — {product_name}")
        self.geometry("520x400")
        self.minsize(450, 300)
        self.grab_set()  # Modal
        self.focus_set()
        
        # Center window
        self.after(10, self._center)
        
        # UI Structure
        self.configure(fg_color=BG_DEEP)
        
        ctk.CTkLabel(self, text=f"👕  اختر المقاس واللون لـ {product_name}", font=("Cairo", 15, "bold"), text_color=CYAN).pack(pady=12)
        
        # Container
        self.scroll = ctk.CTkScrollableFrame(self, fg_color=BG_PANEL, corner_radius=12, border_width=1, border_color=BORDER)
        self.scroll.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        
        # Load variants
        self.variants = self.app.get_pos_variants(product_id)
        self._build_grid()
        
    def _center(self):
        self.update_idletasks()
        width = self.winfo_width()
        height = self.winfo_height()
        x = (self.winfo_screenwidth() // 2) - (width // 2)
        y = (self.winfo_screenheight() // 2) - (height // 2)
        self.geometry(f"+{x}+{y}")
        
    def _build_grid(self):
        if not self.variants:
            ctk.CTkLabel(self.scroll, text="لا توجد مقاسات أو ألوان مسجلة لهذا المنتج.\nيرجى إضافة متغيرات أولاً.", font=("Cairo", 12), text_color=TEXT_DIM).pack(pady=40)
            return
            
        # Grid layout inside scroll
        self.scroll.grid_columnconfigure((0, 1, 2), weight=1)
        
        for idx, var in enumerate(self.variants):
            row = idx // 3
            col = idx % 3
            
            # Stock status color
            stock = var["stock"]
            btn_state = "normal"
            if stock <= 0:
                color = "#441111"
                hover_color = "#552222"
                text_color = RED
                border_col = RED
                btn_state = "disabled"
                lbl_stock = "نفذ"
            elif stock <= 3:
                color = "#2A1500"
                hover_color = "#402000"
                text_color = ORANGE
                border_col = ORANGE
                lbl_stock = f"{stock} ق"
            else:
                color = BG_CARD
                hover_color = BG_CARD2
                text_color = "#ffffff"
                border_col = BORDER
                lbl_stock = f"{stock} ق"
                
            # We build a custom button frame for each variant
            card = ctk.CTkFrame(self.scroll, fg_color=color, border_width=1, border_color=border_col, corner_radius=10, height=80)
            card.grid(row=row, column=col, padx=6, pady=6, sticky="nsew")
            card.grid_propagate(False)
            
            lbl_title = f"{var['size']} / {var['color']}"
            ctk.CTkLabel(card, text=lbl_title, font=("Cairo", 12, "bold"), text_color=text_color).pack(pady=(8, 2))
            ctk.CTkLabel(card, text=f"المخزون: {lbl_stock}", font=("Cairo", 10), text_color=TEXT_DIM).pack()
            
            if btn_state == "normal":
                # Bind click event
                card.bind("<Button-1>", lambda e, v=var: self._select_variant(v))
                for child in card.winfo_children():
                    child.bind("<Button-1>", lambda e, v=var: self._select_variant(v))
                card.configure(cursor="hand2")
                
    def _select_variant(self, variant):
        self.on_select(variant)
        self.destroy()


class ReturnWizardDialog(ctk.CTkToplevel):
    def __init__(self, parent, app, order_id, on_success):
        super().__init__(parent)
        self.app = app
        self.order_id = order_id
        self.on_success = on_success
        
        self.title(f"مرتجع فاتورة مبيعات #{order_id}")
        self.geometry("600x500")
        self.minsize(550, 400)
        self.grab_set()
        self.focus_set()
        self.after(10, self._center)
        
        self.configure(fg_color=BG_DEEP)
        
        # Get order details
        self.order, self.items = self.app.get_pos_order_details(order_id)
        
        ctk.CTkLabel(self, text=f"🔄  طلب إرجاع للفاتورة #{order_id}", font=("Cairo", 16, "bold"), text_color=CYAN).pack(pady=12)
        
        # Items list frame
        self.scroll = ctk.CTkScrollableFrame(self, fg_color=BG_PANEL, corner_radius=12, border_width=1, border_color=BORDER)
        self.scroll.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        
        self.qty_inputs = {}  # variant_id: CTkEntry
        self.check_vars = {}  # variant_id: BooleanVar
        
        self._build_items_list()
        
        # Reason & Confirm frame
        bot_frame = ctk.CTkFrame(self, fg_color="transparent")
        bot_frame.pack(fill="x", padx=16, pady=12)
        
        ctk.CTkLabel(bot_frame, text="سبب الإرجاع:", font=("Cairo", 12)).pack(side="right", padx=6)
        self.reason_ent = ctk.CTkEntry(bot_frame, placeholder_text="اكتب سبب إرجاع المنتجات...", justify="right", height=34)
        self.reason_ent.pack(side="right", fill="x", expand=True, padx=(0, 12))
        
        self.confirm_btn = ctk.CTkButton(bot_frame, text="🔄 تأكيد الإرجاع والاسترداد", font=("Cairo", 13, "bold"), fg_color=RED, hover_color="#b71c1c", height=38, command=self._submit_return)
        self.confirm_btn.pack(side="left")
        
    def _center(self):
        self.update_idletasks()
        width = self.winfo_width()
        height = self.winfo_height()
        x = (self.winfo_screenwidth() // 2) - (width // 2)
        y = (self.winfo_screenheight() // 2) - (height // 2)
        self.geometry(f"+{x}+{y}")

    def _build_items_list(self):
        if not self.items:
            ctk.CTkLabel(self.scroll, text="لا توجد أصناف في هذه الفاتورة", font=("Cairo", 12), text_color=RED).pack(pady=40)
            return
            
        for it in self.items:
            vid = it["variant_id"]
            if not vid: continue
            
            # Fetch how many already returned
            conn = get_db(); c = conn.cursor()
            c.execute("SELECT COALESCE(SUM(qty), 0) FROM pos_returns WHERE order_id = ? AND variant_id = ?", (self.order_id, vid))
            already_returned = c.fetchone()[0]
            conn.close()
            
            available_qty = it["qty"] - already_returned
            if available_qty <= 0:
                continue
                
            row = ctk.CTkFrame(self.scroll, fg_color=BG_CARD, corner_radius=8, border_width=1, border_color=BORDER)
            row.pack(fill="x", pady=4, padx=2)
            
            # Checkbox
            var_chk = ctk.BooleanVar(value=False)
            self.check_vars[vid] = var_chk
            chk = ctk.CTkCheckBox(row, text="", variable=var_chk, width=20)
            chk.pack(side="right", padx=10)
            
            # Label Details
            desc = f"{it['product_name']} ({it['size'] or ''} / {it['color'] or ''})"
            lbl_desc = ctk.CTkLabel(row, text=desc, font=("Cairo", 12, "bold"), text_color="#ffffff", anchor="e")
            lbl_desc.pack(side="right", fill="x", expand=True, padx=8)
            
            # Qty return spin
            spin_fr = ctk.CTkFrame(row, fg_color="transparent")
            spin_fr.pack(side="left", padx=10)
            
            ctk.CTkLabel(spin_fr, text=f"/ {available_qty}", font=("Cairo", 11), text_color=TEXT_DIM).pack(side="left", padx=2)
            
            ent_qty = ctk.CTkEntry(spin_fr, width=40, height=28, justify="center")
            ent_qty.insert(0, str(available_qty))
            ent_qty.pack(side="left", padx=2)
            self.qty_inputs[vid] = ent_qty
            
            ctk.CTkLabel(spin_fr, text="الكمية المرتجعة:", font=("Cairo", 11), text_color=TEXT_DIM).pack(side="left", padx=4)
            ctk.CTkLabel(row, text=f"{it['unit_price']:.0f} ج.م", font=("Cairo", 12), text_color=GOLD).pack(side="left", padx=10)

    def _submit_return(self):
        items_to_return = []
        for vid, chk_var in self.check_vars.items():
            if chk_var.get():
                try:
                    qty = int(self.qty_inputs[vid].get().strip())
                    if qty <= 0: raise ValueError
                    items_to_return.append({"variant_id": vid, "qty": qty})
                except ValueError:
                    messagebox.showerror("خطأ", "يرجى إدخال كمية إرجاع صحيحة")
                    return
                    
        if not items_to_return:
            messagebox.showwarning("تنبيه", "يرجى تحديد صنف واحد على الأقل لإرجاعه")
            return
            
        reason = self.reason_ent.get().strip()
        success, msg = self.app.return_pos_order_items(self.order_id, items_to_return, reason)
        if success:
            messagebox.showinfo("✅", msg)
            self.on_success()
            self.destroy()
        else:
            messagebox.showerror("خطأ", msg)


class InventoryPOSPage:
    def __init__(self, parent, app: GymApp):
        self.app = app
        self.parent = parent
        
        self.cart_items = {}  # {variant_id: {"name":..., "price":..., "qty":..., "cost_price":..., "product_id":..., "variant_name":...}}
        self.selected_member = None  # Dict/Row of member details if bound
        self.active_category_id = None
        self.search_query = ""
        self.coupons = {}  # code: {type, value}
        self.pos_discount_pct_by_pkg = {} # pkg_id: pct
        
        # Load settings & package discounts
        self._load_pos_configurations()

        # Tabview layout
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(0, weight=1)
        
        self.tabview = ctk.CTkTabview(parent, fg_color="transparent",
                                      segmented_button_fg_color=BG_PANEL,
                                      segmented_button_selected_color=NEON_DIM,
                                      segmented_button_selected_hover_color=NEON,
                                      segmented_button_unselected_color=BG_CARD,
                                      text_color="#ffffff")
        self.tabview.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        
        self.tabview.add("شاشة البيع 💳")
        self.tabview.add("إدارة المنتجات 📦")
        self.tabview.add("سجل المبيعات والارتجاع 📋")
        self.tabview.add("الإعدادات والولاء ⚙")
        
        self._init_checkout_tab(self.tabview.tab("شاشة البيع 💳"))
        self._init_products_tab(self.tabview.tab("إدارة المنتجات 📦"))
        self._init_sales_tab(self.tabview.tab("سجل المبيعات والارتجاع 📋"))
        self._init_settings_tab(self.tabview.tab("الإعدادات والولاء ⚙"))

    # ── TAB 1: CHECKOUT TERMINAL ──────────────────────────────────────────────
    def _init_checkout_tab(self, tab):
        tab.grid_columnconfigure(0, weight=3) # Left: Products
        tab.grid_columnconfigure(1, weight=1) # Right: Cart panel
        tab.grid_rowconfigure(0, weight=1)
        
        # Left Panel (Products)
        left = ctk.CTkFrame(tab, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=0) # Search & Scan
        left.grid_rowconfigure(1, weight=0) # Categories
        left.grid_rowconfigure(2, weight=1) # Grid
        
        # Search & Scan Top bar
        top_row = ctk.CTkFrame(left, fg_color="transparent")
        top_row.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        top_row.grid_columnconfigure(0, weight=2)
        top_row.grid_columnconfigure(1, weight=1)
        
        self.prod_search_ent = ctk.CTkEntry(top_row, placeholder_text="🔍 ابحث باسم المنتج...", justify="right", font=FA, height=36, fg_color=BG_PANEL, border_color=BORDER, text_color="#ffffff")
        self.prod_search_ent.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.prod_search_ent.bind("<KeyRelease>", self._on_product_search)
        
        self.tab_scan_entry = ctk.CTkEntry(top_row, placeholder_text="📷 امسح باركود المنتج / كارت المشترك...", justify="center", font=FA_SM, height=36, fg_color=BG_PANEL, border_color=CYAN, text_color="#ffffff")
        self.tab_scan_entry.grid(row=0, column=1, sticky="ew")
        self.tab_scan_entry.bind("<Return>", self._on_direct_scan)
        
        # Categories list (Horizontal scroll)
        self.cats_scroll = ctk.CTkScrollableFrame(left, orientation="horizontal", height=45, fg_color="transparent")
        self.cats_scroll.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        
        # Products Grid container
        self.grid_scroll = ctk.CTkScrollableFrame(left, fg_color="#0b0b14", corner_radius=14, border_width=1, border_color=BORDER)
        self.grid_scroll.grid(row=2, column=0, sticky="nsew")
        
        self._load_categories_buttons()
        self._load_products_grid()
        
        # Right Panel (Cart Terminal)
        right = ctk.CTkFrame(tab, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(0, weight=0) # Member info
        right.grid_rowconfigure(1, weight=1) # Cart Scroll
        right.grid_rowconfigure(2, weight=0) # Checkout totals
        
        # Member lookup section
        memb_frame = ctk.CTkFrame(right, fg_color="#121226", corner_radius=10, border_width=1, border_color=BORDER_LIT)
        memb_frame.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        memb_frame.grid_columnconfigure(0, weight=1)
        
        # Member search entry
        self.memb_search_ent = ctk.CTkEntry(memb_frame, placeholder_text="🔍 ابحث عن مشترك باسمه أو موبايله...", justify="right", font=FA_SM, height=36, fg_color=BG_PANEL, border_color=BORDER, text_color="#ffffff")
        self.memb_search_ent.grid(row=0, column=0, sticky="ew", padx=(6, 2), pady=6)
        self.memb_search_ent.bind("<KeyRelease>", self._on_member_search_typing)
        
        self.clear_memb_btn = ctk.CTkButton(memb_frame, text="✕", font=FA_SM, width=30, height=36, fg_color=RED_DIM, hover_color="#5a0a0a", text_color="#fff", command=self._clear_member_selection)
        self.clear_memb_btn.grid(row=0, column=1, sticky="ew", padx=(2, 6), pady=6)
        
        self.memb_status_lbl = ctk.CTkLabel(memb_frame, text="👤 عميل زائر (نقدي)", font=FA_SM, text_color=TEXT_DIM)
        self.memb_status_lbl.grid(row=1, column=0, columnspan=2, sticky="e", padx=10, pady=(0, 6))

        # Autocomplete dropdown (Scrollable Frame)
        self.memb_search_results = ctk.CTkScrollableFrame(memb_frame, fg_color=BG_PANEL, height=120, border_width=1, border_color=BORDER)
        
        # Cart Scroll list
        self.cart_scroll = ctk.CTkScrollableFrame(right, fg_color="transparent")
        self.cart_scroll.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)
        
        # Financial / Totals panel
        fin_frame = ctk.CTkFrame(right, fg_color="transparent")
        fin_frame.grid(row=2, column=0, sticky="ew", padx=8, pady=8)
        
        # Discount fields
        disc_row = ctk.CTkFrame(fin_frame, fg_color="transparent")
        disc_row.pack(fill="x", pady=2)
        ctk.CTkLabel(disc_row, text="الخصم (ج.م):", font=FA_SM, text_color=TEXT_DIM).pack(side="right")
        self.disc_ent = ctk.CTkEntry(disc_row, placeholder_text="0", justify="center", font=FA_SM, width=70, height=30, fg_color=BG_PANEL, border_color=BORDER, text_color="#ffffff")
        self.disc_ent.pack(side="right", padx=6)
        self.disc_ent.insert(0, "0")
        self.disc_ent.bind("<KeyRelease>", self._on_discount_changed)
        
        self.disc_lock_btn = ctk.CTkButton(disc_row, text="🔒", font=FA_SM, width=28, height=30, fg_color="transparent", hover_color="#2a2a3a", text_color=GOLD, command=self._on_discount_unlock)
        self.disc_lock_btn.pack(side="right")
        
        # Loyalty Checkbox
        self.loyalty_var = ctk.BooleanVar(value=False)
        self.loyalty_chk = ctk.CTkCheckBox(fin_frame, text="استرداد نقاط الولاء (المتاح: 0)", variable=self.loyalty_var, font=FA_SM, text_color=TEXT_DIM, checkbox_width=20, checkbox_height=20, border_color=BORDER, fg_color=NEON_DIM, hover_color="#1a4a0a", state="disabled", command=self._on_loyalty_toggle)
        self.loyalty_chk.pack(fill="x", pady=4, anchor="e")
        
        # Payment Method Dropdown
        self.pm_row = ctk.CTkFrame(fin_frame, fg_color="transparent")
        self.pm_row.pack(fill="x", pady=2)
        ctk.CTkLabel(self.pm_row, text="وسيلة الدفع:", font=FA_SM, text_color=TEXT_DIM).pack(side="right")
        self.pm_combo = ctk.CTkComboBox(self.pm_row, values=["كاش", "انستا", "فيزا", "محفظة", "دفع تقسيم"], font=FA_SM, height=30, fg_color=BG_PANEL, border_color=BORDER, button_color=NEON_DIM, dropdown_fg_color=BG_CARD, text_color="#ffffff", dropdown_text_color="#ffffff", state="readonly", command=self._on_payment_method_changed)
        self.pm_combo.set("كاش")
        self.pm_combo.pack(side="right", fill="x", expand=True, padx=(6, 0))
        
        # Split inputs frame (collapsible)
        self.split_frame = ctk.CTkFrame(fin_frame, fg_color="#0c0c16", corner_radius=10, border_width=1, border_color=BORDER_LIT)
        self.split_frame_open = False
        
        self.split_cash_ent = ctk.CTkEntry(self.split_frame, placeholder_text="كاش", justify="center", font=FA_SM, height=28, width=70)
        self.split_insta_ent = ctk.CTkEntry(self.split_frame, placeholder_text="انستا", justify="center", font=FA_SM, height=28, width=70)
        self.split_visa_ent = ctk.CTkEntry(self.split_frame, placeholder_text="فيزا", justify="center", font=FA_SM, height=28, width=70)
        
        # Total Price
        self.total_lbl = ctk.CTkLabel(fin_frame, text="الإجمالي: 0 ج.م", font=("Cairo", 18, "bold"), text_color=GOLD)
        self.total_lbl.pack(pady=6)
        
        # Checkout buttons
        btn_row = ctk.CTkFrame(fin_frame, fg_color="transparent")
        btn_row.pack(fill="x")
        btn_row.columnconfigure((0, 1), weight=1)
        
        self.checkout_btn = ctk.CTkButton(btn_row, text="💳 إتمام وطباعة", font=FA, fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000", height=42, command=self._checkout)
        self.checkout_btn.grid(row=0, column=0, padx=(0, 4), sticky="nsew")
        
        self.clear_btn = ctk.CTkButton(btn_row, text="🗑 إفراغ السلة", font=FA_SM, fg_color="transparent", hover_color=RED_DIM, text_color=RED, border_width=1, border_color=RED_DIM, height=42, command=self._clear_cart)
        self.clear_btn.grid(row=0, column=1, padx=(4, 0), sticky="nsew")
        
        self._update_member_ui()

    def _load_pos_configurations(self):
        """Read configurations and presets from DB."""
        # Standard settings
        self.loyalty_enabled = (get_setting("pos_loyalty_enabled", "1") != "0")
        self.earn_rate = float(get_setting("pos_points_earn_rate", "10.0")) # 10 EGP = 1 point
        self.point_value = float(get_setting("pos_point_redeem_value", "0.5")) # 1 point = 0.5 EGP
        
        # Fetch package discounts
        try:
            conn = get_db(); c = conn.cursor()
            c.execute("SELECT id, pos_discount_pct FROM packages")
            for row in c.fetchall():
                self.pos_discount_pct_by_pkg[row["id"]] = float(row["pos_discount_pct"] or 0.0)
            conn.close()
        except Exception:
            pass

    def _load_categories_buttons(self):
        for w in self.cats_scroll.winfo_children(): w.destroy()
        
        # Default category: All
        btn_all = ctk.CTkButton(self.cats_scroll, text="الكل 📦", font=FA_SM, width=70, height=32, fg_color=NEON_DIM if self.active_category_id is None else "transparent", hover_color="#1a4a0a", text_color="#000" if self.active_category_id is None else TEXT_MID, command=lambda: self._select_category(None))
        btn_all.pack(side="right", padx=4)
        
        categories = self.app.get_pos_categories()
        for cat in categories:
            cat_id = cat["id"]
            cat_name = cat["name"]
            is_active = (self.active_category_id == cat_id)
            btn = ctk.CTkButton(self.cats_scroll, text=cat_name, font=FA_SM, width=70, height=32, fg_color=NEON_DIM if is_active else "transparent", hover_color="#1a4a0a", text_color="#000" if is_active else TEXT_MID, command=lambda cid=cat_id: self._select_category(cid))
            btn.pack(side="right", padx=4)

    def _select_category(self, category_id):
        self.active_category_id = category_id
        self._load_categories_buttons()
        self._load_products_grid()

    def _load_products_grid(self):
        # Clear grid
        for w in self.grid_scroll.winfo_children(): w.destroy()
        
        products = self.app.get_pos_products(category_id=self.active_category_id, query=self.search_query, active_only=True)
        if not products:
            ctk.CTkLabel(self.grid_scroll, text="لا توجد منتجات مطابقة للبحث", font=FA, text_color=TEXT_DIM).pack(pady=40)
            return
            
        # Grid layout: 4 columns
        # To make it responsive, we use winfo_width or grid geometry
        # For Tkinter inside frames, we configure columns dynamically
        self.grid_scroll.grid_columnconfigure((0, 1, 2, 3), weight=1)
        
        for idx, prod in enumerate(products):
            row = idx // 4
            col = idx % 4
            
            card = ctk.CTkFrame(self.grid_scroll, fg_color=BG_CARD, border_width=1, border_color=BORDER, corner_radius=10, height=150)
            card.grid(row=row, column=col, padx=6, pady=6, sticky="nsew")
            card.grid_propagate(False)
            
            # Stock alert
            total_stock = prod["total_stock"]
            stock_color = NEON if total_stock > 3 else (ORANGE if total_stock > 0 else RED)
            lbl_stock = f"المخزون: {total_stock} قطعة"
            
            # Emoji/Icon mapping based on category name
            cat_name = prod["category_name"] or ""
            icon = "👕" if "ملابس" in cat_name or "تيشرت" in cat_name else ("💊" if "مكملات" in cat_name else "🥤")
            
            ctk.CTkLabel(card, text=icon, font=("Arial", 28)).pack(pady=(12, 2))
            ctk.CTkLabel(card, text=prod["name"], font=FA_SM, text_color="#ffffff").pack()
            ctk.CTkLabel(card, text=f"{prod['selling_price']:.0f} ج.م", font=("Cairo", 11, "bold"), text_color=GOLD).pack()
            ctk.CTkLabel(card, text=lbl_stock, font=("Cairo", 10), text_color=stock_color).pack()
            
            # Add click binding to grid card to buy
            card.bind("<Button-1>", lambda e, p=prod: self._on_product_clicked(p))
            for child in card.winfo_children():
                child.bind("<Button-1>", lambda e, p=prod: self._on_product_clicked(p))
            card.configure(cursor="hand2")

    def _on_product_clicked(self, product):
        pid = product["id"]
        pname = product["name"]
        
        # Get variants
        variants = self.app.get_pos_variants(pid)
        if len(variants) == 0:
            messagebox.showerror("خطأ", "لا توجد مقاسات أو ألوان معرفة لهذا المنتج.")
            return
            
        if len(variants) == 1 and variants[0]["size"] == "Standard" and variants[0]["color"] == "Standard":
            # Add direct standard item
            self._add_to_cart(variants[0], product)
        else:
            # Open variants selection popup modal
            ChooseVariantDialog(self.parent, self.app, pid, pname, lambda var: self._add_to_cart(var, product))

    def _add_to_cart(self, variant, product):
        vid = variant["id"]
        qty_needed = 1
        
        # Check stock already in cart
        in_cart_qty = self.cart_items.get(vid, {}).get("qty", 0)
        if in_cart_qty + qty_needed > variant["stock"]:
            messagebox.showwarning("تنبيه", f"المخزون غير كافٍ. الكمية المتاحة: {variant['stock']} قطعة")
            return
            
        if vid in self.cart_items:
            self.cart_items[vid]["qty"] += qty_needed
        else:
            var_desc = f"{product['name']} ({variant['size']}/{variant['color']})"
            self.cart_items[vid] = {
                "product_id": product["id"],
                "name": product["name"],
                "variant_name": var_desc,
                "price": product["selling_price"],
                "cost_price": product["cost_price"],
                "qty": qty_needed
            }
            
        self._render_cart()
        self._recalculate_totals()

    def _remove_from_cart(self, variant_id, qty=1):
        if variant_id in self.cart_items:
            self.cart_items[variant_id]["qty"] -= qty
            if self.cart_items[variant_id]["qty"] <= 0:
                del self.cart_items[variant_id]
        self._render_cart()
        self._recalculate_totals()

    def _render_cart(self):
        for w in self.cart_scroll.winfo_children(): w.destroy()
        
        if not self.cart_items:
            ctk.CTkLabel(self.cart_scroll, text="السلة فارغة", font=FA_SM, text_color=TEXT_DIM).pack(pady=40)
            return
            
        for vid, item in self.cart_items.items():
            card = ctk.CTkFrame(self.cart_scroll, fg_color=BG_PANEL, corner_radius=10, border_width=1, border_color=BORDER)
            card.pack(fill="x", pady=4, padx=2)
            
            # Line 1: Product variant name (RTL aligned)
            name_lbl = ctk.CTkLabel(card, text=item["variant_name"], font=FA_SM, text_color="#ffffff", anchor="e", justify="right")
            name_lbl.pack(fill="x", padx=10, pady=(6, 2))
            
            # Line 2: Price and Qty Controls
            controls_row = ctk.CTkFrame(card, fg_color="transparent", height=32)
            controls_row.pack(fill="x", padx=10, pady=(2, 6))
            
            # Price on the left
            line_tot = item["price"] * item["qty"]
            price_lbl = ctk.CTkLabel(controls_row, text=f"{line_tot:.0f} ج.م", font=("Cairo", 11, "bold"), text_color=GOLD)
            price_lbl.pack(side="left")
            
            # Qty Controls on the right
            # We fetch max stock dynamically
            conn = get_db(); c = conn.cursor()
            c.execute("SELECT stock, size, color FROM pos_product_variants WHERE id=?", (vid,))
            v_row = c.fetchone()
            max_stock = v_row["stock"] if v_row else 9999
            size, color = (v_row["size"], v_row["color"]) if v_row else ("", "")
            conn.close()
            
            # Plus button
            btn_add = ctk.CTkButton(controls_row, text="+", font=FA_SM, width=26, height=26, fg_color="#004400", hover_color="#006600", text_color="#fff")
            btn_add.configure(command=lambda v=vid, prod={"id": item["product_id"], "name": item["name"], "selling_price": item["price"], "cost_price": item["cost_price"]}, var={"id": vid, "size": size, "color": color, "stock": max_stock}: self._add_to_cart(var, prod))
            btn_add.pack(side="right", padx=2)
            
            # Qty Label
            qty_lbl = ctk.CTkLabel(controls_row, text=str(item["qty"]), font=FA_SM, text_color="#ffffff", width=20)
            qty_lbl.pack(side="right", padx=4)
            
            # Minus button
            btn_sub = ctk.CTkButton(controls_row, text="−", font=FA_SM, width=26, height=26, fg_color="#440000", hover_color="#660000", text_color="#fff", command=lambda v=vid: self._remove_from_cart(v, 1))
            btn_sub.pack(side="right", padx=2)

    def _recalculate_totals(self):
        subtotal = sum(it["price"] * it["qty"] for it in self.cart_items.values())
        
        # Apply package automatic discount if member selected
        auto_disc = 0.0
        if self.selected_member:
            pkg_id = self.selected_member["package_id"]
            discount_pct = self.pos_discount_pct_by_pkg.get(pkg_id, 0.0)
            if discount_pct > 0.0:
                auto_disc = subtotal * (discount_pct / 100.0)
                
        # Coupon discount or manual override discount
        manual_disc = 0.0
        try:
            val = self.disc_ent.get().strip()
            if val:
                manual_disc = float(val)
        except ValueError:
            pass
            
        discount = max(auto_disc + manual_disc, 0.0)
        
        # Loyalty points redemption values
        loyalty_discount = 0.0
        if self.loyalty_var.get() and self.selected_member:
            pts = self.selected_member["loyalty_points"] or 0
            loyalty_discount = pts * self.point_value
            
        total = max(subtotal - discount - loyalty_discount, 0.0)
        
        # Update UI labels
        if auto_disc > 0:
            self.total_lbl.configure(text=f"الصافي: {total:.0f} ج.م (خصم اشتراك: {auto_disc:.0f})")
        else:
            self.total_lbl.configure(text=f"الإجمالي: {total:.0f} ج.م")

    def _on_product_search(self, event=None):
        self.search_query = self.prod_search_ent.get().strip()
        self._load_products_grid()

    def _on_direct_scan(self, event=None):
        raw = self.tab_scan_entry.get().strip()
        self.tab_scan_entry.delete(0, "end")
        if not raw:
            return
            
        conn = get_db(); c = conn.cursor()
        
        # 1. Try matching member card code
        c.execute("SELECT * FROM members WHERE UPPER(card_code) = ?", (raw.upper(),))
        m_row = c.fetchone()
        if m_row:
            # Bind member to cart
            self.selected_member = dict(m_row)
            self._update_member_ui()
            conn.close()
            return
            
        # 2. Try matching variant barcode
        c.execute("""
            SELECT v.id, v.product_id, v.size, v.color, v.stock, p.name, p.selling_price, p.cost_price
            FROM pos_product_variants v
            JOIN pos_products p ON v.product_id = p.id
            WHERE v.barcode = ?
        """, (raw,))
        v_row = c.fetchone()
        if v_row:
            var = {"id": v_row["id"], "product_id": v_row["product_id"], "size": v_row["size"], "color": v_row["color"], "stock": v_row["stock"]}
            prod = {"id": v_row["product_id"], "name": v_row["name"], "selling_price": v_row["selling_price"], "cost_price": v_row["cost_price"]}
            self._add_to_cart(var, prod)
            conn.close()
            return
            
        # 3. Fallback: match by member ID
        if raw.isdigit():
            c.execute("SELECT * FROM members WHERE id = ?", (int(raw),))
            m_row = c.fetchone()
            if m_row:
                self.selected_member = dict(m_row)
                self._update_member_ui()
                conn.close()
                return
                
        messagebox.showwarning("تحذير", f"لم يتم العثور على مشترك أو منتج بالرمز: {raw}")
        conn.close()

    def _load_members_combo_values(self):
        pass

    def _on_member_search_typing(self, event=None):
        query = self.memb_search_ent.get().strip()
        
        # Clear previous suggestions
        for w in self.memb_search_results.winfo_children():
            w.destroy()
            
        if not query or len(query) < 2:
            self.memb_search_results.grid_remove()
            return
            
        conn = get_db(); c = conn.cursor()
        c.execute("""
            SELECT id, name, mobile, package_id, loyalty_points 
            FROM members 
            WHERE name LIKE ? OR mobile LIKE ? OR id = ?
            LIMIT 5
        """, (f"%{query}%", f"%{query}%", query if query.isdigit() else -1))
        matches = [dict(r) for r in c.fetchall()]
        conn.close()
        
        if not matches:
            lbl = ctk.CTkLabel(self.memb_search_results, text="لا توجد نتائج مطابقة", font=FA_SM, text_color=TEXT_DIM)
            lbl.pack(pady=10)
        else:
            for m in matches:
                btn_text = f"#{m['id']} - {m['name']} ({m['mobile'] or 'بلا هاتف'})"
                btn = ctk.CTkButton(
                    self.memb_search_results, 
                    text=btn_text, 
                    font=FA_SM, 
                    height=28, 
                    fg_color="transparent", 
                    hover_color="#1a4a0a", 
                    text_color="#ffffff", 
                    anchor="e",
                    command=lambda mem=m: self._select_member_from_search(mem)
                )
                btn.pack(fill="x", pady=2, padx=4)
                
        self.memb_search_results.grid(row=2, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 6))

    def _select_member_from_search(self, member):
        mid = member["id"]
        # Reload full details including loyalty points
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT * FROM members WHERE id=?", (mid,))
        self.selected_member = dict(c.fetchone())
        conn.close()
        
        # Hide suggestions and clear search entry
        self.memb_search_results.grid_remove()
        self.memb_search_ent.delete(0, "end")
        self.memb_search_ent.insert(0, self.selected_member["name"])
        
        self._update_member_ui()

    def _clear_member_selection(self):
        self.selected_member = None
        self.memb_search_results.grid_remove()
        self.memb_search_ent.delete(0, "end")
        self._update_member_ui()

    def _update_member_ui(self):
        if self.selected_member:
            m = self.selected_member
            pts = m["loyalty_points"] or 0
            val_pts = pts * self.point_value
            
            if self.loyalty_enabled:
                self.memb_status_lbl.configure(text=f"👤 عضو: {m['name']} | نقاط الولاء: {pts} ({val_pts:.0f} ج.م)", text_color=NEON)
                self.loyalty_chk.pack(fill="x", pady=4, anchor="e")
                if pts > 0:
                    self.loyalty_chk.configure(state="normal", text=f"استرداد نقاط الولاء (بقيمة {val_pts:.0f} ج.م)")
                else:
                    self.loyalty_chk.configure(state="disabled", text="استرداد نقاط الولاء (المتاح: 0)")
            else:
                self.memb_status_lbl.configure(text=f"👤 عضو: {m['name']}", text_color=NEON)
                self.loyalty_chk.pack_forget()
                self.loyalty_var.set(False)
        else:
            self.memb_status_lbl.configure(text="👤 عميل زائر (نقدي)", text_color=TEXT_DIM)
            self.loyalty_chk.pack_forget()
            self.loyalty_var.set(False)
            
        self._recalculate_totals()

    def _on_discount_changed(self, event=None):
        self._recalculate_totals()

    def _on_discount_unlock(self):
        def on_granted():
            messagebox.showinfo("صلاحية مقبولة", "تم فك قفل الخصم للمشرف")
            
        # Requests supervisor passcode override
        require_permission(self.app, "can_edit_renewal_amount", on_granted, parent=self.parent)

    def _on_loyalty_toggle(self):
        self._recalculate_totals()

    def _on_payment_method_changed(self, value):
        if value == "دفع تقسيم":
            # Expand split inputs
            self.split_frame.pack(fill="x", pady=4, after=self.pm_row)
            self.split_cash_ent.grid(row=0, column=0, padx=2, pady=4)
            self.split_insta_ent.grid(row=0, column=1, padx=2, pady=4)
            self.split_visa_ent.grid(row=0, column=2, padx=2, pady=4)
            self.split_frame.configure(height=45)
            self.split_frame_open = True
        else:
            # Hide split inputs
            self.split_frame.pack_forget()
            self.split_frame_open = False
        self._recalculate_totals()

    def _build_split_payment_inputs(self):
        # Config columns
        self.split_frame.grid_columnconfigure((0, 1, 2), weight=1)
        self.split_frame.grid_rowconfigure(0, weight=1)

    def _checkout(self):
        if not self.cart_items:
            messagebox.showwarning("تنبيه", "السلة فارغة")
            return
            
        member_id = self.selected_member["id"] if self.selected_member else None
        customer_name = self.selected_member["name"] if self.selected_member else "عميل نقدي"
        payment_method = self.pm_combo.get()
        
        # Calculate discount
        manual_disc = 0.0
        try:
            val = self.disc_ent.get().strip()
            if val: manual_disc = float(val)
        except ValueError:
            pass
            
        # Loyalty points redeemed
        points_redeemed = 0
        if self.loyalty_var.get() and self.selected_member:
            points_redeemed = self.selected_member["loyalty_points"] or 0
            
        # Parse split details
        split_details = None
        if payment_method == "دفع تقسيم":
            try:
                cash = float(self.split_cash_ent.get().strip() or 0.0)
                insta = float(self.split_insta_ent.get().strip() or 0.0)
                visa = float(self.split_visa_ent.get().strip() or 0.0)
                split_details = {"كاش": cash, "انستا": insta, "فيزا": visa}
                
                # Check match totals
                subtotal = sum(it["price"] * it["qty"] for it in self.cart_items.values())
                # Apply discounts
                auto_disc = 0.0
                if self.selected_member:
                    pkg_id = self.selected_member["package_id"]
                    discount_pct = self.pos_discount_pct_by_pkg.get(pkg_id, 0.0)
                    auto_disc = subtotal * (discount_pct / 100.0)
                
                loy_val = points_redeemed * self.point_value
                total_needed = max(subtotal - auto_disc - manual_disc - loy_val, 0.0)
                
                if abs(sum(split_details.values()) - total_needed) > 1.0:
                    messagebox.showerror("خطأ في المبالغ", f"إجمالي التقسيم ({sum(split_details.values()):.0f}) لا يساوي الإجمالي المطلوب ({total_needed:.0f})")
                    return
            except ValueError:
                messagebox.showerror("خطأ في المبالغ", "أدخل مبالغ صحيحة في تقسيم الدفع")
                return

        # Prepare cart payload
        cart_payload = []
        for vid, it in self.cart_items.items():
            cart_payload.append({
                "product_id": it["product_id"],
                "variant_id": vid,
                "qty": it["qty"],
                "unit_price": it["price"]
            })

        # Run checkout business transaction in model
        success, res = self.app.create_pos_order(
            member_id=member_id,
            customer_name=customer_name,
            cart_items=cart_payload,
            payment_method=payment_method,
            discount=manual_disc,
            split_details=split_details,
            points_redeemed=points_redeemed
        )
        
        if success:
            order_id = res["order_id"]
            total_price = res["total"]
            
            # Print receipt
            self._print_pos_receipt(order_id)
            
            # Send WhatsApp confirmation if member selected
            if self.selected_member and self.selected_member["mobile"]:
                self._send_pos_whatsapp(order_id)
                
            messagebox.showinfo("✅ تم بنجاح", f"تم تسجيل المبيعات بنجاح. الفاتورة #{order_id}\nالقيمة المدفوعة: {total_price:.0f} ج.م")
            self._clear_cart()
            self._load_products_grid()
            if self.selected_member:
                # Reload points
                conn = get_db(); c = conn.cursor()
                c.execute("SELECT * FROM members WHERE id=?", (self.selected_member["id"],))
                self.selected_member = dict(c.fetchone())
                conn.close()
                self._update_member_ui()
        else:
            messagebox.showerror("خطأ", res)

    def _clear_cart(self):
        self.cart_items.clear()
        self.disc_ent.delete(0, "end")
        self.disc_ent.insert(0, "0")
        self.loyalty_var.set(False)
        self.split_cash_ent.delete(0, "end")
        self.split_insta_ent.delete(0, "end")
        self.split_visa_ent.delete(0, "end")
        self._render_cart()
        self._recalculate_totals()

    def _print_pos_receipt(self, order_id):
        try:
            from receipt import ReceiptPrinter
            order, items = self.app.get_pos_order_details(order_id)
            
            items_list = []
            for it in items:
                desc = f"{it['product_name']} ({it['size']}/{it['color']})"
                items_list.append({
                    "name": desc,
                    "qty": it["qty"],
                    "total": it["line_total"]
                })
                
            receipt_data = {
                "title": "إيصال مبيعات POS",
                "member_name": order["customer_name"] if order["member_id"] else "عميل نقدي",
                "items": items_list,
                "details": [
                    {"label": "المجموع الفرعي", "value": f"{order['subtotal']:.0f} ج.م"},
                    {"label": "الخصم المطبق", "value": f"{order['discount']:.0f} ج.م"},
                    {"label": "إجمالي الفاتورة", "value": f"{order['total']:.0f} ج.م"},
                    {"label": "طريقة الدفع", "value": order["payment_method"]}
                ]
            }
            ReceiptPrinter.print_receipt(receipt_data)
        except Exception:
            pass

    def _send_pos_whatsapp(self, order_id):
        order, items = self.app.get_pos_order_details(order_id)
        if not order["member_id"]: return
        
        # Build text message in Arabic
        msg = f"مرحباً {order['customer_name']}\nتم تسجيل عملية شراء من الجيم بنجاح:\n"
        for it in items:
            desc = f"- {it['product_name']} ({it['size']}/{it['color']}) × {it['qty']}\n"
            msg += desc
            
        msg += f"\nالقيمة الإجمالية: {order['total']:.0f} ج.م\nطريقة الدفع: {order['payment_method']}\nشكراً لزيارتك!"
        
        # Send asynchronously
        try:
            conn = get_db(); c = conn.cursor()
            c.execute("SELECT mobile FROM members WHERE id = ?", (order["member_id"],))
            row = c.fetchone()
            conn.close()
            if row and row[0]:
                threading.Thread(target=send_whatsapp, args=(row[0], msg), daemon=True).start()
        except Exception:
            pass

    # ── TAB 2: PRODUCTS & VARIANTS MANAGEMENT ─────────────────────────────────
    def _init_products_tab(self, tab):
        tab.grid_columnconfigure(0, weight=2) # Treeview
        tab.grid_columnconfigure(1, weight=1) # Side form
        tab.grid_rowconfigure(0, weight=1)
        
        # Left Panel (Products list treeview)
        left = ctk.CTkFrame(tab, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=1)
        left.grid_rowconfigure(1, weight=0) # Categories crud area
        
        cols = ("التكلفة", "سعر البيع", "المخزون الإجمالي", "الفئة", "الاسم", "الرمز ID")
        tree_fr = ctk.CTkFrame(left, fg_color=BG_PANEL, corner_radius=12)
        tree_fr.grid(row=0, column=0, sticky="nsew", pady=(0, 6))
        
        self.prod_tree = ttk.Treeview(tree_fr, columns=cols, show="headings", style="Mem.Treeview")
        for col in cols:
            self.prod_tree.heading(col, text=col)
            self.prod_tree.column(col, width=80, anchor="center")
        self.prod_tree.pack(fill="both", expand=True, side="right")
        self.prod_tree.bind("<<TreeviewSelect>>", self._on_product_row_selected)
        
        # Category CRUD row at bottom left
        cat_crud = ctk.CTkFrame(left, fg_color=BG_CARD, corner_radius=10, border_width=1, border_color=BORDER)
        cat_crud.grid(row=1, column=0, sticky="ew")
        
        ctk.CTkLabel(cat_crud, text="➕ فئة جديدة:", font=FA_SM, text_color=CYAN).pack(side="right", padx=10, pady=8)
        self.cat_new_ent = ctk.CTkEntry(cat_crud, placeholder_text="اسم الفئة", font=FA_SM, justify="right", width=120, height=28)
        self.cat_new_ent.pack(side="right", padx=6)
        
        ctk.CTkButton(cat_crud, text="حفظ فئة", font=FA_SM, width=70, height=28, fg_color=NEON_DIM, text_color="#000", hover_color="#256b0a", command=self._add_category).pack(side="right", padx=6)
        
        # Delete category combobox
        self.cat_del_combo = ctk.CTkComboBox(cat_crud, values=[], font=FA_SM, height=28, width=120, justify="right", state="readonly")
        self.cat_del_combo.pack(side="left", padx=6, pady=8)
        
        ctk.CTkButton(cat_crud, text="حذف فئة", font=FA_SM, width=70, height=28, fg_color=RED_DIM, text_color="#fff", hover_color="#5a0a0a", command=self._delete_category).pack(side="left", padx=6)
        
        # Right Panel (Product Form + Variant details)
        self.right_tabview = ctk.CTkTabview(tab, fg_color=BG_CARD, corner_radius=14,
                                            segmented_button_fg_color=BG_PANEL,
                                            segmented_button_selected_color=NEON_DIM,
                                            segmented_button_selected_hover_color=NEON,
                                            segmented_button_unselected_color=BG_CARD,
                                            text_color="#ffffff")
        self.right_tabview.grid(row=0, column=1, sticky="nsew")
        
        self.right_tabview.add("📝 المنتج")
        self.right_tabview.add("👕 المتغيرات والمقاسات")
        
        self._init_product_crud_subtab(self.right_tabview.tab("📝 المنتج"))
        self._init_variants_subtab(self.right_tabview.tab("👕 المتغيرات والمقاسات"))
        
        self._load_products_tree()
        self._reload_cat_crud_combos()

    def _init_product_crud_subtab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        
        # Form inputs
        self.prod_id_var = ctk.StringVar(value="")
        
        self.prod_name_ent = ctk.CTkEntry(tab, placeholder_text="اسم المنتج الرياضي", justify="right", font=FA_SM, height=34)
        self.prod_name_ent.pack(fill="x", padx=10, pady=4)
        
        self.prod_desc_ent = ctk.CTkEntry(tab, placeholder_text="وصف المنتج (اختياري)", justify="right", font=FA_SM, height=34)
        self.prod_desc_ent.pack(fill="x", padx=10, pady=4)
        
        self.prod_cat_combo = ctk.CTkComboBox(tab, values=[], font=FA_SM, height=34, justify="right", state="readonly")
        self.prod_cat_combo.pack(fill="x", padx=10, pady=4)
        
        price_row = ctk.CTkFrame(tab, fg_color="transparent")
        price_row.pack(fill="x", padx=10, pady=4)
        price_row.columnconfigure((0, 1), weight=1)
        
        self.prod_cost_ent = ctk.CTkEntry(price_row, placeholder_text="سعر التكلفة", justify="center", font=FA_SM, height=34)
        self.prod_cost_ent.grid(row=0, column=0, padx=(0, 4), sticky="ew")
        
        self.prod_sell_ent = ctk.CTkEntry(price_row, placeholder_text="سعر البيع", justify="center", font=FA_SM, height=34)
        self.prod_sell_ent.grid(row=0, column=1, padx=(4, 0), sticky="ew")
        
        self.prod_active_var = ctk.BooleanVar(value=True)
        self.prod_active_chk = ctk.CTkCheckBox(tab, text="المنتج نشط ومتاح للبيع بالـ POS", variable=self.prod_active_var, font=FA_SM, fg_color=NEON_DIM, text_color=TEXT_DIM)
        self.prod_active_chk.pack(fill="x", padx=14, pady=8, anchor="e")
        
        # Action buttons
        btn_fr = ctk.CTkFrame(tab, fg_color="transparent")
        btn_fr.pack(fill="x", padx=10, pady=12)
        btn_fr.columnconfigure((0, 1), weight=1)
        
        ctk.CTkButton(btn_fr, text="💾 حفظ المنتج", font=FA, fg_color=NEON_DIM, text_color="#000", hover_color="#256b0a", height=38, command=self._save_product).grid(row=0, column=0, padx=(0, 4), sticky="ew")
        ctk.CTkButton(btn_fr, text="🗑 حذف منتج", font=FA_SM, fg_color="transparent", border_width=1, border_color=RED_DIM, text_color=RED, hover_color=RED_DIM, height=38, command=self._delete_product).grid(row=0, column=1, padx=(4, 0), sticky="ew")
        
        ctk.CTkButton(tab, text="🆕 تفريغ الحقول لمنتج جديد", font=FA_SM, fg_color="#121226", hover_color="#2a2a3a", text_color=CYAN, height=32, command=self._clear_product_fields).pack(fill="x", padx=10, pady=4)

    def _init_variants_subtab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(0, weight=1) # List
        tab.grid_rowconfigure(1, weight=0) # Add form
        
        # List of variants inside selected product
        var_list_fr = ctk.CTkScrollableFrame(tab, fg_color=BG_PANEL, corner_radius=10, height=180)
        var_list_fr.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
        self.var_list_scroll = var_list_fr
        
        # Add new variant form
        add_var_fr = ctk.CTkFrame(tab, fg_color="transparent")
        add_var_fr.grid(row=1, column=0, sticky="ew", padx=6, pady=6)
        
        ctk.CTkLabel(add_var_fr, text="➕ إضافة مقاس / لون للمنتج:", font=FA_SM, text_color=CYAN).pack(anchor="e", pady=2)
        
        row1 = ctk.CTkFrame(add_var_fr, fg_color="transparent")
        row1.pack(fill="x", pady=2)
        row1.columnconfigure((0, 1), weight=1)
        
        self.var_size_ent = ctk.CTkEntry(row1, placeholder_text="المقاس (M, L, XL...)", justify="center", font=FA_SM, height=28)
        self.var_size_ent.grid(row=0, column=0, padx=(0, 2), sticky="ew")
        
        self.var_color_ent = ctk.CTkEntry(row1, placeholder_text="اللون (أحمر، أسود...)", justify="center", font=FA_SM, height=28)
        self.var_color_ent.grid(row=0, column=1, padx=(2, 0), sticky="ew")
        
        row2 = ctk.CTkFrame(add_var_fr, fg_color="transparent")
        row2.pack(fill="x", pady=2)
        row2.columnconfigure((0, 1), weight=1)
        
        self.var_barcode_ent = ctk.CTkEntry(row2, placeholder_text="باركود المتغير (سكانر)", justify="center", font=FA_SM, height=28)
        self.var_barcode_ent.grid(row=0, column=0, padx=(0, 2), sticky="ew")
        
        self.var_stock_ent = ctk.CTkEntry(row2, placeholder_text="الكمية الابتدائية", justify="center", font=FA_SM, height=28)
        self.var_stock_ent.grid(row=0, column=1, padx=(2, 0), sticky="ew")
        
        ctk.CTkButton(add_var_fr, text="➕ حفظ المتغير", font=FA_SM, fg_color=NEON_DIM, text_color="#000", hover_color="#256b0a", height=32, command=self._add_variant).pack(fill="x", pady=6)

    def _load_products_tree(self):
        # Clear tree
        for row in self.prod_tree.get_children():
            self.prod_tree.delete(row)
            
        products = self.app.get_pos_products(active_only=False)
        for p in products:
            self.prod_tree.insert("", "end", values=(
                f"{p['cost_price']:.0f} ج.م",
                f"{p['selling_price']:.0f} ج.م",
                f"{p['total_stock']} قطعة",
                p["category_name"] or "عام",
                p["name"],
                p["id"]
            ))

    def _reload_cat_crud_combos(self):
        cats = self.app.get_pos_categories()
        # Dropdowns mapping
        cat_names = [c["name"] for c in cats]
        
        self.cat_del_combo.configure(values=cat_names)
        self.prod_cat_combo.configure(values=cat_names)
        
        # Populate default values
        if cat_names:
            self.cat_del_combo.set(cat_names[0])
            self.prod_cat_combo.set(cat_names[0])

    def _add_category(self):
        name = self.cat_new_ent.get().strip()
        if not name: return
        
        def proceed():
            ok, msg = self.app.add_pos_category(name)
            if ok:
                self.cat_new_ent.delete(0, "end")
                self._reload_cat_crud_combos()
                self._load_categories_buttons()
                messagebox.showinfo("✅", msg)
            else:
                messagebox.showerror("خطأ", msg)
        require_permission(self.app, "can_edit_packages", proceed)

    def _delete_category(self):
        name = self.cat_del_combo.get()
        if not name: return
        
        def proceed():
            # Get cat id
            conn = get_db(); c = conn.cursor()
            c.execute("SELECT id FROM pos_categories WHERE name=?", (name,))
            row = c.fetchone()
            conn.close()
            if not row: return
            
            ok, msg = self.app.delete_pos_category(row["id"])
            if ok:
                self._reload_cat_crud_combos()
                self._load_categories_buttons()
                messagebox.showinfo("✅", msg)
            else:
                messagebox.showerror("خطأ", msg)
        require_permission(self.app, "can_edit_packages", proceed)

    def _on_product_row_selected(self, event=None):
        sel = self.prod_tree.selection()
        if not sel: return
        vals = self.prod_tree.item(sel[0], "values")
        prod_id = int(vals[5])
        
        # Fetch full details
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT * FROM pos_products WHERE id = ?", (prod_id,))
        p = c.fetchone()
        
        c.execute("SELECT name FROM pos_categories WHERE id = ?", (p["category_id"],))
        cat_row = c.fetchone()
        cat_name = cat_row["name"] if cat_row else "عام"
        conn.close()
        
        # Populate fields
        self.prod_id_var.set(str(p["id"]))
        self.prod_name_ent.delete(0, "end")
        self.prod_name_ent.insert(0, p["name"])
        
        self.prod_desc_ent.delete(0, "end")
        self.prod_desc_ent.insert(0, p["description"] or "")
        
        self.prod_cost_ent.delete(0, "end")
        self.prod_cost_ent.insert(0, f"{p['cost_price']:.0f}")
        
        self.prod_sell_ent.delete(0, "end")
        self.prod_sell_ent.insert(0, f"{p['selling_price']:.0f}")
        
        self.prod_cat_combo.set(cat_name)
        self.prod_active_var.set(bool(p["active"]))
        
        # Load variants list
        self._load_variants_list(prod_id)

    def _clear_product_fields(self):
        self.prod_id_var.set("")
        for ent in (self.prod_name_ent, self.prod_desc_ent, self.prod_cost_ent, self.prod_sell_ent):
            ent.delete(0, "end")
        self.prod_active_var.set(True)
        # Clear var list
        for w in self.var_list_scroll.winfo_children(): w.destroy()
        # Switch tab to product info and set focus
        self.right_tabview.set("📝 المنتج")
        self.prod_name_ent.focus_set()

    def _save_product(self):
        def proceed():
            prod_id_str = self.prod_id_var.get().strip()
            name = self.prod_name_ent.get().strip()
            desc = self.prod_desc_ent.get().strip()
            cat_name = self.prod_cat_combo.get()
            cost = self.prod_cost_ent.get().strip()
            sell = self.prod_sell_ent.get().strip()
            active = 1 if self.prod_active_var.get() else 0
            
            # Find category id
            conn = get_db(); c = conn.cursor()
            c.execute("SELECT id FROM pos_categories WHERE name=?", (cat_name,))
            cat_row = c.fetchone()
            conn.close()
            category_id = cat_row["id"] if cat_row else None
            
            if prod_id_str:
                # Update
                ok, msg = self.app.update_pos_product(int(prod_id_str), name, desc, category_id, cost, sell, active=active)
                if ok:
                    messagebox.showinfo("✅", "تم تحديث المنتج بنجاح")
                    self._load_products_tree()
                    self._load_products_grid()
                else:
                    messagebox.showerror("خطأ", msg)
            else:
                # Insert
                ok, res = self.app.add_pos_product(name, desc, category_id, cost, sell)
                if ok:
                    new_id = res
                    # Auto-add default variant Standard/Standard
                    self.app.add_pos_variant(new_id, "Standard", "Standard", None, 0)
                    messagebox.showinfo("✅", "تم إضافة المنتج بنجاح وتوليد متغير قياسي")
                    self._clear_product_fields()
                    self._load_products_tree()
                    self._load_products_grid()
                else:
                    messagebox.showerror("خطأ", res)
                    
        require_permission(self.app, "can_edit_packages", proceed)

    def _delete_product(self):
        prod_id_str = self.prod_id_var.get().strip()
        if not prod_id_str: return
        
        def proceed():
            if messagebox.askyesno("تأكيد الحذف", "هل تريد حذف أو أرشفة هذا المنتج نهائياً من الـ POS؟"):
                ok, msg = self.app.delete_pos_product(int(prod_id_str))
                messagebox.showinfo("💡 إشعار", msg)
                self._clear_product_fields()
                self._load_products_tree()
                self._load_products_grid()
        require_permission(self.app, "can_edit_packages", proceed)

    def _load_variants_list(self, product_id):
        for w in self.var_list_scroll.winfo_children(): w.destroy()
        
        variants = self.app.get_pos_variants(product_id)
        if not variants:
            ctk.CTkLabel(self.var_list_scroll, text="لا توجد مقاسات مسجلة", font=FA_SM, text_color=TEXT_DIM).pack(pady=10)
            return
            
        for var in variants:
            vid = var["id"]
            row = ctk.CTkFrame(self.var_list_scroll, fg_color=BG_CARD, corner_radius=6, border_width=1, border_color=BORDER)
            row.pack(fill="x", pady=2)
            
            # Delete button
            ctk.CTkButton(row, text="🗑", font=FA_SM, width=30, height=26, fg_color="transparent", text_color=RED, hover_color=RED_DIM, command=lambda v=vid: self._delete_variant(v)).pack(side="left", padx=4)
            
            # Stock adjustment spin
            spin_fr = ctk.CTkFrame(row, fg_color="transparent")
            spin_fr.pack(side="left", padx=6)
            
            ent_stock = ctk.CTkEntry(spin_fr, width=45, height=26, justify="center", font=FA_SM)
            ent_stock.insert(0, str(var["stock"]))
            ent_stock.pack(side="left")
            
            # Save button for stock adjustment
            ctk.CTkButton(spin_fr, text="💾", font=FA_SM, width=26, height=26, fg_color=NEON_DIM, text_color="#000", hover_color="#256b0a", command=lambda v=vid, e=ent_stock: self._update_variant_stock(v, e.get())).pack(side="left", padx=2)
            
            # Barcode
            barcode = var["barcode"] or "بلا باركود"
            ctk.CTkLabel(row, text=f"📷 {barcode}", font=FA_SM, text_color=TEXT_DIM).pack(side="left", padx=8)
            
            # Size & Color
            desc = f"{var['size']} / {var['color']}"
            ctk.CTkLabel(row, text=desc, font=FA_SM, text_color="#fff", anchor="e").pack(side="right", padx=10, fill="x", expand=True)

    def _update_variant_stock(self, variant_id, new_stock):
        success, msg = self.app.update_pos_variant_stock(variant_id, new_stock)
        if success:
            messagebox.showinfo("✅", "تم تحديث كمية المتغير بنجاح")
            prod_id = int(self.prod_id_var.get())
            self._load_variants_list(prod_id)
            self._load_products_tree()
            self._load_products_grid()
        else:
            messagebox.showerror("خطأ", msg)

    def _add_variant(self):
        prod_id_str = self.prod_id_var.get().strip()
        if not prod_id_str:
            messagebox.showwarning("تنبيه", "يرجى تحديد منتج أولاً")
            return
            
        sizes_raw = self.var_size_ent.get().strip()
        colors_raw = self.var_color_ent.get().strip()
        barcode = self.var_barcode_ent.get().strip()
        stock = self.var_stock_ent.get().strip() or "0"
        
        import re
        sizes = [s.strip() for s in re.split(r'[,/،-]', sizes_raw) if s.strip()] if sizes_raw else ["Standard"]
        colors = [c.strip() for c in re.split(r'[,/،-]', colors_raw) if c.strip()] if colors_raw else ["Standard"]
        
        success_count = 0
        last_error = ""
        
        # Only assign barcode to single item, or the first item to avoid uniqueness constraint crashes
        use_barcode = (len(sizes) == 1 and len(colors) == 1)
        
        for idx_s, size in enumerate(sizes):
            for idx_c, color in enumerate(colors):
                bc = barcode if (use_barcode or (idx_s == 0 and idx_c == 0)) else ""
                ok, res = self.app.add_pos_variant(int(prod_id_str), size, color, bc, stock)
                if ok:
                    success_count += 1
                else:
                    last_error = res
                    
        if success_count > 0:
            messagebox.showinfo("✅", f"تم إضافة {success_count} متغير(ات) بنجاح.")
            self.var_size_ent.delete(0, "end")
            self.var_color_ent.delete(0, "end")
            self.var_barcode_ent.delete(0, "end")
            self.var_stock_ent.delete(0, "end")
            self._load_variants_list(int(prod_id_str))
            self._load_products_tree()
            self._load_products_grid()
        else:
            messagebox.showerror("خطأ", last_error or "فشلت إضافة المتغيرات")

    def _delete_variant(self):
        pass # To prevent delete issues, wait permission is required
        
    def _delete_variant(self, variant_id):
        def proceed():
            if messagebox.askyesno("تأكيد الحذف", "هل تريد حذف هذا المتغير؟"):
                ok, msg = self.app.delete_pos_variant(variant_id)
                if ok:
                    messagebox.showinfo("✅", msg)
                    prod_id = int(self.prod_id_var.get())
                    self._load_variants_list(prod_id)
                    self._load_products_tree()
                    self._load_products_grid()
                else:
                    messagebox.showerror("خطأ", msg)
        require_permission(self.app, "can_edit_packages", proceed)

    # ── TAB 3: SALES HISTORY & RETURNS ────────────────────────────────────────
    def _init_sales_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(0, weight=0) # Filters
        tab.grid_rowconfigure(1, weight=1) # Treeview
        
        # Filters bar
        filt_fr = ctk.CTkFrame(tab, fg_color="transparent")
        filt_fr.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        
        ctk.CTkLabel(filt_fr, text="التاريخ (اليوم):", font=FA_SM, text_color=TEXT_DIM).pack(side="right", padx=4)
        self.sales_date_ent = ctk.CTkEntry(filt_fr, placeholder_text="YYYY-MM-DD", justify="center", font=FA_SM, width=100, height=30)
        self.sales_date_ent.pack(side="right", padx=6)
        self.sales_date_ent.insert(0, date.today().strftime("%Y-%m-%d"))
        
        ctk.CTkLabel(filt_fr, text="الموظف:", font=FA_SM, text_color=TEXT_DIM).pack(side="right", padx=4)
        self.sales_staff_combo = ctk.CTkComboBox(filt_fr, values=["الكل"], font=FA_SM, height=30, width=110, state="readonly")
        self.sales_staff_combo.set("الكل")
        self.sales_staff_combo.pack(side="right", padx=6)
        
        ctk.CTkLabel(filt_fr, text="الحالة:", font=FA_SM, text_color=TEXT_DIM).pack(side="right", padx=4)
        self.sales_status_combo = ctk.CTkComboBox(filt_fr, values=["الكل", "completed", "returned", "partially_returned"], font=FA_SM, height=30, width=120, state="readonly")
        self.sales_status_combo.set("الكل")
        self.sales_status_combo.pack(side="right", padx=6)
        
        ctk.CTkButton(filt_fr, text="🔍 عرض الفواتير", font=FA_SM, fg_color="#005b6e", hover_color="#007d99", width=90, height=30, command=self._load_sales_history).pack(side="right", padx=8)
        
        # Return action buttons
        self.return_wizard_btn = ctk.CTkButton(filt_fr, text="🔄 عمل مرتجع للفاتورة المحددة", font=FA_SM, fg_color=RED, hover_color="#5a0a0a", text_color="#fff", height=30, command=self._open_return_wizard)
        self.return_wizard_btn.pack(side="left", padx=10)
        
        # Treeview list
        cols = ("الحالة", "الموظف", "صافي الفاتورة", "الخصم", "المجموع", "طريقة الدفع", "المشتري", "رقم الفاتورة")
        tree_fr = ctk.CTkFrame(tab, fg_color=BG_PANEL, corner_radius=12)
        tree_fr.grid(row=1, column=0, sticky="nsew")
        
        self.sales_tree = ttk.Treeview(tree_fr, columns=cols, show="headings", style="Mem.Treeview")
        for col in cols:
            self.sales_tree.heading(col, text=col)
            self.sales_tree.column(col, width=90, anchor="center")
        self.sales_tree.pack(fill="both", expand=True)
        
        self._load_staff_filter_values()
        self._load_sales_history()

    def _load_staff_filter_values(self):
        staff = self.app.get_all_staff()
        self.sales_staff_combo.configure(values=["الكل"] + staff)

    def _load_sales_history(self):
        for row in self.sales_tree.get_children():
            self.sales_tree.delete(row)
            
        date_f = self.sales_date_ent.get().strip() or None
        staff_f = self.sales_staff_combo.get()
        status_f = self.sales_status_combo.get()
        
        orders = self.app.get_pos_orders(date_f=date_f, staff_f=staff_f, status_f=status_f)
        for o in orders:
            status_desc = "مدفوعة ✅" if o["status"] == "completed" else ("مرتجعة بالكامل 🔄" if o["status"] == "returned" else "مرتجعة جزئياً ⚠️")
            self.sales_tree.insert("", "end", values=(
                status_desc,
                o["staff_name"],
                f"{o['total']:.0f} ج.م",
                f"{o['discount']:.0f} ج.م",
                f"{o['subtotal']:.0f} ج.م",
                o["payment_method"],
                o["customer_name"],
                f"#{o['id']}"
            ))

    def _open_return_wizard(self):
        sel = self.sales_tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "يرجى تحديد فاتورة من الجدول أولاً")
            return
        vals = self.sales_tree.item(sel[0], "values")
        order_id = int(vals[7][1:]) # Strip '#'
        
        # Check order status
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT status FROM pos_orders WHERE id=?", (order_id,))
        status = c.fetchone()[0]
        conn.close()
        if status == "returned":
            messagebox.showwarning("تنبيه", "هذه الفاتورة مرتجعة بالكامل بالفعل")
            return
            
        # Open refund wizard dialog modal
        ReturnWizardDialog(self.parent, self.app, order_id, self._load_sales_history)

    # ── TAB 4: SETTINGS & LOYALTY ─────────────────────────────────────────────
    def _init_settings_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_columnconfigure(1, weight=1)
        tab.grid_rowconfigure(0, weight=1)
        
        # Left Panel (Loyalty points settings & Packages pos discount)
        left = ctk.CTkFrame(tab, fg_color=BG_PANEL, corner_radius=14, border_width=1, border_color=BORDER)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=6)
        
        ctk.CTkLabel(left, text="🛡 إعدادات نظام الولاء والخصومات", font=FA_LG, text_color=CYAN).pack(pady=10)
        
        # Loyalty system global toggle switch
        self.loy_enabled_sw = ctk.CTkSwitch(left, text="تفعيل نظام نقاط الولاء للمشتركين", font=FA_SM, text_color="#ffffff", progress_color=NEON, command=self._on_loyalty_switch_changed)
        self.loy_enabled_sw.pack(pady=4)
        if self.loyalty_enabled:
            self.loy_enabled_sw.select()
        else:
            self.loy_enabled_sw.deselect()
            
        # Point settings inputs
        pts_fr = ctk.CTkFrame(left, fg_color="transparent")
        pts_fr.pack(fill="x", padx=16, pady=4)
        
        ctk.CTkLabel(pts_fr, text="معدل كسب النقاط (لكل X جنيه):", font=FA_SM, text_color=TEXT_DIM).pack(side="right")
        self.pts_earn_ent = ctk.CTkEntry(pts_fr, placeholder_text="10", justify="center", font=FA_SM, width=60)
        self.pts_earn_ent.pack(side="right", padx=6)
        self.pts_earn_ent.insert(0, str(int(self.earn_rate)))
        
        ctk.CTkLabel(pts_fr, text="قيمة النقطة عند الاسترداد (بالجنيه):", font=FA_SM, text_color=TEXT_DIM).pack(side="right", padx=(20, 0))
        self.pts_val_ent = ctk.CTkEntry(pts_fr, placeholder_text="0.5", justify="center", font=FA_SM, width=60)
        self.pts_val_ent.pack(side="right", padx=6)
        self.pts_val_ent.insert(0, str(self.point_value))
        
        ctk.CTkButton(left, text="⚙ حفظ إعدادات الولاء", font=FA_SM, fg_color=NEON_DIM, text_color="#000", hover_color="#256b0a", height=32, command=self._save_loyalty_settings).pack(pady=8)
        
        # Packages pos discount editing
        ctk.CTkLabel(left, text="🏷 نسبة خصم الـ POS التلقائي حسب الباقة", font=FA, text_color=GOLD).pack(pady=(16, 6))
        
        pkg_scroll = ctk.CTkScrollableFrame(left, fg_color=BG_CARD, corner_radius=10, height=220)
        pkg_scroll.pack(fill="both", expand=True, padx=16, pady=6)
        self.pkg_discount_entries = {} # pkg_id: CTkEntry
        
        # Fetch package details
        packages = self.app.get_packages()
        for p in packages:
            pid = p["id"]
            p_row = ctk.CTkFrame(pkg_scroll, fg_color="transparent")
            p_row.pack(fill="x", pady=2)
            
            ctk.CTkLabel(p_row, text=f"% خصم", font=FA_SM, text_color=TEXT_DIM).pack(side="left")
            
            # Discount input
            ent = ctk.CTkEntry(p_row, width=50, height=26, justify="center", font=FA_SM)
            ent.insert(0, f"{self.pos_discount_pct_by_pkg.get(pid, 0.0):.0f}")
            ent.pack(side="left", padx=6)
            self.pkg_discount_entries[pid] = ent
            
            ctk.CTkLabel(p_row, text=p["name"], font=FA_SM, text_color="#ffffff", anchor="e").pack(side="right", fill="x", expand=True, padx=10)
            
        ctk.CTkButton(left, text="💾 حفظ خصومات الباقات", font=FA_SM, fg_color=NEON_DIM, text_color="#000", hover_color="#256b0a", height=32, command=self._save_package_discounts).pack(pady=10)

        # Right Panel (Coupons Management)
        right = ctk.CTkFrame(tab, fg_color=BG_PANEL, corner_radius=14, border_width=1, border_color=BORDER)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=6)
        
        ctk.CTkLabel(right, text="🎫 أكواد خصم الكوبونات (Coupons)", font=FA_LG, text_color=CYAN).pack(pady=10)
        
        # Coupons list treeview
        cols = ("تاريخ الصلاحية", "الحد الأدنى", "القيمة", "النوع", "الكود")
        tree_fr = ctk.CTkFrame(right, fg_color=BG_CARD, corner_radius=10)
        tree_fr.pack(fill="both", expand=True, padx=16, pady=4)
        
        self.coupon_tree = ttk.Treeview(tree_fr, columns=cols, show="headings", height=6, style="Mem.Treeview")
        for col in cols:
            self.coupon_tree.heading(col, text=col)
            self.coupon_tree.column(col, width=80, anchor="center")
        self.coupon_tree.pack(fill="both", expand=True)
        
        # Add Coupon form fields
        cpn_form = ctk.CTkFrame(right, fg_color="transparent")
        cpn_form.pack(fill="x", padx=16, pady=6)
        
        row1 = ctk.CTkFrame(cpn_form, fg_color="transparent")
        row1.pack(fill="x", pady=2)
        row1.columnconfigure((0, 1), weight=1)
        
        self.cpn_code_ent = ctk.CTkEntry(row1, placeholder_text="كود الخصم (e.g. SALE50)", justify="center", font=FA_SM, height=28)
        self.cpn_code_ent.grid(row=0, column=0, padx=(0, 2), sticky="ew")
        
        self.cpn_type_combo = ctk.CTkComboBox(row1, values=["percentage", "flat"], font=FA_SM, height=28, state="readonly")
        self.cpn_type_combo.set("percentage")
        self.cpn_type_combo.grid(row=0, column=1, padx=(2, 0), sticky="ew")
        
        row2 = ctk.CTkFrame(cpn_form, fg_color="transparent")
        row2.pack(fill="x", pady=2)
        row2.columnconfigure((0, 1), weight=1)
        
        self.cpn_val_ent = ctk.CTkEntry(row2, placeholder_text="قيمة الخصم", justify="center", font=FA_SM, height=28)
        self.cpn_val_ent.grid(row=0, column=0, padx=(0, 2), sticky="ew")
        
        self.cpn_min_ent = ctk.CTkEntry(row2, placeholder_text="الحد الأدنى للشراء", justify="center", font=FA_SM, height=28)
        self.cpn_min_ent.grid(row=0, column=1, padx=(2, 0), sticky="ew")
        
        self.cpn_expiry_ent = ctk.CTkEntry(cpn_form, placeholder_text="صلاحية الكوبون (YYYY-MM-DD)", justify="center", font=FA_SM, height=28)
        self.cpn_expiry_ent.pack(fill="x", pady=2)
        self.cpn_expiry_ent.insert(0, (date.today() + timedelta(days=30)).strftime("%Y-%m-%d"))
        
        btn_cpn_fr = ctk.CTkFrame(cpn_form, fg_color="transparent")
        btn_cpn_fr.pack(fill="x", pady=8)
        btn_cpn_fr.columnconfigure((0, 1), weight=1)
        
        ctk.CTkButton(btn_cpn_fr, text="➕ حفظ الكوبون", font=FA_SM, fg_color=NEON_DIM, text_color="#000", hover_color="#256b0a", height=32, command=self._save_coupon).grid(row=0, column=0, padx=(0, 2), sticky="ew")
        ctk.CTkButton(btn_cpn_fr, text="🗑 حذف كوبون", font=FA_SM, fg_color="transparent", border_width=1, border_color=RED_DIM, text_color=RED, hover_color=RED_DIM, height=32, command=self._delete_coupon).grid(row=0, column=1, padx=(2, 0), sticky="ew")
        
        self._load_coupons_tree()

    def _on_loyalty_switch_changed(self):
        self.loyalty_enabled = bool(self.loy_enabled_sw.get())
        self._update_member_ui()

    def _save_loyalty_settings(self):
        def proceed():
            earn = self.pts_earn_ent.get().strip()
            val = self.pts_val_ent.get().strip()
            if not earn or not val: return
            
            try:
                earn_val = float(earn)
                pt_val = float(val)
                if earn_val <= 0 or pt_val <= 0: raise ValueError
            except ValueError:
                messagebox.showerror("خطأ", "القيم المدخلة يجب أن تكون أرقاماً موجبة")
                return
                
            from database import set_setting
            set_setting("pos_points_earn_rate", str(earn_val))
            set_setting("pos_point_redeem_value", str(pt_val))
            set_setting("pos_loyalty_enabled", "1" if self.loy_enabled_sw.get() else "0")
            
            self._load_pos_configurations()
            self._update_member_ui()
            messagebox.showinfo("✅", "تم حفظ إعدادات نظام الولاء بنجاح")
            
        require_permission(self.app, "can_manage_staff", proceed)

    def _save_package_discounts(self):
        def proceed():
            conn = get_db(); c = conn.cursor()
            try:
                c.execute("BEGIN IMMEDIATE")
                for pid, ent in self.pkg_discount_entries.items():
                    val = ent.get().strip() or "0"
                    pct = float(val)
                    if pct < 0 or pct > 100:
                        raise Exception("النسبة المئوية للخصم يجب أن تكون بين 0 و 100")
                    c.execute("UPDATE packages SET pos_discount_pct = ? WHERE id = ?", (pct, pid))
                conn.commit()
                self._load_pos_configurations()
                messagebox.showinfo("✅", "تم حفظ نسب خصم الباقات بنجاح")
            except Exception as e:
                conn.rollback()
                messagebox.showerror("خطأ", str(e))
            finally:
                conn.close()
                
        require_permission(self.app, "can_edit_packages", proceed)

    def _load_coupons_tree(self):
        for row in self.coupon_tree.get_children():
            self.coupon_tree.delete(row)
            
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT code, type, value, min_order_amount, active_until FROM pos_coupons")
        for row in c.fetchall():
            self.coupon_tree.insert("", "end", values=(
                row["active_until"] or "بلا انتهاء",
                f"{row['min_order_amount']:.0f} ج.م",
                f"{row['value']:.0f}" + ("%" if row["type"] == "percentage" else " ج.م"),
                row["type"],
                row["code"]
            ))
        conn.close()

    def _save_coupon(self):
        def proceed():
            code = self.cpn_code_ent.get().strip().upper()
            c_type = self.cpn_type_combo.get()
            val = self.cpn_val_ent.get().strip()
            min_amt = self.cpn_min_ent.get().strip() or "0"
            exp = self.cpn_expiry_ent.get().strip()
            
            if not code or not val: return
            try:
                val_num = float(val)
                min_num = float(min_amt)
                if val_num <= 0 or min_num < 0: raise ValueError
            except ValueError:
                messagebox.showerror("خطأ", "القيم المدخلة يجب أن تكون أرقاماً موجبة")
                return
                
            conn = get_db(); c = conn.cursor()
            try:
                c.execute("""
                    INSERT OR REPLACE INTO pos_coupons (code, type, value, min_order_amount, active_until)
                    VALUES (?, ?, ?, ?, ?)
                """, (code, c_type, val_num, min_num, exp or None))
                conn.commit()
                
                # Clear fields
                self.cpn_code_ent.delete(0, "end")
                self.cpn_val_ent.delete(0, "end")
                self.cpn_min_ent.delete(0, "end")
                
                self._load_coupons_tree()
                messagebox.showinfo("✅", "تم حفظ الكوبون بنجاح")
            except Exception as e:
                messagebox.showerror("خطأ", str(e))
            finally:
                conn.close()
                
        require_permission(self.app, "can_edit_packages", proceed)

    def _delete_coupon(self):
        sel = self.coupon_tree.selection()
        if not sel: return
        vals = self.coupon_tree.item(sel[0], "values")
        code = vals[4]
        
        def proceed():
            if messagebox.askyesno("تأكيد الحذف", f"هل تريد حذف الكوبون '{code}'؟"):
                conn = get_db(); c = conn.cursor()
                c.execute("DELETE FROM pos_coupons WHERE code = ?", (code,))
                conn.commit()
                conn.close()
                self._load_coupons_tree()
                messagebox.showinfo("✅", "تم حذف الكوبون بنجاح")
        require_permission(self.app, "can_edit_packages", proceed)


class ExpensesPage:
    def __init__(self, parent, app: GymApp):
        self.app = app
        self._load_id = 0
        parent.columnconfigure(0, weight=1)
        parent.columnconfigure(1, weight=2)
        parent.rowconfigure(0, weight=1)
        # Left: add expense form
        left = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=RED_DIM)
        left.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        ctk.CTkLabel(left, text="💸  تسجيل مصروف",
                      font=FA_LG, text_color=RED).pack(pady=(12,6))
        ctk.CTkLabel(left, text="الوصف", font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=14)
        self.edesc = ctk.CTkEntry(left, placeholder_text="مثلاً: إيجار الشهر", font=FA,
                                   fg_color=BG_PANEL, border_color=BORDER,
                                   justify="right", height=38,
                                     text_color="#ffffff")
        self.edesc.pack(fill="x", padx=14, pady=(2,8))
        ctk.CTkLabel(left, text="المبلغ ج.م", font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=14)
        self.eamount = ctk.CTkEntry(left, placeholder_text="0", font=FA,
                                     fg_color=BG_PANEL, border_color=BORDER,
                                     justify="center", height=38,
                                     text_color="#ffffff")
        self.eamount.pack(fill="x", padx=14, pady=(2,8))
        ctk.CTkLabel(left, text="الفئة", font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=14)
        self.ecategory = ctk.CTkComboBox(left, values=["إيجار","صيانة","فواتير","رواتب","أخرى"],
                                          font=FA, fg_color=BG_PANEL, border_color=BORDER,
                                          button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
                                          width=200, height=38, justify="center",
                                    text_color="#ffffff", dropdown_text_color="#ffffff")
        self.ecategory.pack(fill="x", padx=14, pady=(2,10))
        ctk.CTkButton(left, text="💾 حفظ المصروف",
                       font=FA_LG, fg_color=RED_DIM, hover_color="#5a0a0a",
                       text_color="#fff", corner_radius=10, height=44,
                       command=self._save_expense
                       ).pack(fill="x", padx=14, pady=(0,12))
        # Right: expenses list
        right = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14,
                              border_width=1, border_color=BORDER)
        right.grid(row=0, column=1, sticky="nsew")
        ctk.CTkLabel(right, text="📋  سجل المصروفات",
                      font=FA_LG, text_color=NEON).pack(pady=(12,6))
        self.exp_scroll = ctk.CTkScrollableFrame(right, fg_color="transparent")
        self.exp_scroll.pack(fill="both", expand=True, padx=8, pady=(0,8))
        self._load_expenses()
    def _save_expense(self):
        desc = self.edesc.get().strip()
        try:
            amount = float(self.eamount.get().strip())
        except ValueError:
            messagebox.showerror("خطأ", "المبلغ غير صحيح"); return
        if not desc:
            messagebox.showwarning("تنبيه", "أدخل وصفاً"); return
        cat = self.ecategory.get()
        self.app.add_expense(desc, amount, cat)
        self.edesc.delete(0,"end"); self.eamount.delete(0,"end")
        self._load_expenses()
    def _load_expenses(self):
        self._load_id += 1
        current_load_id = self._load_id

        for w in self.exp_scroll.winfo_children():
            w.destroy()

        loading_lbl = ctk.CTkLabel(self.exp_scroll, text="⏳ جاري تحميل المصروفات...", font=FA_SM, text_color=TEXT_DIM)
        loading_lbl.pack(pady=20)

        def _fetch():
            return self.app.get_expenses()

        def _on_fetched(rows):
            if not self.exp_scroll.winfo_exists():
                return
            if self._load_id != current_load_id:
                return

            loading_lbl.destroy()

            if not rows:
                ctk.CTkLabel(self.exp_scroll, text="لا توجد مصروفات مسجلة",
                              font=FA_SM, text_color=TEXT_DIM).pack(pady=20)
                return

            display_rows = rows[:200]
            for exp_id, desc, amount, date_str, cat, staff in display_rows:
                row = ctk.CTkFrame(self.exp_scroll, fg_color=BG_PANEL,
                                    corner_radius=6, border_width=1, border_color=BORDER)
                row.pack(fill="x", pady=2)
                ctk.CTkLabel(row, text=f"-{amount:.0f} ج.م", font=("Cairo",12,"bold"),
                              text_color=RED).pack(side="left", padx=8)
                ctk.CTkLabel(row, text=date_str[:16], font=MONO,
                              text_color=TEXT_DIM).pack(side="left")
                ctk.CTkLabel(row, text=f"{desc} ({cat or ''})", font=FA_SM,
                              text_color="#ddd").pack(side="right", padx=12)

            if len(rows) > 200:
                ctk.CTkLabel(self.exp_scroll, text="⚠️ تم عرض آخر 200 مصروف فقط لتسريع العرض",
                              font=FA_SM, text_color=ORANGE).pack(pady=(4,0))

            grand_total = sum(r[2] for r in rows)
            ctk.CTkLabel(self.exp_scroll, text=f"📉 الإجمالي: {grand_total:.0f} ج.م",
                          font=("Cairo",14,"bold"), text_color=RED).pack(pady=(4,0))

        self.app.run_async(_fetch, _on_fetched)

# ═══════════════════════════════════════════════════════
#  POPUPS — Member Registration & Session
# ═══════════════════════════════════════════════════════
class MemberRegPopup(ctk.CTkToplevel):
    def __init__(self, app: GymApp, t_type, amount, on_done=None):
        super().__init__(app)
        self.app     = app
        self.t_type  = t_type
        self.amount  = amount
        self.on_done = on_done
        self.title("تسجيل مشترك جديد")
        self.geometry("1160x780")
        self.resizable(True, True)
        self.configure(fg_color=BG_DEEP)
        self.grab_set(); self.focus_force()
        self.lift()
        
        # Center the window on screen
        self.update_idletasks()
        w, h = 1160, 780
        x = (self.winfo_screenwidth() // 2) - (w // 2)
        y = (self.winfo_screenheight() // 2) - (h // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")
        
        # Fetch package duration from the database based on the package name (t_type)
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT duration FROM packages WHERE name = ?", (self.t_type,))
        row = c.fetchone()
        self.pkg_duration = row["duration"] if (row and row["duration"] is not None) else 30
        conn.close()
        
        self._build()
        
    def _build(self):
        # ── Header ──
        hdr = ctk.CTkFrame(self, fg_color=BG_PANEL, corner_radius=0,
                            border_width=1, border_color=NEON_DIM)
        hdr.pack(fill="x")
        ctk.CTkLabel(hdr, text=f"📋  تسجيل مشترك جديد ف باقة: {self.t_type}  —  {self.amount:.0f} ج.م",
                      font=FA_XL, text_color=NEON).pack(side="right", padx=24, pady=16)

        # ── Main columns container ──
        main_fr = ctk.CTkFrame(self, fg_color="transparent")
        main_fr.pack(fill="both", expand=True, padx=20, pady=16)
        
        # Grid columns configuration (RTL orientation: Right -> Middle -> Left)
        main_fr.columnconfigure(0, weight=1) # Left (Payments & Confirm)
        main_fr.columnconfigure(1, weight=1) # Middle (Physical measurements)
        main_fr.columnconfigure(2, weight=1) # Right (Core details)
        main_fr.rowconfigure(0, weight=1)
        
        def add_field(parent, label, default_val="", is_entry=True, kw={}):
            fr = ctk.CTkFrame(parent, fg_color="transparent")
            fr.pack(fill="x", padx=14, pady=6)
            
            lbl = ctk.CTkLabel(fr, text=label, font=FA, text_color=TEXT_DIM, width=120, anchor="e")
            lbl.pack(side="right")
            
            if is_entry:
                e = ctk.CTkEntry(fr, font=FA, fg_color=BG_PANEL, border_color=BORDER,
                                 text_color="#fff", justify="right", height=38, **kw)
                if default_val:
                    e.insert(0, default_val)
                e.pack(side="right", fill="x", expand=True, padx=(0, 10))
                return e
            return fr

        # ─── Right Column: Basic Info ───
        col_right = ctk.CTkScrollableFrame(main_fr, fg_color=BG_CARD, corner_radius=14,
                                          border_width=1, border_color=BORDER)
        col_right.grid(row=0, column=2, sticky="nsew", padx=10, pady=0)
        
        ctk.CTkLabel(col_right, text="👤  البيانات الأساسية", font=FA_LG, text_color=GOLD).pack(pady=(12, 16))
        
        self.e_name = add_field(col_right, "اسم المشترك *", kw={"placeholder_text": "الاسم الكامل"})
        self.e_mob  = add_field(col_right, "رقم الموبايل *", kw={"placeholder_text": "010XXXXXXXX"})
        self.e_age  = add_field(col_right, "السن", default_val="25")
        self.e_goal = add_field(col_right, "الهدف الرياضي", kw={"placeholder_text": "خسارة وزن / بناء عضلي"})
        
        # Trainer combo
        fr_trainer = ctk.CTkFrame(col_right, fg_color="transparent")
        fr_trainer.pack(fill="x", padx=14, pady=6)
        ctk.CTkLabel(fr_trainer, text="المدرب المتابع", font=FA, text_color=TEXT_DIM, width=120, anchor="e").pack(side="right")
        
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT id, name FROM trainers ORDER BY name")
        db_trainers = c.fetchall()
        conn.close()
        trainers = [("بدون مدرب", None)] + [(r["name"], r["id"]) for r in db_trainers]
        self.trainer_names = [t[0] for t in trainers]
        self.trainer_mapping = {t[0]: t[1] for t in trainers}
        self.trainer_var = ctk.StringVar(value="بدون مدرب")
        self.trainer_combo = ctk.CTkComboBox(fr_trainer, values=self.trainer_names, variable=self.trainer_var,
                                              font=FA, fg_color=BG_PANEL, border_color=BORDER,
                                              button_color=BORDER, dropdown_fg_color=BG_CARD,
                                              text_color="#fff", dropdown_text_color="#fff",
                                              justify="right", height=38)
        self.trainer_combo.pack(side="right", fill="x", expand=True, padx=(0, 10))

        # Card code field
        self.e_card_code = add_field(col_right, "🎫 كود الكارت (اختياري)",
                                     kw={"placeholder_text": "اترك فارغلتوليد تلقائي"})

        # Auto-generate code button
        gen_fr = ctk.CTkFrame(col_right, fg_color="transparent")
        gen_fr.pack(fill="x", padx=14, pady=(0, 4))
        ctk.CTkButton(gen_fr, text="🎲 توليد كود تلقائي", font=("Cairo", 11),
                      fg_color="transparent", hover_color=BG_PANEL,
                      text_color=CYAN, border_width=1, border_color=BORDER,
                      corner_radius=6, height=30,
                      command=self._auto_gen_code).pack(side="left", padx=(0, 4))
        ctk.CTkButton(gen_fr, text="❌ مسح", font=("Cairo", 10),
                      fg_color="transparent", hover_color=BG_PANEL,
                      text_color=TEXT_DIM, border_width=0,
                      corner_radius=6, height=30,
                      command=lambda: self.e_card_code.delete(0, "end")
                      ).pack(side="left")

        # Photo field
        photo_fr = ctk.CTkFrame(col_right, fg_color=BG_PANEL, corner_radius=10)
        photo_fr.pack(fill="x", padx=14, pady=(8, 8))
        ctk.CTkLabel(photo_fr, text="📷 صورة العضو",
                     font=FA, text_color=TEXT_DIM).pack(anchor="e", padx=12, pady=(8, 0))

        self._photo_path = None
        self._photo_thumb = ctk.CTkLabel(
            photo_fr, text="لا يوجد صورة", font=("Cairo", 11),
            text_color=TEXT_DIM, width=80, height=80,
            fg_color=BG_CARD, corner_radius=8)
        self._photo_thumb.pack(pady=(4, 4))

        ph_btns = ctk.CTkFrame(photo_fr, fg_color="transparent")
        ph_btns.pack(pady=(0, 8))
        ctk.CTkButton(ph_btns, text="📷 كاميرا", font=("Cairo", 11),
                      fg_color=NEON_DIM, hover_color="#256b0a",
                      text_color=BG_DEEP, corner_radius=6, height=30, width=90,
                      command=self._capture_photo).pack(side="left", padx=3)
        ctk.CTkButton(ph_btns, text="🖼 ملف", font=("Cairo", 11),
                      fg_color="transparent", hover_color=BG_CARD,
                      text_color=TEXT_DIM, border_width=1, border_color=BORDER,
                      corner_radius=6, height=30, width=70,
                      command=self._browse_photo).pack(side="left", padx=3)

        
        # ─── Middle Column: Physical Measurements ───
        col_mid = ctk.CTkScrollableFrame(main_fr, fg_color=BG_CARD, corner_radius=14,
                                         border_width=1, border_color=BORDER)
        col_mid.grid(row=0, column=1, sticky="nsew", padx=10, pady=0)
        
        ctk.CTkLabel(col_mid, text="📏  القياسات البدنية الأولية", font=FA_LG, text_color=CYAN).pack(pady=(12, 16))
        
        self.e_wt    = add_field(col_mid, "الوزن (كجم)", default_val="70")
        self.e_ht    = add_field(col_mid, "الطول (سم)", default_val="170")
        self.e_fat   = add_field(col_mid, "نسبة الدهون (%)", default_val="15")
        self.e_mus   = add_field(col_mid, "نسبة العضلات (%)", default_val="40")
        self.e_chest = add_field(col_mid, "محيط الصدر (سم)", default_val="100")
        self.e_waist = add_field(col_mid, "محيط الخصر (سم)", default_val="80")
        self.e_hips  = add_field(col_mid, "محيط الأرداف (سم)", default_val="90")
        self.e_notes = add_field(col_mid, "ملاحظات صحية", kw={"placeholder_text": "مثال: إصابة في الركبة"})
        
        # ─── Left Column: Sub details & Payments ───
        col_left = ctk.CTkFrame(main_fr, fg_color=BG_CARD, corner_radius=14,
                                border_width=1, border_color=BORDER)
        col_left.grid(row=0, column=0, sticky="nsew", padx=10, pady=0)
        
        ctk.CTkLabel(col_left, text="💰  تفاصيل الباقة والدفع", font=FA_LG, text_color=NEON).pack(pady=(12, 16))
        
        today_str = date.today().strftime("%Y-%m-%d")
        end_str   = (date.today() + timedelta(days=self.pkg_duration)).strftime("%Y-%m-%d")
        
        # ── تاريخ بدء الاشتراك ──
        fr_start = ctk.CTkFrame(col_left, fg_color="transparent")
        fr_start.pack(fill="x", padx=14, pady=6)
        
        lbl_start = ctk.CTkLabel(fr_start, text="تاريخ البدء", font=FA, text_color=TEXT_DIM, width=120, anchor="e")
        lbl_start.pack(side="right")
        
        self.e_start = ctk.CTkEntry(fr_start, font=FA, fg_color=BG_PANEL, border_color=BORDER,
                                    text_color="#fff", justify="right", height=38)
        self.e_start.insert(0, today_str)
        self.e_start.pack(side="right", fill="x", expand=True, padx=(6, 10))
        self.e_start.bind("<KeyRelease>", self._update_end_date)
        
        self.start_cal_btn = ctk.CTkButton(fr_start, text="📅", font=FA, width=38, height=38,
                                             fg_color=BG_PANEL, hover_color=BG_CARD,
                                             border_width=1, border_color=BORDER,
                                             command=lambda: self._choose_date(self.e_start, self._update_end_date))
        self.start_cal_btn.pack(side="right")

        # ── تاريخ انتهاء الاشتراك ──
        fr_end = ctk.CTkFrame(col_left, fg_color="transparent")
        fr_end.pack(fill="x", padx=14, pady=6)
        
        lbl_end = ctk.CTkLabel(fr_end, text="تاريخ الانتهاء", font=FA, text_color=TEXT_DIM, width=120, anchor="e")
        lbl_end.pack(side="right")
        
        self.e_end = ctk.CTkEntry(fr_end, font=FA, fg_color=BG_PANEL, border_color=BORDER,
                                  text_color="#fff", justify="right", height=38)
        self.e_end.insert(0, end_str)
        self.e_end.pack(side="right", fill="x", expand=True, padx=(6, 10))
        
        self.end_cal_btn = ctk.CTkButton(fr_end, text="📅", font=FA, width=38, height=38,
                                           fg_color=BG_PANEL, hover_color=BG_CARD,
                                           border_width=1, border_color=BORDER,
                                           command=lambda: self._choose_date(self.e_end))
        self.end_cal_btn.pack(side="right")
        
        self.e_total = add_field(col_left, "السعر الكامل (ج.م)", default_val=f"{self.amount:.0f}")
        self.e_total.bind("<KeyRelease>", lambda _: self._update_debt())
        
        self.e_paid = add_field(col_left, "المدفوع الآن (ج.م)", default_val=f"{self.amount:.0f}")
        self.e_paid.bind("<KeyRelease>", lambda _: self._update_debt())

        # Payment Method Dropdown
        fr_pm = ctk.CTkFrame(col_left, fg_color="transparent")
        fr_pm.pack(fill="x", padx=14, pady=6)
        ctk.CTkLabel(fr_pm, text="طريقة الدفع", font=FA, text_color=TEXT_DIM, width=120, anchor="e").pack(side="right")

        self.pm_methods = ["كاش", "انستا", "محفظة", "فيزا"]
        self.pm_var = ctk.StringVar(value="كاش")
        self.pm_combo = ctk.CTkComboBox(fr_pm, values=self.pm_methods, variable=self.pm_var,
                                        font=FA, fg_color=BG_PANEL, border_color=BORDER,
                                        button_color=BORDER, dropdown_fg_color=BG_CARD,
                                        text_color="#fff", dropdown_text_color="#fff",
                                        justify="right", height=38)
        self.pm_combo.pack(side="right", fill="x", expand=True, padx=(0, 10))
        
        # Remaining debt card
        debt_fr = ctk.CTkFrame(col_left, fg_color=BG_PANEL, corner_radius=10,
                                 border_width=1, border_color=BORDER)
        debt_fr.pack(fill="x", padx=16, pady=10)
        ctk.CTkLabel(debt_fr, text="المتبقي / الدين:", font=FA, text_color=TEXT_DIM).pack(side="right", padx=16, pady=10)
        self.debt_lbl = ctk.CTkLabel(debt_fr, text="0 ج.م", font=("Cairo", 15, "bold"), text_color=NEON)
        self.debt_lbl.pack(side="left", padx=16)
        
        # WhatsApp switch
        wa_fr = ctk.CTkFrame(col_left, fg_color="transparent")
        wa_fr.pack(fill="x", padx=16, pady=6)
        ctk.CTkLabel(wa_fr, text="إرسال رسالة ترحيب واتساب", font=FA_SM, text_color=TEXT_DIM).pack(side="right", padx=4)
        self.wa_var = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(wa_fr, text="", variable=self.wa_var,
                       button_color=NEON_DIM, progress_color=NEON_DIM,
                       width=42).pack(side="left", padx=4)
                       
        self.err = ctk.CTkLabel(col_left, text="", font=FA_SM, text_color=RED)
        self.err.pack(pady=4)
        
        # Bottom Buttons inside Left Column
        btn_fr = ctk.CTkFrame(col_left, fg_color="transparent")
        btn_fr.pack(fill="x", side="bottom", padx=16, pady=16)
        
        # Cancel Button
        ctk.CTkButton(btn_fr, text="إلغاء", font=FA,
                       fg_color="transparent", hover_color=RED_DIM,
                       text_color=RED, border_width=1, border_color=RED_DIM,
                       corner_radius=10, height=44,
                       command=self.destroy).pack(side="left", fill="x", expand=True, padx=(0, 6))
                       
        # Confirm Button
        ctk.CTkButton(btn_fr, text="✅  تأكيد وتسجيل الدفع", font=FA,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=10, height=44,
                       command=self._confirm).pack(side="right", fill="x", expand=True, padx=(6, 0))

    def _update_end_date(self, event=None):
        start_date_str = self.e_start.get().strip()
        try:
            from datetime import datetime, timedelta
            base = datetime.strptime(start_date_str[:10], "%Y-%m-%d").date()
            new_end = base + timedelta(days=self.pkg_duration)
            self.e_end.delete(0, "end")
            self.e_end.insert(0, new_end.strftime("%Y-%m-%d"))
        except Exception:
            pass

    def _choose_date(self, entry, callback=None):
        # Open a small borderless popup right under the entry
        popup = ctk.CTkToplevel(self)
        popup.overrideredirect(True)
        
        # Position popup exactly under the entry
        self.update_idletasks()
        x = entry.winfo_rootx()
        y = entry.winfo_rooty() + entry.winfo_height()
        popup.geometry(f"+{x}+{y}")
        popup.configure(fg_color=BG_DEEP)
        
        # Add a tkcalendar.Calendar widget inside the popup
        from tkcalendar import Calendar
        from datetime import datetime
        
        # Parse current date from entry
        current_date_str = entry.get().strip()
        try:
            current_date = datetime.strptime(current_date_str[:10], "%Y-%m-%d").date()
        except Exception:
            from datetime import date
            current_date = date.today()
            
        cal = Calendar(
            popup,
            selectmode="day",
            year=current_date.year,
            month=current_date.month,
            day=current_date.day,
            font=("Cairo", 10),
            background="#001a35",
            foreground="#ffffff",
            headersbackground="#00294d",
            headersforeground=CYAN,
            selectbackground=CYAN,
            selectforeground="#000000",
            bordercolor=BORDER,
            normalbackground="#001224",
            normalforeground="#ffffff",
            weekendbackground="#001224",
            weekendforeground=RED,
            othermonthbackground="#000912",
            othermonthforeground="#64748b",
            othermonthwebackground="#000912",
            othermonthweforeground=RED,
            date_pattern="yyyy-mm-dd"
        )
        cal.pack(padx=2, pady=2)
        
        def on_select(e=None):
            selected_date = cal.get_date() # Returns YYYY-MM-DD
            entry.delete(0, "end")
            entry.insert(0, selected_date)
            popup.destroy()
            if callback:
                callback()
            
        cal.bind("<<CalendarSelected>>", on_select)
        
        # Add a close button at the bottom of the popup
        close_btn = ctk.CTkButton(
            popup, text="إغلاق", font=("Cairo", 10), height=26,
            fg_color="#3a0a00", hover_color="#5a1000", text_color=RED,
            command=popup.destroy
        )
        close_btn.pack(fill="x", padx=4, pady=4)
        popup.focus_set()

    def _update_debt(self):
        """Live calculation of remaining debt as user types."""
        try:
            total = float(self.e_total.get().strip() or "0")
            paid  = float(self.e_paid.get().strip()  or "0")
            debt  = max(total - paid, 0.0)
            self.debt_lbl.configure(
                text=f"{debt:.0f} ج.م",
                text_color=RED if debt > 0 else NEON)
        except ValueError:
            self.debt_lbl.configure(text="—", text_color=TEXT_DIM)
    def _confirm(self):
        name  = self.e_name.get().strip()
        mob   = self.e_mob.get().strip()
        if not name:
            self.err.configure(text="⚠ الاسم مطلوب"); return
        if not mob:
            self.err.configure(text="⚠ رقم الموبايل مطلوب"); return
        if not re.match(r"^[0-9]{10,15}$", mob):
            self.err.configure(text="⚠ الموبايل: أرقام فقط (10-15 رقم)"); return

        # Check uniqueness of Mobile
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT id FROM members WHERE mobile = ?", (mob,))
        if c.fetchone():
            self.err.configure(text="⚠ رقم الموبايل مسجل بالفعل لعضو آخر")
            conn.close()
            return
        conn.close()
        try:
            age = int(self.e_age.get().strip() or "0")
            wt  = float(self.e_wt.get().strip() or "0")
        except ValueError:
            self.err.configure(text="⚠  السن أو الوزن غير صحيح"); return
        
        # Get physical measurements
        try:
            ht = float(self.e_ht.get().strip() or "0")
            fat = float(self.e_fat.get().strip() or "0")
            mus = float(self.e_mus.get().strip() or "0")
            chest = float(self.e_chest.get().strip() or "0")
            waist = float(self.e_waist.get().strip() or "0")
            hips = float(self.e_hips.get().strip() or "0")
        except ValueError:
            self.err.configure(text="⚠ قيم القياسات البدنية يجب أن تكون أرقاماً فقط")
            return
        notes = self.e_notes.get().strip()

        try:
            total_price = float(self.e_total.get().strip() or "0")
            amount_paid = float(self.e_paid.get().strip()  or "0")
        except ValueError:
            self.err.configure(text="⚠ السعر والمبلغ المدفوع يجب أن يكونا أرقاماً فقط")
            return
        if total_price < 0 or amount_paid < 0:
            self.err.configure(text="⚠ القيم يجب أن تكون موجبة"); return
        remaining_debt = max(total_price - amount_paid, 0.0)
        goal  = self.e_goal.get().strip()
        start = self.e_start.get().strip()
        end   = self.e_end.get().strip()
        
        trainer_name = self.trainer_var.get()
        trainer_id = self.trainer_mapping.get(trainer_name)
        
        try:
            # Get package id by name
            conn = get_db(); c = conn.cursor()
            c.execute("SELECT id FROM packages WHERE name = ?", (self.t_type,))
            pkg_row = c.fetchone()
            package_id = pkg_row[0] if pkg_row else None
            conn.close()

            payment_method = self.pm_var.get()

            mid = self.app.create_member(
                name, mob, age, wt, goal, start, end,
                package_id=package_id, section="gym",
                total_price=total_price,
                amount_paid=amount_paid,
                trainer_id=trainer_id,
                payment_method=payment_method
            )

            # Save card_code if provided
            card_code = self.e_card_code.get().strip() if hasattr(self, 'e_card_code') else ""
            if card_code:
                try:
                    conn2 = get_db(); c2 = conn2.cursor()
                    c2.execute("UPDATE members SET card_code=? WHERE id=?", (card_code, mid))
                    conn2.commit(); conn2.close()
                except Exception as ce:
                    messagebox.showwarning("تنبيه", f"لم يتم حفظ كود الكارت: {ce}")

            # Save photo if captured
            if getattr(self, '_photo_path', None):
                try:
                    from reports import save_member_photo
                    save_member_photo(mid, self._photo_path)
                except Exception as pe:
                    pass  # Photo save is optional

            # Save initial measurements to database
            if any([wt > 0, ht > 0, fat > 0, mus > 0, chest > 0, waist > 0, hips > 0, notes]):
                wt_val = wt if wt > 0 else None
                ht_val = ht if ht > 0 else None
                fat_val = fat if fat > 0 else None
                mus_val = mus if mus > 0 else None
                chest_val = chest if chest > 0 else None
                waist_val = waist if waist > 0 else None
                hips_val = hips if hips > 0 else None
                notes_val = notes if notes else None
                
                import datetime as dt_pkg
                now_str = dt_pkg.datetime.now().isoformat(timespec="seconds")
                conn = get_db(); c = conn.cursor()
                c.execute("""INSERT INTO member_measurements
                    (member_id, recorded_at, weight, height, fat_pct, muscle_pct, chest, waist, hips, notes)
                    VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (mid, now_str, wt_val, ht_val, fat_val, mus_val, chest_val, waist_val, hips_val, notes_val))
                conn.commit(); conn.close()
            debt_line = f"\n💳 متبقي: {remaining_debt:.0f} ج.م" if remaining_debt > 0 else ""
            # Print receipt
            try:
                from receipt import ReceiptPrinter
                pkg_name = "اشتراك جيم"
                if package_id:
                    conn3 = get_db(); c3 = conn3.cursor()
                    c3.execute("SELECT name FROM packages WHERE id=?", (package_id,))
                    pkg_row = c3.fetchone()
                    if pkg_row:
                        pkg_name = pkg_row["name"]
                    conn3.close()
                
                receipt_data = {
                    "title": "إيصال اشتراك جديد",
                    "member_name": name,
                    "member_id": mid,
                    "card_code": card_code,
                    "details": [
                        {"label": "نوع الاشتراك", "value": pkg_name},
                        {"label": "إجمالي المبلغ", "value": f"{total_price:.0f} ج.م"},
                        {"label": "المبلغ المدفوع", "value": f"{amount_paid:.0f} ج.م"},
                        {"label": "المتبقي (دين)", "value": f"{remaining_debt:.0f} ج.م"},
                        {"label": "طريقة الدفع", "value": payment_method},
                        {"label": "تاريخ نهاية الاشتراك", "value": end}
                    ]
                }
                ReceiptPrinter.print_receipt(receipt_data)
            except Exception:
                pass

            messagebox.showinfo("✅ تم التسجيل",
                f"👤 {name}\n📱 {mob}\n"
                f"💰 السعر: {total_price:.0f} ج.م  |  المدفوع: {amount_paid:.0f} ج.م"
                f"{debt_line}\n📅 حتى: {end}")
            if self.wa_var.get() and mob:
                from permissions import has_permission, require_permission
                def do_send():
                    gym_name = get_gym_info().get("gym_name", "الجيم")
                    if remaining_debt > 0:
                        msg = (f"أهلاً بك كابتن {name} في {gym_name} 💪\n"
                               f"تم تسجيل اشتراكك بنجاح حتى تاريخ {end}\n"
                               f"تبقّى عليك: {remaining_debt:.0f} ج.م\n"
                               f"نسعد بتسويتها في أقرب وقت 🙏")
                    else:
                        msg = (f"أهلاً بك كابتن {name} في {gym_name} 💪\n"
                               f"تم تسجيل اشتراكك بنجاح حتى تاريخ {end}\n"
                               f"نتمنى لك رحلة رياضية ممتازة! 🏋")
                    ok, info = send_whatsapp(mob, msg)
                    if not ok:
                        messagebox.showwarning("واتساب", f"لم يتم فتح واتساب:\n{info}")
                
                if has_permission(self.app, "can_send_whatsapp"):
                    do_send()
                else:
                    require_permission(self.app, "can_send_whatsapp", do_send, parent=self)
            if self.on_done:
                self.on_done()
            self.destroy()
        except Exception as e:
            self.err.configure(text=f"⚠ خطأ: {e}")

    def _auto_gen_code(self):
        """Generate a unique random card code."""
        try:
            from database import generate_unique_card_codes
            codes = generate_unique_card_codes(1, 6)
            if codes:
                self.e_card_code.delete(0, "end")
                self.e_card_code.insert(0, codes[0])
        except Exception as e:
            messagebox.showwarning("تنبيه", f"خطأ في التوليد: {e}")

    def _capture_photo(self):
        """Capture photo from webcam."""
        try:
            import cv2
            from PIL import Image, ImageTk
            from database import set_setting, get_setting
            import os
            import tempfile

            def _init_cam():
                available_cameras = []
                for i in range(5):
                    try:
                        cap_test = cv2.VideoCapture(i, cv2.CAP_DSHOW if os.name == 'nt' else cv2.CAP_ANY)
                        if cap_test.isOpened():
                            available_cameras.append(i)
                            cap_test.release()
                    except Exception:
                        pass
                if not available_cameras:
                    available_cameras = [0]

                pref_cam_str = get_setting("preferred_camera", "0")
                try:
                    preferred_camera = int(pref_cam_str)
                except ValueError:
                    preferred_camera = 0

                if preferred_camera not in available_cameras:
                    preferred_camera = available_cameras[0]

                cap = cv2.VideoCapture(preferred_camera)
                return available_cameras, preferred_camera, cap

            def _show_ui(result):
                available_cameras, preferred_camera, cap = result
                if not cap.isOpened():
                    messagebox.showwarning("تنبيه", "لم يتم العثور على كاميرا متصلة")
                    return

                # Simple capture window
                cam_win = ctk.CTkToplevel(self)
                cam_win.title("📷 التقاط صورة")
                cam_win.geometry("640x580")
                cam_win.grab_set()

                # Top frame for camera selection dropdown
                top_fr = ctk.CTkFrame(cam_win, fg_color="transparent")
                top_fr.pack(fill="x", padx=10, pady=5)
                ctk.CTkLabel(top_fr, text="اختر الكاميرا:", font=FA_SM, text_color=TEXT_MID).pack(side="right", padx=5)

                cam_labels = [f"الكاميرا {i}" for i in available_cameras]
                current_label = f"الكاميرا {preferred_camera}"
                cap_ref = [cap]

                lbl = ctk.CTkLabel(cam_win, text="")
                lbl.pack(fill="both", expand=True, padx=10, pady=10)

                def _change_camera(selected_val):
                    idx = int(selected_val.split()[-1])
                    if cap_ref[0]:
                        cap_ref[0].release()
                    cap_ref[0] = cv2.VideoCapture(idx)
                    set_setting("preferred_camera", str(idx))

                cam_combo = ctk.CTkComboBox(top_fr, values=cam_labels, command=_change_camera, font=FA_SM)
                cam_combo.set(current_label)
                cam_combo.pack(side="right", padx=5)

                captured = [None]

                def _update():
                    if not cam_win.winfo_exists():
                        return
                    cap_inst = cap_ref[0]
                    if cap_inst and cap_inst.isOpened():
                        ret, frame = cap_inst.read()
                        if ret:
                            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                            img = Image.fromarray(frame_rgb)
                            img.thumbnail((620, 440))
                            photo = ctk.CTkImage(img, size=(img.width, img.height))
                            lbl.configure(image=photo)
                            lbl._image = photo
                    if cam_win.winfo_exists():
                        cam_win.after(30, _update)

                def _capture():
                    cap_inst = cap_ref[0]
                    if cap_inst and cap_inst.isOpened():
                        ret, frame = cap_inst.read()
                        if ret:
                            tmp = tempfile.mktemp(suffix=".jpg")
                            cv2.imwrite(tmp, frame)
                            captured[0] = tmp
                    if cap_ref[0]:
                        cap_ref[0].release()
                    cam_win.destroy()
                    if captured[0]:
                        self._set_photo(captured[0])

                def _close():
                    if cap_ref[0]:
                        cap_ref[0].release()
                    cam_win.destroy()

                cam_win.protocol("WM_DELETE_WINDOW", _close)

                btn_fr = ctk.CTkFrame(cam_win, fg_color="transparent")
                btn_fr.pack(pady=8)
                ctk.CTkButton(btn_fr, text="📷 التقاط", font=FA_LG,
                              fg_color=NEON_DIM, text_color=BG_DEEP,
                              corner_radius=8, height=40,
                              command=_capture).pack(side="left", padx=6)
                ctk.CTkButton(btn_fr, text="إلغاء", font=FA,
                              fg_color="transparent", text_color=TEXT_DIM,
                              border_width=1, border_color=BORDER,
                              corner_radius=8, height=40,
                              command=_close).pack(side="left", padx=6)
                _update()

            self.app.run_async(_init_cam, _show_ui)

        except ImportError:
            messagebox.showwarning("تنبيه",
                "مكتبة OpenCV غير مثبتة.\nاستخدم زر 'ملف' لاختيار صورة من الجهاز.")
        except Exception as e:
            messagebox.showerror("خطأ", str(e))

    def _browse_photo(self):
        """Choose photo from file system."""
        path = filedialog.askopenfilename(
            title="اختر صورة العضو",
            filetypes=[("صور", "*.jpg *.jpeg *.png *.bmp *.webp"), ("كل الملفات", "*.*")])
        if path:
            self._set_photo(path)

    def _set_photo(self, path: str):
        """Set the photo path and show thumbnail."""
        self._photo_path = path
        try:
            from PIL import Image
            img = Image.open(path)
            img.thumbnail((100, 100))
            photo = ctk.CTkImage(img, size=(img.width, img.height))
            self._photo_thumb.configure(image=photo, text="")
            self._photo_thumb._image = photo
        except Exception:
            self._photo_thumb.configure(text="✅ صورة")


# ═══════════════════════════════════════════════════════
#  PAGE — تسجيل حصة فردية
# ═══════════════════════════════════════════════════════
class SessionPopup(ctk.CTkToplevel):
    def __init__(self, app: GymApp):
        super().__init__(app)
        self.app = app
        self.title("تسجيل حصة")
        self.geometry("400x300")
        self.resizable(False, False)
        self.configure(fg_color=BG_DEEP)
        self.grab_set(); self.focus_force()
        self.lift(); self.attributes("-topmost", True)
        self._build()
    def _build(self):
        hdr = ctk.CTkFrame(self, fg_color=BG_PANEL, corner_radius=0,
                            border_width=1, border_color=NEON_DIM)
        hdr.pack(fill="x")
        self.price = float(get_setting("session_price", "35"))
        ctk.CTkLabel(hdr, text=f"⚡  تسجيل حصة — {self.price:.0f} ج.م",
                      font=FA_LG, text_color=NEON).pack(side="right", padx=16, pady=12)
        form = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=BORDER)
        form.pack(fill="both", expand=True, padx=20, pady=14)
        ctk.CTkLabel(form, text="اسم العميل  (اختياري)", font=FA,
                      text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(20,2))
        self.ne = ctk.CTkEntry(form, placeholder_text="يمكن تركه فارغاً",
                                font=FA, fg_color=BG_PANEL, border_color=NEON_DIM,
                                text_color="#fff", justify="right", height=44)
        self.ne.pack(fill="x", padx=16, pady=(0,16))
        self.ne.bind("<Return>", lambda e: self._go())
        ctk.CTkButton(form, text="⚡  تسجيل الحصة",
                       font=FA_LG, fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=12, height=48,
                       command=self._go).pack(fill="x", padx=16, pady=(0,8))
        ctk.CTkButton(form, text="إلغاء", font=FA_SM,
                       fg_color="transparent", hover_color=RED_DIM,
                       text_color=RED, border_width=1, border_color=RED_DIM,
                       corner_radius=10, height=36,
                       command=self.destroy).pack(fill="x", padx=16)
    def _go(self):
        name = self.ne.get().strip() or "زائر"
        self.app.record_transaction("حصة واحدة", self.price, section="gym",
                                     member_name=name, member_mobile="—")
        self.destroy()

# ═══════════════════════════════════════════════════════
#  PAGE — Excel and PDF Reports (تصدير التقارير)
# ═══════════════════════════════════════════════════════
class ReportsExportPage:
    def __init__(self, parent, app: GymApp):
        self.app = app
        self.parent = parent
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=0) # Header
        parent.rowconfigure(1, weight=1) # Scrollable Content
        
        # ── Header ──────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14,
                            border_width=1, border_color=BORDER)
        hdr.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        
        ctk.CTkLabel(hdr, text="📄  تقارير Excel & PDF",
                      font=FA_XL, text_color=GOLD).pack(side="right", padx=20, pady=14)
        
        ctk.CTkLabel(hdr, text="تصدير كافة تقارير الجيم بصيغ Excel و PDF",
                      font=FA_SM, text_color=TEXT_DIM).pack(side="left", padx=20, pady=14)
                      
        # ── Scrollable Body ──────────────────────────────────────────────────
        body = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 16))
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        
        # ──────── SECTION 1: التقارير المالية العامة ────────
        sec1 = ctk.CTkFrame(body, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        sec1.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        
        ctk.CTkLabel(sec1, text="📊  التقارير المالية العامة لشهر معين", font=FA_LG, text_color=CYAN).pack(pady=(12, 4), padx=16, anchor="e")
        ctk.CTkLabel(sec1, text="تصدير تقرير الإيرادات والمصروفات وصافي الأرباح والتحليلات المالية.", font=FA_SM, text_color=TEXT_DIM).pack(pady=(0, 12), padx=16, anchor="e")
        
        # Month Selector
        months = ["كل الوقت"]
        for i in range(12):
            d = date.today().replace(day=1)
            for _ in range(i):
                d = (d - timedelta(days=1)).replace(day=1)
            months.append(d.strftime("%Y-%m"))
            
        self.rpt_month = ctk.CTkComboBox(sec1, values=months, font=FA, fg_color=BG_PANEL, border_color=BORDER, button_color=NEON_DIM, dropdown_fg_color=BG_CARD, justify="right", height=38, text_color="#ffffff", dropdown_text_color="#ffffff", state="readonly")
        self.rpt_month.set(months[1])
        self.rpt_month.pack(fill="x", padx=16, pady=8)
        
        btn_fr1 = ctk.CTkFrame(sec1, fg_color="transparent")
        btn_fr1.pack(fill="x", padx=16, pady=(8, 16))
        btn_fr1.columnconfigure((0, 1), weight=1)
        
        ctk.CTkButton(btn_fr1, text="📊 تصدير Excel", font=FA, fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000", corner_radius=10, height=42, command=self._export_excel).grid(row=0, column=0, padx=(0, 4), sticky="nsew")
        ctk.CTkButton(btn_fr1, text="📄 تصدير PDF", font=FA, fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000", corner_radius=10, height=42, command=self._export_pdf).grid(row=0, column=1, padx=(4, 0), sticky="nsew")
        
        # ──────── SECTION 2: تقارير الديون المتأخرة ────────
        sec2 = ctk.CTkFrame(body, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        sec2.grid(row=0, column=1, sticky="nsew", padx=8, pady=8)
        
        ctk.CTkLabel(sec2, text="💳  تقرير الديون والمدفوعات المتأخرة", font=FA_LG, text_color=ORANGE).pack(pady=(12, 4), padx=16, anchor="e")
        ctk.CTkLabel(sec2, text="تصدير كشف كامل بأسماء المشتركين الذين لديهم مستحقات مالية متبقية.", font=FA_SM, text_color=TEXT_DIM).pack(pady=(0, 24), padx=16, anchor="e")
        
        btn_fr2 = ctk.CTkFrame(sec2, fg_color="transparent")
        btn_fr2.pack(fill="x", padx=16, pady=(16, 16))
        btn_fr2.columnconfigure((0, 1), weight=1)
        
        ctk.CTkButton(btn_fr2, text="📊 قائمة الديون Excel", font=FA, fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000", corner_radius=10, height=42, command=self._export_debt_excel).grid(row=0, column=0, padx=(0, 4), sticky="nsew")
        ctk.CTkButton(btn_fr2, text="📄 قائمة الديون PDF", font=FA, fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000", corner_radius=10, height=42, command=self._export_debt_pdf).grid(row=0, column=1, padx=(4, 0), sticky="nsew")
        
        # ──────── SECTION 3: ملف المشترك الفردي ────────
        sec3 = ctk.CTkFrame(body, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        sec3.grid(row=1, column=0, sticky="nsew", padx=8, pady=8)
        
        ctk.CTkLabel(sec3, text="👤  تصدير ملف مشترك فردي", font=FA_LG, text_color=CYAN).pack(pady=(12, 4), padx=16, anchor="e")
        ctk.CTkLabel(sec3, text="البحث عن مشترك وتصدير ملفه الشخصي الشامل متضمناً القياسات.", font=FA_SM, text_color=TEXT_DIM).pack(pady=(0, 10), padx=16, anchor="e")
        
        search_fr = ctk.CTkFrame(sec3, fg_color="transparent")
        search_fr.pack(fill="x", padx=16, pady=4)
        search_fr.columnconfigure(0, weight=1)
        
        self.member_search_ent = ctk.CTkEntry(search_fr, placeholder_text="اكتب اسم المشترك أو الموبايل للبحث...", font=FA, fg_color=BG_PANEL, border_color=BORDER, justify="right", height=38, text_color="#ffffff")
        self.member_search_ent.grid(row=0, column=0, padx=(0, 8), sticky="ew")
        self.member_search_ent.bind("<Return>", lambda e: self._search_member())
        
        ctk.CTkButton(search_fr, text="🔍 بحث", font=FA, fg_color="#005b6e", hover_color="#007d99", text_color="#fff", corner_radius=8, width=70, height=38, command=self._search_member).grid(row=0, column=1, sticky="nsew")
        
        self.member_combo = ctk.CTkComboBox(sec3, values=[], font=FA, fg_color=BG_PANEL, border_color=BORDER, button_color=NEON_DIM, dropdown_fg_color=BG_CARD, justify="right", height=38, text_color="#ffffff", dropdown_text_color="#ffffff", state="readonly")
        self.member_combo.pack(fill="x", padx=16, pady=8)
        self.member_combo.set("ابحث واختر مشتركاً")
        
        ctk.CTkButton(sec3, text="📄 تصدير ملف المشترك المختار (PDF)", font=FA, fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000", corner_radius=10, height=42, command=self._export_member_pdf).pack(fill="x", padx=16, pady=(8, 16))
        
        # ──────── SECTION 4: كروت الأعضاء والأكواد ────────
        sec4 = ctk.CTkFrame(body, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        sec4.grid(row=1, column=1, sticky="nsew", padx=8, pady=8)
        
        ctk.CTkLabel(sec4, text="🎫  كروت الأعضاء والباركود", font=FA_LG, text_color=GOLD).pack(pady=(12, 4), padx=16, anchor="e")
        ctk.CTkLabel(sec4, text="تصدير كشف كامل بكافة أكواد الكروت وأرقام الباركود للأعضاء (ملف CSV).", font=FA_SM, text_color=TEXT_DIM).pack(pady=(0, 36), padx=16, anchor="e")
        
        ctk.CTkButton(sec4, text="💾 تصدير قائمة الكروت والباركود (CSV)", font=FA, fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000", corner_radius=10, height=42, command=self._export_cards_csv).pack(fill="x", padx=16, pady=(16, 16))

    def _export_excel(self):
        from reports import _ensure_xlsx, _report_data, export_excel
        if not _ensure_xlsx():
            import subprocess, sys
            messagebox.showinfo("تثبيت مكتبة", "جاري تثبيت openpyxl...", parent=self.parent)
            subprocess.check_call([sys.executable, "-m", "pip", "install", "openpyxl"])
            if not _ensure_xlsx():
                messagebox.showerror("خطأ", "فشل تثبيت openpyxl", parent=self.parent); return
        month = self.rpt_month.get()
        if month == "كل الوقت": month = None
        month_label = month or "كل_الوقت"
        default_name = f"omar_gym_report_{month_label}.xlsx"
        path = filedialog.asksaveasfilename(
            title="حفظ تقرير Excel",
            defaultextension=".xlsx",
            initialfile=default_name,
            filetypes=[("Excel", "*.xlsx")], parent=self.parent)
        if not path: return
        def _do():
            data = _report_data(month)
            export_excel(data, path)
            return path
        def _done(p):
            messagebox.showinfo("✅ تم التصدير", f"تم حفظ تقرير Excel في:\n{p}", parent=self.parent)
        def _err(e):
            messagebox.showerror("خطأ", f"فشل التصدير:\n{e}", parent=self.parent)
        self.app.run_async(_do, _done, _err)

    def _export_pdf(self):
        from reports import _ensure_pdf, _report_data, export_pdf
        if not _ensure_pdf():
            import subprocess, sys
            messagebox.showinfo("تثبيت مكتبة", "جاري تثبيت reportlab...", parent=self.parent)
            subprocess.check_call([sys.executable, "-m", "pip", "install", "reportlab"])
            if not _ensure_pdf():
                messagebox.showerror("خطأ", "فشل تثبيت reportlab", parent=self.parent); return
        month = self.rpt_month.get()
        if month == "كل الوقت": month = None
        month_label = month or "كل_الوقت"
        default_name = f"omar_gym_report_{month_label}.pdf"
        path = filedialog.asksaveasfilename(
            title="حفظ تقرير PDF",
            defaultextension=".pdf",
            initialfile=default_name,
            filetypes=[("PDF", "*.pdf")], parent=self.parent)
        if not path: return
        def _do():
            data = _report_data(month)
            export_pdf(data, path)
            return path
        def _done(p):
            messagebox.showinfo("✅ تم التصدير", f"تم حفظ تقرير PDF في:\n{p}", parent=self.parent)
        def _err(e):
            messagebox.showerror("خطأ", f"فشل التصدير:\n{e}", parent=self.parent)
        self.app.run_async(_do, _done, _err)

    def _export_debt_excel(self):
        from permissions import require_permission
        def proceed():
            from reports import export_debt_excel
            path = filedialog.asksaveasfilename(
                title="تصدير ديون إكسل",
                defaultextension=".xlsx",
                initialfile="outstanding_debts.xlsx",
                filetypes=[("Excel", "*.xlsx")], parent=self.parent)
            if not path: return
            def _do():
                export_debt_excel(path)
                return path
            def _done(p):
                messagebox.showinfo("✅ تم التصدير", f"تم حفظ تقرير الديون في:\n{p}", parent=self.parent)
            def _err(e):
                messagebox.showerror("خطأ", f"فشل التصدير:\n{e}", parent=self.parent)
            self.app.run_async(_do, _done, _err)
        require_permission(self.app, "can_export_reports", proceed, parent=self.parent)

    def _export_debt_pdf(self):
        from permissions import require_permission
        def proceed():
            from reports import export_debt_pdf
            path = filedialog.asksaveasfilename(
                title="تصدير ديون PDF",
                defaultextension=".pdf",
                initialfile="outstanding_debts.pdf",
                filetypes=[("PDF", "*.pdf")], parent=self.parent)
            if not path: return
            def _do():
                export_debt_pdf(path)
                return path
            def _done(p):
                messagebox.showinfo("✅ تم التصدير", f"تم حفظ تقرير الديون في:\n{p}", parent=self.parent)
            def _err(e):
                messagebox.showerror("خطأ", f"فشل التصدير:\n{e}", parent=self.parent)
            self.app.run_async(_do, _done, _err)
        require_permission(self.app, "can_export_reports", proceed, parent=self.parent)

    def _search_member(self):
        query = self.member_search_ent.get().strip()
        if not query:
            messagebox.showwarning("تنبيه", "أدخل اسم المشترك أو الموبايل للبحث", parent=self.parent)
            return
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT id, name, mobile FROM members WHERE name LIKE ? OR mobile LIKE ? LIMIT 20",
                  (f"%{query}%", f"%{query}%"))
        rows = c.fetchall()
        conn.close()
        if not rows:
            messagebox.showinfo("البحث", "لم يتم العثور على أي مشترك يطابق هذا البحث", parent=self.parent)
            return
        self.search_results = {f"{r['id']} - {r['name']} ({r['mobile'] or 'بدون رقم'})": r['id'] for r in rows}
        self.member_combo.configure(values=list(self.search_results.keys()))
        self.member_combo.set(list(self.search_results.keys())[0])

    def _export_member_pdf(self):
        sel = self.member_combo.get()
        if not sel or sel not in getattr(self, "search_results", {}):
            messagebox.showwarning("تنبيه", "الرجاء البحث عن مشترك واختياره أولاً", parent=self.parent)
            return
        member_id = self.search_results[sel]
        name_clean = re.sub(r'[\\/*?:"<>|]', "", sel.split(" - ")[1])
        from permissions import require_permission
        def proceed():
            from reports import _ensure_pdf, export_member_pdf
            if not _ensure_pdf():
                messagebox.showerror("خطأ", "مكتبة reportlab غير مثبتة", parent=self.parent); return
            path = filedialog.asksaveasfilename(
                title="حفظ ملف العضو PDF",
                defaultextension=".pdf",
                initialfile=f"member_{member_id}_{name_clean}.pdf",
                filetypes=[("PDF", "*.pdf")], parent=self.parent)
            if not path: return
            def _do():
                export_member_pdf(member_id, path)
                return path
            def _done(p):
                messagebox.showinfo("✅ تم", f"تم حفظ ملف العضو في:\n{p}", parent=self.parent)
            def _err(e):
                messagebox.showerror("خطأ", f"فشل التصدير:\n{e}", parent=self.parent)
            self.app.run_async(_do, _done, _err)
        require_permission(self.app, "can_export_reports", proceed, parent=self.parent)

    def _export_cards_csv(self):
        from permissions import require_permission
        def proceed():
            import csv
            path = filedialog.asksaveasfilename(
                title="حفظ قائمة الكروت CSV",
                defaultextension=".csv",
                initialfile="member_cards.csv",
                filetypes=[("CSV", "*.csv")], parent=self.parent)
            if not path: return
            def _do():
                conn = get_db(); c = conn.cursor()
                c.execute("SELECT id, name, card_code, mobile FROM members ORDER BY id")
                rows = c.fetchall()
                conn.close()
                with open(path, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.writer(f)
                    w.writerow(["ID", "Name", "Card Code", "Mobile"])
                    for r in rows:
                        w.writerow([r[0], r[1], r[2], r[3]])
                return path
            def _done(p):
                messagebox.showinfo("✅ تم", f"تم تصدير قائمة الكروت إلى:\n{p}", parent=self.parent)
            def _err(e):
                messagebox.showerror("خطأ", f"فشل التصدير:\n{e}", parent=self.parent)
            self.app.run_async(_do, _done, _err)
        require_permission(self.app, "can_export_reports", proceed, parent=self.parent)
