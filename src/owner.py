"""
owner.py — لوحة المالك: كل التابات (تقارير، موظفون، أمان، نسخ احتياطي، واتساب، إلخ)
"""
import sqlite3, threading
import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox, ttk, filedialog
from datetime import datetime, date, timedelta
from constants import *
from database import get_db, _now, _init_ttk_styles, get_setting, set_setting
from auth import get_gym_info, save_gym_info, verify_owner_pass, _hash, set_owner_pass_hash
from backup import get_backup_list, do_manual_backup, do_restore
from reports import export_excel, export_pdf, _report_data, _ensure_xlsx, _ensure_pdf
from whatsapp import (WA_TEMPLATES, send_whatsapp, record_wa_sent,
                       get_members_needing_whatsapp,
                       get_lapsed_members, get_renewal_due_members,
                       get_winback_members, get_debt_members)
from notifications import get_expiring_members
from pages import RenewDialog, PayDebtDialog, MembersPage

class OwnerScreen:
    # Tab groups for sidebar navigation
    TAB_GROUPS = [
        ("📊", "المالية", [
            ("tx",        "📊  المعاملات"),
            ("reports",   "📄  التقارير"),
            ("analytics", "📈  التحليلات"),
        ]),
        ("👥", "الأعضاء", [
            ("members",   "👥  المشتركين"),
            ("expired",   "⏰  اشتراكات منتهية"),
            ("attendance","📷  سجل الحضور"),
            ("physio",    "🏥  العلاج"),
            ("cards",     "🎫  كروت الأعضاء"),
        ]),
        ("👔", "الكوادر", [
            ("staff",     "🛠  الموظفون"),
            ("trainers",  "🏃  المدربون"),
        ]),
        ("⚙", "الإعدادات", [
            ("gym_info",  "🏪  بيانات الجيم"),
            ("security",  "🔐  الأمان"),
            ("backup",    "💾  النسخ الاحتياطي"),
            ("whatsapp",  "💬  واتساب"),
            ("api",       "📱  التطبيق"),
            ("audit",     "🔍  سجل التعديلات"),
        ]),
    ]

    def __init__(self, app):
        self.app = app
        self._active_tab = "tx"
        self._exp_load_id = 0
        self._tx_load_id = 0

        # ── TOP BAR ────────────────────────────────────────────────────────
        tb = ctk.CTkFrame(app, fg_color=BG_PANEL, height=58,
                           corner_radius=0, border_width=1, border_color=BORDER)
        tb.pack(fill="x")
        tb.pack_propagate(False)

        ctk.CTkLabel(tb, text="👑  لوحة تحكم المالك",
                     font=FA_LG, text_color=GOLD).pack(side="right", padx=20, pady=10)

        ctk.CTkButton(tb, text="← خروج", font=FA,
                      fg_color="transparent", hover_color=BG_CARD,
                      text_color=TEXT_DIM, border_width=1, border_color=BORDER,
                      corner_radius=8, width=100, height=36,
                      command=app._show_login).pack(side="left", padx=16, pady=10)

        # ── STATS BAR ──────────────────────────────────────────────────────
        stats_fr = ctk.CTkFrame(app, fg_color=BG_PANEL,
                                 border_width=1, border_color=BORDER, height=90)
        stats_fr.pack(fill="x", padx=10, pady=(8, 0))
        stats_fr.pack_propagate(False)
        self._stats(stats_fr)

        # ── BODY: SIDEBAR + CONTENT ────────────────────────────────────────
        body = ctk.CTkFrame(app, fg_color=BG_DEEP)
        body.pack(fill="both", expand=True, padx=10, pady=(8, 10))
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # Left sidebar
        sidebar = ctk.CTkFrame(body, fg_color=BG_SIDEBAR, corner_radius=14,
                                border_width=1, border_color=BORDER, width=190)
        sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        sidebar.pack_propagate(False)
        sidebar.grid_propagate(False)

        self._tab_btns = {}
        self._group_frames = {}

        sidebar_scroll = ctk.CTkScrollableFrame(sidebar, fg_color="transparent",
                                                 scrollbar_button_color=NEON_DIM)
        sidebar_scroll.pack(fill="both", expand=True, padx=4, pady=8)

        for grp_icon, grp_label, grp_tabs in self.TAB_GROUPS:
            # Group header
            gh = ctk.CTkFrame(sidebar_scroll, fg_color=BG_CARD, corner_radius=8,
                               border_width=1, border_color=BORDER)
            gh.pack(fill="x", pady=(0, 2))
            ctk.CTkLabel(gh, text=f"{grp_icon}  {grp_label}",
                         font=("Cairo", 11, "bold"), text_color=GOLD).pack(
                             anchor="e", padx=10, pady=(6, 4))
            for key, label in grp_tabs:
                b = ctk.CTkButton(
                    sidebar_scroll, text=label,
                    font=("Cairo", 12),
                    fg_color=NEON_DIM if key == "tx" else "transparent",
                    hover_color="#1a4a0a",
                    text_color=BG_DEEP if key == "tx" else TEXT_DIM,
                    anchor="e", corner_radius=8, height=34,
                    command=lambda k=key: self._tab(k))
                b.pack(fill="x", padx=4, pady=1)
                self._tab_btns[key] = b

        # Content area
        self.content = ctk.CTkFrame(body, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew")

        self._tab("tx")
    def _stats(self, p):
        p.columnconfigure((0,1,2,3,4,5), weight=1)
        self.stat_labels = []
        stats_placeholders = [
            ("💰 إجمالي الإيرادات", "ج.م"),
            ("📉 إجمالي المصروفات", "ج.م"),
            ("📊 صافي الربح", "ج.م"),
            ("📅 إيرادات اليوم", "ج.م"),
            ("👥 إجمالي المشتركين", ""),
            ("✅ مشتركين نشطين", ""),
        ]
        
        for i, (lbl, suffix) in enumerate(stats_placeholders):
            box = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=10,
                                border_width=1, border_color=BORDER)
            box.grid(row=0, column=i, padx=5, pady=10, sticky="nsew")
            
            lbl_val = ctk.CTkLabel(box, text="⏳",
                                   font=("Cairo", 16, "bold"), text_color=TEXT_DIM)
            lbl_val.pack(pady=(8, 0))
            ctk.CTkLabel(box, text=lbl, font=("Cairo", 11), text_color=TEXT_DIM).pack(pady=(0, 8))
            self.stat_labels.append((lbl_val, suffix))

        def _fetch_stats():
            conn = get_db(); c = conn.cursor()
            today = datetime.now().strftime("%Y-%m-%d")
            today_like = today + "%"
            
            c.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE section='gym'")
            gym_total = c.fetchone()[0]
            
            c.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE section='physio'")
            phy_total = c.fetchone()[0]
            
            c.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE section='pos'")
            pos_total = c.fetchone()[0]
            
            total_revenue = gym_total + phy_total + pos_total
            
            c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses")
            total_expenses = c.fetchone()[0]
            
            c.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE timestamp LIKE ?", (today_like,))
            today_rev = c.fetchone()[0]
            
            c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE date LIKE ?", (today_like,))
            today_exp = c.fetchone()[0]
            
            c.execute("SELECT COUNT(*) FROM members")
            mem_count = c.fetchone()[0]
            
            c.execute("SELECT COUNT(*) FROM members WHERE end_date >= ?", (today,))
            active_count = c.fetchone()[0]
            
            conn.close()
            
            net_all = total_revenue - total_expenses
            net_today = today_rev - today_exp
            
            return (total_revenue, total_expenses, net_all, today_rev, mem_count, active_count)

        def _on_fetched(result):
            if not p.winfo_exists():
                return
            total_revenue, total_expenses, net_all, today_rev, mem_count, active_count = result
            
            vals = [
                (total_revenue, GOLD),
                (total_expenses, RED),
                (net_all, NEON if net_all >= 0 else RED),
                (today_rev, CYAN),
                (mem_count, TEXT_MID),
                (active_count, NEON),
            ]
            
            for i, (val, color) in enumerate(vals):
                lbl_val, suffix = self.stat_labels[i]
                if i < 4:
                    val_str = f"{val:,.0f} {suffix}"
                else:
                    val_str = str(val)
                lbl_val.configure(text=val_str, text_color=color)

        self.app.run_async(_fetch_stats, _on_fetched)

    def _tab(self, key):
        self._active_tab = key
        for k, b in self._tab_btns.items():
            b.configure(
                fg_color=NEON_DIM if k == key else "transparent",
                text_color=BG_DEEP if k == key else TEXT_DIM)
        for w in self.content.winfo_children():
            w.destroy()
        {
            "tx":         self._tx_tab,
            "members":    self._mem_tab,
            "physio":     self._physio_tab,
            "staff":      self._staff_tab,
            "trainers":   self._trainers_tab,
            "analytics":  self._analytics_tab,
            "security":   self._security_tab,
            "backup":     self._backup_tab,
            "reports":    self._reports_tab,
            "gym_info":   self._gym_info_tab,
            "attendance": self._attendance_tab,
            "expired":    self._expired_members_tab,
            "audit":      self._audit_tab,
            "whatsapp":   self._whatsapp_tab,
            "api":        self._api_tab,
            "cards":      self._cards_tab,
        }[key]()

    def _refresh_tab(self):
        """تحديث التبويب النشط حالياً بشكل آمن عن طريق تفريغ الحاويات القديمة أولاً لمنع التكرار."""
        if hasattr(self, "_active_tab") and self._active_tab:
            for w in self.content.winfo_children():
                w.destroy()
            {
                "tx":         self._tx_tab,
                "members":    self._mem_tab,
                "physio":     self._physio_tab,
                "staff":      self._staff_tab,
                "trainers":   self._trainers_tab,
                "analytics":  self._analytics_tab,
                "security":   self._security_tab,
                "backup":     self._backup_tab,
                "reports":    self._reports_tab,
                "gym_info":   self._gym_info_tab,
                "attendance": self._attendance_tab,
                "expired":    self._expired_members_tab,
                "audit":      self._audit_tab,
                "whatsapp":   self._whatsapp_tab,
                "api":        self._api_tab,
                "cards":      self._cards_tab,
            }[self._active_tab]()
    def _tx_tab(self):
        flt = ctk.CTkFrame(self.content, fg_color=BG_CARD, corner_radius=12,
                            border_width=1, border_color=BORDER)
        flt.pack(fill="x", pady=(0,8))
        inner = ctk.CTkFrame(flt, fg_color="transparent")
        inner.pack(fill="x", padx=12, pady=10)
        ctk.CTkLabel(inner, text="📅", font=FA).pack(side="right", padx=2)
        self.d_ent = ctk.CTkEntry(inner, width=120, height=36, font=MONO,
                                    fg_color=BG_PANEL, border_color=BORDER,
                                    placeholder_text=datetime.now().strftime("%Y-%m-%d"),
                                    text_color="#ffffff",
                                    justify="center")
        self.d_ent.pack(side="right", padx=4)
        ctk.CTkLabel(inner, text="👤", font=FA).pack(side="right", padx=2)
        staffs = ["الكل"] + self.app.get_all_staff()
        self.sf_var = ctk.StringVar(value="الكل")
        ctk.CTkComboBox(inner, values=staffs, variable=self.sf_var,
                          font=FA, fg_color=BG_PANEL, border_color=BORDER,
                          button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
                          width=150, height=36, justify="right",
                                    text_color="#ffffff", dropdown_text_color="#ffffff").pack(side="right", padx=4)
        ctk.CTkLabel(inner, text="القسم:", font=FA,
                      text_color=TEXT_DIM).pack(side="right", padx=2)
        self.sec_var = ctk.StringVar(value="الكل")
        ctk.CTkComboBox(inner, values=["الكل","gym","physio","pos"],
                          variable=self.sec_var,
                          font=FA, fg_color=BG_PANEL, border_color=BORDER,
                          button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
                          width=110, height=36, justify="center",
                                    text_color="#ffffff", dropdown_text_color="#ffffff").pack(side="right", padx=4)
        ctk.CTkButton(inner, text="🔍", font=FA,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=8, width=70, height=36,
                       command=self._load_tx).pack(side="left", padx=4)
        tbl = ctk.CTkFrame(self.content, fg_color=BG_CARD, corner_radius=12,
                             border_width=1, border_color=BORDER)
        tbl.pack(fill="both", expand=True)
        cols = ("الوقت","النوع","طريقة الدفع","المبلغ","الموظف","العميل","الموبايل","القسم")
        self.tx_tree = ttk.Treeview(tbl, columns=cols, show="headings", style="Tx.Treeview")
        ws = {"الوقت":140,"النوع":170,"طريقة الدفع":90,"المبلغ":80,"الموظف":110,
              "العميل":110,"الموبايل":100,"القسم":70}
        for col in cols:
            self.tx_tree.heading(col, text=col)
            self.tx_tree.column(col, width=ws[col], anchor="center")
        sc_y = ttk.Scrollbar(tbl, orient="vertical",   command=self.tx_tree.yview)
        sc_x = ttk.Scrollbar(tbl, orient="horizontal", command=self.tx_tree.xview)
        self.tx_tree.configure(yscrollcommand=sc_y.set, xscrollcommand=sc_x.set)
        sc_y.pack(side="right",  fill="y",  pady=(8,0), padx=(0,6))
        sc_x.pack(side="bottom", fill="x",  padx=8,    pady=(0,6))
        self.tx_tree.pack(side="left", fill="both", expand=True, padx=(8,0), pady=(8,0))
        self._load_tx()

    def _load_tx(self):
        self._tx_load_id += 1
        current_load_id = self._tx_load_id
        df = self.d_ent.get().strip() or None
        sf = self.sf_var.get()
        sec = self.sec_var.get()
        
        for i in self.tx_tree.get_children():
            self.tx_tree.delete(i)
            
        self.tx_tree.insert("", "end", values=("⏳ جاري التحميل...", "", "", "", "", "", "", ""))
        
        def _fetch():
            return self.app.get_transactions(date_f=df, staff_f=sf, section_f=sec)
            
        def _on_fetched(rows):
            if not self.tx_tree.winfo_exists():
                return
            if self._tx_load_id != current_load_id:
                return
            for i in self.tx_tree.get_children():
                self.tx_tree.delete(i)
            # Limit display to 1000 items to avoid Treeview widget rendering lag
            display_rows = rows[:1000]
            for idx, (ts, t_type, amount, staff, mname, mmob, section, pm) in enumerate(display_rows):
                tag = "even" if idx % 2 == 0 else "odd"
                self.tx_tree.insert("", "end",
                                     values=(ts[:19], t_type, pm, f"{amount:.0f}", staff, mname, mmob, section),
                                     tags=(tag,))
        self.app.run_async(_fetch, _on_fetched)

    def _mem_tab(self):
        MembersPage(self.content, self.app)

    def _physio_tab(self):
        card = ctk.CTkFrame(self.content, fg_color=BG_CARD, corner_radius=12,
                             border_width=1, border_color=BORDER)
        card.pack(fill="both", expand=True)
        ctk.CTkLabel(card, text="🏥  سجل مرضى العلاج الطبيعي",
                       font=FA_LG, text_color=CYAN).pack(pady=(14,8))
        cols = ("الاسم","الموبايل","الخدمة","التشخيص","الجلسات","المتبقي","التاريخ")
        tree = ttk.Treeview(card, columns=cols, show="headings", style="PhO.Treeview")
        ws = {"الاسم":130,"الموبايل":110,"الخدمة":100,"التشخيص":150,
              "الجلسات":80,"المتبقي":70,"التاريخ":120}
        for col in cols:
            tree.heading(col, text=col)
            tree.column(col, width=ws[col], anchor="center")
        sc_y = ttk.Scrollbar(card, orient="vertical",   command=tree.yview)
        sc_x = ttk.Scrollbar(card, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=sc_y.set, xscrollcommand=sc_x.set)
        sc_y.pack(side="right",  fill="y",  pady=(8,0), padx=(0,8))
        sc_x.pack(side="bottom", fill="x",  padx=10,   pady=(0,6))
        tree.pack(side="left", fill="both", expand=True, padx=(10,0), pady=(8,0))
        
        tree.insert("", "end", values=("⏳ جاري التحميل...", "", "", "", "", "", ""))
        
        def _fetch():
            return self.app.get_physio_patients()
            
        def _populate(rows):
            if not tree.winfo_exists():
                return
            for i in tree.get_children():
                tree.delete(i)
            for idx, (pid,name,mobile,diag,svc,total,done,price,created) in enumerate(rows):
                tag = "even" if idx % 2 == 0 else "odd"
                tree.insert("", "end", values=(
                    name, mobile, svc or "—", diag or "—",
                    f"{done}/{total}", str(total-done), created[:10]
                ), tags=(tag,))
        self.app.run_async(_fetch, _populate)
    def _staff_tab(self):
        """Enhanced staff management with role assignment and permissions editor."""
        from permissions import ROLE_LABELS, ROLE_ICONS, ALL_PERMISSIONS, PERMISSION_LABELS, ROLE_DEFAULTS
        from database import get_db, set_staff_role, get_staff_permissions, set_staff_permissions

        outer = ctk.CTkFrame(self.content, fg_color="transparent")
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=2)
        outer.columnconfigure(1, weight=3)
        outer.rowconfigure(0, weight=1)

        # ── LEFT: Add staff + staff list ──────────────────────────────────
        left = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=BORDER)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        ctk.CTkLabel(left, text="➕  إضافة موظف جديد",
                     font=FA_LG, text_color=NEON).pack(pady=(14, 8))

        add_fr = ctk.CTkFrame(left, fg_color=BG_PANEL, corner_radius=10)
        add_fr.pack(fill="x", padx=14, pady=(0, 12))

        r1 = ctk.CTkFrame(add_fr, fg_color="transparent")
        r1.pack(fill="x", padx=12, pady=(10, 4))
        ctk.CTkLabel(r1, text="اسم الموظف:", font=FA_SM,
                     text_color=TEXT_DIM).pack(side="right", padx=6)
        self.sn = ctk.CTkEntry(r1, placeholder_text="الاسم الكامل",
                                font=FA, fg_color=BG_CARD, border_color=BORDER,
                                justify="right", height=38)
        self.sn.pack(side="right", fill="x", expand=True, padx=(0, 6))

        r2 = ctk.CTkFrame(add_fr, fg_color="transparent")
        r2.pack(fill="x", padx=12, pady=4)
        ctk.CTkLabel(r2, text="PIN السري:", font=FA_SM,
                     text_color=TEXT_DIM).pack(side="right", padx=6)
        self.sp = ctk.CTkEntry(r2, placeholder_text="4-6 أرقام",
                                show="●", font=FA, fg_color=BG_CARD,
                                border_color=BORDER, justify="center", height=38)
        self.sp.pack(side="right", fill="x", expand=True, padx=(0, 6))

        r3 = ctk.CTkFrame(add_fr, fg_color="transparent")
        r3.pack(fill="x", padx=12, pady=(4, 10))
        ctk.CTkLabel(r3, text="الدور:", font=FA_SM,
                     text_color=TEXT_DIM).pack(side="right", padx=6)
        role_options = [f"{ROLE_ICONS.get(r,'⚙')} {ROLE_LABELS.get(r,r)}"
                        for r in ["manager", "supervisor", "receptionist"]]
        self._new_role_var = ctk.StringVar(value=role_options[2])
        ctk.CTkComboBox(r3, values=role_options, variable=self._new_role_var,
                        font=FA, fg_color=BG_CARD, border_color=BORDER,
                        button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
                        height=38, justify="right").pack(
                            side="right", fill="x", expand=True, padx=(0, 6))

        ctk.CTkButton(add_fr, text="💾  حفظ الموظف", font=FA_LG,
                      fg_color=NEON_DIM, hover_color="#256b0a",
                      text_color=BG_DEEP, corner_radius=8, height=42,
                      command=self._add_staff).pack(fill="x", padx=12, pady=(0, 12))

        # Staff list
        ctk.CTkLabel(left, text="─  قائمة الموظفين  ─",
                     font=("Cairo", 12), text_color=TEXT_DIM).pack(pady=(0, 4))

        scroll = ctk.CTkScrollableFrame(left, fg_color="transparent",
                                         scrollbar_button_color=NEON_DIM)
        scroll.pack(fill="both", expand=True, padx=8, pady=(0, 10))

        self._perm_panel_ref = [None]  # holds the current right-panel staff name

        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT name, role FROM staff ORDER BY name")
        staff_rows = c.fetchall()
        conn.close()

        for s_name, s_role in staff_rows:
            srow = ctk.CTkFrame(scroll, fg_color=BG_PANEL, corner_radius=8,
                                 border_width=1, border_color=BORDER)
            srow.pack(fill="x", pady=3)

            icon = ROLE_ICONS.get(s_role or "receptionist", "👤")
            rlabel = ROLE_LABELS.get(s_role or "receptionist", s_role or "")
            ctk.CTkLabel(srow, text=f"{icon}  {s_name}",
                         font=FA, text_color="#ddd").pack(side="right", padx=12, pady=8)
            ctk.CTkLabel(srow, text=rlabel, font=("Cairo", 11),
                         text_color=GOLD).pack(side="right", padx=4)

            btns_fr = ctk.CTkFrame(srow, fg_color="transparent")
            btns_fr.pack(side="left", padx=8)

            ctk.CTkButton(btns_fr, text="⚙ صلاحيات", font=("Cairo", 11),
                          fg_color=NEON_DIM, hover_color="#256b0a",
                          text_color=BG_DEEP, corner_radius=6, height=28, width=80,
                          command=lambda n=s_name: self._show_perms_panel(n)
                          ).pack(side="left", padx=2)
            ctk.CTkButton(btns_fr, text="🗑", font=("Cairo", 11),
                          fg_color=RED_DIM, hover_color="#5a0a0a",
                          text_color="#fff", corner_radius=6, height=28, width=36,
                          command=lambda n=s_name: self._delete_staff(n)
                          ).pack(side="left", padx=2)

        # ── RIGHT: Permissions panel (loads when staff selected) ──────────
        self._right_perm = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=14,
                                         border_width=1, border_color=BORDER)
        self._right_perm.grid(row=0, column=1, sticky="nsew")

        # Placeholder
        ctk.CTkLabel(self._right_perm,
                     text="⚙\n\nاختر موظفاً من القائمة\nلعرض وتعديل صلاحياته",
                     font=FA_LG, text_color=TEXT_DIM, justify="center").place(
                         relx=0.5, rely=0.5, anchor="center")

    def _show_perms_panel(self, staff_name: str):
        """Load the permissions editor for a specific staff member in the right panel."""
        from permissions import ALL_PERMISSIONS, PERMISSION_LABELS, ROLE_DEFAULTS, ROLE_LABELS, ROLE_ICONS
        from database import get_db, set_staff_role, get_staff_permissions, set_staff_permissions

        # Clear right panel
        for w in self._right_perm.winfo_children():
            w.destroy()

        # Header
        hdr = ctk.CTkFrame(self._right_perm, fg_color=BG_PANEL, corner_radius=10,
                            border_width=1, border_color=BORDER)
        hdr.pack(fill="x", padx=12, pady=(12, 8))
        ctk.CTkLabel(hdr, text=f"⚙  صلاحيات: {staff_name}",
                     font=FA_LG, text_color=NEON).pack(side="right", padx=14, pady=10)

        # Get current staff role
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT role FROM staff WHERE name=?", (staff_name,))
        row = c.fetchone()
        conn.close()
        current_role = row[0] if row else "receptionist"

        # Role selector row
        role_fr = ctk.CTkFrame(self._right_perm, fg_color="transparent")
        role_fr.pack(fill="x", padx=14, pady=(0, 8))
        ctk.CTkLabel(role_fr, text="الدور الوظيفي:",
                     font=FA, text_color=TEXT_DIM).pack(side="right", padx=6)

        roles_list = ["manager", "supervisor", "receptionist"]
        role_disp = [f"{ROLE_ICONS.get(r,'⚙')} {ROLE_LABELS.get(r,r)}" for r in roles_list]
        role_var = ctk.StringVar()
        cur_disp = f"{ROLE_ICONS.get(current_role,'⚙')} {ROLE_LABELS.get(current_role, current_role)}"
        role_var.set(cur_disp if cur_disp in role_disp else role_disp[2])

        role_combo = ctk.CTkComboBox(
            role_fr, values=role_disp, variable=role_var,
            font=FA, fg_color=BG_CARD, border_color=BORDER,
            button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
            height=38, justify="right", width=200)
        role_combo.pack(side="right", padx=(0, 6))

        # Load effective permissions
        eff_perms = get_staff_permissions(staff_name)
        perm_vars = {}

        def _apply_role_defaults():
            sel_disp = role_var.get()
            sel_role = "receptionist"
            for r in roles_list:
                if ROLE_LABELS.get(r, r) in sel_disp:
                    sel_role = r
                    break
            defs = ROLE_DEFAULTS.get(sel_role, {})
            for perm, var in perm_vars.items():
                var.set(defs.get(perm, False))

        ctk.CTkButton(role_fr, text="تطبيق الافتراضي", font=("Cairo", 12),
                      fg_color="transparent", hover_color=BG_CARD,
                      text_color=CYAN, border_width=1, border_color=BORDER,
                      corner_radius=6, height=36, width=120,
                      command=_apply_role_defaults).pack(side="left", padx=4)

        # Permissions grid
        perms_scroll = ctk.CTkScrollableFrame(
            self._right_perm, fg_color=BG_PANEL, corner_radius=10,
            scrollbar_button_color=NEON_DIM)
        perms_scroll.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        perms_scroll.columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(perms_scroll, text="الصلاحيات الفردية (Override)",
                     font=("Cairo", 12, "bold"), text_color=GOLD).grid(
                         row=0, column=0, columnspan=2, pady=(8, 4), sticky="e", padx=10)

        for i, perm in enumerate(ALL_PERMISSIONS):
            row_num = i + 1
            col_num = 0 if i % 2 == 0 else 1
            if i % 2 == 0:
                row_num = (i // 2) + 1

            frame = ctk.CTkFrame(perms_scroll, fg_color=BG_CARD, corner_radius=8)
            frame.grid(row=(i // 2) + 1, column=i % 2,
                       sticky="nsew", padx=5, pady=3)

            var = ctk.BooleanVar(value=bool(eff_perms.get(perm, False)))
            perm_vars[perm] = var

            ctk.CTkLabel(frame, text=PERMISSION_LABELS.get(perm, perm),
                         font=("Cairo", 12), text_color="#ddd",
                         justify="right").pack(side="right", padx=10, pady=6)
            ctk.CTkSwitch(frame, text="", variable=var,
                          onvalue=True, offvalue=False,
                          button_color=NEON_DIM, progress_color=NEON_DIM,
                          width=46).pack(side="left", padx=10, pady=6)

        # Save buttons
        save_fr = ctk.CTkFrame(self._right_perm, fg_color="transparent")
        save_fr.pack(fill="x", padx=12, pady=(0, 12))

        def _save():
            # Save role
            sel_disp = role_var.get()
            sel_role = "receptionist"
            for r in roles_list:
                if ROLE_LABELS.get(r, r) in sel_disp:
                    sel_role = r
                    break
            set_staff_role(staff_name, sel_role)
            # Save individual perms
            new_perms = {p: v.get() for p, v in perm_vars.items()}
            set_staff_permissions(staff_name, new_perms)
            messagebox.showinfo("✅", f"تم حفظ صلاحيات {staff_name}")
            self._refresh_tab()  # Refresh

        def _reset():
            if messagebox.askyesno("تأكيد", "إزالة الـ Override وإعادة للدور الافتراضي؟"):
                from database import set_staff_permissions
                set_staff_permissions(staff_name, {})
                messagebox.showinfo("✅", "تم إعادة الضبط")
                self._refresh_tab()

        ctk.CTkButton(save_fr, text="🔄 إعادة للافتراضي", font=FA,
                      fg_color="transparent", hover_color=BG_CARD,
                      text_color=TEXT_DIM, border_width=1, border_color=BORDER,
                      corner_radius=8, height=40,
                      command=_reset).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ctk.CTkButton(save_fr, text="💾  حفظ الصلاحيات", font=FA_LG,
                      fg_color=NEON_DIM, hover_color="#256b0a",
                      text_color=BG_DEEP, corner_radius=8, height=40,
                      command=_save).pack(side="right", fill="x", expand=True, padx=(4, 0))

    def _delete_staff(self, name):
        if messagebox.askyesno("تأكيد", f"هل أنت متأكد من حذف الموظف '{name}'؟"):
            if self.app.delete_staff(name):
                messagebox.showinfo("✅", f"تم حذف الموظف: {name}")
                self._refresh_tab()
            else:
                messagebox.showerror("خطأ", "فشل الحذف، قد يكون الموظف غير موجود.")

    def _add_staff(self):
        from permissions import ROLE_LABELS
        n = self.sn.get().strip()
        p = self.sp.get().strip()
        if not n or not p:
            messagebox.showwarning("تنبيه", "أدخل الاسم والـ PIN")
            return
        # Determine selected role
        role_disp = getattr(self, "_new_role_var", None)
        sel_role = "receptionist"
        if role_disp:
            disp = role_disp.get()
            for r, lbl in ROLE_LABELS.items():
                if lbl in disp:
                    sel_role = r
                    break
        # Add staff via app
        from database import get_db, set_staff_role
        import hashlib
        ph = hashlib.sha256(p.encode()).hexdigest()
        try:
            conn = get_db()
            c = conn.cursor()
            c.execute("INSERT INTO staff (name, pin, role) VALUES (?,?,?)",
                      (n, ph, sel_role))
            conn.commit()
            conn.close()
            messagebox.showinfo("✅", f"تم إضافة الموظف: {n} — دور: {ROLE_LABELS.get(sel_role, sel_role)}")
            self.sn.delete(0, "end")
            self.sp.delete(0, "end")
            self._refresh_tab()
        except Exception as e:
            if "UNIQUE" in str(e):
                messagebox.showerror("خطأ", "الاسم موجود مسبقاً")
            else:
                messagebox.showerror("خطأ", str(e))

    def _cards_tab(self):
        """توليد وإدارة أكواد كروت الأعضاء."""
        from database import generate_unique_card_codes

        outer = ctk.CTkFrame(self.content, fg_color="transparent")
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.columnconfigure(1, weight=2)
        outer.rowconfigure(0, weight=1)

        # ── LEFT: Controls ───────────────────────────────────────────────
        left = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=BORDER)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        ctk.CTkLabel(left, text="🎫  توليد أكواد الكروت",
                     font=FA_LG, text_color=NEON).pack(pady=(16, 10))

        info = ctk.CTkFrame(left, fg_color=BG_PANEL, corner_radius=10)
        info.pack(fill="x", padx=14, pady=(0, 12))

        ctk.CTkLabel(info, text="عدد الأكواد:", font=FA, text_color=TEXT_DIM
                     ).pack(anchor="e", padx=14, pady=(12, 0))
        self._card_count = ctk.CTkEntry(
            info, placeholder_text="مثلاً: 500",
            font=FA, fg_color=BG_CARD, border_color=BORDER,
            justify="center", height=42)
        self._card_count.insert(0, "100")
        self._card_count.pack(fill="x", padx=14, pady=(4, 0))

        ctk.CTkLabel(info, text="عدد الأرقام (طول الكود):", font=FA, text_color=TEXT_DIM
                     ).pack(anchor="e", padx=14, pady=(8, 0))
        self._card_digits_var = ctk.StringVar(value="6 أرقام")
        ctk.CTkComboBox(info, values=["4 أرقام", "5 أرقام", "6 أرقام", "7 أرقام", "8 أرقام"],
                        variable=self._card_digits_var,
                        font=FA, fg_color=BG_CARD, border_color=BORDER,
                        button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
                        height=42, justify="center").pack(fill="x", padx=14, pady=(4, 14))

        ctk.CTkButton(info, text="🎲  توليد أكواد عشوائية", font=FA_LG,
                      fg_color=NEON_DIM, hover_color="#256b0a",
                      text_color=BG_DEEP, corner_radius=8, height=46,
                      command=self._generate_cards).pack(fill="x", padx=14, pady=(0, 14))

        # Info box
        info2 = ctk.CTkFrame(left, fg_color=BG_PANEL, corner_radius=10)
        info2.pack(fill="x", padx=14)
        ctk.CTkLabel(info2,
                     text="💡 معلومة",
                     font=("Cairo", 13, "bold"), text_color=GOLD).pack(anchor="e", padx=12, pady=(10, 2))
        ctk.CTkLabel(info2,
                     text="الأكواد المولدة عشوائية وغير\nمتكررة في النظام كله.\nاطبعها على كروت ووزعها.\nعند التسجيل: ادخل الكود\nيدوياً في بيانات العضو.",
                     font=("Cairo", 11), text_color=TEXT_DIM,
                     justify="right").pack(anchor="e", padx=12, pady=(0, 12))

        # Export button (enabled after generation)
        self._card_export_btn = ctk.CTkButton(
            left, text="💾  تصدير CSV", font=FA,
            fg_color="transparent", hover_color=BG_CARD,
            text_color=TEXT_DIM, border_width=1, border_color=BORDER,
            corner_radius=8, height=40,
            state="disabled",
            command=self._export_cards_csv)
        self._card_export_btn.pack(fill="x", padx=14, pady=10)

        # ── RIGHT: Generated codes display ─────────────────────────────
        right = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=14,
                              border_width=1, border_color=BORDER)
        right.grid(row=0, column=1, sticky="nsew")

        self._cards_header = ctk.CTkLabel(
            right, text="🎫  الأكواد المولدة",
            font=FA_LG, text_color=TEXT_DIM)
        self._cards_header.pack(pady=(14, 4))

        self._generated_codes = []  # Store for export

        self._cards_box = ctk.CTkTextbox(
            right, font=("Courier New", 13),
            fg_color=BG_PANEL, text_color="#00E5FF",
            border_width=1, border_color=BORDER,
            wrap="word", state="disabled")
        self._cards_box.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        ctk.CTkLabel(right,
                     text="│  اضغط 'توليد' لتظهر الأكواد هنا",
                     font=("Cairo", 12), text_color=TEXT_DIM).pack()

    def _generate_cards(self):
        from database import generate_unique_card_codes
        try:
            count = int(self._card_count.get().strip())
        except ValueError:
            messagebox.showwarning("تنبيه", "أدخل عدداً صحيحاً")
            return
        if count < 1 or count > 5000:
            messagebox.showwarning("تنبيه", "الحد من 1 إلى 5000")
            return
        digits_str = self._card_digits_var.get()
        digits = int(digits_str.split()[0]) if digits_str else 6

        def _gen():
            return generate_unique_card_codes(count, digits)

        def _show(codes):
            self._generated_codes = codes
            self._cards_box.configure(state="normal")
            self._cards_box.delete("1.0", "end")
            # Display 4 per row
            for i in range(0, len(codes), 4):
                row_codes = codes[i:i+4]
                self._cards_box.insert("end", "   ".join(row_codes) + "\n")
            self._cards_box.configure(state="disabled")
            self._cards_header.configure(
                text=f"🎫  تم توليد {len(codes)} كود بنجاح",
                text_color=NEON)
            self._card_export_btn.configure(
                state="normal",
                fg_color=CYAN, text_color=BG_DEEP)

        self.app.run_async(_gen, _show)

    def _export_cards_csv(self):
        if not self._generated_codes:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), ("كل الملفات", "*.*")],
            title="حفظ الأكواد",
            initialfile="card_codes.csv")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("كود الكارت\n")
                for code in self._generated_codes:
                    f.write(code + "\n")
            messagebox.showinfo("✅", f"تم تصدير {len(self._generated_codes)} كود\n{path}")
        except Exception as e:
            messagebox.showerror("خطأ", str(e))

    def _security_tab(self):
        """تغيير كلمة مرور المالك وإدارة رخصة البرنامج."""
        outer = ctk.CTkFrame(self.content, fg_color="transparent")
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(0, weight=1)

        # ── يمين: تغيير كلمة المرور ──────────────────────────────────────────
        card_pass = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=16,
                                  border_width=1, border_color=GOLD)
        card_pass.grid(row=0, column=1, sticky="nsew", padx=20, pady=20)
        
        ctk.CTkLabel(card_pass, text="🔐  تغيير كلمة مرور المالك",
                      font=FA_LG, text_color=GOLD).pack(pady=(18,6))
        ctk.CTkLabel(card_pass, text="أدخل كلمة المرور الحالية ثم الجديدة",
                      font=FA_SM, text_color=TEXT_DIM).pack(pady=(0,14))
        ctk.CTkLabel(card_pass, text="كلمة المرور الحالية", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=20)
        self.sec_old = ctk.CTkEntry(card_pass, show="●", font=FA, height=42,
                                     fg_color=BG_PANEL, border_color=BORDER,
                                     justify="center", placeholder_text="●●●●●●")
        self.sec_old.pack(fill="x", padx=20, pady=(4,10))
        ctk.CTkLabel(card_pass, text="كلمة المرور الجديدة", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=20)
        self.sec_new1 = ctk.CTkEntry(card_pass, show="●", font=FA, height=42,
                                       fg_color=BG_PANEL, border_color=BORDER,
                                       justify="center", placeholder_text="6 أحرف على الأقل")
        self.sec_new1.pack(fill="x", padx=20, pady=(4,0))
        ctk.CTkLabel(card_pass, text="تأكيد كلمة المرور الجديدة", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=20, pady=(10,0))
        self.sec_new2 = ctk.CTkEntry(card_pass, show="●", font=FA, height=42,
                                       fg_color=BG_PANEL, border_color=BORDER,
                                       justify="center", placeholder_text="أعد الكتابة")
        self.sec_new2.pack(fill="x", padx=20, pady=(4,0))
        self.sec_err = ctk.CTkLabel(card_pass, text="", font=FA_SM, text_color=RED)
        self.sec_err.pack(pady=(8,0))
        ctk.CTkButton(card_pass, text="💾  تغيير كلمة المرور", font=FA_LG,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color=BG_DEEP, corner_radius=10, height=44,
                       command=self._do_change_pass).pack(fill="x", padx=20, pady=(6,18))

        # ── يسار: إدارة الترخيص ورخصة النظام ──────────────────────────────────
        card_lic = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=16,
                                 border_width=1, border_color=NEON_DIM)
        card_lic.grid(row=0, column=0, sticky="nsew", padx=20, pady=20)

        from activation import get_hwid, verify_activation
        hwid = get_hwid()
        status, days_left = verify_activation()

        ctk.CTkLabel(card_lic, text="🛡️  ترخيص وحماية النظام",
                      font=FA_LG, text_color=NEON).pack(pady=(18,6))
        ctk.CTkLabel(card_lic, text="معلومات تفعيل رخصة Venom System",
                      font=FA_SM, text_color=TEXT_DIM).pack(pady=(0,14))

        # معرف الجهاز HWID
        ctk.CTkLabel(card_lic, text="المعرف الفريد للجهاز (HWID)", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=20)
        hwid_entry = ctk.CTkEntry(card_lic, font=("Arial", 14, "bold"), height=38,
                                   fg_color=BG_PANEL, border_color=BORDER,
                                   justify="center", text_color=GOLD)
        hwid_entry.insert(0, hwid)
        hwid_entry.configure(state="readonly")
        hwid_entry.pack(fill="x", padx=20, pady=(4,6))

        # زر نسخ الـ HWID
        ctk.CTkButton(card_lic, text="🔗  نسخ معرف الجهاز", font=FA_SM,
                       fg_color="#002244", hover_color="#003366", text_color=CYAN, height=30,
                       command=lambda: self._copy_to_clipboard(hwid)).pack(pady=(0,16))

        # حالة الترخيص
        ctk.CTkLabel(card_lic, text="حالة الترخيص الحالية", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=20)
        
        status_text = "نسخة كاملة مفعلة مدى الحياة ✅" if status == "ACTIVATED" else f"فترة تجريبية مجانية (متبقي {days_left} يوم) ⏳"
        status_color = NEON if status == "ACTIVATED" else CYAN

        ctk.CTkLabel(card_lic, text=status_text, font=("Cairo", 15, "bold"),
                      text_color=status_color).pack(pady=(4,16))

        if status != "ACTIVATED":
            # خيار التفعيل
            ctk.CTkLabel(card_lic, text="مفتاح التفعيل (Activation Key)", font=FA_SM,
                          text_color=TEXT_DIM).pack(anchor="e", padx=20)
            self.lic_entry = ctk.CTkEntry(card_lic, font=("Arial", 14), height=40,
                                           fg_color=BG_PANEL, border_color=BORDER,
                                           justify="center", placeholder_text="أدخل كود التفعيل هنا")
            self.lic_entry.pack(fill="x", padx=20, pady=(4,0))
            
            self.lic_err = ctk.CTkLabel(card_lic, text="", font=FA_SM, text_color=RED)
            self.lic_err.pack(pady=(4,0))

            ctk.CTkButton(card_lic, text="🔑  تفعيل النسخة الكاملة", font=FA_LG,
                           fg_color=NEON_DIM, hover_color="#256b0a",
                           text_color=BG_DEEP, corner_radius=10, height=44,
                           command=self._do_activate_license).pack(fill="x", padx=20, pady=(6,18))
    def _do_change_pass(self):
        old   = self.sec_old.get().strip()
        new1  = self.sec_new1.get().strip()
        new2  = self.sec_new2.get().strip()
        if not verify_owner_pass(old):
            self.sec_err.configure(text="❌  كلمة المرور الحالية غير صحيحة"); return
        if len(new1) < 6:
            self.sec_err.configure(text="⚠  كلمة المرور الجديدة لازم 6 أحرف على الأقل"); return
        if new1 != new2:
            self.sec_err.configure(text="❌  كلمتا المرور الجديدتان غير متطابقتين"); return
        set_owner_pass_hash(_hash(new1))
        messagebox.showinfo("✅  تم", "تم تغيير كلمة مرور المالك بنجاح")
        for e in (self.sec_old, self.sec_new1, self.sec_new2):
            e.delete(0, "end")
        self.sec_err.configure(text="")

    def _copy_to_clipboard(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo("✅ تم النسخ", "تم نسخ معرف الجهاز (HWID) إلى الحافظة بنجاح!")

    def _do_activate_license(self):
        entered = self.lic_entry.get().strip().upper()
        from activation import get_hwid, generate_key_for_hwid, _reg_set
        hwid = get_hwid()
        if entered == generate_key_for_hwid(hwid):
            _reg_set("ActivationKey", entered)
            set_setting("ActivationKey", entered)
            messagebox.showinfo("✅ تم التفعيل", "تم تفعيل النسخة الكاملة لـ Venom System بنجاح!")
            self._refresh_tab()
        else:
            self.lic_err.configure(text="❌ مفتاح التفعيل غير صحيح!")

    def _backup_tab(self):
        """لوحة إدارة النسخ الاحتياطية."""
        outer = ctk.CTkFrame(self.content, fg_color="transparent")
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.columnconfigure(1, weight=2)
        outer.rowconfigure(0, weight=1)
        # ── يسار: أزرار التحكم ──────────────────────────────────────────
        ctrl = ctk.CTkScrollableFrame(outer, fg_color=BG_CARD, corner_radius=14,
                                       border_width=1, border_color=BORDER)
        ctrl.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        ctk.CTkLabel(ctrl, text="💾  النسخ الاحتياطي",
                      font=FA_LG, text_color=GOLD).pack(pady=(16,4))
        ctk.CTkLabel(ctrl,
                      text="يتم حفظ نسخة تلقائية\nعند كل تشغيل للبرنامج\n(آخر 7 نسخ)",
                      font=FA_SM, text_color=TEXT_DIM, justify="center").pack(pady=(0,16))
        ctk.CTkButton(ctrl, text="📁  نسخة احتياطية الآن",
                       font=FA_LG, fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color=BG_DEEP, corner_radius=10, height=46,
                       command=self._manual_backup).pack(fill="x", padx=16, pady=(0,10))
        ctk.CTkButton(ctrl, text="♻  استعادة نسخة من الجهاز",
                       font=FA, fg_color=RED_DIM, hover_color="#5a0a0a",
                       text_color="#fff", corner_radius=10, height=40,
                       command=self._restore_backup).pack(fill="x", padx=16, pady=(0,10))
        ctk.CTkFrame(ctrl, fg_color=BORDER, height=1).pack(fill="x", padx=16, pady=8)
        ctk.CTkLabel(ctrl, text=f"📂  مجلد النسخ:\n{BACKUP_DIR.absolute()}",
                      font=FA_SM, text_color=TEXT_DIM,
                      wraplength=200, justify="center").pack(padx=10, pady=4)
        count = len(list(BACKUP_DIR.glob("backup_*.db"))) if BACKUP_DIR.exists() else 0
        color = NEON if count > 0 else RED
        ctk.CTkLabel(ctrl, text=f"النسخ المحفوظة: {count} / {MAX_BACKUPS}",
                      font=("Cairo",13,"bold"), text_color=color).pack(pady=(4,10))

        # ☁️ المزامنة السحابية تلقائياً
        ctk.CTkFrame(ctrl, fg_color=BORDER, height=1).pack(fill="x", padx=16, pady=8)
        ctk.CTkLabel(ctrl, text="☁️ مزامنة سحابية تلقائية", font=("Cairo", 12, "bold"), text_color=CYAN).pack(pady=(2, 2))
        ctk.CTkLabel(ctrl, text="نسخ احتياطي إلى Google Drive / OneDrive", font=FA_SM, text_color=TEXT_DIM).pack(pady=(0, 6))

        self.cloud_path_var = ctk.StringVar(value=get_setting("cloud_backup_path", "لم يتم تحديد مجلد"))
        self.cloud_lbl = ctk.CTkLabel(ctrl, text=self.cloud_path_var.get(), font=("Cairo", 10), text_color=TEXT_DIM, wraplength=200, justify="center")

        ctk.CTkButton(ctrl, text="🔗 اختر مجلد السحابة", font=FA_SM, fg_color="#002244", hover_color="#003366", text_color=CYAN, height=32,
                       command=self._select_cloud_folder).pack(fill="x", padx=24, pady=4)
        self.cloud_lbl.pack(padx=10, pady=(2, 10))
        # ── يمين: قائمة النسخ ───────────────────────────────────────────
        lst = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=14,
                            border_width=1, border_color=BORDER)
        lst.grid(row=0, column=1, sticky="nsew")
        ctk.CTkLabel(lst, text="📋  النسخ المتوفرة",
                      font=FA_LG, text_color=TEXT_DIM).pack(pady=(14,6))
        scroll = ctk.CTkScrollableFrame(lst, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=8, pady=(0,8))
        self._backup_scroll = scroll
        self._load_backup_list(scroll)
    def _load_backup_list(self, scroll):
        for w in scroll.winfo_children(): w.destroy()
        backups = get_backup_list()
        if not backups:
            ctk.CTkLabel(scroll, text="لا توجد نسخ احتياطية بعد",
                          font=FA_SM, text_color=TEXT_DIM).pack(pady=30)
            return
        for i, b in enumerate(backups):
            row = ctk.CTkFrame(scroll, fg_color=BG_PANEL, corner_radius=8,
                                border_width=1, border_color=BORDER)
            row.pack(fill="x", pady=3)
            if i == 0:
                ctk.CTkLabel(row, text="أحدث", font=("Cairo",10,"bold"),
                              fg_color=NEON_DIM, text_color="#000",
                              corner_radius=4, width=46).pack(side="left", padx=6, pady=8)
            else:
                ctk.CTkLabel(row, text=f"#{i+1}", font=FA_SM,
                              text_color=TEXT_DIM, width=46).pack(side="left", padx=6)
            ctk.CTkLabel(row, text=b["mtime"], font=MONO,
                          text_color=CYAN).pack(side="left", padx=4)
            ctk.CTkLabel(row, text=b["size"], font=FA_SM,
                          text_color=TEXT_DIM).pack(side="left", padx=8)
            ctk.CTkButton(row, text="♻ استعادة", font=FA_SM,
                           fg_color=RED_DIM, hover_color="#5a0a0a",
                           text_color="#fff", corner_radius=6, width=80, height=28,
                           command=lambda p=b["path"]: self._confirm_restore(p)
                           ).pack(side="right", padx=6, pady=6)
    def _manual_backup(self):
        folder = filedialog.askdirectory(title="اختر مجلد حفظ النسخة الاحتياطية")
        if not folder:
            return
        ok, msg = do_manual_backup(folder)
        if ok:
            messagebox.showinfo("✅  تم الحفظ", f"تم حفظ النسخة في:\n{msg}")
            self._load_backup_list(self._backup_scroll)
        else:
            messagebox.showerror("خطأ", msg)
    def _restore_backup(self):
        path = filedialog.askopenfilename(
            title="اختر ملف النسخة الاحتياطية",
            filetypes=[("SQLite DB", "*.db"), ("All Files", "*.*")])
        if path:
            self._confirm_restore(path)
    def _confirm_restore(self, path):
        name = Path(path).name
        if not messagebox.askyesno("⚠  تأكيد الاستعادة",
                f"سيتم استبدال قاعدة البيانات الحالية بـ:\n{name}\n\n"
                "سيتم حفظ نسخة من الحالية تلقائياً قبل الاستعادة.\n\nهل أنت متأكد؟"):
            return
        ok, msg = do_restore(path)
        if ok:
            messagebox.showinfo("✅  تمت الاستعادة", msg)
        else:
            messagebox.showerror("خطأ", msg)

    def _select_cloud_folder(self):
        folder = filedialog.askdirectory(title="اختر مجلد مزامنة Google Drive أو OneDrive")
        if folder:
            set_setting("cloud_backup_path", folder)
            self.cloud_path_var.set(folder)
            self.cloud_lbl.configure(text=folder)
            messagebox.showinfo("✅ تم", "تم حفظ مسار المزامنة السحابية. سيقوم البرنامج بنسخ الاحتياطيات تلقائياً إلى هذا المجلد عند البدء.")

    def _reports_tab(self):
        """لوحة تصدير التقارير — Excel و PDF."""
        outer = ctk.CTkFrame(self.content, fg_color="transparent")
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(0, weight=1)
        # ── يسار: إعدادات التقرير ──────────────────────────────────────
        ctrl = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=BORDER)
        ctrl.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        ctk.CTkLabel(ctrl, text="📄  تصدير التقارير",
                      font=FA_LG, text_color=GOLD).pack(pady=(18,4))
        ctk.CTkLabel(ctrl, text="اختر الفترة ونوع التقرير",
                      font=FA_SM, text_color=TEXT_DIM).pack(pady=(0,16))
        # اختيار الشهر
        ctk.CTkLabel(ctrl, text="الشهر (اتركه فارغاً للكل)", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=20)
        months = ["كل الوقت"]
        # آخر 12 شهر
        for i in range(12):
            d = date.today().replace(day=1)
            for _ in range(i):
                d = (d - timedelta(days=1)).replace(day=1)
            months.append(d.strftime("%Y-%m"))
        self.rpt_month = ctk.CTkComboBox(ctrl, values=months,
                                          font=FA, fg_color=BG_PANEL,
                                          border_color=BORDER, button_color=NEON_DIM,
                                          dropdown_fg_color=BG_CARD,
                                          height=40, justify="center",
                                    text_color="#ffffff", dropdown_text_color="#ffffff")
        self.rpt_month.set(months[1])   # الشهر الحالي
        self.rpt_month.pack(fill="x", padx=20, pady=(4,16))
        # أزرار التصدير — تظهر دايماً، المكتبات تتثبت تلقائياً عند الضغط
        ctk.CTkButton(ctrl, text="📊  تصدير Excel",
                       font=FA_LG, fg_color="#1a4a0a", hover_color="#256b0a",
                       text_color=NEON, corner_radius=10, height=48,
                       command=self._export_excel).pack(fill="x", padx=20, pady=(0,10))
        ctk.CTkButton(ctrl, text="🖨  تصدير PDF",
                       font=FA_LG, fg_color=RED_DIM, hover_color="#5a0a0a",
                       text_color="#fff", corner_radius=10, height=48,
                       command=self._export_pdf).pack(fill="x", padx=20, pady=(0,10))
        ctk.CTkFrame(ctrl, fg_color=BORDER, height=1).pack(fill="x", padx=20, pady=12)
        ctk.CTkLabel(ctrl,
                      text="📋 يحتوي التقرير على:\n"
                           "• ملخص الإيرادات والمصروفات\n"
                           "• صافي الربح\n"
                           "• المعاملات التفصيلية\n"
                           "• المصروفات\n"
                           "• اشتراكات ستنتهي قريباً",
                      font=FA_SM, text_color=TEXT_DIM,
                      justify="right").pack(padx=20, pady=(0,16))
        # ── يمين: معاينة أرقام سريعة ──────────────────────────────────
        prev = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=BORDER)
        prev.grid(row=0, column=1, sticky="nsew")
        ctk.CTkLabel(prev, text="👁  معاينة سريعة",
                      font=FA_LG, text_color=TEXT_DIM).pack(pady=(14,8))
        self._rpt_preview = ctk.CTkScrollableFrame(prev, fg_color="transparent")
        self._rpt_preview.pack(fill="both", expand=True, padx=8, pady=(0,8))
        self._refresh_preview()
        # تحديث المعاينة عند تغيير الشهر
        self.rpt_month.configure(command=lambda _: self._refresh_preview())
    def _refresh_preview(self):
        for w in self._rpt_preview.winfo_children(): w.destroy()
        month = self.rpt_month.get()
        if month == "كل الوقت": month = None
        def _fetch():
            return _report_data(month)
        def _show(data):
            items = [
                ("💰 إيرادات الجيم",    f"{data['gym_rev']:,.0f} ج.م",   NEON),
                ("🏥 إيرادات العلاج",   f"{data['physio_rev']:,.0f} ج.م", CYAN),
                ("🛒 مبيعات المخزون",   f"{data['pos_rev']:,.0f} ج.م",    PURPLE),
                ("📈 إجمالي الإيرادات", f"{data['total_rev']:,.0f} ج.م",  GOLD),
                ("📉 إجمالي المصروفات", f"{data['total_exp']:,.0f} ج.م",  RED),
                ("📊 صافي الربح",        f"{data['net']:,.0f} ج.م",
                 NEON if data["net"] >= 0 else RED),
                ("📝 عدد المعاملات",     str(len(data["transactions"])),   TEXT_MID),
                ("⚠ اشتراكات ستنتهي",   str(len(data["expiring"])),
                 ORANGE if data["expiring"] else NEON),
            ]
            for lbl, val, color in items:
                row = ctk.CTkFrame(self._rpt_preview, fg_color=BG_PANEL,
                                    corner_radius=8, border_width=1, border_color=BORDER)
                row.pack(fill="x", pady=3)
                ctk.CTkLabel(row, text=val, font=("Cairo",13,"bold"),
                              text_color=color).pack(side="left", padx=14, pady=8)
                ctk.CTkLabel(row, text=lbl, font=FA_SM,
                              text_color=TEXT_DIM).pack(side="right", padx=14)
        self.app.run_async(_fetch, _show)
    def _export_excel(self):
        if not _ensure_xlsx():
            import subprocess, sys
            messagebox.showinfo("تثبيت مكتبة", "جاري تثبيت openpyxl...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", "openpyxl"])
            if not _ensure_xlsx():
                messagebox.showerror("خطأ", "فشل تثبيت openpyxl\nثبّتها يدوياً: pip install openpyxl"); return
        month = self.rpt_month.get()
        if month == "كل الوقت": month = None
        month_label = month or "كل_الوقت"
        default_name = f"omar_gym_report_{month_label}.xlsx"
        path = filedialog.asksaveasfilename(
            title="حفظ تقرير Excel",
            defaultextension=".xlsx",
            initialfile=default_name,
            filetypes=[("Excel", "*.xlsx")])
        if not path: return
        def _do():
            data = _report_data(month)
            export_excel(data, path)
            return path
        def _done(p):
            messagebox.showinfo("✅  تم التصدير",
                                 f"تم حفظ تقرير Excel في:\n{p}")
        def _err(e):
            messagebox.showerror("خطأ", f"فشل التصدير:\n{e}")
        self.app.run_async(_do, _done, _err)
    def _export_pdf(self):
        if not _ensure_pdf():
            import subprocess, sys
            messagebox.showinfo("تثبيت مكتبة", "جاري تثبيت reportlab...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", "reportlab"])
            if not _ensure_pdf():
                messagebox.showerror("خطأ", "فشل تثبيت reportlab\nثبّتها يدوياً: pip install reportlab"); return
        month = self.rpt_month.get()
        if month == "كل الوقت": month = None
        month_label = month or "كل_الوقت"
        default_name = f"omar_gym_report_{month_label}.pdf"
        path = filedialog.asksaveasfilename(
            title="حفظ تقرير PDF",
            defaultextension=".pdf",
            initialfile=default_name,
            filetypes=[("PDF", "*.pdf")])
        if not path: return
        def _do():
            data = _report_data(month)
            export_pdf(data, path)
            return path
        def _done(p):
            messagebox.showinfo("✅  تم التصدير",
                                 f"تم حفظ تقرير PDF في:\n{p}")
        def _err(e):
            messagebox.showerror("خطأ", f"فشل التصدير:\n{e}")
        self.app.run_async(_do, _done, _err)

    def _gym_info_tab(self):
        """صفحة تخصيص بيانات الجيم التي تظهر في الإيصالات."""
        outer = ctk.CTkFrame(self.content, fg_color="transparent")
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(0, weight=1)
        # ── يسار: نموذج التعديل ──────────────────────────────────────────
        form = ctk.CTkScrollableFrame(outer, fg_color=BG_CARD, corner_radius=14,
                                       border_width=1, border_color=BORDER)
        form.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        ctk.CTkLabel(form, text="🏪  بيانات الجيم",
                      font=FA_LG, text_color=GOLD).pack(pady=(18,4))
        ctk.CTkLabel(form, text="تظهر هذه البيانات في كل الإيصالات والتقارير",
                      font=FA_SM, text_color=TEXT_DIM).pack(pady=(0,14))
        info = get_gym_info()
        fields = [
            ("اسم الجيم",        "gym_name",    info.get("gym_name",    "")),
            ("العنوان",           "gym_address", info.get("gym_address", "")),
            ("رقم التليفون",      "gym_phone",   info.get("gym_phone",   "")),
            ("رسالة الإيصال",    "gym_slogan",  info.get("gym_slogan",  "")),
        ]
        self._info_entries = {}
        for label, key, value in fields:
            ctk.CTkLabel(form, text=label, font=FA_SM,
                          text_color=TEXT_DIM).pack(anchor="e", padx=20, pady=(8,0))
            e = ctk.CTkEntry(form, font=FA, height=42,
                              fg_color=BG_PANEL, border_color=BORDER,
                              justify="right", placeholder_text=label,
                                     text_color="#ffffff")
            e.insert(0, value)
            e.pack(fill="x", padx=20, pady=(4,0))
            self._info_entries[key] = e
        self._info_err = ctk.CTkLabel(form, text="", font=FA_SM, text_color=RED)
        self._info_err.pack(pady=(5,0))
        # --- UI Scale ---
        ctk.CTkLabel(form, text="حجم الواجهة (التوافق مع دقة الشاشة):", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=20, pady=(4,0))
        self.scale_var = ctk.StringVar(value=get_setting("ui_scale", "1.0"))
        scales = {"صغير جداً (80%)": "0.8", "صغير (90%)": "0.9", "طبيعي (100%)": "1.0", "كبير (110%)": "1.1", "كبير جداً (120%)": "1.2"}
        current_scale_val = get_setting("ui_scale", "1.0")
        current_scale_name = [k for k, v in scales.items() if v == current_scale_val]
        current_scale_name = current_scale_name[0] if current_scale_name else "طبيعي (100%)"
        self.scale_cb = ctk.CTkComboBox(form, values=list(scales.keys()), font=FA, height=42,
                                         fg_color=BG_PANEL, border_color=BORDER, justify="right",
                                         command=lambda n: self.scale_var.set(scales[n]))
        self.scale_cb.set(current_scale_name)
        self.scale_cb.pack(fill="x", padx=20, pady=(4,0))
        # --- Thermal Printer Settings ---
        ctk.CTkLabel(form, text="⚙️ إعدادات الطابعة الحرارية:", font=FA_LG,
                      text_color=CYAN).pack(anchor="e", padx=20, pady=(14,0))

        # Auto print checkbox
        self.print_auto_var = ctk.BooleanVar(value=get_setting("receipt_print_auto", "0") == "1")
        self.print_auto_cb = ctk.CTkCheckBox(form, text="طباعة الإيصال تلقائياً فوراً (بدون فتح صفحة المعاينة)", font=FA_SM,
                                             variable=self.print_auto_var, text_color=TEXT_MID, fg_color=NEON, hover_color="#1a5a0a")
        self.print_auto_cb.pack(anchor="e", padx=20, pady=(6,0))

        # Paper width combobox
        ctk.CTkLabel(form, text="مقاس ورق الطابعة الحرارية:", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=20, pady=(6,0))
        self.paper_width_var = ctk.StringVar(value=get_setting("receipt_paper_width", "80mm"))
        self.paper_width_cb = ctk.CTkComboBox(form, values=["80mm", "58mm"], font=FA, height=42,
                                              fg_color=BG_PANEL, border_color=BORDER, justify="right",
                                              variable=self.paper_width_var)
        self.paper_width_cb.pack(fill="x", padx=20, pady=(4,0))

        ctk.CTkButton(form, text="💾  حفظ البيانات", font=FA_LG,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color=BG_DEEP, corner_radius=10, height=46,
                       command=self._save_gym_info).pack(fill="x", padx=20, pady=(14,18))
        # ── يمين: معاينة الإيصال ─────────────────────────────────────────
        prev = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=14,
                             border_width=1, border_color=BORDER)
        prev.grid(row=0, column=1, sticky="nsew")
        ctk.CTkLabel(prev, text="🖨  معاينة الإيصال",
                      font=FA_LG, text_color=TEXT_DIM).pack(pady=(14,8))
        self._receipt_preview = ctk.CTkTextbox(
            prev, font=("Courier New", 12),
            fg_color="#0a0a0a", text_color=NEON,
            border_width=1, border_color=BORDER,
            wrap="none", state="disabled")
        self._receipt_preview.pack(fill="both", expand=True, padx=12, pady=(0,12))
        self._refresh_receipt_preview()
        # تحديث المعاينة عند الكتابة
        for e in self._info_entries.values():
            e.bind("<KeyRelease>", lambda _: self._refresh_receipt_preview())
    def _refresh_receipt_preview(self):
        """بنيّ معاينة الإيصال من القيم الحالية في الحقول."""
        name    = self._info_entries["gym_name"].get().strip()    or "Omar Gym"
        address = self._info_entries["gym_address"].get().strip() or ""
        phone   = self._info_entries["gym_phone"].get().strip()   or ""
        slogan  = self._info_entries["gym_slogan"].get().strip()  or "شكراً لثقتكم"
        W = 32
        def center(t): return t.center(W)
        lines = []
        lines.append("=" * W)
        lines.append(center(name))
        if address: lines.append(center(address))
        if phone:   lines.append(center(f"📞 {phone}"))
        lines.append(center("إيصــــال دفــــع"))
        lines.append("=" * W)
        lines.append(f"التاريخ : {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        lines.append(f"الموظف  : موظف")
        lines.append("العميل  : عميل")
        lines.append("-" * W)
        lines.append("الخدمة  : اشتراك شهري")
        lines.append("المبلغ  : 350 ج.م")
        lines.append("القسم   : gym")
        lines.append("=" * W)
        lines.append(center(slogan))
        lines.append("=" * W)
        text = "\n".join(lines)
        self._receipt_preview.configure(state="normal")
        self._receipt_preview.delete("1.0", "end")
        self._receipt_preview.insert("1.0", text)
        self._receipt_preview.configure(state="disabled")
    def _save_gym_info(self):
        name    = self._info_entries["gym_name"].get().strip()
        address = self._info_entries["gym_address"].get().strip()
        phone   = self._info_entries["gym_phone"].get().strip()
        slogan  = self._info_entries["gym_slogan"].get().strip()
        if not name:
            self._info_err.configure(text="⚠  اسم الجيم مطلوب"); return
        save_gym_info(name, address, phone, slogan)
        # Save scale
        set_setting("ui_scale", self.scale_var.get())
        # Save thermal printer settings
        set_setting("receipt_print_auto", "1" if self.print_auto_var.get() else "0")
        set_setting("receipt_paper_width", self.paper_width_var.get())
        try:
            scale = float(self.scale_var.get())
            import customtkinter as ctk
            ctk.set_widget_scaling(scale)
            ctk.set_window_scaling(scale)
        except: pass
        self._info_err.configure(text="")
        from tkinter import messagebox
        messagebox.showinfo("✅  تم الحفظ",
                             "تم حفظ بيانات الجيم وتحديث حجم الواجهة بنجاح\n"
                             "ستظهر في جميع الإيصالات والتطبيقات الحالية")
        self._refresh_receipt_preview()

    def _attendance_tab(self):
        """سجل الحضور الكامل للمالك مع فلتر بالتاريخ."""
        outer = ctk.CTkFrame(self.content, fg_color="transparent")
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(1, weight=1)
        # ── Filter bar ──
        fbar = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=12,
                             border_width=1, border_color=BORDER)
        fbar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(fbar, text="📷  سجل الحضور",
                      font=FA_LG, text_color=CYAN).pack(side="right", padx=16, pady=10)
        self._att_date = ctk.CTkEntry(fbar, placeholder_text="التاريخ YYYY-MM-DD",
                                       font=FA, fg_color=BG_PANEL,
                                       border_color=BORDER, height=36,
                                       justify="center", width=160,
                                     text_color="#ffffff")
        self._att_date.insert(0, date.today().isoformat())
        self._att_date.pack(side="left", padx=(8, 4), pady=8)
        
        ctk.CTkButton(fbar, text="🔍  بحث", font=FA,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=8,
                       height=36, width=90,
                       command=self._load_attendance).pack(side="left", padx=4)
        ctk.CTkButton(fbar, text="اليوم", font=FA_SM,
                       fg_color=BORDER_LIT, hover_color=BORDER,
                       text_color=TEXT_MID, corner_radius=8,
                       height=36, width=70,
                       command=self._att_today).pack(side="left", padx=4)
        self._att_count = ctk.CTkLabel(fbar, text="",
                                        font=FA, text_color=CYAN)
        self._att_count.pack(side="left", padx=12)
        
        # ── Stats bar (placeholders first) ────────────────────────────────────
        stats_bar = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=12,
                                  border_width=1, border_color=BORDER)
        stats_bar.grid(row=1, column=0, sticky="ew", pady=(0,8))
        stats_bar.columnconfigure((0,1,2,3), weight=1)
        
        stat_boxes = []
        for i, lbl in enumerate([
            "إجمالي الزيارات",
            "متوسط آخر 4 أسابيع",
            "أكثر يوم ازدحاماً",
            "الأكثر حضوراً (الشهر)",
        ]):
            box = ctk.CTkFrame(stats_bar, fg_color=BG_PANEL, corner_radius=8)
            box.grid(row=0, column=i, padx=8, pady=8, sticky="nsew")
            val_lbl = ctk.CTkLabel(box, text="⏳", font=("Cairo",13,"bold"), text_color=TEXT_DIM)
            val_lbl.pack(pady=(6,0))
            ctk.CTkLabel(box, text=lbl, font=FA_SM, text_color=TEXT_DIM).pack(pady=(0,6))
            stat_boxes.append(val_lbl)
            
        # ── Table ──
        tbl_frame = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=12,
                                  border_width=1, border_color=BORDER)
        tbl_frame.grid(row=2, column=0, sticky="nsew")
        cols = ("ID", "الاسم", "وقت الدخول", "الطريقة")
        self._att_tree = ttk.Treeview(tbl_frame, columns=cols,
                                       show="headings", height=20)
        widths = [60, 220, 180, 100]
        for col, w in zip(cols, widths):
            self._att_tree.heading(col, text=col)
            self._att_tree.column(col, width=w, anchor="center")
        vsb = ttk.Scrollbar(tbl_frame, orient="vertical",
                             command=self._att_tree.yview)
        self._att_tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="left", fill="y")
        self._att_tree.pack(fill="both", expand=True, padx=(0, 0))
        self._att_tree.tag_configure("odd", background="#0d0d1a")
        self._att_tree.tag_configure("even", background=BG_PANEL)
        
        # Load stats asynchronously
        def _fetch_all_tab_data():
            conn = get_db()
            c = conn.cursor()
            
            c.execute("SELECT COUNT(*) FROM attendance WHERE status = 'success'")
            total_all = c.fetchone()[0]
            
            four_weeks_ago = (datetime.now() - timedelta(days=28)).strftime("%Y-%m-%d")
            c.execute("""SELECT COALESCE(COUNT(*)/28.0, 0) FROM attendance
                         WHERE check_in >= ? AND status = 'success'""", (four_weeks_ago,))
            avg_day = c.fetchone()[0]
            
            c.execute("""SELECT strftime('%w', check_in) as dow, COUNT(*) as cnt
                         FROM attendance WHERE status = 'success' GROUP BY dow ORDER BY cnt DESC LIMIT 1""")
            row = c.fetchone()
            days_ar = ["الأحد","الاثنين","الثلاثاء","الأربعاء","الخميس","الجمعة","السبت"]
            busiest = days_ar[int(row["dow"])] if row else "—"
            
            current_month = datetime.now().strftime("%Y-%m")
            c.execute("""SELECT member_name, COUNT(*) as cnt FROM attendance
                         WHERE check_in LIKE ? AND status = 'success'
                         GROUP BY member_id ORDER BY cnt DESC LIMIT 1""", (current_month + "%",))
            row2 = c.fetchone()
            top_member = f"{row2['member_name']} ({row2['cnt']})" if row2 else "—"
            conn.close()
            
            return total_all, avg_day, busiest, top_member

        def _update_ui(result):
            if not stats_bar.winfo_exists():
                return
            total_all, avg_day, busiest, top_member = result
            stat_boxes[0].configure(text=str(total_all), text_color=CYAN)
            stat_boxes[1].configure(text=f"{avg_day:.1f}/يوم", text_color=NEON)
            stat_boxes[2].configure(text=busiest, text_color=GOLD)
            stat_boxes[3].configure(text=top_member, text_color=ORANGE)
            
        self.app.run_async(_fetch_all_tab_data, _update_ui)
        self._load_attendance()
        
    def _att_today(self):
        self._att_date.delete(0, "end")
        self._att_date.insert(0, date.today().isoformat())
        self._load_attendance()
        
    def _load_attendance(self):
        for row in self._att_tree.get_children():
            self._att_tree.delete(row)
        d = self._att_date.get().strip() or date.today().isoformat()
        d_like = d + "%"
        
        def _fetch():
            conn = get_db()
            c = conn.cursor()
            c.execute("""SELECT member_id, member_name, check_in, method
                         FROM attendance
                         WHERE check_in LIKE ? AND status = 'success'
                         ORDER BY check_in DESC""", (d_like,))
            rows = c.fetchall()
            conn.close()
            return rows
            
        def _populate(rows):
            if not self._att_tree.winfo_exists():
                return
            self._att_count.configure(text=f"إجمالي الزيارات: {len(rows)}")
            for i, (mid, name, ts, method) in enumerate(rows):
                tag = "even" if i % 2 == 0 else "odd"
                self._att_tree.insert("", "end",
                                       values=(mid, name, ts[:19], method or "barcode"),
                                       tags=(tag,))
                                       
        self.app.run_async(_fetch, _populate)

    def _expired_members_tab(self):
        """
        Expired Members Dashboard — shows all members where end_date < today.
        SQL uses date('now') for strict ISO 8601 TEXT comparison, which
        is the correct way to compare dates stored as TEXT in SQLite.
        Edge case: empty result → shows a clean "all good" state.
        """
        outer = ctk.CTkFrame(self.content, fg_color="transparent")
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(1, weight=1)
        # ── Header + stats bar ────────────────────────────────────────────────
        hdr = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=12,
                            border_width=1, border_color=RED_DIM)
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        
        # Grid layout configuration for header
        hdr.columnconfigure(0, weight=0) # count label
        hdr.columnconfigure(1, weight=0) # refresh button
        hdr.columnconfigure(2, weight=1) # search entry
        hdr.columnconfigure(3, weight=0) # title
        
        ctk.CTkLabel(hdr, text="⏰  الاشتراكات المنتهية",
                      font=FA_LG, text_color=RED).grid(
                      row=0, column=3, padx=16, pady=12, sticky="e")
                      
        self._owner_exp_search_var = ctk.StringVar()
        self._owner_exp_search_var.trace_add("write", lambda *args: self._on_owner_exp_search_changed())
        
        self._owner_exp_search_ent = ctk.CTkEntry(hdr, placeholder_text="🔍 بحث باسم العضو أو الموبايل...", font=FA,
                                                   fg_color=BG_PANEL, border_color=BORDER,
                                                   justify="right", height=34, width=220,
                                                   text_color="#ffffff", textvariable=self._owner_exp_search_var)
        self._owner_exp_search_ent.grid(row=0, column=2, padx=16, pady=12, sticky="e")

        self._exp_count_lbl = ctk.CTkLabel(hdr, text="",
                                            font=FA, text_color=ORANGE)
        self._exp_count_lbl.grid(row=0, column=0, padx=16, sticky="w")
        
        ctk.CTkButton(hdr, text="🔄  تحديث", font=FA_SM,
                       fg_color=RED_DIM, hover_color="#5a0a0a",
                       text_color=RED, corner_radius=8,
                       height=34, width=90,
                       command=self._load_expired).grid(
                       row=0, column=1, padx=8, sticky="w")
                       
        # ── Scrollable member cards ───────────────────────────────────────────
        self._exp_scroll = ctk.CTkScrollableFrame(
            outer, fg_color="transparent",
            corner_radius=12)
        self._exp_scroll.grid(row=1, column=0, sticky="nsew")
        self._exp_scroll.columnconfigure(0, weight=1)
        self._load_expired()

    def _on_owner_exp_search_changed(self):
        if hasattr(self, "_owner_exp_search_timer") and self._owner_exp_search_timer:
            self.content.after_cancel(self._owner_exp_search_timer)
        self._owner_exp_search_timer = self.content.after(250, self._load_expired)

    def _load_expired(self):
        self._exp_load_id += 1
        current_load_id = self._exp_load_id
        search_txt = self._owner_exp_search_var.get().strip() if hasattr(self, "_owner_exp_search_var") else ""

        for w in self._exp_scroll.winfo_children():
            w.destroy()

        loading_lbl = ctk.CTkLabel(self._exp_scroll, text="⏳ جاري تحميل الاشتراكات المنتهية...", font=FA_LG, text_color=TEXT_DIM)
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
            if not self._exp_scroll.winfo_exists():
                return
            if self._exp_load_id != current_load_id:
                return

            loading_lbl.destroy()

            # ── Edge case: no expired members ─────────────────────────────────────
            if not rows:
                self._exp_count_lbl.configure(text="لا توجد اشتراكات منتهية")
                empty = ctk.CTkFrame(self._exp_scroll, fg_color=BG_CARD,
                                      corner_radius=14, border_width=1,
                                      border_color=NEON_DIM)
                empty.pack(fill="x", pady=20, padx=10)
                ctk.CTkLabel(empty, text="✅",
                              font=("Arial", 48)).pack(pady=(20, 4))
                ctk.CTkLabel(empty,
                              text="جميع الاشتراكات سارية المفعول",
                              font=FA_LG, text_color=NEON).pack()
                ctk.CTkLabel(empty,
                              text="لا يوجد أي عضو منتهي الاشتراك حالياً",
                              font=FA_SM, text_color=TEXT_DIM).pack(pady=(2, 20))
                return

            self._exp_count_lbl.configure(
                text=f"إجمالي المنتهيين: {len(rows)} عضو")

            self._all_exp_rows = rows
            self._exp_render_idx = 0
            self._render_next_exp_chunk()

        self.app.run_async(_fetch, _on_fetched)

    def _render_next_exp_chunk(self):
        chunk_size = 20
        rows = self._all_exp_rows
        start_idx = self._exp_render_idx
        end_idx = min(start_idx + chunk_size, len(rows))

        if hasattr(self, "_owner_load_more_btn") and self._owner_load_more_btn.winfo_exists():
            self._owner_load_more_btn.destroy()

        for idx in range(start_idx, end_idx):
            row = rows[idx]
            days_exp  = row["days_expired"] or 0
            debt      = float(row["remaining_debt"] or 0.0)
            has_debt  = debt > 0.0

            if days_exp <= 7:
                border_c, badge_c = ORANGE, "#2A1500"
            elif days_exp <= 30:
                border_c, badge_c = RED, RED_DIM
            else:
                border_c, badge_c = "#FF0000", "#3a0000"

            card = ctk.CTkFrame(self._exp_scroll, fg_color=BG_CARD,
                                 corner_radius=12, border_width=1,
                                 border_color=border_c)
            card.pack(fill="x", padx=8, pady=4)
            card.columnconfigure(1, weight=1)

            # Days-expired badge
            badge = ctk.CTkLabel(card,
                                  text=f"منذ\n{days_exp}ي",
                                  font=("Cairo", 11, "bold"),
                                  text_color=border_c,
                                  fg_color=badge_c,
                                  corner_radius=8,
                                  width=54, height=48)
            badge.grid(row=0, column=0, rowspan=2, padx=(10, 0), pady=10, sticky="ns")

            # Member info
            ctk.CTkLabel(card, text=row["name"],
                          font=FA_LG, text_color="#ccc",
                          anchor="e").grid(row=0, column=1, sticky="e",
                                           padx=10, pady=(10, 0))
            detail = f"📱 {row['mobile'] or '—'}   |   📅 انتهى: {row['end_date'][:10]}"
            if has_debt:
                detail += f"   |   💳 دين: {debt:.0f} ج.م"
            ctk.CTkLabel(card, text=detail,
                          font=FA_SM,
                          text_color=ORANGE if has_debt else TEXT_DIM,
                          anchor="e").grid(row=1, column=1, sticky="e",
                                            padx=10, pady=(0, 10))

            # Quick-renew button
            ctk.CTkButton(card, text="🔄 تجديد",
                           font=FA_SM,
                           fg_color=NEON_DIM, hover_color="#256b0a",
                           text_color="#000", corner_radius=8,
                           width=80, height=34,
                           command=lambda mid=row["id"], n=row["name"],
                                          ed=row["end_date"]:
                               RenewDialog(self.app, mid, n, ed,
                                           on_done=self._load_expired)
                           ).grid(row=0, column=2, rowspan=2,
                                  padx=10, pady=10)

        self._exp_render_idx = end_idx

        if end_idx < len(rows):
            self._owner_load_more_btn = ctk.CTkButton(self._exp_scroll, text="➕ عرض المزيد من الأعضاء...",
                                                       font=FA, fg_color=BG_PANEL, hover_color=BG_CARD,
                                                       text_color=NEON, corner_radius=10, height=44,
                                                       command=self._render_next_exp_chunk)
            self._owner_load_more_btn.pack(fill="x", padx=8, pady=12)


    def _audit_tab(self):
        """سجل كل التعديلات الحساسة — من حذف ومنح وتجديد وتجميد."""
        outer = ctk.CTkFrame(self.content, fg_color="transparent")
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(1, weight=1)
        # ── Filter bar ────────────────────────────────────────────────────────
        fbar = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=12,
                             border_width=1, border_color=BORDER)
        fbar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(fbar, text="🔍  سجل التعديلات",
                      font=FA_LG, text_color=GOLD).pack(side="right", padx=16, pady=10)
        self._audit_search = ctk.CTkEntry(fbar, placeholder_text="بحث...",
                                           font=FA, fg_color=BG_PANEL,
                                           border_color=BORDER, height=36, width=200,
                                     text_color="#ffffff")
        self._audit_search.pack(side="left", padx=(8, 4), pady=8)
        self._audit_search.bind("<KeyRelease>", lambda _: self._load_audit())
        self._audit_date = ctk.CTkEntry(fbar, placeholder_text="YYYY-MM-DD",
                                         font=FA, fg_color=BG_PANEL,
                                         border_color=BORDER, height=36, width=130,
                                     text_color="#ffffff")
        self._audit_date.pack(side="left", padx=4, pady=8)
        ctk.CTkButton(fbar, text="🔍", font=FA,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=8, height=36, width=50,
                       command=self._load_audit).pack(side="left", padx=4)
        ctk.CTkButton(fbar, text="اليوم", font=FA_SM,
                       fg_color=BORDER_LIT, hover_color=BORDER,
                       text_color=TEXT_MID, corner_radius=8, height=36, width=70,
                       command=self._audit_today).pack(side="left", padx=4)
        self._audit_count = ctk.CTkLabel(fbar, text="", font=FA_SM, text_color=CYAN)
        self._audit_count.pack(side="left", padx=12)
        # ── Treeview ─────────────────────────────────────────────────────────
        tbl = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=12,
                            border_width=1, border_color=BORDER)
        tbl.grid(row=1, column=0, sticky="nsew")

        cols = ("الوقت", "الموظف", "الإجراء", "الهدف", "التفاصيل")
        self._audit_tree = ttk.Treeview(tbl, columns=cols,
                                         show="headings", style="Audit.Treeview")
        ws = {"الوقت": 140, "الموظف": 110, "الإجراء": 150,
              "الهدف": 140, "التفاصيل": 280}
        for col in cols:
            self._audit_tree.heading(col, text=col)
            self._audit_tree.column(col, width=ws[col], anchor="center")
        # Row colors by action type
        self._audit_tree.tag_configure("delete", foreground="#ff4d4d")
        self._audit_tree.tag_configure("add",    foreground="#2ed573")
        self._audit_tree.tag_configure("renew",  foreground="#54a0ff")
        self._audit_tree.tag_configure("freeze", foreground="#ffa502")
        self._audit_tree.tag_configure("other",  foreground="#a4b0be")
        sc_y = ttk.Scrollbar(tbl, orient="vertical",   command=self._audit_tree.yview)
        sc_x = ttk.Scrollbar(tbl, orient="horizontal", command=self._audit_tree.xview)
        self._audit_tree.configure(yscrollcommand=sc_y.set, xscrollcommand=sc_x.set)
        sc_y.pack(side="right",  fill="y",  pady=(8, 0), padx=(0, 6))
        sc_x.pack(side="bottom", fill="x",  padx=8,     pady=(0, 6))
        self._audit_tree.pack(side="left", fill="both", expand=True,
                               padx=(8, 0), pady=(8, 0))
        self._load_audit()
    def _audit_today(self):
        self._audit_date.delete(0, "end")
        self._audit_date.insert(0, date.today().isoformat())
        self._load_audit()
    def _load_audit(self):
        for row in self._audit_tree.get_children():
            self._audit_tree.delete(row)
        search = self._audit_search.get().strip() if hasattr(self, "_audit_search") else ""
        d      = self._audit_date.get().strip()    if hasattr(self, "_audit_date")   else ""
        
        def _fetch():
            from database import get_db
            conn = get_db()
            c = conn.cursor()
            query  = "SELECT timestamp, staff_name, action, target, details FROM audit_log WHERE 1=1"
            params = []
            if d:
                query += " AND date(timestamp) = ?"
                params.append(d)
            if search:
                query += " AND (action LIKE ? OR target LIKE ? OR staff_name LIKE ?)"
                params += [f"%{search}%", f"%{search}%", f"%{search}%"]
            query += " ORDER BY id DESC LIMIT 500"  # LIMIT prevents memory overload on large logs
            c.execute(query, params)
            return c.fetchall()
            
        def _populate(rows):
            if not self._audit_tree.winfo_exists():
                return
            self._audit_count.configure(text=f"{len(rows)} إجراء")
            for row in rows:
                action = row["action"] or ""
                if "حذف" in action:     tag = "delete"
                elif "إضافة" in action: tag = "add"
                elif "تجديد" in action: tag = "renew"
                elif "تجميد" in action: tag = "freeze"
                else:                    tag = "other"
                self._audit_tree.insert("", "end", tags=(tag,), values=(
                    row["timestamp"][:16],
                    row["staff_name"] or "—",
                    action,
                    row["target"]  or "—",
                    row["details"] or "—",
                ))
                
        self.app.run_async(_fetch, _populate)

    def _whatsapp_tab(self):
        """لوحة إرسال واتساب للمشتركين المنتهيين أو أصحاب الديون."""
        outer = ctk.CTkFrame(self.content, fg_color="transparent")
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(3, weight=1)  # 0=bridge, 1=header, 2=categories, 3=content

        # ── Bridge Status Banner + Meta API Setup ─────────────────────────────
        from database import get_setting, set_setting

        # تحقق من إعدادات الـ API
        saved_token    = get_setting("wa_api_token") or ""
        saved_phone_id = get_setting("wa_phone_id")  or ""
        use_meta_api   = bool(saved_token and saved_phone_id)

        # ═══════════════════════════════════════════════════════════════════════
        # بانر الحالة مع التحذير إن لزم
        # ═══════════════════════════════════════════════════════════════════════
        self._bridge_banner = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=12,
                                            border_width=2,
                                            border_color="#1a4a00" if use_meta_api else "#6b0000")
        self._bridge_banner.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))

        if not use_meta_api:
            # ─── تحذير البان بالأحمر ──────────────────────────────────────────
            warn_fr = ctk.CTkFrame(self._bridge_banner, fg_color="#3a0000", corner_radius=8)
            warn_fr.pack(fill="x", padx=10, pady=(8, 4))
            ctk.CTkLabel(warn_fr,
                         text="⚠️  تحذير: الجسر الصامت الحالي قد يسبب حظر (BAN) لحسابك على واتساب!",
                         font=(FA[0], FA[1], "bold"), text_color="#ff6b6b").pack(side="right", padx=12, pady=8)
            ctk.CTkLabel(warn_fr,
                         text="واتساب يكتشف الأتمتة غير الرسمية ويوقف الحساب مراقبة 24 ساعة أو أكثر",
                         font=FA_SM, text_color="#ffaaaa").pack(side="right", padx=12, pady=(0, 8))

        # ─── شريط الحالة ─────────────────────────────────────────────────────
        status_row = ctk.CTkFrame(self._bridge_banner, fg_color="transparent")
        status_row.pack(fill="x", padx=10, pady=(4, 6))

        status_left = ctk.CTkFrame(status_row, fg_color="transparent")
        status_left.pack(side="right", padx=4)

        if use_meta_api:
            self._bridge_status_dot = ctk.CTkLabel(status_left,
                text="✅  Meta Business API نشطة — إرسال آمن 100% بدون حظر",
                font=FA_SM, text_color=NEON)
        else:
            ctk.CTkLabel(status_left, text="🤖 الجسر الصامت:", font=FA_SM,
                          text_color=TEXT_DIM).pack(side="right", padx=(0, 6))
            self._bridge_status_dot = ctk.CTkLabel(status_left, text="⚪ جارٍ التحقق...",
                                                    font=FA_SM, text_color=TEXT_DIM)
        self._bridge_status_dot.pack(side="right")

        btn_right = ctk.CTkFrame(status_row, fg_color="transparent")
        btn_right.pack(side="left", padx=8)

        if not use_meta_api:
            ctk.CTkButton(btn_right, text="📷  عرض QR للربط",
                           font=FA_SM, fg_color="#1a4a00", hover_color="#256b00",
                           text_color="#25D366", corner_radius=8, height=32, width=140,
                           command=self._show_bridge_qr).pack(side="left", padx=4)
            ctk.CTkButton(btn_right, text="🔄 تحقق",
                           font=FA_SM, fg_color="transparent", hover_color=BG_PANEL,
                           text_color=TEXT_DIM, border_width=1, border_color=BORDER,
                           corner_radius=8, height=32, width=70,
                           command=self._refresh_bridge_status).pack(side="left", padx=4)

        # زر إعدادات Meta API دائماً ظاهر
        ctk.CTkButton(btn_right, text="⚙️  إعداد Meta API الآمن",
                       font=FA_SM,
                       fg_color="#1a3a6b" if not use_meta_api else "#0a4a1a",
                       hover_color="#204a8b" if not use_meta_api else "#0a6b2a",
                       text_color="#7ab8ff" if not use_meta_api else "#25D366",
                       corner_radius=8, height=32, width=160,
                       command=self._show_meta_api_setup).pack(side="left", padx=4)

        # Check status immediately (non-blocking)
        if not use_meta_api:
            self.app.after(200, self._refresh_bridge_status)
        # ── Header ────────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=12,
                            border_width=1, border_color="#1a4a00")
        hdr.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(hdr, text="💬  إرسال واتساب تلقائي",
                      font=FA_LG, text_color="#25D366").pack(side="right", padx=16, pady=10)
        ctk.CTkButton(hdr, text="🔄  تحديث القائمة", font=FA_SM,
                       fg_color="#1a4a00", hover_color="#256b00",
                       text_color="#25D366", corner_radius=8, height=34,
                       command=self._load_wa_members).pack(side="left", padx=16, pady=8)

        # ── Smart Category Tabs ─────────────────────────────────────────────────
        self._wa_category = ctk.StringVar(value="renewal")
        cat_fr = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=12,
                              border_width=1, border_color=BORDER)
        cat_fr.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        cat_inner = ctk.CTkFrame(cat_fr, fg_color="transparent")
        cat_inner.pack(fill="x", padx=8, pady=8)
        self._cat_btns = {}
        categories = [
            ("renewal",  "🟡  تجديد وشيك",   GOLD),
            ("lapsed",   "🔴  انقطعوا",       RED),
            ("winback",  "🟢  استرجاع",       NEON),
            ("debt",     "💳  ديون",          ORANGE),
            ("all",      "⚪️  الكل",           TEXT_DIM),
        ]
        for key, label, color in categories:
            is_active = (key == "renewal")
            b = ctk.CTkButton(cat_inner, text=label, font=FA_SM,
                               fg_color=BG_PANEL if is_active else "transparent",
                               hover_color=BG_PANEL,
                               text_color=color if is_active else TEXT_DIM,
                               border_width=1,
                               border_color=color if is_active else BORDER,
                               corner_radius=8, height=34,
                               command=lambda k=key: self._wa_switch_category(k))
            b.pack(side="left", padx=4)
            self._cat_btns[key] = (b, color)
        self._wa_count = ctk.CTkLabel(cat_inner, text="", font=FA_SM, text_color=TEXT_DIM)
        self._wa_count.pack(side="right", padx=12)
        # ── Left: member list ─────────────────────────────────────────────────
        left = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=12,
                             border_width=1, border_color=BORDER)
        left.grid(row=3, column=0, sticky="nsew", padx=(0, 8))
        ctk.CTkLabel(left, text="المشتركين المستهدفون",
                      font=FA, text_color=TEXT_DIM).pack(pady=(10, 4))
        self._wa_scroll = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self._wa_scroll.pack(fill="both", expand=True, padx=6, pady=(0, 8))
        # ── Right: message editor ─────────────────────────────────────────────
        right = ctk.CTkScrollableFrame(outer, fg_color=BG_CARD, corner_radius=12,
                                       border_width=1, border_color=BORDER)
        right.grid(row=3, column=1, sticky="nsew")
        ctk.CTkLabel(right, text="✏️  تخصيص الرسالة",
                      font=FA, text_color=TEXT_DIM).pack(pady=(10, 4))
        # Template selector
        tmpl_row = ctk.CTkFrame(right, fg_color="transparent")
        tmpl_row.pack(fill="x", padx=12)
        ctk.CTkLabel(tmpl_row, text="قالب:", font=FA_SM,
                      text_color=TEXT_DIM).pack(side="right")
        self._wa_tmpl = ctk.CTkComboBox(
            tmpl_row,
            values=["انتهاء خلال 7 أيام", "انتهاء خلال 3 أيام",
                    "اشتراك منتهي", "تذكير دين", "مخصص"],
            font=FA_SM, fg_color=BG_PANEL, border_color=BORDER,
            button_color=NEON_DIM, dropdown_fg_color=BG_CARD,
            height=34, width=200,
            command=self._load_wa_template,
            text_color="#ffffff", dropdown_text_color="#ffffff")
        self._wa_tmpl.set("انتهاء خلال 7 أيام")
        self._wa_tmpl.pack(side="left", padx=(8, 0), pady=4)
        # Message box
        self._wa_msg = ctk.CTkTextbox(right, font=FA, fg_color=BG_PANEL,
                                       border_color=BORDER, height=100,
                                       wrap="word")
        self._wa_msg.pack(fill="x", padx=12, pady=(6, 0))
        # Variables guide
        ctk.CTkLabel(right,
                      text="المتغيرات: {name} {gym} {date} {debt}",
                      font=("Courier New", 11), text_color=TEXT_DIM).pack(pady=(4, 8))
        ctk.CTkFrame(right, fg_color=BORDER, height=1).pack(fill="x", padx=12)
        # Send all / send selected
        btn_row = ctk.CTkFrame(right, fg_color="transparent")
        btn_row.pack(fill="x", padx=12, pady=10)
        self._wa_send_all_btn = ctk.CTkButton(btn_row, text="📤  إرسال للكل",
                       font=FA, fg_color="#1a4a00", hover_color="#256b00",
                       text_color="#25D366", corner_radius=10, height=42,
                       command=self._wa_send_all)
        self._wa_send_all_btn.pack(side="right", fill="x", expand=True, padx=(4, 0))
        self._wa_send_selected_btn = ctk.CTkButton(btn_row, text="👤  إرسال للمحدد",
                       font=FA, fg_color=BORDER_LIT, hover_color=BORDER,
                       text_color=TEXT_MID, corner_radius=10, height=42,
                       command=self._wa_send_selected)
        self._wa_send_selected_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._wa_status = ctk.CTkLabel(right, text="", font=FA_SM, text_color=NEON)
        self._wa_status.pack(pady=(0, 8))
        # Load default template and members
        self._load_wa_members()

    def _wa_switch_category(self, key: str):
        """يغير الفئة النشطة ويحدث الأزرار والقائمة."""
        self._wa_category.set(key)
        for k, (btn, color) in self._cat_btns.items():
            active = (k == key)
            btn.configure(
                fg_color=BG_PANEL if active else "transparent",
                text_color=color if active else TEXT_DIM,
                border_color=color if active else BORDER
            )
        # تحديث القالب تلقائياً حسب الفئة
        tmpl_map = {
            "renewal": "انتهاء خلال 7 أيام",
            "lapsed":  "مخصص",
            "winback": "اشتراك منتهي",
            "debt":    "تذكير دين",
            "all":     "انتهاء خلال 7 أيام",
        }
        self._wa_tmpl.set(tmpl_map.get(key, "انتهاء خلال 7 أيام"))
        self._load_wa_template()
        self._load_wa_members()
    def _load_wa_template(self, choice=None):
        choice = choice or self._wa_tmpl.get()
        tmpl_map = {
            "انتهاء خلال 7 أيام": WA_TEMPLATES["expiry_7"],
            "انتهاء خلال 3 أيام": WA_TEMPLATES["expiry_3"],
            "اشتراك منتهي":       WA_TEMPLATES["expired"],
            "تذكير دين":          WA_TEMPLATES["debt"],
            "مخصص":               "أكتب رسالتك هنا...",
        }
        self._wa_msg.delete("1.0", "end")
        self._wa_msg.insert("1.0", tmpl_map.get(choice, ""))
    def _load_wa_members(self):
        for w in self._wa_scroll.winfo_children(): w.destroy()
        self._wa_member_vars = {}
        category = self._wa_category.get() if hasattr(self, "_wa_category") else "all"
        # الفلترة الذكية حسب الفئة المختارة
        cat_funcs = {
            "renewal": lambda: get_renewal_due_members(days_ahead=7),
            "lapsed":  lambda: get_lapsed_members(days_absent=7),
            "winback": lambda: get_winback_members(max_days_expired=30),
            "debt":    get_debt_members,
            "all":     lambda: get_members_needing_whatsapp(days_ahead=7),
        }
        members = cat_funcs.get(category, cat_funcs["all"])()
        cat_labels = {
            "renewal": "🟡 تجديد وشيك",
            "lapsed":  "🔴 انقطعوا",
            "winback": "🔵 استرجاع",
            "debt":    "💳 ديون",
            "all":     "⚪ الكل",
        }
        self._wa_count.configure(text=f"{len(members)} مشترك ({cat_labels.get(category,'')})")
        if not members:
            ctk.CTkLabel(self._wa_scroll,
                          text="لا يوجد مشتركين يحتاجون تذكيراً الآن ✅",
                          font=FA_SM, text_color=TEXT_DIM).pack(pady=20)
            self._wa_send_all_btn.configure(state="disabled", text="📤  إرسال للكل")
            self._wa_send_selected_btn.configure(state="disabled")
            return
        gym_info = get_gym_info()
        self._wa_gym_name = gym_info.get("gym_name", "الجيم")
        
        # تعطيل أزرار الإرسال أثناء التحميل التدريجي لحماية البيانات ومنع النقرات المبكرة
        self._wa_send_all_btn.configure(state="disabled", text="⏳ جاري تحميل المشتركين...")
        self._wa_send_selected_btn.configure(state="disabled")
        
        current_cat = category
        chunk_size = 25
        
        def load_chunk(start_idx):
            if not self._wa_scroll.winfo_exists():
                return
            # حماية لمنع تداخل تحميل الفئات عند الضغط بسرعة
            if self._wa_category.get() != current_cat:
                return
                
            end_idx = min(start_idx + chunk_size, len(members))
            for i in range(start_idx, end_idx):
                m = members[i]
                days  = m.get("days_left") or 0
                debt  = float(m.get("remaining_debt") or 0)
                color = RED if days <= 0 else ORANGE if days <= 3 else GOLD
                var = ctk.BooleanVar(value=True)
                mid   = m.get("id")
                if mid is not None:
                    self._wa_member_vars[mid] = (var, m)
                
                row = ctk.CTkFrame(self._wa_scroll, fg_color=BG_PANEL,
                                    corner_radius=8, border_width=1,
                                    border_color=BORDER)
                row.pack(fill="x", pady=3, padx=2)
                
                ctk.CTkCheckBox(row, text="", variable=var,
                                 checkbox_width=18, checkbox_height=18,
                                 fg_color=NEON_DIM, hover_color=NEON).pack(
                                 side="left", padx=6, pady=8)
                                 
                info_fr = ctk.CTkFrame(row, fg_color="transparent")
                info_fr.pack(side="right", fill="x", expand=True, padx=8, pady=6)
                
                badge = f"منذ {abs(days)}ي" if days < 0 else \
                        f"اليوم" if days == 0 else f"{days} أيام"
                ctk.CTkLabel(info_fr, text=m["name"],
                              font=FA, text_color="#ccc").pack(anchor="e")
                
                detail = f"📱 {m['mobile']}  |  📅 {badge}"
                if debt > 0:
                    detail += f"  |  💳 {debt:.0f} ج.م"
                ctk.CTkLabel(info_fr, text=detail, font=FA_SM,
                              text_color=color).pack(anchor="e")
                
                # زر إرسال سريع فردي
                ctk.CTkButton(row, text="💬", font=("Arial", 16),
                               fg_color="transparent", hover_color="#1a4a00",
                               text_color="#25D366", width=36, height=36,
                               command=lambda mem=m: self._wa_send_one(mem)
                               ).pack(side="left", padx=4)
            
            if end_idx < len(members):
                self._wa_status.configure(
                    text=f"⏳ جاري تجهيز القائمة: تم تحميل {end_idx} من {len(members)}", 
                    text_color=GOLD
                )
                self.app.after(5, lambda: load_chunk(end_idx))
            else:
                self._wa_status.configure(text="✅ تم تحميل جميع المشتركين بنجاح", text_color=NEON)
                self._wa_send_all_btn.configure(state="normal", text="📤  إرسال للكل")
                self._wa_send_selected_btn.configure(state="normal")
                
        # بدء الدفعة الأولى فوراً
        load_chunk(0)
    def _build_wa_message(self, member: dict) -> str:
        """Fill in template variables for a specific member."""
        tmpl = self._wa_msg.get("1.0", "end").strip()
        end  = member.get("end_date") or "—"
        debt = float(member.get("remaining_debt") or 0)
        return tmpl.format(
            name=member.get("name", ""),
            gym=getattr(self, "_wa_gym_name", "الجيم"),
            date=end[:10] if end != "—" else "—",
            debt=f"{debt:.0f}")
    def _wa_send_one(self, member: dict):
        msg = self._build_wa_message(member)
        ok, info = send_whatsapp(member["mobile"], msg)
        if ok:
            record_wa_sent(member["id"], member["mobile"],
                           self._wa_tmpl.get(),
                           self.app.current_staff or "owner")
            self._wa_status.configure(
                text=f"✅ تم فتح واتساب لـ {member['name']}", text_color=NEON)
        else:
            self._wa_status.configure(text=f"❌ {info}", text_color=RED)
    def _wa_send_selected(self):
        sel = [(mid, data) for mid, (var, data)
               in self._wa_member_vars.items() if var.get()]
        if not sel:
            messagebox.showwarning("تنبيه", "اختر مشتركاً على الأقل"); return
        # Send one at a time — user confirms each
        mid, data = sel[0]
        self._wa_send_one(data)
    def _wa_send_all(self):
        sel = [(mid, data) for mid, (var, data)
               in self._wa_member_vars.items() if var.get()]
        if not sel:
            messagebox.showwarning("تنبيه", "لا يوجد مشتركون محددون"); return
        # هل الجسر الصامت جاهز؟
        try:
            from wa_bridge_manager import is_ready as bridge_ready, send_bulk_silent
            bridge_active = bridge_ready()
        except Exception:
            bridge_active = False
        send_mode = "🤖 صامت Anti-Ban" if bridge_active else "🌐 متصفح"
        if not messagebox.askyesno("تأكيد الإرسال",
                f"سيتم إرسال {len(sel)} رسالة بوضع: {send_mode}\n\n"
                + ("✅ الإرسال صامت بالكامل وتلقائي!" if bridge_active else
                   "⚠️ سيفتح المتصفح لكل رسالة")
                + "\n\nمتابعة؟"):
            return
        tmpl_name = self._wa_tmpl.get()
        staff     = self.app.current_staff or "owner"
        self._wa_status.configure(
            text=f"⏳ {'جارٍ الإرسال الصامت...' if bridge_active else 'جارٍ الفتح...'}",
            text_color=GOLD)
        if bridge_active:
            # ── الإرسال الصامت المجمع المدار من بايثون لتفادي التعليق وقفل قاعدة البيانات ──
            def _bulk_send():
                from wa_bridge_manager import send_silent
                import time
                import random

                sent = 0
                failed = 0
                total = len(sel)

                for i, (mid, data) in enumerate(sel):
                    # التحقق من أن تبويب الواتساب ما زال مفتوحاً والبرنامج يعمل
                    if not hasattr(self, "_wa_scroll") or not self._wa_scroll.winfo_exists():
                        break

                    # تحديث النص في الواجهة لإظهار التقدم الحالي للمستخدم
                    self.app.after(0, lambda idx=i+1: self._wa_status.configure(
                        text=f"⏳ جاري إرسال الرسالة {idx} من {total}...",
                        text_color=GOLD))

                    msg_content = self._build_wa_message(data)
                    ok, res_info = send_silent(data["mobile"], msg_content)

                    if ok:
                        record_wa_sent(mid, data["mobile"], tmpl_name, staff)
                        sent += 1
                    else:
                        failed += 1
                        print(f"[Python-WA] Failed to send to {data['mobile']}: {res_info}")

                    # تأخير Anti-Ban لتفادي حظر الحساب على واتساب
                    if i < total - 1:
                        # كل 10 رسائل نأخذ استراحة أطول لتقليد السلوك البشري الطبيعي
                        if (i + 1) % 10 == 0:
                            pause_time = random.randint(15, 25)
                            self.app.after(0, lambda p=pause_time: self._wa_status.configure(
                                text=f"☕ استراحة Anti-Ban لمدة {p} ثانية لتجنب الحظر...",
                                text_color=GOLD))
                            time.sleep(pause_time)
                        else:
                            delay_time = random.randint(3, 8)
                            time.sleep(delay_time)

                # تحديث الحالة النهائية في واجهة المستخدم
                if failed == 0:
                    self.app.after(0, lambda: self._wa_status.configure(
                        text=f"✅ تم الإرسال بنجاح لجميع المشتركين ({sent} رسالة)",
                        text_color=NEON))
                else:
                    self.app.after(0, lambda: self._wa_status.configure(
                        text=f"⚠️ تم الإرسال: {sent} نجح، {failed} فشل من أصل {total}",
                        text_color=ORANGE))

            import threading
            threading.Thread(target=_bulk_send, daemon=True).start()
        else:
            # ── الطريقة القديمة (فتح متصفح) في خيط منفصل ───────────────────
            def _fallback_send():
                import time
                sent = 0
                for mid, data in sel:
                    msg = self._build_wa_message(data)
                    ok, _ = send_whatsapp(data["mobile"], msg)
                    if ok:
                        record_wa_sent(mid, data["mobile"], tmpl_name, staff)
                        sent += 1
                    time.sleep(1.5)
                self.app.after(0, lambda: self._wa_status.configure(
                    text=f"✅ {sent} / {len(sel)} رسالة", text_color=NEON))
            import threading
            threading.Thread(target=_fallback_send, daemon=True).start()

    # ── WhatsApp Silent Bridge helpers ────────────────────────────────────────
    def _refresh_bridge_status(self):
        """يتحقق من حالة الجسر الصامت ويحدث البانر."""
        if not hasattr(self, "_bridge_status_dot"):
            return
        def _check():
            try:
                from wa_bridge_manager import get_status
                return get_status()
            except Exception:
                return "offline"
        def _show(status):
            if not hasattr(self, "_bridge_status_dot"):
                return
            configs = {
                "connected":    ("🟢 متصل — الإرسال صامت 100%", NEON),
                "qr_needed":    ("🟡 في انتظار مسح QR",         GOLD),
                "loading":      ("🔵 جارٍ التحميل...",          CYAN),
                "offline":      ("🔴 غير متصل",                  RED),
                "disconnected": ("🔴 انقطع الاتصال",             RED),
            }
            text, color = configs.get(status, (f"⚪ {status}", TEXT_DIM))
            self._bridge_status_dot.configure(text=text, text_color=color)
        self.app.run_async(_check, _show)

    def _show_bridge_qr(self):
        """يعرض نافذة QR Code لربط الواتساب بالجسر الصامت."""
        # Check status first
        try:
            from wa_bridge_manager import get_status, get_qr_base64, is_ready
        except ImportError:
            messagebox.showerror("خطأ", "مدير الجسر غير موجود\n(wa_bridge_manager.py)"); return
        if is_ready():
            messagebox.showinfo("✅ متصل بالفعل",
                                "الواتساب متصل بالفعل!\nالإرسال الصامت جاهز للعمل."); return
        qr_b64 = get_qr_base64()
        if not qr_b64:
            messagebox.showinfo("⏳ انتظر",
                                "الجسر لم يولّد QR Code بعد.\nانتظر 5-10 ثوانٍ وحاول مجدداً.")
            self.app.after(3000, self._refresh_bridge_status)
            return
        # Create QR window
        win = ctk.CTkToplevel(self.app)
        win.title("📷  مسح QR لربط الواتساب الصامت")
        win.geometry("420x520")
        win.configure(fg_color=BG_DEEP)
        win.grab_set()
        win.resizable(False, False)
        ctk.CTkLabel(win, text="📱  اربط الواتساب الصامت",
                      font=FA_LG, text_color="#25D366").pack(pady=(20, 4))
        ctk.CTkLabel(win,
                      text="افتح واتساب من هاتفك\n← الأجهزة المرتبطة ← ربط جهاز\nثم امسح الكود أدناه",
                      font=FA_SM, text_color=TEXT_DIM, justify="center").pack(pady=(0, 14))
        # Decode base64 image and display
        try:
            import base64, io
            from PIL import Image, ImageTk
            # qr_b64 is like "data:image/png;base64,XXXX"
            header, encoded = qr_b64.split(",", 1)
            img_data = base64.b64decode(encoded)
            img = Image.open(io.BytesIO(img_data)).resize((280, 280), Image.LANCZOS)
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(280, 280))
            qr_lbl = ctk.CTkLabel(win, image=ctk_img, text="")
            qr_lbl.image = ctk_img
            qr_lbl.pack(pady=8)
        except ImportError:
            ctk.CTkLabel(win, text="⚠️ مكتبة Pillow غير مثبتة\nشغّل: pip install Pillow",
                          font=FA_SM, text_color=RED).pack(pady=20)
        except Exception as e:
            ctk.CTkLabel(win, text=f"⚠️ خطأ في تحميل QR:\n{e}",
                          font=FA_SM, text_color=RED).pack(pady=20)
        # Status label that auto-refreshes
        status_lbl = ctk.CTkLabel(win, text="⏳ في انتظار المسح...",
                                   font=FA_SM, text_color=GOLD)
        status_lbl.pack(pady=4)
        def _poll_connected():
            """يراقب الاتصال كل 3 ثوانٍ ويغلق النافذة تلقائياً عند النجاح."""
            if not win.winfo_exists():
                return
            try:
                from wa_bridge_manager import is_ready
                if is_ready():
                    status_lbl.configure(text="✅ تم الربط بنجاح! النافذة ستغلق...",
                                         text_color=NEON)
                    self._refresh_bridge_status()
                    win.after(1500, win.destroy)
                    return
            except Exception:
                pass
            win.after(3000, _poll_connected)
        win.after(3000, _poll_connected)
        ctk.CTkButton(win, text="✕  إغلاق", font=FA_SM,
                       fg_color="transparent", hover_color=BG_PANEL,
                       text_color=TEXT_DIM, border_width=1, border_color=BORDER,
                       corner_radius=8, height=36, width=120,
                       command=win.destroy).pack(pady=(8, 20))

    def _show_meta_api_setup(self):
        """
        نافذة إعداد Meta WhatsApp Business API الرسمية.
        تشرح الخطوات بالعربي وتحفظ بيانات الـ API في قاعدة البيانات.
        """
        from database import get_setting, set_setting
        import webbrowser

        win = ctk.CTkToplevel(self.app)
        win.title("⚙️  إعداد Meta WhatsApp Business API الآمن")
        win.geometry("680x780")
        win.configure(fg_color=BG_DEEP)
        win.grab_set()
        win.resizable(False, False)

        # ── Header ────────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(win, fg_color="#0a2a0a", corner_radius=10)
        hdr.pack(fill="x", padx=16, pady=(16, 8))
        ctk.CTkLabel(hdr, text="✅  WhatsApp Business API الرسمية من Meta",
                     font=FA_LG, text_color="#25D366").pack(pady=(12, 4))
        ctk.CTkLabel(hdr, text="الحل الوحيد 100% آمن بدون أي حظر أو مراقبة",
                     font=FA_SM, text_color=NEON).pack(pady=(0, 12))

        # ── Scrollable content ────────────────────────────────────────────────
        scroll = ctk.CTkScrollableFrame(win, fg_color="transparent",
                                         scrollbar_button_color=NEON_DIM)
        scroll.pack(fill="both", expand=True, padx=16, pady=4)

        # ── المميزات ──────────────────────────────────────────────────────────
        feat_card = ctk.CTkFrame(scroll, fg_color=BG_CARD, corner_radius=10,
                                  border_width=1, border_color="#1a4a00")
        feat_card.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(feat_card, text="🎯  مقارنة: Meta API مقابل الجسر الصامت",
                     font=FA, text_color=GOLD).pack(anchor="e", padx=14, pady=(12, 6))
        feats = [
            ("✅  بدون حظر أبداً",          "Meta API مصرّح رسمياً — لا خوف من BAN"),
            ("✅  مجاني 1000 محادثة/شهر",   "مجاني تماماً لكل الجيمات الصغيرة والمتوسطة"),
            ("✅  إرسال فوري وموثوق",        "لا تأخيرات ولا انقطاع"),
            ("❌  الجسر الصامت الحالي",      "غير رسمي ← حظر 24 ساعة أو أكثر كل ما ترسل"),
        ]
        for title, desc in feats:
            row_f = ctk.CTkFrame(feat_card, fg_color="transparent")
            row_f.pack(fill="x", padx=14, pady=3)
            ctk.CTkLabel(row_f, text=title, font=(FA_SM[0], FA_SM[1], "bold"),
                          text_color=NEON if "✅" in title else RED,
                          width=210, anchor="e").pack(side="right")
            ctk.CTkLabel(row_f, text=desc, font=FA_SM,
                          text_color=TEXT_DIM).pack(side="left", padx=8)
        ctk.CTkFrame(feat_card, fg_color=BORDER, height=1).pack(fill="x", padx=14, pady=6)

        # ── خطوات الإعداد ─────────────────────────────────────────────────────
        steps_card = ctk.CTkFrame(scroll, fg_color=BG_CARD, corner_radius=10,
                                   border_width=1, border_color=BORDER)
        steps_card.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(steps_card, text="📋  خطوات الإعداد — مرة واحدة فقط (10 دقائق)",
                     font=FA, text_color=CYAN).pack(anchor="e", padx=14, pady=(12, 6))

        steps = [
            ("1️⃣", "افتح موقع Meta for Developers",
             "اضغط الزر أدناه لفتح الموقع مباشرة في المتصفح"),
            ("2️⃣", "أنشئ تطبيقاً جديداً",
             "Create App ← Business ← اكتب اسم الجيم ← Create"),
            ("3️⃣", "أضف منتج WhatsApp للتطبيق",
             "Add Product ← WhatsApp ← Setup"),
            ("4️⃣", "انسخ Phone Number ID",
             "من قسم API Setup ← ستجد رقماً طويلاً تحت 'Phone number ID'"),
            ("5️⃣", "انسخ Access Token",
             "في نفس الصفحة ← Generate Token ← انسخه وضعه أدناه"),
            ("6️⃣", "اضغط 'اختبار وحفظ' هنا في السيستم",
             "سيتحقق السيستم من البيانات ويحفظها تلقائياً"),
        ]
        for emoji, title, desc in steps:
            step_fr = ctk.CTkFrame(steps_card, fg_color=BG_PANEL, corner_radius=8)
            step_fr.pack(fill="x", padx=14, pady=3)
            ctk.CTkLabel(step_fr, text=emoji, font=("Arial", 18)).pack(side="right", padx=10, pady=10)
            info_fr = ctk.CTkFrame(step_fr, fg_color="transparent")
            info_fr.pack(side="right", fill="x", expand=True, pady=6)
            ctk.CTkLabel(info_fr, text=title, font=(FA[0], FA[1], "bold"),
                          text_color="#ddd", anchor="e").pack(anchor="e")
            ctk.CTkLabel(info_fr, text=desc, font=FA_SM,
                          text_color=TEXT_DIM, anchor="e",
                          wraplength=400, justify="right").pack(anchor="e")

        ctk.CTkButton(steps_card, text="🌐  افتح Meta for Developers الآن",
                       font=FA_SM, fg_color="#1877f2", hover_color="#155ec0",
                       text_color="#fff", corner_radius=8, height=38,
                       command=lambda: webbrowser.open(
                           "https://developers.facebook.com/apps/")
                       ).pack(padx=14, pady=(4, 14))

        # ── حقول الإدخال ──────────────────────────────────────────────────────
        creds_card = ctk.CTkFrame(scroll, fg_color=BG_CARD, corner_radius=10,
                                   border_width=1, border_color=BORDER)
        creds_card.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(creds_card, text="🔑  أدخل بياناتك هنا بعد الإعداد",
                     font=FA, text_color=GOLD).pack(anchor="e", padx=14, pady=(12, 8))

        # Phone Number ID
        r1 = ctk.CTkFrame(creds_card, fg_color="transparent")
        r1.pack(fill="x", padx=14, pady=4)
        ctk.CTkLabel(r1, text="Phone Number ID:", font=FA_SM,
                      text_color=TEXT_DIM, width=130, anchor="e").pack(side="right")
        phone_id_ent = ctk.CTkEntry(r1, font=(FA[0], FA[1]), fg_color=BG_PANEL,
                                     border_color=BORDER, text_color="#fff",
                                     placeholder_text="مثال: 123456789012345",
                                     height=38, justify="left")
        phone_id_ent.pack(side="left", fill="x", expand=True, padx=(8, 0))
        saved_pid = get_setting("wa_phone_id") or ""
        if saved_pid:
            phone_id_ent.insert(0, saved_pid)

        # Access Token
        r2 = ctk.CTkFrame(creds_card, fg_color="transparent")
        r2.pack(fill="x", padx=14, pady=4)
        ctk.CTkLabel(r2, text="Access Token:", font=FA_SM,
                      text_color=TEXT_DIM, width=130, anchor="e").pack(side="right")
        token_ent = ctk.CTkEntry(r2, font=(FA[0], FA[1]), fg_color=BG_PANEL,
                                  border_color=BORDER, text_color="#fff",
                                  placeholder_text="EAAxxxxxxxx...",
                                  height=38, justify="left", show="●")
        token_ent.pack(side="left", fill="x", expand=True, padx=(8, 0))
        saved_tok = get_setting("wa_api_token") or ""
        if saved_tok:
            token_ent.insert(0, saved_tok)

        # زر إظهار/إخفاء التوكن
        def toggle_token_vis():
            token_ent.configure(show="" if token_ent.cget("show") == "●" else "●")
        ctk.CTkButton(creds_card, text="👁  إظهار/إخفاء التوكن", font=FA_SM,
                       fg_color="transparent", hover_color=BG_PANEL,
                       text_color=TEXT_DIM, border_width=1, border_color=BORDER,
                       corner_radius=6, height=30, command=toggle_token_vis
                       ).pack(padx=14, pady=(2, 4))

        # رسالة الحالة
        status_lbl = ctk.CTkLabel(creds_card, text="", font=FA_SM, text_color=NEON)
        status_lbl.pack(pady=4)

        def _test_and_save():
            """اختبر الاتصال وإذا نجح احفظ البيانات."""
            pid = phone_id_ent.get().strip()
            tok = token_ent.get().strip()
            if not pid or not tok:
                status_lbl.configure(
                    text="❌  يرجى ملء Phone Number ID و Access Token",
                    text_color=RED)
                return
            status_lbl.configure(text="⏳  جارٍ الاختبار...", text_color=GOLD)
            win.update()
            try:
                import urllib.request, json, urllib.error
                test_url = (f"https://graph.facebook.com/v17.0/{pid}"
                            f"?access_token={tok}")
                req = urllib.request.Request(test_url)
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read())
                display_num = data.get("display_phone_number") or data.get("id", pid)
                set_setting("wa_api_token", tok)
                set_setting("wa_phone_id",  pid)
                status_lbl.configure(
                    text=f"✅  تم الاتصال بنجاح! رقم واتساب: {display_num}",
                    text_color=NEON)
                win.after(2000, win.destroy)
                win.after(2100, self._refresh_tab)
            except Exception as e:
                err_msg = str(e)
                try:
                    import urllib.error, json
                    if isinstance(e, urllib.error.HTTPError):
                        body = json.loads(e.read())
                        err_msg = body.get("error", {}).get("message", err_msg)
                except Exception:
                    pass
                status_lbl.configure(
                    text=f"❌  خطأ: {err_msg[:120]}",
                    text_color=RED)

        def _clear_api():
            """حذف بيانات Meta API والعودة للجسر الصامت."""
            if messagebox.askyesno("تأكيد",
                    "هل تريد حذف بيانات Meta API؟\n"
                    "⚠️ سيعود السيستم للجسر الصامت الذي قد يسبب الحظر!"):
                set_setting("wa_api_token", "")
                set_setting("wa_phone_id",  "")
                phone_id_ent.delete(0, "end")
                token_ent.delete(0, "end")
                status_lbl.configure(
                    text="🗑  تم المسح — سيُسخدم الجسر الصامت مرة أخرى",
                    text_color=ORANGE)
                win.after(1500, win.destroy)
                win.after(1600, self._refresh_tab)

        btn_fr = ctk.CTkFrame(creds_card, fg_color="transparent")
        btn_fr.pack(fill="x", padx=14, pady=(4, 14))
        ctk.CTkButton(btn_fr, text="🗑  إزالة Meta API", font=FA_SM,
                       fg_color="transparent", hover_color="#3a0000",
                       text_color=RED, border_width=1, border_color=RED,
                       corner_radius=8, height=40, command=_clear_api
                       ).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ctk.CTkButton(btn_fr, text="🔗  اختبار الاتصال وحفظ", font=FA_LG,
                       fg_color="#1a4a00", hover_color="#256b00",
                       text_color="#25D366", corner_radius=8, height=40,
                       command=_test_and_save
                       ).pack(side="right", fill="x", expand=True, padx=(4, 0))

        ctk.CTkButton(win, text="✕  إغلاق", font=FA_SM,
                       fg_color="transparent", hover_color=BG_PANEL,
                       text_color=TEXT_DIM, border_width=1, border_color=BORDER,
                       corner_radius=8, height=36, width=120,
                       command=win.destroy).pack(pady=(4, 12))

    # ── TRAINERS & COMMISSIONS TAB ───────────────────────────────────────────
    def _trainers_tab(self):
        container = ctk.CTkScrollableFrame(self.content, fg_color="transparent")
        container.pack(fill="both", expand=True)
        upper = ctk.CTkFrame(container, fg_color="transparent")
        upper.pack(fill="x", pady=(0, 15))
        upper.columnconfigure(0, weight=3)
        upper.columnconfigure(1, weight=2)
        form_card = ctk.CTkFrame(upper, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        form_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        ctk.CTkLabel(form_card, text="🏃 إضافة مدرب جديد", font=FA_LG, text_color=NEON).pack(pady=10)
        fields = [
            ("الاسم:", "tr_name"),
            ("الموبايل:", "tr_mobile"),
            ("عمولة ثابتة (ج.م):", "tr_fixed"),
            ("عمولة نسبة (%):", "tr_pct"),
            ("الراتب الأساسي (ج.م):", "tr_salary")
        ]
        self.trainer_inputs = {}
        for lbl, attr in fields:
            row = ctk.CTkFrame(form_card, fg_color="transparent")
            row.pack(fill="x", padx=15, pady=4)
            ctk.CTkLabel(row, text=lbl, font=FA_SM, text_color=TEXT_DIM, width=120, anchor="e").pack(side="right")
            ent = ctk.CTkEntry(row, font=FA, fg_color=BG_PANEL, border_color=BORDER, text_color="#fff", justify="right", height=32)
            ent.pack(side="right", fill="x", expand=True)
            self.trainer_inputs[attr] = ent
        self.tr_name = self.trainer_inputs["tr_name"]
        self.tr_mobile = self.trainer_inputs["tr_mobile"]
        self.tr_fixed = self.trainer_inputs["tr_fixed"]
        self.tr_pct = self.trainer_inputs["tr_pct"]
        self.tr_salary = self.trainer_inputs["tr_salary"]
        ctk.CTkButton(form_card, text="حفظ المدرب", font=FA, fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000", height=38, command=self._add_trainer).pack(pady=15, fill="x", padx=15)
        list_card = ctk.CTkFrame(upper, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        list_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        ctk.CTkLabel(list_card, text="قائمة المدربين", font=FA_LG, text_color=TEXT_DIM).pack(pady=10)
        style = ttk.Style()
        style.configure("Trainer.Treeview", background=BG_CARD, foreground="#fff", fieldbackground=BG_CARD, rowheight=30, font=FA_SM)
        style.configure("Trainer.Treeview.Heading", font=FA_SM, background=BG_PANEL, foreground="#000")
        tree_frame = ctk.CTkFrame(list_card, fg_color="transparent")
        tree_frame.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        cols = ("salary", "pct", "fixed", "mobile", "name", "id")
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", style="Trainer.Treeview")
        tree.pack(side="right", fill="both", expand=True)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        vsb.pack(side="left", fill="y")
        tree.configure(yscrollcommand=vsb.set)
        headings = {
            "id": "كود",
            "name": "الاسم",
            "mobile": "الموبايل",
            "fixed": "عمولة ثابتة",
            "pct": "عمولة نسبة",
            "salary": "الراتب"
        }
        for c_col, h_col in headings.items():
            tree.heading(c_col, text=h_col)
            tree.column(c_col, width=80 if c_col in ("id", "fixed", "pct", "salary") else 120, anchor="center")
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT id, name, mobile, commission_fixed, commission_pct, salary FROM trainers ORDER BY id DESC")
        for row in c.fetchall():
            tree.insert("", "end", values=(
                f"{row['salary']:.0f} ج.م",
                f"{row['commission_pct']:.0f}%",
                f"{row['commission_fixed']:.0f} ج.م",
                row["mobile"] or "—",
                row["name"],
                row["id"]
            ))
        def _delete_selected():
            sel = tree.selection()
            if sel:
                vals = tree.item(sel[0], "values")
                self._delete_trainer(vals[5], vals[4])
        ctk.CTkButton(list_card, text="🗑 حذف المدرب المحدد", font=FA_SM, fg_color=RED_DIM, hover_color="#5a0a0a", text_color="#fff", command=_delete_selected).pack(pady=8)
        comm_card = ctk.CTkFrame(container, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        comm_card.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(comm_card, text="📈 سجل عمولات المدربين", font=FA_LG, text_color=CYAN).pack(pady=10)
        comm_frame = ctk.CTkFrame(comm_card, fg_color="transparent")
        comm_frame.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        comm_cols = ("date", "amount", "member", "trainer", "id")
        comm_tree = ttk.Treeview(comm_frame, columns=comm_cols, show="headings", style="Trainer.Treeview")
        comm_tree.pack(side="right", fill="both", expand=True)
        cvsb = ttk.Scrollbar(comm_frame, orient="vertical", command=comm_tree.yview)
        cvsb.pack(side="left", fill="y")
        comm_tree.configure(yscrollcommand=cvsb.set)
        comm_headings = {
            "id": "م",
            "trainer": "المدرب",
            "member": "العضو",
            "amount": "قيمة العمولة",
            "date": "التاريخ"
        }
        for c_col, h_col in comm_headings.items():
            comm_tree.heading(c_col, text=h_col)
            comm_tree.column(c_col, width=120 if c_col != "id" else 60, anchor="center")
        c.execute("""
            SELECT tc.id, t.name as trainer_name, m.name as member_name, tc.amount, tc.date
            FROM trainer_commissions tc
            JOIN trainers t ON tc.trainer_id = t.id
            JOIN members m ON tc.member_id = m.id
            ORDER BY tc.date DESC LIMIT 100
        """)
        for r_comm in c.fetchall():
            comm_tree.insert("", "end", values=(
                r_comm["date"][:16],
                f"{r_comm['amount']:.1f} ج.م",
                r_comm["member_name"],
                r_comm["trainer_name"],
                r_comm["id"]
            ))
        conn.close()
    def _add_trainer(self):
        import sqlite3
        name = self.tr_name.get().strip()
        mobile = self.tr_mobile.get().strip()
        fixed = self.tr_fixed.get().strip()
        pct = self.tr_pct.get().strip()
        salary = self.tr_salary.get().strip()
        if not name:
            messagebox.showwarning("تنبيه", "يجب إدخال اسم المدرب")
            return
            
        try:
            fixed_val = float(fixed) if fixed else 0.0
            pct_val = float(pct) if pct else 0.0
            salary_val = float(salary) if salary else 0.0
        except ValueError:
            messagebox.showerror("خطأ", "يجب إدخال قيم عددية صحيحة للعمولات والراتب")
            return
            
        # التحقق من صحة المدخلات المالية ومنع القيم السالبة أو النسب المستحيلة
        if fixed_val < 0 or pct_val < 0 or salary_val < 0:
            messagebox.showerror("خطأ", "لا يمكن إدخال قيم سالبة للعمولات أو الراتب")
            return
        if pct_val > 100:
            messagebox.showerror("خطأ", "نسبة العمولة لا يمكن أن تتجاوز 100%")
            return
            
        conn = get_db(); c = conn.cursor()
        try:
            c.execute("""INSERT INTO trainers (name, mobile, commission_fixed, commission_pct, salary, created_at)
                         VALUES (?, ?, ?, ?, ?, datetime('now', 'localtime'))""",
                      (name, mobile, fixed_val, pct_val, salary_val))
            conn.commit()
            messagebox.showinfo("نجاح", "تم إضافة المدرب بنجاح!")
            self.tr_name.delete(0, "end")
            self.tr_mobile.delete(0, "end")
            self.tr_fixed.delete(0, "end")
            self.tr_pct.delete(0, "end")
            self.tr_salary.delete(0, "end")
            self._refresh_tab()
        except sqlite3.IntegrityError as e:
            if "UNIQUE" in str(e):
                messagebox.showerror("خطأ", "هذا الاسم مسجل بالفعل لمدرب آخر. يرجى اختيار اسم فريد.")
            else:
                messagebox.showerror("خطأ", f"فشل الإضافة: {e}")
        except Exception as e:
            messagebox.showerror("خطأ", f"فشل الإضافة: {e}")
        finally:
            conn.close()

    def _delete_trainer(self, tr_id, tr_name):
        if messagebox.askyesno("تأكيد", f"هل أنت متأكد من حذف المدرب '{tr_name}'؟"):
            conn = get_db(); c = conn.cursor()
            try:
                c.execute("DELETE FROM trainers WHERE id=?", (tr_id,))
                conn.commit()
                messagebox.showinfo("نجاح", "تم حذف المدرب")
                self._refresh_tab()
            except Exception as e:
                messagebox.showerror("خطأ", f"فشل الحذف: {e}")
            finally:
                conn.close()
    # ── ANALYTICS & HEATMAPS TAB ─────────────────────────────────────────────
    def _analytics_tab(self):
        container = ctk.CTkScrollableFrame(self.content, fg_color="transparent")
        container.pack(fill="both", expand=True)
        peak_card = ctk.CTkFrame(container, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        peak_card.pack(fill="x", pady=(0, 15))
        ctk.CTkLabel(peak_card, text="📊 ساعات الذروة (حسب تسجيلات الدخول)", font=FA_LG, text_color=NEON).pack(pady=10)
        chart_frame = ctk.CTkFrame(peak_card, fg_color=BG_PANEL, corner_radius=10, height=220)
        chart_frame.pack(fill="x", padx=15, pady=(5, 15))
        chart_frame.pack_propagate(False)
        conn = get_db(); c = conn.cursor()
        c.execute("""
            SELECT strftime('%H', check_in) as hr, COUNT(*) as cnt
            FROM attendance
            WHERE status = 'success'
            GROUP BY hr
            ORDER BY hr
        """)
        hours_data = {int(row["hr"]): row["cnt"] for row in c.fetchall()}
        target_hours = list(range(8, 24))
        max_cnt = max(hours_data.values()) if hours_data else 1
        chart_frame.columnconfigure(list(range(len(target_hours))), weight=1)
        chart_frame.rowconfigure(0, weight=1)
        for idx, hr in enumerate(target_hours):
            cnt = hours_data.get(hr, 0)
            height = int((cnt / max_cnt) * 130) + 5
            bar_container = ctk.CTkFrame(chart_frame, fg_color="transparent")
            bar_container.grid(row=0, column=idx, sticky="ns", padx=2, pady=10)
            ctk.CTkLabel(bar_container, text=str(cnt) if cnt > 0 else "", font=("Arial", 10, "bold"), text_color=CYAN).pack(side="top")
            bar = ctk.CTkFrame(bar_container, fg_color=CYAN if cnt == max_cnt else NEON, width=16, height=height, corner_radius=4)
            bar.pack(side="top", fill="y", expand=True)
            bar.pack_propagate(False)
            hr_lbl = f"{hr-12}م" if hr > 12 else (f"{hr}ص" if hr < 12 else "12م")
            ctk.CTkLabel(bar_container, text=hr_lbl, font=FA_SM, text_color=TEXT_MID).pack(side="bottom")
        absent_card = ctk.CTkFrame(container, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        absent_card.pack(fill="both", expand=True)
        ctk.CTkLabel(absent_card, text="⚠️ الأعضاء المتغيبون (لم يحضروا منذ 7 أيام أو أكثر)", font=FA_LG, text_color=RED).pack(pady=10)
        list_frame = ctk.CTkFrame(absent_card, fg_color="transparent")
        list_frame.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        cols = ("action", "last_seen", "mobile", "name", "id")
        tree = ttk.Treeview(list_frame, columns=cols, show="headings", style="Trainer.Treeview")
        tree.pack(side="right", fill="both", expand=True)
        vsb = ttk.Scrollbar(list_frame, orient="vertical", command=tree.yview)
        vsb.pack(side="left", fill="y")
        tree.configure(yscrollcommand=vsb.set)
        headings = {
            "id": "كود",
            "name": "الاسم",
            "mobile": "الموبايل",
            "last_seen": "آخر ظهور",
            "action": "الإجراء"
        }
        for col_name, col_text in headings.items():
            tree.heading(col_name, text=col_text)
            tree.column(col_name, width=120 if col_name != "id" else 60, anchor="center")
        c.execute("""
            SELECT id, name, mobile, 
                   (SELECT MAX(check_in) FROM attendance WHERE member_id = members.id AND status = 'success') as last_seen
            FROM members
            WHERE section='gym' AND date(end_date) >= date('now') AND (freeze_date IS NULL)
        """)
        absentees = []
        import datetime as dt_mod
        limit_dt = dt_mod.datetime.now() - dt_mod.timedelta(days=7)
        for row in c.fetchall():
            last_check_str = row["last_seen"]
            if not last_check_str:
                absentees.append((row["id"], row["name"], row["mobile"], "لم يحضر أبداً"))
            else:
                last_check_dt = dt_mod.datetime.strptime(last_check_str[:10], "%Y-%m-%d")
                if last_check_dt < limit_dt:
                    absentees.append((row["id"], row["name"], row["mobile"], last_check_str[:10]))
        for ab in absentees:
            tree.insert("", "end", values=(
                "أرسل رسالة تذكير",
                ab[3],
                ab[2] or "—",
                ab[1],
                ab[0]
            ))
        conn.close()
        def _send_followup(event=None):
            sel = tree.selection()
            if not sel:
                return
            vals = tree.item(sel[0], "values")
            mem_name = vals[3]
            mem_mobile = vals[2]
            last_seen = vals[1]
            if not mem_mobile or mem_mobile == "—":
                messagebox.showerror("خطأ", "لا يوجد رقم موبايل مسجل لهذا العضو")
                return
            msg = f"مرحباً {mem_name} 👋\nاشتقنا لك في الجيم! لم نرك منذ {last_seen}.\nنتمنى أن تكون بخير وننتظر عودتك لمواصلة التمارين 💪"
            import webbrowser
            import urllib.parse
            phone = mem_mobile.strip()
            if not phone.startswith("+") and not phone.startswith("2"):
                if phone.startswith("0"):
                    phone = "2" + phone
                else:
                    phone = "20" + phone
            url = f"https://web.whatsapp.com/send?phone={phone}&text={urllib.parse.quote(msg)}"
            webbrowser.open(url)
            messagebox.showinfo("واتساب", "تم فتح WhatsApp Web لإرسال الرسالة للمشترك.")
        tree.bind("<Double-1>", _send_followup)
        ctk.CTkButton(absent_card, text="💬 إرسال رسالة تذكير عبر واتساب (نقرتين على العضو)", font=FA_SM, fg_color=PURPLE, hover_color="#8033ff", text_color="#fff", command=_send_followup).pack(pady=8)

    def _api_tab(self):
        """لوحة التحكم بالـ API والربط مع الموبايل."""
        import qrcode
        import socket
        import threading
        import subprocess
        import re
        import sys
        import os
        from api_server import app as api_app, get_local_ip
        from database import get_db

        outer = ctk.CTkFrame(self.content, fg_color="transparent")
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(0, weight=1)

        # ── 1. العمود الأيسر: تشغيل السيرفر والتحكم به ─────────────────────────
        left_card = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=14,
                                 border_width=1, border_color=BORDER)
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        ctk.CTkLabel(left_card, text="📡  سيرفر الربط (API Server)",
                      font=FA_LG, text_color=GOLD).pack(pady=(16, 4))
        ctk.CTkLabel(left_card, text="يتيح لتطبيق الموبايل الاتصال بالكمبيوتر ومزامنة البيانات",
                      font=FA_SM, text_color=TEXT_DIM).pack(pady=(0, 10))

        # مؤشر حالة السيرفر
        status_fr = ctk.CTkFrame(left_card, fg_color=BG_PANEL, corner_radius=8, height=50)
        status_fr.pack(fill="x", padx=16, pady=4)
        status_fr.pack_propagate(False)

        ctk.CTkLabel(status_fr, text="الحالة الحالية:", font=FA, text_color=TEXT_DIM).pack(side="right", padx=12, pady=10)
        self._server_status_lbl = ctk.CTkLabel(status_fr, text="", font=FA)
        self._server_status_lbl.pack(side="left", padx=12, pady=10)

        # اختيار نوع الاتصال (محلي / سحابي)
        self._remote_var = ctk.BooleanVar(value=get_setting("api_remote_enabled", "0") == "1")
        
        def on_remote_toggle():
            if self._remote_var.get():
                set_setting("api_remote_enabled", "1")
                if self.app.api_server_instance is not None:
                    start_tunnel()
            else:
                set_setting("api_remote_enabled", "0")
                stop_tunnel()
                if self.app.api_server_instance is not None:
                    active_port = getattr(self.app, 'api_server_port', 5000)
                    local_ip = get_local_ip()
                    server_url = f"http://{local_ip}:{active_port}"
                    self.app.api_active_url = server_url
                    self._url_ent.configure(state="normal")
                    self._url_ent.delete(0, "end")
                    self._url_ent.insert(0, server_url)
                    self._url_ent.configure(state="readonly")
                    generate_qr(server_url, self._token_ent.get())

        self._remote_chk = ctk.CTkCheckBox(left_card, text="تفعيل الاتصال عن بُعد (عبر الإنترنت خارج الجيم)",
                                            font=FA_SM, variable=self._remote_var,
                                            command=on_remote_toggle)
        self._remote_chk.pack(anchor="e", padx=20, pady=(10, 0))

        # رابط السيرفر
        ctk.CTkLabel(left_card, text="رابط السيرفر / الـ IP الخاص بك:", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=20, pady=(12, 0))

        url_row = ctk.CTkFrame(left_card, fg_color="transparent")
        url_row.pack(fill="x", padx=20, pady=4)

        self._url_ent = ctk.CTkEntry(url_row, font=MONO, height=40,
                                     fg_color=BG_PANEL, border_color=BORDER,
                                     text_color=CYAN, justify="center")
        active_url = getattr(self.app, 'api_active_url', None)
        if not active_url:
            active_port = getattr(self.app, 'api_server_port', 5000)
            local_ip = get_local_ip()
            active_url = f"http://{local_ip}:{active_port}"
        self._url_ent.insert(0, active_url)
        self._url_ent.configure(state="readonly")
        self._url_ent.pack(side="right", fill="x", expand=True, padx=(4, 0))

        def copy_url():
            url_to_copy = self._url_ent.get()
            self.app.clipboard_clear()
            self.app.clipboard_append(url_to_copy)
            messagebox.showinfo("✅ تم النسخ", "تم نسخ رابط السيرفر إلى الحافظة")

        ctk.CTkButton(url_row, text="📋 نسخ", font=FA_SM,
                       fg_color=BORDER_LIT, hover_color=BORDER,
                       text_color=TEXT_MID, corner_radius=8,
                       width=70, height=40, command=copy_url).pack(side="left")

        # أزرار التشغيل والإيقاف
        btn_fr = ctk.CTkFrame(left_card, fg_color="transparent")
        btn_fr.pack(fill="x", padx=20, pady=20)

        # إدارة عمليات الـ Tunnel
        def start_tunnel():
            stop_tunnel()
            
            self._url_ent.configure(state="normal")
            self._url_ent.delete(0, "end")
            self._url_ent.insert(0, "جاري طلب اتصال سحابي آمن...")
            self._url_ent.configure(state="readonly")
            
            # تحديد مسار cloudflared.exe المدمج
            if getattr(sys, 'frozen', False):
                base_dir = os.path.dirname(sys.executable)
                meipass_path = getattr(sys, '_MEIPASS', '')
                paths_to_try = [
                    os.path.join(meipass_path, "cloudflared.exe"),
                    os.path.join(meipass_path, "_internal", "cloudflared.exe"),
                    os.path.join(base_dir, "cloudflared.exe"),
                    os.path.join(base_dir, "_internal", "cloudflared.exe")
                ]
                cloudflared_path = next((p for p in paths_to_try if os.path.exists(p)), None)
                if not cloudflared_path:
                    # في حال عدم وجوده، نحدد مساره الافتراضي في المجلد التنفيذي للتحميل
                    cloudflared_path = os.path.join(base_dir, "_internal", "cloudflared.exe")
            else:
                base_dir = os.path.dirname(os.path.abspath(__file__))
                if os.path.basename(base_dir) == "src":
                    base_dir = os.path.dirname(base_dir)
                cloudflared_path = os.path.join(base_dir, "cloudflared.exe")
                
            # إذا كان الملف غير موجود إطلاقاً، نقوم بتحميله تلقائياً بشكل ديناميكي ومخفي
            if not os.path.exists(cloudflared_path):
                self._url_ent.configure(state="normal")
                self._url_ent.delete(0, "end")
                self._url_ent.insert(0, "تحميل ملفات الشبكة الآمنة...")
                self._url_ent.configure(state="readonly")
                
                def download_and_start():
                    import urllib.request
                    try:
                        os.makedirs(os.path.dirname(cloudflared_path), exist_ok=True)
                        url = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
                        urllib.request.urlretrieve(url, cloudflared_path)
                        # إعادة التشغيل بعد اكتمال التحميل بنجاح
                        self.app.after(0, start_tunnel)
                    except Exception as e:
                        self.app.after(0, lambda: messagebox.showerror("❌ خطأ شبكة", f"فشل تحميل ملفات السحابة الآمنة تلقائياً من الإنترنت. يرجى التأكد من اتصال الجهاز بالإنترنت:\n{e}"))
                        self.app.after(0, lambda: self._url_ent.configure(state="normal"))
                        self.app.after(0, lambda: self._url_ent.delete(0, "end"))
                        self.app.after(0, lambda: self._url_ent.insert(0, "فشل الاتصال السحابي"))
                        self.app.after(0, lambda: self._url_ent.configure(state="readonly"))
                
                threading.Thread(target=download_and_start, daemon=True).start()
                return

            # تشغيل تحديث ذاتي صامت في الخلفية للتأكد من استخدام أحدث نسخة للأمان دائماً
            def run_update():
                try:
                    creationflags = 0
                    if os.name == 'nt':
                        creationflags = subprocess.CREATE_NO_WINDOW
                    subprocess.run([cloudflared_path, "update"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=creationflags)
                except Exception:
                    pass
            threading.Thread(target=run_update, daemon=True).start()

            startupinfo = None
            if os.name == 'nt':
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = subprocess.SW_HIDE
                
            try:
                active_port = getattr(self.app, 'api_server_port', 5000)
                self.app.api_tunnel_process = subprocess.Popen(
                    [cloudflared_path, "tunnel", "--url", f"http://localhost:{active_port}"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    stdin=subprocess.PIPE,
                    text=True,
                    startupinfo=startupinfo
                )
                
                def read_stderr():
                    url_pattern = re.compile(r'https://[a-zA-Z0-9.-]+\.trycloudflare\.com')
                    for line in iter(self.app.api_tunnel_process.stderr.readline, ''):
                        match = url_pattern.search(line)
                        if match:
                            public_url = match.group(0)
                            self.app.after(0, lambda url=public_url: on_tunnel_success(url))
                            break
                            
                threading.Thread(target=read_stderr, daemon=True).start()
                
            except Exception as e:
                self._url_ent.configure(state="normal")
                self._url_ent.delete(0, "end")
                self._url_ent.insert(0, "فشل الاتصال السحابي")
                self._url_ent.configure(state="readonly")
                messagebox.showerror("❌ خطأ Cloudflare", f"فشل تشغيل نفق Cloudflare التلقائي. تأكد من وجود ملف cloudflared.exe:\n{e}")

        def on_tunnel_success(public_url):
            self.app.api_active_url = public_url
            self._url_ent.configure(state="normal")
            self._url_ent.delete(0, "end")
            self._url_ent.insert(0, public_url)
            self._url_ent.configure(state="readonly")
            generate_qr(public_url, self._token_ent.get())

        def stop_tunnel():
            if hasattr(self.app, 'api_tunnel_process') and self.app.api_tunnel_process:
                try:
                    self.app.api_tunnel_process.terminate()
                    self.app.api_tunnel_process.wait(timeout=1)
                except Exception:
                    pass
                self.app.api_tunnel_process = None
            active_port = getattr(self.app, 'api_server_port', 5000)
            local_ip = get_local_ip()
            self.app.api_active_url = f"http://{local_ip}:{active_port}"

        def start_server():
            if self.app.api_server_instance is not None:
                return

            import socket
            def find_available_port(start=5000, end=5010):
                for p in range(start, end + 1):
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                        try:
                            s.bind(('127.0.0.1', p))
                            return p
                        except OSError:
                            continue
                return start

            port = find_available_port(5000, 5010)
            self.app.api_server_port = port

            class ServerThread(threading.Thread):
                def __init__(self, app, host='0.0.0.0', port=5000):
                    threading.Thread.__init__(self)
                    from werkzeug.serving import make_server
                    self.server = make_server(host, port, app)
                    self.ctx = app.app_context()
                    self.ctx.push()
                    self.daemon = True

                def run(self):
                    try:
                        self.server.serve_forever()
                    except Exception:
                        pass

                def shutdown(self):
                    try:
                        self.server.shutdown()
                    except Exception:
                        pass

            try:
                self.app.api_server_instance = ServerThread(api_app, port=port)
                self.app.api_server_instance.start()
                messagebox.showinfo("🟢 تم التشغيل", f"تم تشغيل سيرفر الربط بنجاح على المنفذ {port}!")
                
                if self._remote_var.get():
                    start_tunnel()
                else:
                    local_ip = get_local_ip()
                    server_url = f"http://{local_ip}:{port}"
                    self.app.api_active_url = server_url
                    self._url_ent.configure(state="normal")
                    self._url_ent.delete(0, "end")
                    self._url_ent.insert(0, server_url)
                    self._url_ent.configure(state="readonly")
                    generate_qr(server_url, self._token_ent.get())
                    
                self._update_server_status_ui()
            except Exception as e:
                messagebox.showerror("❌ خطأ", f"فشل تشغيل السيرفر على المنفذ {port}:\n{e}")
                self.app.api_server_instance = None
                self._update_server_status_ui()

        def stop_server():
            if self.app.api_server_instance is None:
                return

            try:
                stop_tunnel()
                self.app.api_server_instance.shutdown()
                self.app.api_server_instance = None
                self.app.api_active_url = None
                messagebox.showinfo("🔴 تم الإيقاف", "تم إيقاف سيرفر الربط ونفق الاتصال بنجاح.")
                self._update_server_status_ui()
            except Exception as e:
                messagebox.showerror("❌ خطأ", f"فشل إيقاف السيرفر بشكل طبيعي:\n{e}")
                self.app.api_server_instance = None
                self._update_server_status_ui()

        self._start_btn = ctk.CTkButton(btn_fr, text="▶️  تشغيل السيرفر", font=FA,
                                         fg_color=NEON_DIM, hover_color="#256b0a",
                                         text_color="#000", corner_radius=10, height=44,
                                         command=start_server)
        self._start_btn.pack(side="right", fill="x", expand=True, padx=(4, 0))

        self._stop_btn = ctk.CTkButton(btn_fr, text="⏹️  إيقاف السيرفر", font=FA,
                                        fg_color=RED_DIM, hover_color="#5a0a0a",
                                        text_color="#fff", corner_radius=10, height=44,
                                        command=stop_server)
        self._stop_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        # ── 2. العمود الأيمن: كود اقتران الموبايل (QR Code) ────────────────────
        right_card = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=14,
                                  border_width=1, border_color=BORDER)
        right_card.grid(row=0, column=1, sticky="nsew")

        ctk.CTkLabel(right_card, text="📱  اقتران تطبيق الموبايل",
                      font=FA_LG, text_color=GOLD).pack(pady=(16, 4))
        ctk.CTkLabel(right_card, text="امسح كود QR من تطبيق الموبايل للاقتران الفوري وتعبئة البيانات تلقائياً",
                      font=FA_SM, text_color=TEXT_DIM, justify="center").pack(pady=(0, 10))

        # استخراج رمز الأمان من قاعدة البيانات
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT value FROM settings WHERE key='api_secret_token'")
        row = c.fetchone()
        if not row:
            import secrets
            token = secrets.token_hex(16)
            c.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('api_secret_token',?)", (token,))
            conn.commit()
        else:
            token = row[0]
        conn.close()

        # حقل عرض رمز الأمان
        ctk.CTkLabel(right_card, text="رمز الأمان الخاص بك (API Key):", font=FA_SM,
                      text_color=TEXT_DIM).pack(anchor="e", padx=20, pady=(6, 0))

        token_row = ctk.CTkFrame(right_card, fg_color="transparent")
        token_row.pack(fill="x", padx=20, pady=4)

        self._token_ent = ctk.CTkEntry(token_row, font=MONO, height=40,
                                       fg_color=BG_PANEL, border_color=BORDER,
                                       text_color=GOLD, justify="center")
        self._token_ent.insert(0, token)
        self._token_ent.configure(state="readonly")
        self._token_ent.pack(side="right", fill="x", expand=True, padx=(4, 0))

        def copy_token():
            self.app.clipboard_clear()
            self.app.clipboard_append(self._token_ent.get())
            messagebox.showinfo("✅ تم النسخ", "تم نسخ رمز الأمان إلى الحافظة")

        ctk.CTkButton(token_row, text="📋 نسخ", font=FA_SM,
                       fg_color=BORDER_LIT, hover_color=BORDER,
                       text_color=TEXT_MID, corner_radius=8,
                       width=70, height=40, command=copy_token).pack(side="left")

        # حاوية كود الـ QR
        self._qr_container = ctk.CTkFrame(right_card, fg_color="#ffffff", corner_radius=10,
                                           border_width=2, border_color=BORDER, width=190, height=190)
        self._qr_container.pack(pady=10)
        self._qr_container.pack_propagate(False)

        self._qr_label = ctk.CTkLabel(self._qr_container, text="", fg_color="#ffffff")
        self._qr_label.pack(fill="both", expand=True, padx=5, pady=5)

        def generate_qr(url, tok):
            qr_data = f"{url}|{tok}"
            qr = qrcode.QRCode(version=1, box_size=6, border=1)
            qr.add_data(qr_data)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
            # تحويل لصورة متوافقة مع CustomTkinter
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(180, 180))
            self._qr_label.configure(image=ctk_img)
            self._qr_label.image = ctk_img

        generate_qr(self._url_ent.get(), token)

        def regenerate_token():
            if not messagebox.askyesno("⚠ تأكيد تغيير الرمز",
                                        "هل أنت متأكد من توليد رمز أمان جديد؟\n"
                                        "سيؤدي هذا إلى إلغاء اقتران جميع الهواتف المتصلة حالياً ويجب عليك مسح كود QR الجديد من الهواتف مرة أخرى."):
                return

            import secrets
            new_tok = secrets.token_hex(16)
            conn = get_db()
            c = conn.cursor()
            c.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('api_secret_token',?)", (new_tok,))
            conn.commit()
            conn.close()

            self._token_ent.configure(state="normal")
            self._token_ent.delete(0, "end")
            self._token_ent.insert(0, new_tok)
            self._token_ent.configure(state="readonly")

            generate_qr(self._url_ent.get(), new_tok)
            messagebox.showinfo("✅ تم التجديد", "تم توليد رمز أمان جديد وتحديث كود QR بنجاح.")

        ctk.CTkButton(right_card, text="🔄  توليد رمز أمان جديد", font=FA_SM,
                       fg_color="transparent", hover_color="#1c1c1c",
                       text_color=GOLD, border_width=1, border_color=GOLD,
                       corner_radius=8, height=36, command=regenerate_token).pack(pady=(6, 16))

        if self.app.api_server_instance is not None:
            if hasattr(self.app, 'api_tunnel_process') and self.app.api_tunnel_process:
                self._remote_var.set(True)

        self._update_server_status_ui()


    def _update_server_status_ui(self):
        if not hasattr(self, '_server_status_lbl'):
            return

        running = self.app.api_server_instance is not None
        if running:
            self._server_status_lbl.configure(text="🟢 يعمل بنجاح (قيد التشغيل)", text_color=NEON)
            self._start_btn.configure(state="disabled")
            self._stop_btn.configure(state="normal")
        else:
            self._server_status_lbl.configure(text="🔴 متوقف (غير نشط)", text_color=RED)
            self._start_btn.configure(state="normal")
            self._stop_btn.configure(state="disabled")
