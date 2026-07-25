"""

models.py — GymApp: المنطق التجاري الرئيسي، إدارة الأعضاء، المعاملات، الورديات

"""

import sqlite3, hashlib, threading

import customtkinter as ctk

from tkinter import messagebox, ttk

from datetime import datetime, date, timedelta

from constants import *

# activation imported lazily in GymApp.__init__ to save ~264ms startup

from database import get_db, get_next_member_id, init_db, _now, _init_ttk_styles, get_setting

from auth import get_gym_info, verify_owner_pass, _hash, set_owner_pass_hash, get_owner_pass_hash, FirstRunSetup

from pages import LoginScreen, MainAppController



class GymApp(ctk.CTk):

    def __init__(self):

        # ── تهيئة قاعدة البيانات أولاً قبل قراءة أي إعدادات ──
        init_db()

        # ── Load saved theme before anything else ──
        from constants import apply_theme, THEMES
        saved_theme = get_setting("app_theme", "dark")
        if saved_theme not in THEMES:
            saved_theme = "dark"
        apply_theme(saved_theme)

        ctk.set_appearance_mode(THEMES[saved_theme].get("CTK_MODE", "dark"))

        ctk.set_default_color_theme("green")

        super().__init__()

        self.title("💪 OMAR GYM MANAGER SYSTEM | نظام إدارة جيم عمر")

        self.geometry("1100x720")

        self.minsize(900, 600)



        # Set window icon robustly

        import sys, os, ctypes

        try:

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("omargym.venom.system.1.1")

        except Exception:

            pass



        try:

            if getattr(sys, 'frozen', False):

                base_path = sys._MEIPASS

            else:
                base_path = os.path.dirname(os.path.abspath(__file__))
                if os.path.basename(base_path) == "src":
                    base_path = os.path.dirname(base_path)

            self.iconbitmap(os.path.join(base_path, "images", "venom_logo.ico"))

        except Exception as e:

            import logging

            logging.error(f"Icon error: {e}")



        self.configure(fg_color=BG_DEEP)



        self.current_staff  = None

        self.current_role   = None

        self.current_permissions = {}

        self.current_shift  = None

        self.shift_gym      = 0.0

        self.shift_physio   = 0.0

        self.shift_pos      = 0.0

        self.dashboard      = None
        self.customer_display = None
        self.api_server_instance = None
        self.api_tunnel_process = None
        self.api_active_url = None



        # Apply UI scale from settings

        scale_str = get_setting("ui_scale", "1.0")

        try:

            scale = float(scale_str)

            ctk.set_widget_scaling(scale)

            ctk.set_window_scaling(scale)

        except ValueError:

            pass



        _init_ttk_styles()   # configure all treeview styles once

        def run_backup():
            from backup import do_auto_backup
            do_auto_backup()
        threading.Thread(target=run_backup, daemon=True).start()

        # Handle window close (X button) — auto-save shift before exit

        self.protocol("WM_DELETE_WINDOW", self._on_app_close)

        # First-run: if no owner password set yet, force setup

        if get_owner_pass_hash() is None:

            self.withdraw()   # hide main window during setup

            dlg = FirstRunSetup(self)

            self.wait_window(dlg)

            if not dlg.result:

                self.destroy()

                return

            self.deiconify()




        # Check Activation (lazy import to save ~264ms startup)
        from activation import verify_activation, ActivationScreen
        status, days_left = verify_activation()



        if status == "ACTIVATED":

            self._show_login()

        elif status == "TRIAL":

            from tkinter import messagebox

            messagebox.showinfo("فترة تجريبية", f"مرحباً بك في نظام Venom System!\nمتبقي لك {days_left} يوم في الفترة التجريبية المجانية.")

            self._show_login()

        else: # EXPIRED

            self.withdraw()

            act = ActivationScreen(self, on_success=self._show_login)

            self.wait_window(act)

            self.deiconify()



        def maximize():

            try: self.state('zoomed')

            except: pass

        self.after(200, maximize)
        self.after(500, self._start_bg_api)

    def run_async(self, db_func, on_result, on_error=None):

        """

        شغّل db_func في thread منفصل.

        لما تخلص، استدعي on_result(data) على الـ main thread بأمان.



        الاستخدام:

            self.app.run_async(

                db_func  = lambda: get_db_data(...),

                on_result= lambda data: self._populate_ui(data),

            )

        """

        def _worker():

            try:

                data = db_func()

                # ارجع للـ main thread عن طريق after()

                self.after(0, lambda: on_result(data))

            except Exception as e:

                if on_error:

                    self.after(0, lambda: on_error(str(e)))

                else:

                    self.after(0, lambda: print(f"[DB Error] {e}"))



        t = threading.Thread(target=_worker, daemon=True)

        t.start()

    # ── SCREENS ───────────────────────────────────────────────────────────────

    def _clear(self):

        for w in self.winfo_children():

            w.destroy()



    def _on_app_close(self):
        """
        Called when the user closes the app window (X button or Alt+F4).
        If a shift is open, force-close it with a warning and save all totals.
        """
        # Stop background API server if running
        if hasattr(self, 'api_server_instance') and self.api_server_instance:
            try:
                self.api_server_instance.shutdown()
            except Exception:
                pass
        # Stop background Cloudflare tunnel if running
        if hasattr(self, 'api_tunnel_process') and self.api_tunnel_process:
            try:
                self.api_tunnel_process.terminate()
                self.api_tunnel_process.wait(timeout=1)
            except Exception:
                pass

        if self.current_shift and self.current_staff:

            total = self.shift_gym + self.shift_physio + self.shift_pos

            answer = messagebox.askyesnocancel(

                "⚠  إغلاق البرنامج",

                f"الوردية الحالية للموظف '{self.current_staff}' لم تُنهَ بعد.\n\n"

                f"💰 الإجمالي المسجل حتى الآن: {total:.0f} ج.م\n\n"

                "اضغط 'نعم' لإنهاء الوردية وإغلاق البرنامج\n"

                "اضغط 'لا' لإغلاق البرنامج بدون إنهاء الوردية\n"

                "اضغط 'إلغاء' للرجوع"

            )

            if answer is None:        # Cancel — go back to app

                return

            elif answer:              # Yes — end shift properly then close

                self._force_close_shift(closed_flag=1)

            else:                     # No — mark shift as force-closed and exit

                self._force_close_shift(closed_flag=2)

        self.destroy()

    def _start_bg_api(self):
        """Starts the Flask API server and optional Cloudflare tunnel automatically in the background."""
        import threading
        import socket
        import subprocess
        import os
        import sys
        import re
        import logging
        from database import get_setting, set_setting
        from api_server import app as api_app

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
        self.api_server_port = port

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
            self.api_server_instance = ServerThread(api_app, port=port)
            self.api_server_instance.start()
            logging.info(f"API server auto-started on port {port}")
            
            # Default active URL is local IP
            from api_server import get_local_ip
            local_ip = get_local_ip()
            self.api_active_url = f"http://{local_ip}:{port}"
            
            # Check if remote access was enabled in settings
            remote_enabled = get_setting("api_remote_enabled", "0") == "1"
            if remote_enabled:
                self._start_tunnel(port)
        except Exception as e:
            logging.error(f"Failed to auto-start API server: {e}")

    def _start_tunnel(self, port):
        """Starts Cloudflare Tunnel for remote access."""
        import subprocess
        import os
        import sys
        import re
        import threading
        import logging
        from database import set_setting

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
                cloudflared_path = os.path.join(base_dir, "_internal", "cloudflared.exe")
        else:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            if os.path.basename(base_dir) == "src":
                base_dir = os.path.dirname(base_dir)
            cloudflared_path = os.path.join(base_dir, "cloudflared.exe")

        if not os.path.exists(cloudflared_path):
            logging.warning("cloudflared.exe not found. Cannot start tunnel.")
            return

        startupinfo = None
        if os.name == 'nt':
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = subprocess.SW_HIDE

        try:
            self.api_tunnel_process = subprocess.Popen(
                [cloudflared_path, "tunnel", "--url", f"http://localhost:{port}"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.PIPE,
                text=True,
                startupinfo=startupinfo
            )

            def read_stderr():
                url_pattern = re.compile(r'https://[a-zA-Z0-9.-]+\.trycloudflare\.com')
                for line in iter(self.api_tunnel_process.stderr.readline, ''):
                    match = url_pattern.search(line)
                    if match:
                        public_url = match.group(0)
                        self.api_active_url = public_url
                        set_setting("api_tunnel_url", public_url)
                        logging.info(f"Cloudflare Tunnel auto-started: {public_url}")
                        break

            threading.Thread(target=read_stderr, daemon=True).start()
        except Exception as e:
            logging.error(f"Failed to auto-start Cloudflare tunnel: {e}")



    def _force_close_shift(self, closed_flag: int = 2):

        """

        Save shift totals and mark it closed in DB.

        closed_flag: 1 = closed normally via exit, 2 = force-closed (app killed)

        """

        if not self.current_shift:

            return

        try:

            conn = get_db(); c = conn.cursor()

            c.execute("""UPDATE shifts

                         SET logout_time     = ?,

                             total_gym       = ?,

                             total_physio    = ?,

                             total_pos       = ?,

                             live_updated_at = ?,

                             closed          = ?

                         WHERE id = ?""",

                      (_now(), self.shift_gym, self.shift_physio,

                       self.shift_pos, _now(), closed_flag,

                       self.current_shift))

            conn.commit(); conn.close()

        except Exception:

            pass



    def _show_login(self):

        self._clear(); LoginScreen(self)



    def _show_main(self):

        self._clear()

        self.page_registry = {}

        MainAppController(self)

        def _check():
            from notifications import get_expiring_members
            return get_expiring_members(days=7)

        def _notify(members):
            if members:
                def _open_notif():
                    try:
                        from notifications import ExpiryNotificationWindow
                        ExpiryNotificationWindow(self, members)
                    except Exception as e:
                        print(f"[Notification Error] {e}")
                self.after(600, _open_notif)

        self.run_async(_check, _notify)



    def register_page(self, name: str, page_obj):

        if not hasattr(self, "page_registry"):

            self.page_registry = {}

        self.page_registry[name] = page_obj



    def refresh_page(self, name: str):

        registry = getattr(self, "page_registry", {})

        page = registry.get(name)

        if page and hasattr(page, "_load"):

            try:

                page._load()

            except Exception:

                pass



    def _show_owner(self):
        from owner import OwnerScreen
        self._clear(); OwnerScreen(self)



    # ── AUTH ──────────────────────────────────────────────────────────────────

    def login(self, name, pin_hash):

        conn = get_db(); c = conn.cursor()

        c.execute("SELECT name, role FROM staff WHERE name=? AND pin=?", (name, pin_hash))

        row = c.fetchone(); conn.close()

        if not row:

            return False

        self.current_staff = row[0]
        self.current_role  = row[1] if len(row) > 1 else "receptionist"

        # Load permissions
        try:
            from permissions import get_effective_permissions
            self.current_permissions = get_effective_permissions(self.current_staff)
        except Exception:
            self.current_permissions = {}



        # Check for an unclosed shift from a previous session (crash recovery)

        conn2 = get_db(); c2 = conn2.cursor()

        c2.execute("""SELECT id, total_gym, total_physio, total_pos, login_time

                      FROM shifts

                      WHERE staff_name = ? AND closed = 0 AND logout_time IS NULL

                      ORDER BY id DESC LIMIT 1""", (self.current_staff,))

        open_shift = c2.fetchone()



        if open_shift:

            # Recover the open shift — restore saved totals

            self.current_shift = open_shift["id"]

            self.shift_gym     = float(open_shift["total_gym"]    or 0.0)

            self.shift_physio  = float(open_shift["total_physio"] or 0.0)

            self.shift_pos     = float(open_shift["total_pos"]    or 0.0)

            conn2.close()

            total = self.shift_gym + self.shift_physio + self.shift_pos

            messagebox.showwarning(

                "⚠  استرجاع وردية",

                f"تم استرجاع وردية غير مكتملة للموظف '{name}'\n"

                f"من تاريخ: {open_shift['login_time'][:16]}\n\n"

                f"💰 الإجمالي المسجل: {total:.0f} ج.م\n\n"

                "تم استرجاع كل البيانات بنجاح ✅")

        else:

            # Normal login — start a new shift

            c2.execute("INSERT INTO shifts (staff_name, login_time, closed) VALUES (?,?,0)",

                       (self.current_staff, _now()))

            self.current_shift = c2.lastrowid

            self.shift_gym     = 0.0

            self.shift_physio  = 0.0

            self.shift_pos     = 0.0

            conn2.commit(); conn2.close()



        self._show_main()

        return True



    def end_shift(self):

        conn = get_db(); c = conn.cursor()

        ts = _now()

        c.execute("""UPDATE shifts

                     SET logout_time=?, total_gym=?, total_physio=?,

                         total_pos=?, live_updated_at=?, closed=1

                     WHERE id=?""",

                  (ts, self.shift_gym, self.shift_physio,

                   self.shift_pos, ts, self.current_shift))

        conn.commit(); conn.close()

        total = self.shift_gym + self.shift_physio + self.shift_pos

        name  = self.current_staff

        messagebox.showinfo("انتهاء الوردية",

            f"✅ وردية: {name}\n"

            f"🏋 الجيم: {self.shift_gym:.0f} ج.م\n"

            f"🏥 العلاج: {self.shift_physio:.0f} ج.م\n"

            f"🛒 المبيعات: {self.shift_pos:.0f} ج.م\n"

            f"💰 الإجمالي: {total:.0f} ج.م\n"

            f"🕐 الخروج: {ts}")

        self.current_staff = None; self.current_shift = None

        self.shift_gym = 0.0; self.shift_physio = 0.0; self.shift_pos = 0.0

        self._show_login()



    # ── TRANSACTIONS ──────────────────────────────────────────────────────────

    def record_transaction(self, t_type, amount, section="gym",
                           member_id=None, member_name=None, member_mobile=None, payment_method="كاش"):
        if not self.current_staff:
            return
        conn = get_db(); c = conn.cursor()
        c.execute("""INSERT INTO transactions
                     (type,amount,timestamp,staff_name,shift_id,member_id,
                      member_name,member_mobile,section,payment_method)
                     VALUES (?,?,?,?,?,?,?,?,?,?)""",
                  (t_type, amount, _now(), self.current_staff, self.current_shift,
                   member_id, member_name, member_mobile, section, payment_method))
        # NOTE: total_paid is updated directly in create_member / renew_member / record_partial_payment
        # Do NOT update it here — that would double-count every payment
        conn.commit(); conn.close()



        # Update in-memory counters

        if section == "physio":

            self.shift_physio += amount

        elif section == "pos":

            self.shift_pos += amount

        else:

            self.shift_gym += amount



        # CRITICAL: Live-save shift totals to DB after every transaction.

        # This ensures data is not lost if the app is closed without ending the shift.

        self._save_shift_live()



        if self.dashboard:

            self.dashboard.refresh_topbar()



    def _save_shift_live(self):

        """

        Persist current shift totals to DB immediately.

        Called after every transaction — makes the shift crash-proof.

        If the app crashes or is force-closed, the last known totals

        are already saved and the shift is marked as recoverable.

        """

        if not self.current_shift:

            return

        try:

            conn = get_db(); c = conn.cursor()

            c.execute("""UPDATE shifts

                         SET total_gym       = ?,

                             total_physio    = ?,

                             total_pos       = ?,

                             live_updated_at = ?

                         WHERE id = ?""",

                      (self.shift_gym, self.shift_physio,

                       self.shift_pos, _now(), self.current_shift))

            conn.commit(); conn.close()

        except Exception:

            pass   # Never crash the app over a live-save failure



    def _audit(self, action: str, target: str = "", details: str = ""):

        """Record a sensitive action to the audit log. Never raises."""

        try:

            conn = get_db(); c = conn.cursor()

            c.execute("""INSERT INTO audit_log (timestamp, staff_name, action, target, details)

                         VALUES (?,?,?,?,?)""",

                      (_now(), self.current_staff or "system", action, target, details))

            conn.commit(); conn.close()

        except Exception:

            pass



    # ── MEMBERS ───────────────────────────────────────────────────────────────

    def create_member(self, name, mobile, age, weight, goal,
                      start_date, end_date, package_id, section="gym",
                      total_price: float = 0.0, amount_paid: float = 0.0,
                      trainer_id: int | None = None, payment_method: str = "كاش"):
        """
        Insert a new member using the smallest available recycled ID.
        Calculates remaining_debt = max(total_price - amount_paid, 0)
        to prevent negative debt even if amount_paid > total_price.
        """
        # Guard: overpayment is allowed but debt floor is 0
        amount_paid    = max(float(amount_paid), 0.0)
        total_price    = max(float(total_price), 0.0)
        remaining_debt = max(total_price - amount_paid, 0.0)

        conn = get_db()
        c    = conn.cursor()

        # Fetch package details to check sessions_limit
        sessions_limit = 0
        pkg_name = "اشتراك جديد"
        if package_id:
            c.execute("SELECT name, sessions_limit FROM packages WHERE id=?", (package_id,))
            pkg = c.fetchone()
            if pkg:
                pkg_name = pkg["name"] or "اشتراك جديد"
                sessions_limit = pkg["sessions_limit"] or 0

        # Calculate loyalty points from payment: 10 points per 100 EGP (10% of amount_paid)
        points_earned = 0

        # Get smallest available ID (ID recycling)
        new_id = get_next_member_id(conn)

        creator = self.current_staff or "system"
        c.execute("""INSERT INTO members
                     (id, name, mobile, age, weight, goal, start_date, end_date,
                      package_id, created_at, section,
                      total_price, amount_paid, remaining_debt, total_paid,
                      trainer_id, sessions_remaining, loyalty_points, created_by)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (new_id, name, mobile, age, weight, goal, start_date, end_date,
                   package_id, _now(), section,
                   total_price, amount_paid, remaining_debt, amount_paid,
                   trainer_id, sessions_limit, points_earned, creator))

        payment_id = None
        # Record the initial payment in the payments ledger if money was paid
        if amount_paid > 0:
            c.execute("""INSERT INTO payments (member_id, amount, paid_at, staff_name, note, payment_method)
                         VALUES (?, ?, ?, ?, 'دفعة أولى', ?)""",
                      (new_id, amount_paid, _now(), self.current_staff or "system", payment_method))
            payment_id = c.lastrowid

        # Record loyalty transaction
        if points_earned > 0:
            c.execute("""INSERT INTO loyalty_transactions (member_id, points, type, date)
                         VALUES (?, ?, 'earn_payment', ?)""",
                      (new_id, points_earned, _now()))

        # Calculate and record trainer commission if trainer_id is set
        if trainer_id:
            c.execute("SELECT commission_fixed, commission_pct FROM trainers WHERE id=?", (trainer_id,))
            trainer = c.fetchone()
            if trainer:
                fixed = float(trainer["commission_fixed"] or 0)
                pct = float(trainer["commission_pct"] or 0)
                comm_amount = fixed + (pct / 100.0 * total_price)
                if comm_amount > 0:
                    c.execute("""INSERT INTO trainer_commissions (trainer_id, member_id, amount, date, payment_id)
                                 VALUES (?, ?, ?, ?, ?)""",
                              (trainer_id, new_id, comm_amount, _now(), payment_id))

        conn.commit()
        conn.close()

        self._audit("إضافة عضو جديد", f"ID={new_id} | {name}",
                    f"موبايل: {mobile} | السعر: {total_price:.0f} | المدفوع: {amount_paid:.0f} | المدرب: {trainer_id}")

        if amount_paid > 0:
            self.record_transaction(
                pkg_name, amount_paid, section=section,
                member_id=new_id, member_name=name, member_mobile=mobile,
                payment_method=payment_method
            )

        # Auto-create sauna/jacuzzi/invitation/boxing sessions if package includes them
        if package_id:
            conn2 = get_db(); c2 = conn2.cursor()
            c2.execute("SELECT sauna_sessions, jacuzzi_sessions, invitation_sessions, boxing_sessions FROM packages WHERE id=?", (package_id,))
            row = c2.fetchone()
            if row:
                if row["sauna_sessions"] and int(row["sauna_sessions"] or 0) > 0:
                    c2.execute("""INSERT INTO sauna_sessions
                                  (member_id, member_name, sessions_total, sessions_done, created_at, staff_name)
                                  VALUES (?,?,?,0,?,?)""",
                               (new_id, name, int(row["sauna_sessions"] or 0), _now(), self.current_staff or "system"))
                if row["jacuzzi_sessions"] and int(row["jacuzzi_sessions"] or 0) > 0:
                    c2.execute("""INSERT INTO jacuzzi_sessions
                                  (member_id, member_name, sessions_total, sessions_done, created_at, staff_name)
                                  VALUES (?,?,?,0,?,?)""",
                               (new_id, name, int(row["jacuzzi_sessions"] or 0), _now(), self.current_staff or "system"))
                if row["invitation_sessions"] and int(row["invitation_sessions"] or 0) > 0:
                    c2.execute("""INSERT INTO invitation_sessions
                                  (member_id, member_name, sessions_total, sessions_done, created_at, staff_name)
                                  VALUES (?,?,?,0,?,?)""",
                               (new_id, name, int(row["invitation_sessions"] or 0), _now(), self.current_staff or "system"))
                if row["boxing_sessions"] and int(row["boxing_sessions"] or 0) > 0:
                    c2.execute("""INSERT INTO boxing_sessions
                                  (member_id, member_name, sessions_total, sessions_done, created_at, staff_name)
                                  VALUES (?,?,?,0,?,?)""",
                               (new_id, name, int(row["boxing_sessions"] or 0), _now(), self.current_staff or "system"))
                conn2.commit()
            conn2.close()

        return new_id

    def record_partial_payment(self, member_id: int, amount: float,
                               note: str = "", payment_method: str = "كاش") -> tuple[bool, str, float]:
        """
        Record a partial or full debt payment for an existing member.

        Edge cases:
          - amount <= 0          -> rejected (validation error)
          - amount > remaining   -> capped at remaining_debt (no negative debt)
          - member not found     -> returns error tuple

        Returns (success, message, new_remaining_debt).
        """
        if amount <= 0:
            return False, "المبلغ يجب أن يكون أكبر من صفر", 0.0

        conn = get_db(); c = conn.cursor()
        c.execute("SELECT name, mobile, remaining_debt FROM members WHERE id = ?", (member_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return False, "العضو غير موجود", 0.0

        name          = row["name"]
        mobile        = row["mobile"]
        current_debt  = row["remaining_debt"]

        # Guard: cap payment at current debt - prevents negative remaining_debt
        actual_payment = min(amount, current_debt)
        new_debt       = max(current_debt - actual_payment, 0.0)

        c.execute("""UPDATE members
                     SET amount_paid     = amount_paid + ?,
                         remaining_debt  = ?,
                         total_paid      = total_paid + ?
                     WHERE id = ?""",
                  (actual_payment, new_debt, actual_payment, member_id))

        c.execute("""INSERT INTO payments (member_id, amount, paid_at, staff_name, note, payment_method)
                     VALUES (?, ?, ?, ?, ?, ?)""",
                  (member_id, actual_payment, _now(),
                   self.current_staff or "system", note or "سداد دين", payment_method))

        conn.commit(); conn.close()

        msg = f"تم تسجيل {actual_payment:.0f} ج.م — المتبقي: {new_debt:.0f} ج.م"
        if amount > current_debt:
            msg += f"\n⚠ تم قبول {actual_payment:.0f} ج.م فقط (الدين الأصلي {current_debt:.0f} ج.م)"

        # Also record as a transaction for the shift
        self.record_transaction(f"سداد دين — {name}", actual_payment,
                                section="gym", member_id=member_id, member_name=name, member_mobile=mobile,
                                payment_method=payment_method)
        return True, msg, new_debt

    def get_member_debt(self, member_id: int) -> float:
        """Return remaining_debt for a member, or 0.0 if not found."""
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT remaining_debt FROM members WHERE id = ?", (member_id,))
        row = c.fetchone()
        conn.close()
        return row["remaining_debt"] if row else 0.0

    def get_members(self, search="", section="gym"):
        conn = get_db(); c = conn.cursor()
        q = f"%{search}%"
        
        try:
            search_id = int(search) if search else -1
        except ValueError:
            search_id = -1

        c.execute("""SELECT id,name,mobile,age,goal,start_date,end_date,total_paid,
                            freeze_date, freeze_remaining,
                            COALESCE(remaining_debt, 0) as remaining_debt,
                             sessions_remaining, loyalty_points, trainer_id,
                            created_by
                      FROM members WHERE section=? AND (
                          name LIKE ? OR mobile LIKE ? OR card_code LIKE ? OR goal LIKE ?
                          OR id = ?
                      )
                      ORDER BY created_at DESC LIMIT 1000""", (section, q, q, q, q, search_id))
        rows = c.fetchall(); conn.close()
        return rows

    def renew_member(self, member_id: int, duration_days: int, amount: float,
                     package_id: int | None = None, trainer_id: int | None = None,
                     points_to_redeem: int = 0, total_price: float = 0.0,
                     payment_method: str = "كاش", start_date_str: str | None = None,
                     discount: float = 0.0) -> tuple[bool, str]:
        """تجديد اشتراك عضو مع دعم تاريخ بدء تجديد مخصص والخصم والمدربين والزيارات ونقاط الولاء"""
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT name, mobile, end_date, loyalty_points, sessions_remaining FROM members WHERE id=?", (member_id,))
        row = c.fetchone()
        if not row:
            conn.close(); return False, "العضو غير موجود"
        name, mobile, end_str, current_points, current_sessions = row

        # Verify loyalty points redemption
        if points_to_redeem > 0:
            if current_points < points_to_redeem:
                conn.close()
                return False, f"نقاط العضو غير كافية (المتوفر: {current_points})"

        # Calculate new sessions limit if package is set
        sessions_limit = 0
        if package_id:
            c.execute("SELECT sessions_limit FROM packages WHERE id=?", (package_id,))
            pkg = c.fetchone()
            if pkg:
                sessions_limit = pkg["sessions_limit"] or 0

        try:
            if start_date_str:
                try:
                    base = datetime.strptime(start_date_str.strip()[:10], "%Y-%m-%d").date()
                except ValueError:
                    conn.close()
                    return False, "تاريخ البدء غير صحيح (يجب أن يكون YYYY-MM-DD)"
            else:
                if end_str:
                    current_end = datetime.strptime(end_str[:10], "%Y-%m-%d").date()
                    base = max(current_end, date.today())
                else:
                    base = date.today()
            new_end = base + timedelta(days=duration_days)

            # Loyalty points earned for this renewal (10% of cash amount paid)
            points_earned = 0

            # New points balance
            new_points = 0

            # Apply discount to package price
            discounted_price = max(total_price - discount, 0.0)
            debt_added = max(discounted_price - amount, 0.0)

            # Update member
            c.execute("""UPDATE members
                          SET end_date=?, 
                              total_price=total_price+?,
                              amount_paid=amount_paid+?,
                              remaining_debt=remaining_debt+?,
                              total_paid=total_paid+?,
                              freeze_date=NULL, 
                              freeze_remaining=NULL,
                              package_id=?,
                              trainer_id=?,
                              sessions_remaining=sessions_remaining+?,
                              loyalty_points=?
                          WHERE id=?""",
                       (new_end.isoformat(), discounted_price, amount, debt_added, amount,
                        package_id, trainer_id, sessions_limit, new_points, member_id))

            # Record payment
            note_str = f"تجديد اشتراك {duration_days} يوم"
            if discount > 0:
                note_str += f" (خصم {discount:.0f} ج.م)"
            if start_date_str:
                note_str += f" (بدءاً من {start_date_str})"

            c.execute("""INSERT INTO payments (member_id, amount, paid_at, staff_name, note, payment_method)
                         VALUES (?, ?, ?, ?, ?, ?)""",
                       (member_id, amount, _now(), self.current_staff or "system", note_str, payment_method))
            payment_id = c.lastrowid

            # Record loyalty transactions
            if points_to_redeem > 0:
                c.execute("""INSERT INTO loyalty_transactions (member_id, points, type, date)
                             VALUES (?, ?, 'redeem', ?)""",
                          (member_id, -points_to_redeem, _now()))
            if points_earned > 0:
                c.execute("""INSERT INTO loyalty_transactions (member_id, points, type, date)
                             VALUES (?, ?, 'earn_payment', ?)""",
                          (member_id, points_earned, _now()))

            # Record trainer commission
            if trainer_id:
                c.execute("SELECT commission_fixed, commission_pct FROM trainers WHERE id=?", (trainer_id,))
                trainer = c.fetchone()
                if trainer:
                    fixed = float(trainer["commission_fixed"] or 0)
                    pct = float(trainer["commission_pct"] or 0)
                    comm_amount = fixed + (pct / 100.0 * discounted_price)
                    if comm_amount > 0:
                        c.execute("""INSERT INTO trainer_commissions (trainer_id, member_id, amount, date, payment_id)
                                     VALUES (?, ?, ?, ?, ?)""",
                                  (trainer_id, member_id, comm_amount, _now(), payment_id))

            # Auto-add package sessions on renewal
            if package_id:
                c.execute("SELECT sauna_sessions, jacuzzi_sessions, invitation_sessions, boxing_sessions FROM packages WHERE id=?", (package_id,))
                pkg_row = c.fetchone()
                if pkg_row:
                    for tbl, col in [("sauna_sessions", "sauna_sessions"), 
                                     ("jacuzzi_sessions", "jacuzzi_sessions"), 
                                     ("invitation_sessions", "invitation_sessions"),
                                     ("boxing_sessions", "boxing_sessions")]:
                        qty = int(pkg_row[col] or 0)
                        if qty > 0:
                            c.execute(f"SELECT id FROM {tbl} WHERE member_id=?", (member_id,))
                            exist = c.fetchone()
                            if exist:
                                c.execute(f"UPDATE {tbl} SET sessions_total = sessions_total + ? WHERE id=?", (qty, exist["id"]))
                            else:
                                c.execute(f"""INSERT INTO {tbl} (member_id, member_name, sessions_total, sessions_done, created_at, staff_name)
                                              VALUES (?, ?, ?, 0, ?, ?)""", (member_id, name, qty, _now(), self.current_staff or "system"))

            conn.commit(); conn.close()

            audit_details = f"المدة: {duration_days}يوم | حتى: {new_end} | المدفوع: {amount:.0f}"
            if discount > 0:
                audit_details += f" | الخصم: {discount:.0f}"
            if start_date_str:
                audit_details += f" | البدء: {start_date_str}"
            if trainer_id:
                audit_details += f" | المدرب: {trainer_id}"

            self._audit("تجديد اشتراك", f"ID={member_id} | {name}", audit_details)
            self.record_transaction(
                f"تجديد اشتراك — {name}",
                amount, section="gym",
                member_id=member_id, member_name=name, member_mobile=mobile or "",
                payment_method=payment_method)
            return True, f"تم التجديد حتى {new_end.strftime('%Y-%m-%d')}"
        except Exception as e:
            conn.close(); return False, str(e)

    def freeze_member(self, member_id):

        conn = get_db(); c = conn.cursor()

        c.execute("SELECT end_date, freeze_date FROM members WHERE id=?", (member_id,))

        row = c.fetchone()

        if not row: conn.close(); return False

        end_str, frozen = row[0], row[1]

        if frozen:

            conn.close(); return False  # already frozen

        try:

            end_date = datetime.strptime(end_str[:10], "%Y-%m-%d").date()

            today = date.today()

            remaining = (end_date - today).days

            if remaining < 0: remaining = 0

            c.execute("UPDATE members SET freeze_date=?, freeze_remaining=? WHERE id=?",

                      (today.isoformat(), remaining, member_id))

            conn.commit(); conn.close()

            self._audit("تجميد اشتراك", f"ID={member_id}",

                        f"أيام متبقية: {remaining}")

            return True

        except Exception:

            conn.close(); return False



    def unfreeze_member(self, member_id):

        conn = get_db(); c = conn.cursor()

        c.execute("SELECT freeze_date, freeze_remaining, name FROM members WHERE id=?", (member_id,))

        row = c.fetchone()

        if not row or not row[0]: conn.close(); return False

        remaining = row[1] or 0

        name = row[2] if len(row) > 2 else str(member_id)

        new_end = date.today() + timedelta(days=remaining)

        c.execute("UPDATE members SET freeze_date=NULL, freeze_remaining=NULL, end_date=? WHERE id=?",

                  (new_end.isoformat(), member_id))

        conn.commit(); conn.close()

        self._audit("فك تجميد اشتراك", f"ID={member_id} | {name}",

                    f"ينتهي الاشتراك: {new_end.isoformat()}")

        return True



    # ── PHYSIO ────────────────────────────────────────────────────────────────

    def create_physio_patient(self, name, mobile, age, diagnosis,

                               sessions_total, price_per_session, service_type):

        conn = get_db(); c = conn.cursor()

        c.execute("""INSERT INTO physio_patients

                     (name,mobile,age,diagnosis,sessions_total,sessions_done,

                      price_per_session,service_type,created_at,staff_name)

                     VALUES (?,?,?,?,?,0,?,?,?,?)""",

                  (name, mobile, age, diagnosis, sessions_total,

                   price_per_session, service_type, _now(), self.current_staff))

        pid = c.lastrowid

        conn.commit(); conn.close()

        return pid



    def get_physio_patients(self, search=""):

        conn = get_db(); c = conn.cursor()

        q = f"%{search}%"

        c.execute("""SELECT id,name,mobile,diagnosis,service_type,

                            sessions_total,sessions_done,price_per_session,created_at

                     FROM physio_patients WHERE name LIKE ? OR mobile LIKE ?

                     ORDER BY created_at DESC""", (q, q))

        rows = c.fetchall(); conn.close()

        return rows



    def record_physio_session(self, patient_id):

        conn = get_db(); c = conn.cursor()

        c.execute("""SELECT name,mobile,sessions_done,sessions_total,price_per_session

                     FROM physio_patients WHERE id=?""", (patient_id,))

        row = c.fetchone()

        if not row: conn.close(); return

        name, mobile, done, total, price = row

        if done >= total:

            conn.close()

            messagebox.showwarning("تنبيه", "انتهت جلسات هذا المريض!")

            return

        c.execute("UPDATE physio_patients SET sessions_done=sessions_done+1 WHERE id=?",

                  (patient_id,))

        conn.commit(); conn.close()

        self.record_transaction(f"جلسة علاج — {name}", price,

                                section="physio",

                                member_id=None,

                                member_name=name,

                                member_mobile=mobile)



    # ── PACKAGES ──────────────────────────────────────────────────────────────

    def get_packages(self, active_only=True):

        conn = get_db(); c = conn.cursor()

        if active_only:

            c.execute("SELECT id,name,price,duration FROM packages WHERE active=1")

        else:

            c.execute("SELECT id,name,price,duration,active FROM packages")

        rows = c.fetchall(); conn.close()

        return rows



    def save_package(self, name, price, duration):

        conn = get_db(); c = conn.cursor()

        c.execute("INSERT INTO packages (name,price,duration) VALUES (?,?,?)",

                  (name, price, duration))

        conn.commit(); conn.close()



    def update_package(self, pkg_id, name, price, duration):

        conn = get_db(); c = conn.cursor()

        c.execute("UPDATE packages SET name=?, price=?, duration=? WHERE id=?",

                  (name, price, duration, pkg_id))

        conn.commit(); conn.close()



    def toggle_package_active(self, pkg_id):

        conn = get_db(); c = conn.cursor()

        c.execute("UPDATE packages SET active = CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?", (pkg_id,))

        conn.commit(); conn.close()



    # ── INVENTORY & POS ──────────────────────────────────────────────────────

    def get_inventory(self):
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT id,name,price,stock,category,barcode FROM inventory ORDER BY name")
        rows = c.fetchall(); conn.close()
        return rows



    def sell_item(self, item_id, qty, customer_name="", payment_method="كاش"):

        """Sell qty of item, deduct stock, record transaction."""

        conn = get_db(); c = conn.cursor()

        c.execute("SELECT name,price,stock FROM inventory WHERE id=?", (item_id,))

        row = c.fetchone()

        if not row:

            conn.close(); return False, "الصنف غير موجود"

        name, price, stock = row

        if stock < qty:

            conn.close(); return False, f"المخزون غير كاف ({stock} متاح)"

        total_amount = price * qty

        c.execute("UPDATE inventory SET stock=stock-? WHERE id=?", (qty, item_id))

        conn.commit(); conn.close()



        self.record_transaction(f"بيع {name} × {qty}", total_amount,

                                section="pos",

                                member_name=customer_name or "زائر",

                                member_mobile="—",
                                payment_method=payment_method)

        return True, f"تم بيع {qty} × {name} — {total_amount:.0f} ج.م"



    def add_inventory_item(self, name, price, stock, category, barcode=""):
        """Add a new product to the inventory."""
        if not name:
            return False, "أدخل اسم المنتج"
        try:
            price = float(price)
            stock = int(stock)
        except (ValueError, TypeError):
            return False, "السعر أو الكمية غير صحيحة"
        conn = get_db(); c = conn.cursor()
        c.execute("INSERT INTO inventory (name,price,stock,category,barcode) VALUES (?,?,?,?,?)",
                  (name, price, stock, category or "عام", barcode or ""))
        conn.commit(); conn.close()
        self._audit("إضافة منتج مخزون", name,
                    f"السعر: {price:.0f} | الكمية: {stock} | الفئة: {category} | باركود: {barcode}")
        return True, f"تمت إضافة: {name}"



    def delete_inventory_item(self, item_id):

        """Delete a product from inventory by id."""

        conn = get_db(); c = conn.cursor()

        c.execute("SELECT name FROM inventory WHERE id=?", (item_id,))

        row = c.fetchone()

        name = row[0] if row else str(item_id)

        c.execute("DELETE FROM inventory WHERE id=?", (item_id,))

        conn.commit(); conn.close()

        self._audit("حذف منتج مخزون", name, f"ID={item_id}")

        return True, "تم حذف المنتج"



    # ── EXPENSES ─────────────────────────────────────────────────────────────

    def add_expense(self, description, amount, category):

        conn = get_db(); c = conn.cursor()

        c.execute("INSERT INTO expenses (description,amount,date,category,staff_name) VALUES (?,?,?,?,?)",

                  (description, amount, _now(), category, self.current_staff))

        conn.commit(); conn.close()



    def get_expenses(self, date_f=None):

        conn = get_db(); c = conn.cursor()

        q = "SELECT id,description,amount,date,category,staff_name FROM expenses WHERE 1=1"

        params = []

        if date_f:

            q += " AND date(date)=?"

            params.append(date_f)

        q += " ORDER BY date DESC"

        c.execute(q, params)

        rows = c.fetchall(); conn.close()

        return rows



    # ── QUERIES ───────────────────────────────────────────────────────────────

    def get_transactions(self, date_f=None, staff_f=None, section_f=None):

        conn = get_db(); c = conn.cursor()

        q = """SELECT timestamp,type,amount,staff_name,
                      COALESCE(member_name,'—'),COALESCE(member_mobile,'—'),section,payment_method
               FROM transactions WHERE 1=1"""

        p = []

        if date_f:

            q += " AND date(timestamp)=?"; p.append(date_f)

        if staff_f and staff_f != "الكل":

            q += " AND staff_name=?"; p.append(staff_f)

        if section_f and section_f != "الكل":

            q += " AND section=?"; p.append(section_f)

        q += " ORDER BY timestamp DESC"

        c.execute(q, p); rows = c.fetchall(); conn.close()

        return rows



    def get_all_staff(self):

        conn = get_db(); c = conn.cursor()

        c.execute("SELECT name FROM staff")

        return [r[0] for r in c.fetchall()]



    def add_staff(self, name, pin):

        conn = get_db(); c = conn.cursor()

        h = hashlib.sha256(pin.encode()).hexdigest()

        try:

            c.execute("INSERT INTO staff (name,pin) VALUES (?,?)", (name, h))

            conn.commit(); conn.close(); return True

        except Exception:

            conn.close(); return False



    def delete_staff(self, name):

        conn = get_db(); c = conn.cursor()

        try:

            c.execute("DELETE FROM staff WHERE name=?", (name,))

            conn.commit(); conn.close(); return True

        except Exception:

            conn.close(); return False



    def verify_staff_pin(self, name, pin_hash):

        """Verify staff PIN — used for shift end confirmation."""

        conn = get_db(); c = conn.cursor()

        c.execute("SELECT 1 FROM staff WHERE name=? AND pin=?", (name, pin_hash))

        row = c.fetchone(); conn.close()

        return row is not None

    # ── RETAIL POS BUSINESS LOGIC ─────────────────────────────────────────────

    def get_pos_categories(self):
        """Get all POS categories ordered by name."""
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT id, name, created_at FROM pos_categories ORDER BY name")
        rows = c.fetchall(); conn.close()
        return [dict(r) for r in rows]

    def add_pos_category(self, name):
        """Add a new POS category."""
        if not name:
            return False, "اسم الفئة مطلوب"
        conn = get_db(); c = conn.cursor()
        try:
            c.execute("INSERT INTO pos_categories (name, created_at) VALUES (?, ?)", (name.strip(), _now()))
            conn.commit()
            self._audit("إضافة فئة POS", name, "")
            return True, "تم إضافة الفئة بنجاح"
        except sqlite3.IntegrityError:
            return False, "الفئة موجودة بالفعل"
        except Exception as e:
            return False, str(e)
        finally:
            conn.close()

    def delete_pos_category(self, cat_id):
        """Delete a POS category."""
        conn = get_db(); c = conn.cursor()
        try:
            # Check if category has products
            c.execute("SELECT COUNT(*) FROM pos_products WHERE category_id = ?", (cat_id,))
            if c.fetchone()[0] > 0:
                return False, "لا يمكن حذف فئة تحتوي على منتجات"
            c.execute("DELETE FROM pos_categories WHERE id = ?", (cat_id,))
            conn.commit()
            return True, "تم حذف الفئة بنجاح"
        except Exception as e:
            return False, str(e)
        finally:
            conn.close()

    def get_pos_products(self, category_id=None, query=None, active_only=True):
        """Get products with category names and stock summaries."""
        conn = get_db(); c = conn.cursor()
        q = """
            SELECT p.*, c.name as category_name, 
                   COALESCE(SUM(v.stock), 0) as total_stock
            FROM pos_products p
            LEFT JOIN pos_categories c ON p.category_id = c.id
            LEFT JOIN pos_product_variants v ON p.id = v.product_id
            WHERE 1=1
        """
        p = []
        if active_only:
            q += " AND p.active = 1"
        if category_id:
            q += " AND p.category_id = ?"
            p.append(category_id)
        if query:
            # Simple text normalization for search
            q += " AND (p.name LIKE ? OR p.description LIKE ? OR p.id = ?)"
            normalized = f"%{query}%"
            p.extend([normalized, normalized, query])
        
        q += " GROUP BY p.id ORDER BY p.name"
        c.execute(q, p)
        rows = c.fetchall(); conn.close()
        return [dict(r) for r in rows]

    def add_pos_product(self, name, description, category_id, cost_price, selling_price, image_path=None):
        """Add a new product to pos_products."""
        if not name:
            return False, "اسم المنتج مطلوب"
        try:
            cost_price = float(cost_price)
            selling_price = float(selling_price)
            if cost_price < 0 or selling_price < 0:
                raise ValueError
        except (ValueError, TypeError):
            return False, "أسعار التكلفة والبيع يجب أن تكون أرقاماً موجبة"

        conn = get_db(); c = conn.cursor()
        try:
            c.execute("""
                INSERT INTO pos_products (name, description, category_id, cost_price, selling_price, image_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (name.strip(), description or "", category_id, cost_price, selling_price, image_path, _now()))
            prod_id = c.lastrowid
            conn.commit()
            self._audit("إضافة منتج POS جديد", name, f"ID: {prod_id} | التكلفة: {cost_price} | البيع: {selling_price}")
            return True, prod_id
        except Exception as e:
            return False, str(e)
        finally:
            conn.close()

    def update_pos_product(self, prod_id, name, description, category_id, cost_price, selling_price, image_path=None, active=1):
        """Update pos_products details."""
        if not name:
            return False, "اسم المنتج مطلوب"
        try:
            cost_price = float(cost_price)
            selling_price = float(selling_price)
            if cost_price < 0 or selling_price < 0:
                raise ValueError
        except (ValueError, TypeError):
            return False, "أسعار التكلفة والبيع يجب أن تكون أرقاماً موجبة"

        conn = get_db(); c = conn.cursor()
        try:
            c.execute("""
                UPDATE pos_products 
                SET name=?, description=?, category_id=?, cost_price=?, selling_price=?, image_path=?, active=?
                WHERE id=?
            """, (name.strip(), description or "", category_id, cost_price, selling_price, image_path, active, prod_id))
            conn.commit()
            self._audit("تعديل منتج POS", name, f"ID: {prod_id} | التكلفة: {cost_price} | البيع: {selling_price} | نشط: {active}")
            return True, "تم تحديث المنتج بنجاح"
        except Exception as e:
            return False, str(e)
        finally:
            conn.close()

    def delete_pos_product(self, prod_id):
        """Delete a product from pos_products."""
        conn = get_db(); c = conn.cursor()
        try:
            c.execute("DELETE FROM pos_products WHERE id = ?", (prod_id,))
            conn.commit()
            self._audit("حذف منتج POS", f"ID: {prod_id}", "")
            return True, "تم حذف المنتج بنجاح"
        except Exception as e:
            # If foreign key blocks it, archive it instead
            try:
                c.execute("UPDATE pos_products SET active = 0 WHERE id = ?", (prod_id,))
                conn.commit()
                self._audit("أرشفة منتج POS (لوجود فواتير)", f"ID: {prod_id}", "")
                return True, "تمت أرشفة المنتج لوجود فواتير مسجلة عليه"
            except Exception as ex:
                return False, str(ex)
        finally:
            conn.close()

    def get_pos_variants(self, product_id):
        """Get all variants for a product."""
        conn = get_db(); c = conn.cursor()
        c.execute("""
            SELECT id, size, color, barcode, stock, sku, created_at 
            FROM pos_product_variants 
            WHERE product_id = ? 
            ORDER BY size, color
        """, (product_id,))
        rows = c.fetchall(); conn.close()
        return [dict(r) for r in rows]

    def add_pos_variant(self, product_id, size, color, barcode, stock, sku=None):
        """Add a size/color variant for a product."""
        if not size or not color:
            return False, "المقاس واللون مطلوبان"
        try:
            stock = int(stock)
            if stock < 0: raise ValueError
        except (ValueError, TypeError):
            return False, "الكمية يجب أن تكون عدداً صحيحاً غير سالب"

        conn = get_db(); c = conn.cursor()
        try:
            c.execute("""
                INSERT INTO pos_product_variants (product_id, size, color, barcode, stock, sku, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (product_id, size.strip(), color.strip(), barcode or None, stock, sku or None, _now()))
            variant_id = c.lastrowid
            conn.commit()
            return True, variant_id
        except sqlite3.IntegrityError:
            return False, "الباركود أو الـ SKU مكرر لمشترك آخر"
        except Exception as e:
            return False, str(e)
        finally:
            conn.close()

    def update_pos_variant_stock(self, variant_id, new_stock):
        """Quickly adjust stock for a specific variant."""
        try:
            new_stock = int(new_stock)
            if new_stock < 0: raise ValueError
        except (ValueError, TypeError):
            return False, "الكمية يجب أن تكون عدداً صحيحاً غير سالب"
        conn = get_db(); c = conn.cursor()
        try:
            c.execute("UPDATE pos_product_variants SET stock = ? WHERE id = ?", (new_stock, variant_id))
            conn.commit()
            return True, "تم تحديث المخزون بنجاح"
        except Exception as e:
            return False, str(e)
        finally:
            conn.close()

    def delete_pos_variant(self, variant_id):
        """Delete a variant."""
        conn = get_db(); c = conn.cursor()
        try:
            c.execute("DELETE FROM pos_product_variants WHERE id = ?", (variant_id,))
            conn.commit()
            return True, "تم حذف المتغير بنجاح"
        except Exception as e:
            return False, str(e)
        finally:
            conn.close()

    def create_pos_order(self, member_id, customer_name, cart_items, payment_method, discount=0.0, split_details=None, points_redeemed=0):
        """
        Record a POS sale securely with complete stock validation.
        cart_items format: list of dicts {"product_id": x, "variant_id": y, "qty": z, "unit_price": p}
        """
        if not cart_items:
            return False, "السلة فارغة"
        
        conn = get_db()
        # Use transaction context block
        try:
            c = conn.cursor()
            c.execute("BEGIN IMMEDIATE")

            # 1. Calculate subtotal & totals
            subtotal = 0.0
            order_items_to_save = []
            
            for item in cart_items:
                pid = item["product_id"]
                vid = item["variant_id"]
                qty = item["qty"]
                unit_price = item["unit_price"]
                
                # Fetch current cost price & name
                c.execute("SELECT name, cost_price FROM pos_products WHERE id = ?", (pid,))
                prod_row = c.fetchone()
                if not prod_row:
                    raise Exception(f"المنتج ذو الرقم {pid} غير موجود")
                prod_name = prod_row["name"]
                cost_price = prod_row["cost_price"] or 0.0
                
                # Fetch variant details and check stock
                if vid:
                    c.execute("SELECT size, color, stock FROM pos_product_variants WHERE id = ? AND product_id = ?", (vid, pid))
                    var_row = c.fetchone()
                    if not var_row:
                        raise Exception(f"المتغير المحدد للمنتج '{prod_name}' غير موجود")
                    current_stock = var_row["stock"]
                    var_name = f"{prod_name} ({var_row['size']}/{var_row['color']})"
                else:
                    # Non-variant item stock? (not supported by variants matrix, but let's check basic stock in pos_products just in case)
                    current_stock = 9999
                    var_name = prod_name
                
                if current_stock < qty:
                    raise Exception(f"المخزون غير كافٍ للصنف: {var_name} (المتاح: {current_stock} قطعة)")
                
                line_total = unit_price * qty
                subtotal += line_total
                
                order_items_to_save.append({
                    "product_id": pid,
                    "variant_id": vid,
                    "qty": qty,
                    "unit_price": unit_price,
                    "cost_price": cost_price,
                    "line_total": line_total,
                    "name": var_name
                })
            
            total = max(subtotal - discount, 0.0)

            # 2. Redeem loyalty points if any
            if points_redeemed > 0 and member_id:
                c.execute("SELECT value FROM settings WHERE key='pos_loyalty_enabled'")
                loy_en_row = c.fetchone()
                loyalty_enabled = (loy_en_row[0] != "0") if loy_en_row else True
                if not loyalty_enabled:
                    raise Exception("نظام نقاط الولاء معطل حالياً")

                c.execute("SELECT loyalty_points FROM members WHERE id = ?", (member_id,))
                member_pts = c.fetchone()
                member_pts = member_pts[0] if member_pts else 0
                if member_pts < points_redeemed:
                    raise Exception(f"نقاط العضو غير كافية (المتاح: {member_pts} نقطة)")
                
                c.execute("SELECT value FROM settings WHERE key='pos_point_redeem_value'")
                pt_val_row = c.fetchone()
                point_value = float(pt_val_row[0]) if pt_val_row else 0.5
                
                redeem_value = points_redeemed * point_value
                total = max(total - redeem_value, 0.0)
                
                # Deduct points from member
                c.execute("UPDATE members SET loyalty_points = loyalty_points - ? WHERE id = ?", (points_redeemed, member_id))
                # Log loyalty transaction
                c.execute("""
                    INSERT INTO loyalty_transactions (member_id, points, type, date)
                    VALUES (?, ?, ?, ?)
                """, (member_id, -points_redeemed, "redeem_pos", _now()))

            # 3. Add loyalty points earned based on setting
            points_earned = 0
            c.execute("SELECT value FROM settings WHERE key='pos_loyalty_enabled'")
            loy_en_row = c.fetchone()
            loyalty_enabled = (loy_en_row[0] != "0") if loy_en_row else True
            
            if loyalty_enabled and member_id and total > 0:
                c.execute("SELECT value FROM settings WHERE key='pos_points_earn_rate'")
                earn_rate_row = c.fetchone()
                earn_rate = float(earn_rate_row[0]) if earn_rate_row else 10.0
                if earn_rate > 0:
                    points_earned = int(total // earn_rate)
                
                if points_earned > 0:
                    c.execute("UPDATE members SET loyalty_points = loyalty_points + ? WHERE id = ?", (points_earned, member_id))
                    c.execute("""
                        INSERT INTO loyalty_transactions (member_id, points, type, date)
                        VALUES (?, ?, ?, ?)
                    """, (member_id, points_earned, "earn_pos", _now()))

            # 4. Insert into general transactions to update shift cash registers
            # Format split details as JSON if present, otherwise default to payment method
            import json
            split_json = json.dumps(split_details) if split_details else None
            
            # Insert General transaction row
            c.execute("""
                INSERT INTO transactions (type, amount, timestamp, staff_name, shift_id, member_id, member_name, section, payment_method)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pos', ?)
            """, ("income", total, _now(), self.current_staff, self.current_shift, member_id, customer_name, payment_method))
            tx_id = c.lastrowid

            # 5. Insert POS Order
            c.execute("""
                INSERT INTO pos_orders (transaction_id, member_id, customer_name, subtotal, discount, total, payment_method, split_details, staff_name, shift_id, loyalty_points_earned, loyalty_points_redeemed, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'completed', ?)
            """, (tx_id, member_id, customer_name, subtotal, discount, total, payment_method, split_json, self.current_staff, self.current_shift, points_earned, points_redeemed, _now()))
            order_id = c.lastrowid

            # 6. Save order items & decrement stock
            for item in order_items_to_save:
                c.execute("""
                    INSERT INTO pos_order_items (order_id, product_id, variant_id, qty, unit_price, cost_price, line_total)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (order_id, item["product_id"], item["variant_id"], item["qty"], item["unit_price"], item["cost_price"], item["line_total"]))
                
                # Decrement stock
                if item["variant_id"]:
                    c.execute("UPDATE pos_product_variants SET stock = stock - ? WHERE id = ?", (item["qty"], item["variant_id"]))
            
            # Update live shift counters in-memory & save to shifts DB
            self.shift_pos += total
            self._save_shift_live()
            
            conn.commit()
            
            # Audit log
            self._audit("إتمام عملية بيع POS", customer_name, f"فاتورة رقم: {order_id} | الإجمالي: {total:.0f} ج.م")
            
            if self.dashboard:
                self.dashboard.refresh_topbar()
                
            return True, {"order_id": order_id, "total": total, "points_earned": points_earned}
        except Exception as e:
            conn.rollback()
            return False, str(e)

    def return_pos_order_items(self, order_id, returned_items, reason=""):
        """
        Process returned items from a POS invoice, incrementing stock and updating order status.
        returned_items: list of dicts {"variant_id": x, "qty": y}
        """
        if not returned_items:
            return False, "لم يتم تحديد أصناف للإرجاع"
            
        conn = get_db()
        try:
            c = conn.cursor()
            c.execute("BEGIN IMMEDIATE")
            
            # Verify order exists
            c.execute("SELECT id, total, customer_name, status FROM pos_orders WHERE id = ?", (order_id,))
            order_row = c.fetchone()
            if not order_row:
                raise Exception("الفاتورة غير موجودة")
            customer_name = order_row["customer_name"]
            
            refund_total = 0.0
            
            for r_item in returned_items:
                vid = r_item["variant_id"]
                qty_to_return = r_item["qty"]
                
                # Get item details in order
                c.execute("""
                    SELECT id, qty, unit_price 
                    FROM pos_order_items 
                    WHERE order_id = ? AND variant_id = ?
                """, (order_id, vid))
                item_row = c.fetchone()
                if not item_row:
                    raise Exception("هذا الصنف لم يكن موجوداً بالفاتورة")
                
                purchased_qty = item_row["qty"]
                unit_price = item_row["unit_price"]
                
                # Check already returned quantities?
                c.execute("SELECT COALESCE(SUM(qty), 0) FROM pos_returns WHERE order_id = ? AND variant_id = ?", (order_id, vid))
                already_returned = c.fetchone()[0]
                
                if (already_returned + qty_to_return) > purchased_qty:
                    raise Exception(f"الكمية المرتجعة أكبر من الكمية المباعة المتبقية (المباع: {purchased_qty} | المرتجع سابقاً: {already_returned})")
                
                line_refund = unit_price * qty_to_return
                refund_total += line_refund
                
                # Record return
                c.execute("""
                    INSERT INTO pos_returns (order_id, variant_id, qty, reason, refund_amount, staff_name, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (order_id, vid, qty_to_return, reason, line_refund, self.current_staff, _now()))
                
                # Increment variant stock
                c.execute("UPDATE pos_product_variants SET stock = stock + ? WHERE id = ?", (qty_to_return, vid))
            
            # Check if all items in order are fully returned
            c.execute("SELECT SUM(qty) FROM pos_order_items WHERE order_id = ?", (order_id,))
            total_purchased = c.fetchone()[0] or 0
            
            c.execute("SELECT SUM(qty) FROM pos_returns WHERE order_id = ?", (order_id,))
            total_returned = c.fetchone()[0] or 0
            
            new_status = "completed"
            if total_returned >= total_purchased:
                new_status = "returned"
            elif total_returned > 0:
                new_status = "partially_returned"
                
            c.execute("UPDATE pos_orders SET status = ? WHERE id = ?", (new_status, order_id))
            
            # Insert expense transaction in transactions
            c.execute("""
                INSERT INTO transactions (type, amount, timestamp, staff_name, shift_id, member_name, section, payment_method)
                VALUES (?, ?, ?, ?, ?, ?, 'pos', ?)
            """, ("expense", refund_total, _now(), self.current_staff, self.current_shift, customer_name, "كاش"))
            
            # Update shift counters
            self.shift_pos -= refund_total
            self._save_shift_live()
            
            conn.commit()
            self._audit("إرجاع مبيعات POS", customer_name, f"فاتورة رقم: {order_id} | المسترد: {refund_total:.0f} ج.م")
            
            if self.dashboard:
                self.dashboard.refresh_topbar()
                
            return True, f"تم تسجيل المرتجع بنجاح واسترداد {refund_total:.0f} ج.م"
        except Exception as e:
            conn.rollback()
            return False, str(e)

    def get_pos_orders(self, member_id=None, date_f=None, staff_f=None, status_f=None):
        """Get list of orders matching filters."""
        conn = get_db(); c = conn.cursor()
        q = "SELECT * FROM pos_orders WHERE 1=1"
        p = []
        if member_id:
            q += " AND member_id = ?"; p.append(member_id)
        if date_f:
            q += " AND date(created_at) = ?"; p.append(date_f)
        if staff_f and staff_f != "الكل":
            q += " AND staff_name = ?"; p.append(staff_f)
        if status_f and status_f != "الكل":
            q += " AND status = ?"; p.append(status_f)
            
        q += " ORDER BY created_at DESC"
        c.execute(q, p)
        rows = c.fetchall(); conn.close()
        return [dict(r) for r in rows]

    def get_pos_order_details(self, order_id):
        """Get order row and items list."""
        conn = get_db(); c = conn.cursor()
        c.execute("SELECT * FROM pos_orders WHERE id = ?", (order_id,))
        order_row = c.fetchone()
        if not order_row:
            conn.close(); return None, []
        
        c.execute("""
            SELECT i.*, p.name as product_name, v.size, v.color
            FROM pos_order_items i
            JOIN pos_products p ON i.product_id = p.id
            LEFT JOIN pos_product_variants v ON i.variant_id = v.id
            WHERE i.order_id = ?
        """, (order_id,))
        items = c.fetchall(); conn.close()
        return dict(order_row), [dict(it) for it in items]

# ─── LOGIN SCREEN ─────────────────────────────────────────────────────────────

