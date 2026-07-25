# -*- coding: utf-8 -*-
"""
customer_display.py — شاشة العميل المواجهة (Dual Screen)
======================================================
تعرض عروض ترويجية للجيم أثناء وضع الخمول ونقاط الولاء وتفاصيل الاشتراك عند تسجيل الدضور.
"""
import customtkinter as ctk
import tkinter as tk
from datetime import datetime
from constants import *

class CustomerFacingWindow(ctk.CTkToplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Venom System - شاشة المشتركين")
        self.geometry("800x600")
        self.configure(fg_color=BG_DEEP)
        self.resizable(True, True)
        
        # Keyboard shortcuts
        self.bind("<F11>", self.toggle_fullscreen)
        self.bind("<Escape>", self.exit_fullscreen)
        
        self.current_state = "idle"  # "idle" or "check-in"
        self.slides = [
            {
                "title": "Venom Gym 💪",
                "text": "🔥 أقوى العروض والاشتراكات متوفرة الآن! اسأل موظف الاستقبال.",
                "color": CYAN
            },
            {
                "title": "نصائح صحية 💧",
                "text": "شرب الماء الكافي أثناء التمرين يزيد من أدائك العضلي ويمنع التشنجات.",
                "color": NEON
            },
            {
                "title": "الاستشفاء العضلي 🧖",
                "text": "استمتع بجلسات الساونا والجاكوزي لتسريع استشفاء العضلات بعد التمرين.",
                "color": PURPLE
            }
        ]
        self.current_slide_idx = 0
        self._build_ui()
        self._start_clock()
        self._start_slideshow()
        
    def _build_ui(self):
        # 1. Main container
        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.pack(fill="both", expand=True, padx=40, pady=40)
        
        # 2. Clock Frame (Header)
        self.header_frame = ctk.CTkFrame(self.main_container, fg_color=BG_PANEL, corner_radius=15, border_width=1, border_color=BORDER)
        self.header_frame.pack(fill="x", pady=(0, 20))
        
        self.logo_lbl = ctk.CTkLabel(self.header_frame, text="💪 VENOM GYM SYSTEM", font=("Cairo", 24, "bold"), text_color=NEON)
        self.logo_lbl.pack(side="right", padx=30, pady=15)
        
        self.time_lbl = ctk.CTkLabel(self.header_frame, text="00:00:00", font=("Cairo", 24, "bold"), text_color=CYAN)
        self.time_lbl.pack(side="left", padx=30, pady=15)
        
        # 3. Content Frame
        self.content_frame = ctk.CTkFrame(self.main_container, fg_color=BG_CARD, corner_radius=25, border_width=2, border_color=BORDER)
        self.content_frame.pack(fill="both", expand=True)
        
        # Idle UI elements
        self.idle_title = ctk.CTkLabel(self.content_frame, text="", font=("Cairo", 36, "bold"), text_color=CYAN)
        self.idle_text = ctk.CTkLabel(self.content_frame, text="", font=("Cairo", 22), text_color=TEXT_MID, wraplength=600)
        
        # Check-in UI elements (initially hidden)
        self.checkin_icon = ctk.CTkLabel(self.content_frame, text="", font=("Cairo", 72))
        self.checkin_photo_lbl = tk.Label(self.content_frame, bg=BG_CARD, width=1, height=1)
        self.checkin_photo_tk = None
        self.checkin_name = ctk.CTkLabel(self.content_frame, text="", font=("Cairo", 36, "bold"))
        self.checkin_status = ctk.CTkLabel(self.content_frame, text="", font=("Cairo", 24, "bold"))
        self.checkin_details = ctk.CTkLabel(self.content_frame, text="", font=("Cairo", 20), text_color=TEXT_MID)
        
        self._show_idle()
        
    def _start_clock(self):
        def _update():
            if self.winfo_exists():
                now = datetime.now().strftime("%I:%M:%S %p")
                self.time_lbl.configure(text=now)
                self.after(1000, _update)
        _update()
        
    def _start_slideshow(self):
        def _cycle():
            if self.winfo_exists():
                if self.current_state == "idle":
                    self.current_slide_idx = (self.current_slide_idx + 1) % len(self.slides)
                    slide = self.slides[self.current_slide_idx]
                    
                    self.idle_title.configure(text_color=slide["color"])
                    self.idle_title.configure(text=slide["title"])
                    self.idle_text.configure(text=slide["text"])
                    
                self.after(6000, _cycle)
        _cycle()
        
    def _show_idle(self):
        self.current_state = "idle"
        
        # Hide checkin
        self.checkin_icon.pack_forget()
        self.checkin_photo_lbl.pack_forget()
        self.checkin_name.pack_forget()
        self.checkin_status.pack_forget()
        self.checkin_details.pack_forget()
        
        # Update border
        self.content_frame.configure(border_color=BORDER)
        
        # Show idle
        self.idle_title.pack(expand=True, pady=(80, 10))
        self.idle_text.pack(expand=True, pady=(10, 80))
        
        # Show first slide immediately
        slide = self.slides[self.current_slide_idx]
        self.idle_title.configure(text=slide["title"], text_color=slide["color"])
        self.idle_text.configure(text=slide["text"])
        
    def show_checkin_data(self, data):
        """عرض بيانات تسجيل الدخول وتغيير لون الإطار"""
        if not self.winfo_exists():
            return
        
        self.current_state = "check-in"
        
        # Hide idle
        self.idle_title.pack_forget()
        self.idle_text.pack_forget()
        
        # Unpack data
        name = data.get("name", "")
        status = data.get("status", "active")
        sessions_left = data.get("sessions_left")
        end_date = data.get("end_date", "—")
        pts = data.get("loyalty_points", 0)
        member_id = data.get("member_id")
        
        # Styling based on status
        if status == "active":
            border_color = NEON
            icon = "✅"
            status_text = "اشتراك سارٍ"
            status_color = NEON
        elif status == "frozen":
            border_color = GOLD
            icon = "⏸"
            status_text = "اشتراك مجمد"
            status_color = GOLD
        else:
            border_color = RED
            icon = "🚫"
            status_text = "اشتراك غير سارٍ"
            status_color = RED
            
        self.content_frame.configure(border_color=border_color)
        
        # Setup labels
        self.checkin_icon.configure(text=icon)
        self.checkin_name.configure(text=name, text_color=CYAN)
        self.checkin_status.configure(text=status_text, text_color=status_color)
        
        if sessions_left is not None:
            details_text = f"الزيارات المتبقية: {sessions_left} زيارة"
        else:
            details_text = f"ينتهي الاشتراك في: {end_date}"
        self.checkin_details.configure(text=details_text)
        
        # Load photo if available
        photo_shown = False
        if member_id:
            try:
                from PIL import Image, ImageTk
                from reports import get_member_photo
                photo_path = get_member_photo(member_id)
                if photo_path:
                    img = Image.open(photo_path)
                    img.thumbnail((140, 140), Image.LANCZOS)
                    self.checkin_photo_tk = ImageTk.PhotoImage(img)
                    self.checkin_photo_lbl.configure(image=self.checkin_photo_tk, width=140, height=140, bg=BG_CARD)
                    photo_shown = True
            except Exception:
                pass
        
        # Pack checkin elements
        if photo_shown:
            self.checkin_photo_lbl.pack(expand=True, pady=(20, 5))
        else:
            self.checkin_icon.pack(expand=True, pady=(30, 5))
            
        self.checkin_name.pack(expand=True, pady=(5, 5))
        self.checkin_status.pack(expand=True, pady=(5, 5))
        self.checkin_details.pack(expand=True, pady=(5, 30))
        
        # Return to idle after 5 seconds
        self.after(5000, self._show_idle)
        
    def toggle_fullscreen(self, event=None):
        self.attributes("-fullscreen", True)
        
    def exit_fullscreen(self, event=None):
        self.attributes("-fullscreen", False)
