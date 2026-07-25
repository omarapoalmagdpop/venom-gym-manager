"""
reports.py — التقارير (Excel/PDF)، الباركود، صور الأعضاء
"""
import sqlite3, re, shutil, os, threading
import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox, filedialog, ttk
from pathlib import Path
from datetime import datetime, date, timedelta
from constants import *
from database import get_db
from auth import get_gym_info

# ── Report exports — lazy loaded on first use (NOT at startup) ────────────────
HAS_XLSX = None   # None = not checked yet
HAS_PDF  = None
HAS_PIL  = None

def _ensure_xlsx() -> bool:
    global HAS_XLSX, openpyxl, Font, PatternFill, Alignment, Border, Side, get_column_letter
    if HAS_XLSX is not None: return HAS_XLSX
    try:
        import openpyxl as _xl
        from openpyxl.styles import Font as _F, PatternFill as _P, Alignment as _A, Border as _B, Side as _S
        from openpyxl.utils import get_column_letter as _G
        openpyxl = _xl
        Font = _F; PatternFill = _P; Alignment = _A; Border = _B; Side = _S
        get_column_letter = _G
        HAS_XLSX = True
    except ImportError:
        HAS_XLSX = False
    return HAS_XLSX

def _ensure_pdf() -> bool:
    global HAS_PDF, A4, colors, cm
    global SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable
    global getSampleStyleSheet, ParagraphStyle
    global pdfmetrics, TTFont
    if HAS_PDF is not None: return HAS_PDF
    try:
        from reportlab.lib.pagesizes import A4 as _A4
        from reportlab.lib import colors as _c
        from reportlab.lib.units import cm as _cm
        from reportlab.platypus import (SimpleDocTemplate as _SDT, Table as _T,
                                         TableStyle as _TS, Paragraph as _P,
                                         Spacer as _SP, HRFlowable as _HR)
        from reportlab.lib.styles import getSampleStyleSheet as _GSS, ParagraphStyle as _PS
        from reportlab.pdfbase import pdfmetrics as _pm
        from reportlab.pdfbase.ttfonts import TTFont as _TTF
        
        A4=_A4; colors=_c; cm=_cm; SimpleDocTemplate=_SDT; Table=_T
        TableStyle=_TS; Paragraph=_P; Spacer=_SP; HRFlowable=_HR
        getSampleStyleSheet=_GSS; ParagraphStyle=_PS
        pdfmetrics=_pm; TTFont=_TTF
        
        # تسجيل خطوط تدعم اللغة العربية (Arial)
        import os
        font_paths = [
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/Library/Fonts/Arial.ttf"
        ]
        bold_font_paths = [
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/Library/Fonts/Arial-Bold.ttf"
        ]
        
        font_registered = False
        for fp in font_paths:
            if os.path.exists(fp):
                pdfmetrics.registerFont(TTFont("Arial-Arabic", fp))
                font_registered = True
                break
                
        if font_registered:
            bold_registered = False
            for fp in bold_font_paths:
                if os.path.exists(fp):
                    pdfmetrics.registerFont(TTFont("Arial-Arabic-Bold", fp))
                    bold_registered = True
                    break
            if not bold_registered:
                pdfmetrics.registerFont(TTFont("Arial-Arabic-Bold", font_paths[0]))
        
        HAS_PDF = True
    except ImportError:
        HAS_PDF = False
    return HAS_PDF

def reshape_arabic(text: str) -> str:
    """تشكيل وعكس النصوص العربية لتظهر بشكل صحيح في الـ PDF"""
    if not text:
        return ""
    text_str = str(text)
    # تحقق من وجود حروف عربية في النص
    has_arabic = any(ord(char) >= 0x0600 and ord(char) <= 0x06FF for char in text_str)
    if not has_arabic:
        return text_str
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        reshaped = arabic_reshaper.reshape(text_str)
        return get_display(reshaped)
    except Exception:
        return text_str

def _ensure_pil() -> bool:
    global HAS_PIL, Image, ImageDraw, ImageFont, ImageTk
    if HAS_PIL is not None: return HAS_PIL
    try:
        from PIL import Image as _I, ImageDraw as _D, ImageFont as _F, ImageTk as _T
        Image=_I; ImageDraw=_D; ImageFont=_F; ImageTk=_T
        HAS_PIL = True
    except ImportError:
        HAS_PIL = False
    return HAS_PIL

# ─── THEME ────────────────────────────────────────────────────────────────────

GREEN_ROW   = "#0a2a0a"
RED_ROW     = "#2a0a0a"


# ─── GLOBAL PATH CONSTANTS ────────────────────────────────────────────────────
BARCODES_DIR = Path("barcodes")   # folder for member barcode PNGs
PHOTOS_DIR   = Path("photos")     # folder for member profile photos

# ── ttk Style cache — configured once, reused everywhere ─────────────────────
_TTK_STYLE_READY = False

def _init_ttk_styles():
    """Configure all ttk Treeview styles once at startup."""
    global _TTK_STYLE_READY
    if _TTK_STYLE_READY: return
    s = ttk.Style()
    try: s.theme_use("clam")
    except Exception: pass
    base = {"background": "#0d0d1a", "foreground": "#e0e0e0",
            "rowheight": 28, "fieldbackground": "#0d0d1a",
            "font": ("Cairo", 11), "borderwidth": 0}
    hdr  = {"background": "#111133", "foreground": "#FFD700",
            "font": ("Cairo", 11, "bold")}
    for name in ("Mem","Phy","Tx","PhO","Audit","Att"):
        s.configure(f"{name}.Treeview", **base)
        s.configure(f"{name}.Treeview.Heading", **hdr)
        s.map(f"{name}.Treeview",
              background=[("selected","#1a4a0a")],
              foreground=[("selected","#ffffff")])
    # plain Treeview fallback
    s.configure("Treeview", **base)
    s.configure("Treeview.Heading", **hdr)
    _TTK_STYLE_READY = True


def get_member_photo(member_id: int):
    """Return Path to member photo or None."""
    PHOTOS_DIR.mkdir(exist_ok=True)
    for ext in ("jpg","jpeg","png","webp"):
        p = PHOTOS_DIR / f"member_{member_id:06d}.{ext}"
        if p.exists():
            return p
    return None

def save_member_photo(member_id: int, src_path: str) -> Path:
    """Copy photo to PHOTOS_DIR, update DB, return dest Path."""
    PHOTOS_DIR.mkdir(exist_ok=True)
    ext  = Path(src_path).suffix.lower().lstrip(".")
    dest = PHOTOS_DIR / f"member_{member_id:06d}.{ext}"
    shutil.copy2(src_path, dest)
    conn = get_db(); c = conn.cursor()
    c.execute("UPDATE members SET photo_path=? WHERE id=?", (str(dest), member_id))
    conn.commit(); conn.close()
    return dest


# ─── REPORT ENGINE ────────────────────────────────────────────────────────────

def _report_data(month: str | None = None) -> dict:
    """
    جمع كل بيانات التقرير من قاعدة البيانات.
    month: 'YYYY-MM' أو None (كل الوقت)
    """
    conn = get_db()
    c = conn.cursor()

    where = ""
    params: list = []
    exp_where = ""
    exp_params: list = []
    if month:
        where      = " AND strftime('%Y-%m', timestamp) = ?"
        params     = [month]
        exp_where  = " AND strftime('%Y-%m', date) = ?"
        exp_params = [month]

    # Safe: where/exp_where are ONLY set to hardcoded strings above, never user input.
    SAFE_WHERE     = {" AND strftime('%Y-%m', timestamp) = ?": True, "": True}
    SAFE_EXP_WHERE = {" AND strftime('%Y-%m', date) = ?": True,      "": True}
    if where not in SAFE_WHERE or exp_where not in SAFE_EXP_WHERE:
        raise ValueError("Invalid WHERE clause — possible injection attempt")

    # إيرادات per section
    c.execute("""SELECT section, COALESCE(SUM(amount),0)
                  FROM transactions WHERE 1=1"""
              + where + " GROUP BY section", params)
    rev_by_section = {r[0]: r[1] for r in c.fetchall()}

    # إجمالي المصروفات
    c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE 1=1"
              + exp_where, exp_params)
    total_exp = c.fetchone()[0]

    # إيرادات يومية (آخر 30 يوم أو الشهر المحدد)
    if month:
        c.execute("""SELECT date(timestamp), COALESCE(SUM(amount),0)
                     FROM transactions
                     WHERE strftime('%Y-%m', timestamp) = ?
                     GROUP BY date(timestamp)
                     ORDER BY date(timestamp)""", [month])
    else:
        c.execute("""SELECT date(timestamp), COALESCE(SUM(amount),0)
                     FROM transactions
                     GROUP BY date(timestamp)
                     ORDER BY date(timestamp) DESC LIMIT 30""")
    daily_rev = c.fetchall()

    # معاملات تفصيلية
    c.execute("SELECT timestamp, type, amount, staff_name,"
              " COALESCE(member_name,'—'), section, payment_method"
              " FROM transactions WHERE 1=1"
              + where + " ORDER BY timestamp DESC LIMIT 1000", params)
    transactions = [dict(r) for r in c.fetchall()]

    # المشتركين المنتهية اشتراكاتهم أو قاربت
    today_str = date.today().isoformat()
    soon_str  = (date.today() + timedelta(days=7)).isoformat()
    c.execute("""SELECT name, mobile, end_date FROM members
                 WHERE end_date IS NOT NULL AND end_date <= ? AND end_date >= ?
                 ORDER BY end_date""", (soon_str, today_str))
    expiring = [dict(r) for r in c.fetchall()]

    # المصروفات تفصيلياً
    c.execute("SELECT date, description, amount, category, staff_name"
              " FROM expenses WHERE 1=1"
              + exp_where + " ORDER BY date DESC LIMIT 1000", exp_params)
    expenses = [dict(r) for r in c.fetchall()]

    # مبيعات المخزون
    c.execute("SELECT type, COALESCE(SUM(amount),0), COUNT(*)"
              " FROM transactions"
              " WHERE section='pos'"
              + where +
              " GROUP BY type ORDER BY SUM(amount) DESC LIMIT 15", params)
    top_sales = c.fetchall()

    conn.close()

    gym_rev   = rev_by_section.get("gym", 0)
    physio_rev = rev_by_section.get("physio", 0)
    pos_rev   = rev_by_section.get("pos", 0)
    total_rev = gym_rev + physio_rev + pos_rev
    net       = total_rev - total_exp

    return {
        "month": month or "كامل",
        "gym_rev": gym_rev, "physio_rev": physio_rev,
        "pos_rev": pos_rev, "total_rev": total_rev,
        "total_exp": total_exp, "net": net,
        "daily_rev": daily_rev,
        "transactions": transactions,
        "expiring": expiring,
        "expenses": expenses,
        "top_sales": top_sales,
    }


# ── Excel ──────────────────────────────────────────────────────────────────────
def export_excel(data: dict, filepath: str):
    if not _ensure_xlsx():
        raise RuntimeError("openpyxl غير مثبت")
    wb = openpyxl.Workbook()
    wb.remove(wb.active)  # remove default sheet

    # ── الألوان ──
    C_DARK   = "0D0D1A"
    C_GREEN  = "39FF14"
    C_GOLD   = "FFD700"
    C_RED    = "FF3333"
    C_CYAN   = "00E5FF"
    C_HEADER = "111133"
    C_ALT    = "0F1A0F"
    C_WHITE  = "EEEEEE"
    C_DIM    = "888899"

    def hdr_style(cell, bg=C_HEADER, fg=C_GREEN, bold=True, size=12, center=True):
        cell.font      = Font(name="Arial", bold=bold, color=fg, size=size)
        cell.fill      = PatternFill("solid", fgColor=bg)
        cell.alignment = Alignment(horizontal="center" if center else "right",
                                    vertical="center", wrap_text=True)

    def border_thin():
        s = Side(style="thin", color="1A1A35")
        return Border(left=s, right=s, top=s, bottom=s)

    # ════════════════════════════════════════════
    # ورقة 1 — ملخص تنفيذي
    # ════════════════════════════════════════════
    ws = wb.create_sheet("ملخص تنفيذي")
    ws.sheet_view.rightToLeft = True
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 20

    title = ws.cell(1, 1, f"تقرير Omar Gym Manager — {data['month']}")
    title.font      = Font(name="Arial", bold=True, size=16, color=C_GOLD)
    title.fill      = PatternFill("solid", fgColor=C_DARK)
    title.alignment = Alignment(horizontal="center", vertical="center")
    ws.merge_cells("A1:B1"); ws.row_dimensions[1].height = 36

    sub = ws.cell(2, 1, f"تاريخ الإصدار: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    sub.font = Font(name="Arial", italic=True, size=10, color=C_DIM)
    sub.fill = PatternFill("solid", fgColor=C_DARK)
    sub.alignment = Alignment(horizontal="center")
    ws.merge_cells("A2:B2")

    kpis = [
        ("💰 إيرادات الجيم",    data["gym_rev"],    C_GREEN),
        ("🏥 إيرادات العلاج",   data["physio_rev"], C_CYAN),
        ("🛒 مبيعات المخزون",   data["pos_rev"],    "9B59FF"),
        ("📈 إجمالي الإيرادات", data["total_rev"],  C_GOLD),
        ("📉 إجمالي المصروفات", data["total_exp"],  C_RED),
        ("📊 صافي الربح",       data["net"],
         C_GREEN if data["net"] >= 0 else C_RED),
    ]
    for i, (lbl, val, color) in enumerate(kpis, start=4):
        ws.row_dimensions[i].height = 28
        lc = ws.cell(i, 1, lbl)
        lc.font      = Font(name="Arial", bold=True, size=12, color=C_WHITE)
        lc.fill      = PatternFill("solid", fgColor=C_HEADER)
        lc.alignment = Alignment(horizontal="right", vertical="center")
        lc.border    = border_thin()

        vc = ws.cell(i, 2, val)
        vc.font      = Font(name="Arial", bold=True, size=13, color=color)
        vc.fill      = PatternFill("solid", fgColor=C_DARK)
        vc.number_format = '#,##0.00 "ج.م"'
        vc.alignment = Alignment(horizontal="center", vertical="center")
        vc.border    = border_thin()

    # ════════════════════════════════════════════
    # ورقة 2 — المعاملات التفصيلية
    # ════════════════════════════════════════════
    ws2 = wb.create_sheet("المعاملات")
    ws2.sheet_view.rightToLeft = True
    cols2 = ["الوقت", "النوع", "طريقة الدفع", "المبلغ (ج.م)", "الموظف", "العميل", "القسم"]
    widths2 = [22, 32, 16, 16, 18, 20, 12]
    for ci, (h, w) in enumerate(zip(cols2, widths2), 1):
        ws2.column_dimensions[get_column_letter(ci)].width = w
        c = ws2.cell(1, ci, h)
        hdr_style(c)
        c.border = border_thin()
    ws2.row_dimensions[1].height = 24

    for ri, tx in enumerate(data["transactions"], start=2):
        row_bg = C_ALT if ri % 2 == 0 else C_DARK
        vals = [tx["timestamp"][:16], tx["type"],
                tx.get("payment_method", "كاش"),
                tx["amount"], tx["staff_name"],
                tx["COALESCE(member_name,'—')"] if "COALESCE(member_name,'—')" in tx
                else tx.get("member_name", "—"),
                tx["section"]]
        # fix key name
        vals[5] = list(tx.values())[4]
        for ci, v in enumerate(vals, 1):
            cell = ws2.cell(ri, ci, v)
            cell.fill      = PatternFill("solid", fgColor=row_bg)
            cell.font      = Font(name="Arial", size=10,
                                   color=C_GREEN if ci == 4 else C_WHITE)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border    = border_thin()
            if ci == 4:
                cell.number_format = '#,##0.00'
        ws2.row_dimensions[ri].height = 20

    # ════════════════════════════════════════════
    # ورقة 3 — المصروفات
    # ════════════════════════════════════════════
    ws3 = wb.create_sheet("المصروفات")
    ws3.sheet_view.rightToLeft = True
    cols3 = ["التاريخ", "الوصف", "المبلغ (ج.م)", "الفئة", "الموظف"]
    widths3 = [18, 36, 16, 16, 18]
    for ci, (h, w) in enumerate(zip(cols3, widths3), 1):
        ws3.column_dimensions[get_column_letter(ci)].width = w
        c = ws3.cell(1, ci, h)
        hdr_style(c, bg="3A0808", fg=C_RED)
        c.border = border_thin()
    ws3.row_dimensions[1].height = 24

    for ri, ex in enumerate(data["expenses"], start=2):
        row_bg = "1A0808" if ri % 2 == 0 else C_DARK
        vals = [ex["date"][:16], ex["description"],
                ex["amount"], ex["category"] or "—", ex["staff_name"] or "—"]
        for ci, v in enumerate(vals, 1):
            cell = ws3.cell(ri, ci, v)
            cell.fill      = PatternFill("solid", fgColor=row_bg)
            cell.font      = Font(name="Arial", size=10,
                                   color=C_RED if ci == 3 else C_WHITE)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border    = border_thin()
            if ci == 3:
                cell.number_format = '#,##0.00'
        ws3.row_dimensions[ri].height = 20

    # صف الإجمالي
    total_row = len(data["expenses"]) + 2
    ws3.cell(total_row, 1, "الإجمالي").font = Font(name="Arial", bold=True, color=C_RED)
    total_cell = ws3.cell(total_row, 3, f'=SUM(C2:C{total_row-1})')
    total_cell.font         = Font(name="Arial", bold=True, color=C_RED)
    total_cell.number_format = '#,##0.00 "ج.م"'
    total_cell.fill         = PatternFill("solid", fgColor="3A0808")

    # ════════════════════════════════════════════
    # ورقة 4 — اشتراكات على وشك الانتهاء
    # ════════════════════════════════════════════
    ws4 = wb.create_sheet("اشتراكات منتهية قريباً")
    ws4.sheet_view.rightToLeft = True
    for ci, (h, w) in enumerate(
            zip(["الاسم", "الموبايل", "تاريخ الانتهاء"], [28, 18, 18]), 1):
        ws4.column_dimensions[get_column_letter(ci)].width = w
        c = ws4.cell(1, ci, h)
        hdr_style(c, bg="3A2200", fg=C_GOLD)
        c.border = border_thin()

    if not data["expiring"]:
        ws4.cell(2, 1, "لا توجد اشتراكات ستنتهي خلال 7 أيام ✅")\
           .font = Font(name="Arial", color=C_GREEN, bold=True)
    for ri, m in enumerate(data["expiring"], start=2):
        for ci, v in enumerate([m["name"], m["mobile"], m["end_date"]], 1):
            cell = ws4.cell(ri, ci, v)
            cell.font      = Font(name="Arial", size=11, color=C_GOLD, bold=True)
            cell.fill      = PatternFill("solid", fgColor="2A1500")
            cell.alignment = Alignment(horizontal="center")
            cell.border    = border_thin()

    wb.save(filepath)


# ── PDF ────────────────────────────────────────────────────────────────────────
def export_pdf(data: dict, filepath: str):
    if not _ensure_pdf():
        raise RuntimeError("reportlab غير مثبت")
    doc = SimpleDocTemplate(filepath, pagesize=A4,
                             rightMargin=1.5*cm, leftMargin=1.5*cm,
                             topMargin=1.5*cm, bottomMargin=1.5*cm)
    styles = getSampleStyleSheet()
    story  = []

    # ── Styles ──
    title_style = ParagraphStyle("title", parent=styles["Title"],
                                  fontName="Arial-Arabic-Bold",
                                  fontSize=18, textColor=colors.HexColor("#FFD700"),
                                  spaceAfter=4, alignment=1)
    sub_style   = ParagraphStyle("sub", parent=styles["Normal"],
                                  fontName="Arial-Arabic",
                                  fontSize=9, textColor=colors.HexColor("#888899"),
                                  spaceAfter=12, alignment=1)
    sec_style   = ParagraphStyle("sec", parent=styles["Heading2"],
                                  fontName="Arial-Arabic-Bold",
                                  fontSize=13, textColor=colors.HexColor("#39FF14"),
                                  spaceBefore=14, spaceAfter=6)

    def tbl_style_base(header_bg="#111133", header_fg="#39FF14"):
        return TableStyle([
            ("BACKGROUND",  (0, 0), (-1, 0), colors.HexColor(header_bg)),
            ("TEXTCOLOR",   (0, 0), (-1, 0), colors.HexColor(header_fg)),
            ("FONTNAME",    (0, 0), (-1, 0), "Arial-Arabic-Bold"),
            ("FONTSIZE",    (0, 0), (-1, 0), 10),
            ("ALIGN",       (0, 0), (-1, -1), "CENTER"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [colors.HexColor("#0D0D1A"), colors.HexColor("#0F1A0F")]),
            ("TEXTCOLOR",   (0, 1), (-1, -1), colors.HexColor("#DDDDEE")),
            ("FONTNAME",    (0, 1), (-1, -1), "Arial-Arabic"),
            ("FONTSIZE",    (0, 1), (-1, -1), 9),
            ("GRID",        (0, 0), (-1, -1), 0.4, colors.HexColor("#1A1A35")),
            ("ROWHEIGHT",   (0, 0), (-1, -1), 18),
        ])

    # ── Header ──
    story.append(Paragraph("Omar Gym Manager System", title_style))
    story.append(Paragraph(
        reshape_arabic(f"تقرير مالي شامل — {data['month']} | "
                       f"تاريخ الإصدار: {datetime.now().strftime('%Y-%m-%d %H:%M')}"),
        sub_style))
    story.append(HRFlowable(width="100%", thickness=1,
                              color=colors.HexColor("#39FF14"), spaceAfter=10))

    # ── KPI Summary Table ──
    story.append(Paragraph(reshape_arabic("الملخص المالي"), sec_style))
    kpi_rows = [[reshape_arabic("البند"), reshape_arabic("المبلغ (ج.م)")]]
    kpis = [
        ("إيرادات الجيم",     data["gym_rev"]),
        ("إيرادات العلاج الطبيعي", data["physio_rev"]),
        ("مبيعات المخزون",   data["pos_rev"]),
        ("إجمالي الإيرادات", data["total_rev"]),
        ("إجمالي المصروفات", data["total_exp"]),
        ("صافي الربح",        data["net"]),
    ]
    for lbl, val in kpis:
        kpi_rows.append([reshape_arabic(lbl), f"{val:,.0f}"])

    t = Table(kpi_rows, colWidths=[10*cm, 6*cm])
    ts = tbl_style_base()
    # لون صافي الربح
    net_row = len(kpi_rows) - 1
    net_color = colors.HexColor("#39FF14") if data["net"] >= 0 \
                else colors.HexColor("#FF3333")
    ts.add("TEXTCOLOR", (1, net_row), (1, net_row), net_color)
    ts.add("FONTNAME",  (0, net_row), (-1, net_row), "Arial-Arabic-Bold")
    t.setStyle(ts)
    story.append(t)
    story.append(Spacer(1, 14))

    # ── اشتراكات منتهية ──
    if data["expiring"]:
        story.append(Paragraph(reshape_arabic("⚠ اشتراكات ستنتهي خلال 7 أيام"), sec_style))
        exp_rows = [[reshape_arabic("الاسم"), reshape_arabic("الموبايل"), reshape_arabic("تاريخ الانتهاء")]]
        for m in data["expiring"]:
            exp_rows.append([reshape_arabic(m["name"]), reshape_arabic(m["mobile"]), m["end_date"]])
        te = Table(exp_rows, colWidths=[7*cm, 5*cm, 5*cm])
        te.setStyle(tbl_style_base(header_bg="#3A2200", header_fg="#FFD700"))
        story.append(te)
        story.append(Spacer(1, 14))

    # ── المصروفات ──
    if data["expenses"]:
        story.append(Paragraph(reshape_arabic("المصروفات"), sec_style))
        exp_rows2 = [[reshape_arabic("التاريخ"), reshape_arabic("الوصف"), reshape_arabic("المبلغ"), reshape_arabic("الفئة")]]
        for ex in data["expenses"][:40]:   # أول 40 سطر
            exp_rows2.append([ex["date"][:10], reshape_arabic(ex["description"] or "—"),
                               f"{ex['amount']:,.0f}", reshape_arabic(ex["category"] or "—")])
        te2 = Table(exp_rows2, colWidths=[3.5*cm, 8*cm, 3.5*cm, 3*cm])
        te2.setStyle(tbl_style_base(header_bg="#3A0808", header_fg="#FF3333"))
        story.append(te2)
        story.append(Spacer(1, 14))

    # ── آخر المعاملات ──
    story.append(Paragraph(reshape_arabic("آخر المعاملات"), sec_style))
    tx_rows = [[reshape_arabic("الوقت"), reshape_arabic("النوع"), reshape_arabic("طريقة الدفع"), reshape_arabic("المبلغ"), reshape_arabic("الموظف"), reshape_arabic("القسم")]]
    for tx in data["transactions"][:50]:
        tx_rows.append([
            tx["timestamp"][:16], reshape_arabic(tx["type"][:24]),
            reshape_arabic(tx.get("payment_method", "كاش")),
            f"{tx['amount']:,.0f}", reshape_arabic(tx["staff_name"]), reshape_arabic(tx["section"])
        ])
    tt = Table(tx_rows, colWidths=[3.8*cm, 6.2*cm, 2.0*cm, 2.4*cm, 3.0*cm, 1.8*cm])
    tt.setStyle(tbl_style_base())
    story.append(tt)

    doc.build(story)


# ── Member Card PDF ───────────────────────────────────────────────────────────
def export_member_pdf(member_id: int, filepath: str):
    """Single-page member profile PDF with barcode, financials, and attendance."""
    if not _ensure_pdf():
        raise RuntimeError("reportlab غير مثبت")
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT id,name,mobile,age,goal,start_date,end_date,
                        total_price,amount_paid,remaining_debt,section,
                        freeze_date,created_at
                 FROM members WHERE id=?""", (member_id,))
    m = c.fetchone()
    if not m: conn.close(); raise ValueError(f"العضو #{member_id} غير موجود")

    c.execute("SELECT COUNT(*) FROM attendance WHERE member_id=? AND status = 'success'", (member_id,))
    total_visits = c.fetchone()[0]
    c.execute("""SELECT paid_at,amount,note FROM payments
                 WHERE member_id=? ORDER BY paid_at DESC LIMIT 10""", (member_id,))
    payments = c.fetchall()
    info = get_gym_info()
    conn.close()

    doc   = SimpleDocTemplate(filepath, pagesize=A4,
                               rightMargin=1.5*cm, leftMargin=1.5*cm,
                               topMargin=1.5*cm,  bottomMargin=1.5*cm)
    styles = getSampleStyleSheet()
    story  = []

    CG = colors.HexColor("#FFD700"); CN = colors.HexColor("#39FF14")
    CC = colors.HexColor("#00E5FF"); CR = colors.HexColor("#FF3333")
    CD = colors.HexColor("#0D0D1A"); CK = colors.HexColor("#111133")
    CM = colors.HexColor("#888899"); CW = colors.HexColor("#EEEEEE")
    CO = colors.HexColor("#FF8C00")

    def ps(size=11, color=CW, bold=False, align=1):
        return ParagraphStyle("_", parent=styles["Normal"], fontSize=size,
                               textColor=color, alignment=align,
                               fontName="Arial-Arabic-Bold" if bold else "Arial-Arabic",
                               spaceAfter=2)

    def cell(t, bold=False, color=CW, align=1):
        return Paragraph(reshape_arabic(t), ps(11, color, bold, align))

    def tbl_style(hdr_bg=CK):
        return TableStyle([
            ("BACKGROUND",     (0,0),(-1, 0), hdr_bg),
            ("ROWBACKGROUNDS", (0,1),(-1,-1), [CD, colors.HexColor("#0F0F20")]),
            ("GRID",           (0,0),(-1,-1), 0.4, colors.HexColor("#1A1A35")),
            ("ROWHEIGHT",      (0,0),(-1,-1), 20),
            ("ALIGN",          (0,0),(-1,-1), "CENTER"),
        ])

    # Header
    story.append(Paragraph(reshape_arabic(info.get("gym_name","Omar Gym")), ps(18,CG,bold=True)))
    if info.get("gym_address"): story.append(Paragraph(reshape_arabic(info["gym_address"]), ps(10,CM)))
    if info.get("gym_phone"):   story.append(Paragraph(reshape_arabic(f"📞 {info['gym_phone']}"), ps(10,CM)))
    story.append(HRFlowable(width="100%",thickness=1.5,color=CN,spaceAfter=8))
    story.append(Paragraph(reshape_arabic("بطاقة العضو — Member Card"), ps(14,CC,bold=True)))
    story.append(Spacer(1,6))

    # Status badge
    end_str = m["end_date"] or ""
    debt    = float(m["remaining_debt"] or 0)
    if m["freeze_date"]:
        st, sc = "⏸ مجمد", CO
    elif end_str:
        try:
            dl = (datetime.strptime(end_str[:10],"%Y-%m-%d").date()-date.today()).days
            st,sc = (f"✅ نشط — {dl} يوم",CN) if dl>7 else \
                    (f"⚠ ينتهي خلال {dl} أيام",CO) if dl>=0 else \
                    (f"❌ منتهي منذ {abs(dl)} يوم",CR)
        except ValueError:
            st,sc = "غير معروف", CM
    else:
        st,sc = "غير محدد", CM
    story.append(Paragraph(reshape_arabic(st), ps(13,sc,bold=True)))
    story.append(Spacer(1,8))

    # Member info
    rows_info = [
        [cell("القيمة",bold=True,color=CG), cell("البيان",bold=True,color=CG)],
        [cell(f"#{m['id']:06d}"),    cell("رقم العضو")],
        [cell(m["name"] or "—"),     cell("الاسم")],
        [cell(m["mobile"] or "—"),   cell("الموبايل")],
        [cell(m["age"] or "—"),      cell("السن")],
        [cell(m["goal"] or "—"),     cell("الهدف")],
        [cell(m["start_date"] or "—"), cell("بداية الاشتراك")],
        [cell(end_str[:10] if end_str else "—"), cell("نهاية الاشتراك")],
        [cell(str(total_visits)),    cell("إجمالي الزيارات")],
    ]
    t = Table(rows_info, colWidths=[9*cm,7*cm])
    t.setStyle(tbl_style())
    story.append(t); story.append(Spacer(1,10))

    # Financials
    dc = CR if debt>0 else CN
    rows_fin = [
        [cell("المبلغ",bold=True,color=CG), cell("البيان",bold=True,color=CG)],
        [cell(f"{float(m['total_price'] or 0):,.0f} ج.م"),  cell("سعر الاشتراك")],
        [cell(f"{float(m['amount_paid'] or 0):,.0f} ج.م"),  cell("المدفوع")],
        [cell(f"{debt:,.0f} ج.م", color=dc, bold=debt>0),   cell("المتبقي / دين")],
    ]
    t2 = Table(rows_fin, colWidths=[9*cm,7*cm])
    t2.setStyle(tbl_style(hdr_bg=colors.HexColor("#3A2200")))
    story.append(Paragraph(reshape_arabic("الملخص المالي"), ps(12,CG,bold=True)))
    story.append(Spacer(1,4)); story.append(t2); story.append(Spacer(1,10))

    # Barcode image
    if _ensure_pil():
        try:
            from reportlab.platypus import Image as RLImage
            png = generate_barcode_png(member_id, m["name"] or "", force=False)
            story.append(RLImage(str(png), width=7*cm, height=2.2*cm))
            story.append(Spacer(1,6))
        except Exception:
            pass

    # Payment history
    if payments:
        story.append(HRFlowable(width="100%",thickness=0.5,color=CM,spaceAfter=4))
        story.append(Paragraph(reshape_arabic("آخر المدفوعات"), ps(12,CC,bold=True)))
        ph = [[cell("الملاحظة",bold=True,color=CC),
               cell("المبلغ",bold=True,color=CC),
               cell("التاريخ",bold=True,color=CC)]]
        for p_ in payments:
            ph.append([cell(p_["note"] or "—"),
                       cell(f"{p_['amount']:,.0f} ج.م", color=CN),
                       cell(p_["paid_at"][:10])])
        tp = Table(ph, colWidths=[8*cm,4*cm,5*cm])
        tp.setStyle(tbl_style())
        story.append(tp); story.append(Spacer(1,6))

    # Footer
    story.append(HRFlowable(width="100%",thickness=0.5,color=CM,spaceAfter=4))
    story.append(Paragraph(reshape_arabic(info.get("gym_slogan","شكراً لثقتكم")), ps(9,CM)))
    story.append(Paragraph(reshape_arabic(f"إصدار: {datetime.now().strftime('%Y-%m-%d %H:%M')}"), ps(8,CM)))
    doc.build(story)


# ── Debt Reports ─────────────────────────────────────────────────────────────
def export_debt_excel(filepath: str):
    """تصدير تقرير الديون إلى ملف Excel."""
    if not _ensure_xlsx():
        raise RuntimeError("openpyxl غير مثبت")
    conn = get_db()
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("""
        SELECT id, name, mobile, end_date, remaining_debt, total_price, amount_paid
        FROM members WHERE remaining_debt > 0 ORDER BY remaining_debt DESC
    """)
    rows = c.fetchall()
    conn.close()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "تقرير الديون"
    ws.sheet_view.rightToLeft = True

    cols = ["رقم العضو", "الاسم", "الموبايل", "المديونية", "إجمالي الاشتراك", "المدفوع"]
    widths = [12, 30, 18, 16, 16, 16]
    for ci, (h, w) in enumerate(zip(cols, widths), 1):
        ws.column_dimensions[get_column_letter(ci)].width = w
        cell = ws.cell(1, ci, h)
        cell.font = Font(name="Arial", bold=True, color="FFFFFF", size=12)
        cell.fill = PatternFill("solid", fgColor="8B0000")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    total_debt = 0
    for ri, row in enumerate(rows, start=2):
        debt = float(row["remaining_debt"] or 0)
        total_debt += debt
        vals = [row["id"], row["name"], row["mobile"], debt, 
                float(row["total_price"] or 0), float(row["amount_paid"] or 0)]
        for ci, v in enumerate(vals, 1):
            cell = ws.cell(ri, ci, v)
            cell.font = Font(name="Arial", size=11)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if ci >= 4:
                cell.number_format = '#,##0.00'

    tr = len(rows) + 2
    ws.cell(tr, 1, "الإجمالي").font = Font(bold=True, color="FF0000")
    tc = ws.cell(tr, 4, total_debt)
    tc.font = Font(bold=True, color="FF0000")
    tc.number_format = '#,##0.00'
    wb.save(filepath)

def export_debt_pdf(filepath: str):
    """تصدير تقرير الديون إلى ملف PDF."""
    if not _ensure_pdf():
        raise RuntimeError("reportlab غير مثبت")
    conn = get_db()
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("""
        SELECT name, mobile, remaining_debt
        FROM members WHERE remaining_debt > 0 ORDER BY remaining_debt DESC
    """)
    rows = c.fetchall()
    conn.close()

    doc = SimpleDocTemplate(filepath, pagesize=A4, rightMargin=2*cm, leftMargin=2*cm)
    styles = getSampleStyleSheet()
    story = []

    title_style = ParagraphStyle("title", parent=styles["Title"],
                                  fontName="Arial-Arabic-Bold",
                                  fontSize=18, textColor=colors.HexColor("#FF3333"),
                                  spaceAfter=12, alignment=1)
    story.append(Paragraph(reshape_arabic("تقرير المديونيات المستحقة"), title_style))
    
    date_style = ParagraphStyle("date", parent=styles["Normal"], fontName="Arial-Arabic")
    story.append(Paragraph(reshape_arabic(f"التاريخ: {datetime.now().strftime('%Y-%m-%d %H:%M')}"), 
                           date_style))
    story.append(Spacer(1, 10))

    tbl_data = [[reshape_arabic("الاسم"), reshape_arabic("الموبايل"), reshape_arabic("المديونية (ج.م)")]]
    total_debt = 0
    for row in rows:
        debt = float(row["remaining_debt"] or 0)
        total_debt += debt
        tbl_data.append([reshape_arabic(row["name"]), reshape_arabic(row["mobile"]), f"{debt:,.0f}"])
    
    tbl_data.append([reshape_arabic("الإجمالي"), "", f"{total_debt:,.0f}"])

    t = Table(tbl_data, colWidths=[8*cm, 5*cm, 4*cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#8B0000")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, -1), "Arial-Arabic"),
        ("FONTNAME", (0, 0), (-1, 0), "Arial-Arabic-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#DDDDDD")),
        ("FONTNAME", (0, -1), (-1, -1), "Arial-Arabic-Bold"),
    ]))
    story.append(t)
    doc.build(story)


# ─── BARCODE ENGINE (pure PIL — no external barcode lib needed) ───────────────

_CODE128B_VALUES = {
    ' ':0,'!':1,'"':2,'#':3,'$':4,'%':5,'&':6,"'":7,'(':8,')':9,
    '*':10,'+':11,',':12,'-':13,'.':14,'/':15,'0':16,'1':17,'2':18,
    '3':19,'4':20,'5':21,'6':22,'7':23,'8':24,'9':25,':':26,';':27,
    '<':28,'=':29,'>':30,'?':31,'@':32,'A':33,'B':34,'C':35,'D':36,
    'E':37,'F':38,'G':39,'H':40,'I':41,'J':42,'K':43,'L':44,'M':45,
    'N':46,'O':47,'P':48,'Q':49,'R':50,'S':51,'T':52,'U':53,'V':54,
    'W':55,'X':56,'Y':57,'Z':58,'[':59,'\\':60,']':61,'^':62,'_':63,
    '`':64,'a':65,'b':66,'c':67,'d':68,'e':69,'f':70,'g':71,'h':72,
    'i':73,'j':74,'k':75,'l':76,'m':77,'n':78,'o':79,'p':80,'q':81,
    'r':82,'s':83,'t':84,'u':85,'v':86,'w':87,'x':88,'y':89,'z':90,
    '{':91,'|':92,'}':93,'~':94
}
_CODE128_PATTERNS = [
    "11011001100","11001101100","11001100110","10010011000","10010001100",
    "10001001100","10011001000","10011000100","10001100100","11001001000",
    "11001000100","11000100100","10110011100","10011011100","10011001110",
    "10111001100","10011101100","10011100110","11001110010","11001011100",
    "11001001110","11011100100","11001110100","11101101110","11101001100",
    "11100101100","11100100110","11101100100","11100110100","11100110010",
    "11011011000","11011000110","11000110110","10100011000","10001011000",
    "10001000110","10110001000","10001101000","10001100010","11010001000",
    "11000101000","11000100010","10110111000","10110001110","10001101110",
    "10111011000","10111000110","10001110110","11101110110","11010001110",
    "11000101110","11011101000","11011100010","11011101110","11101011000",
    "11101000110","11100010110","11101101000","11101100010","11100011010",
    "11101111010","11001000010","11110001010","10100110000","10100001100",
    "10010110000","10010000110","10000101100","10000100110","10110010000",
    "10110000100","10011010000","10011000010","10000110100","10000110010",
    "11000010010","11001010000","11110111010","11000010100","10001111010",
    "10100111100","10010111100","10010011110","10111100100","10011110100",
    "10011110010","11110100100","11110010100","11110010010","11011011110",
    "11011110110","11110110110","10101111000","10100011110","10001011110",
"10111101000","10111100010","11110101000","11110100010","10111011110",
    "10111101110","11101011110","11110101110",
    "11010000100","11010010000","11010011100","1100011101011"
]

def _encode_code128b(data: str) -> str:
    """Encode string as Code-128B bit pattern string."""
    START_B = 104; STOP = 106
    checksum = START_B
    values   = []
    for i, ch in enumerate(data):
        v = _CODE128B_VALUES.get(ch)
        if v is None:
            raise ValueError(f"Character '{ch}' not in Code-128B charset")
        values.append(v)
        checksum += v * (i + 1)
    checksum %= 103
    return (_CODE128_PATTERNS[START_B]
            + ''.join(_CODE128_PATTERNS[v] for v in values)
            + _CODE128_PATTERNS[checksum]
            + _CODE128_PATTERNS[STOP])

def member_barcode_id(member_id: int) -> str:
    """Return the canonical barcode string for a member (plain number)."""
    return str(member_id)

def generate_barcode_png(member_id: int, member_name: str = "",
                          force: bool = True, card_code: str = None) -> Path:
    """
    Generate a Code-128B barcode PNG for the given member.
    Always overwrites the file when force=True (default) to prevent
    serving a stale barcode after ID recycling.

    IMPORTANT: This function is I/O-safe to call from a background thread.
    Do NOT create ImageTk.PhotoImage here — do that on the main thread.
    """
    if not _ensure_pil():
        raise RuntimeError("Pillow غير مثبت — شغّل: pip install pillow")

    # Fetch card_code if not passed
    if card_code is None:
        try:
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT card_code FROM members WHERE id=?", (member_id,))
            row = c.fetchone()
            if row and row["card_code"]:
                card_code = row["card_code"].strip()
        except Exception:
            pass

    BARCODES_DIR.mkdir(exist_ok=True)
    out_path    = BARCODES_DIR / f"member_{member_id:06d}.png"
    barcode_str = card_code if card_code else member_barcode_id(member_id)

    # Always regenerate when force=True (handles ID recycling)
    if out_path.exists() and not force:
        return out_path

    bits = _encode_code128b(barcode_str)

    BAR_W  = 3;   BAR_H  = 100
    QUIET  = 20;  TEXT_H = 50
    IMG_W  = len(bits) * BAR_W + QUIET * 2
    IMG_H  = BAR_H + TEXT_H + 20

    img  = Image.new("RGB", (IMG_W, IMG_H), "white")
    draw = ImageDraw.Draw(img)

    # Draw bars
    x = QUIET
    for bit in bits:
        color = "black" if bit == "1" else "white"
        draw.rectangle([x, 10, x + BAR_W - 1, 10 + BAR_H], fill=color)
        x += BAR_W

    # Load font — try multiple paths for cross-platform support
    font_num = font_name = None
    for font_path in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/Library/Fonts/Arial.ttf",
    ]:
        try:
            font_num  = ImageFont.truetype(font_path, 15)
            font_name = ImageFont.truetype(font_path, 12)
            break
        except (IOError, OSError):
            continue
    if font_num is None:
        font_num = font_name = ImageFont.load_default()

    # Barcode number centred below bars
    bbox = draw.textbbox((0, 0), barcode_str, font=font_num)
    tw   = bbox[2] - bbox[0]
    draw.text(((IMG_W - tw) // 2, BAR_H + 14),
              barcode_str, fill="black", font=font_num)

    # Member name below barcode number
    if member_name:
        display_name = member_name[:30]   # truncate long names
        bbox2 = draw.textbbox((0, 0), display_name, font=font_name)
        tw2   = bbox2[2] - bbox2[0]
        draw.text(((IMG_W - tw2) // 2, BAR_H + 34),
                  display_name, fill="#444444", font=font_name)

    # Save with high DPI for print quality
    img.save(out_path, dpi=(300, 300))
    return out_path


def generate_member_qr(member_id: int, card_code: str = "") -> Path:
    """
    Generate a QR code containing card_code or member_id/barcode format.
    Saves in barcodes directory as member_{member_id:06d}_qr.png.
    """
    import qrcode
    BARCODES_DIR.mkdir(exist_ok=True)
    out_path = BARCODES_DIR / f"member_{member_id:06d}_qr.png"
    
    # Query card_code if not passed
    if not card_code:
        try:
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT card_code FROM members WHERE id=?", (member_id,))
            row = c.fetchone()
            if row and row["card_code"]:
                card_code = row["card_code"].strip()
        except Exception:
            pass

    # Text to encode: card_code if provided, else standard barcode string
    text = card_code.strip() if card_code else member_barcode_id(member_id)
    
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(text)
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="black", back_color="white")
    img.save(out_path)
    return out_path


def checkin_member(barcode_text: str) -> dict:
    """
    Validate a scanned barcode and record attendance.
    Must run in a background thread — never call from the main thread.

    Returns a dict:
      ok          : bool   — True only if check-in was recorded
      name        : str    — member name (or "" if not found)
      message     : str    — primary display message
      sub_message : str    — secondary warning (e.g. debt alert)
      end_date    : str    — subscription end date
      has_debt    : bool   — True if remaining_debt > 0
      debt_amount : float  — the debt value
      status      : str    — 'success' | 'expired' | 'frozen' | 'not_found'
                             | 'invalid' | 'expired_debt' | 'sessions_expired'
    """
    # ── 1. Parse barcode/card_code input ──────────────────────────────────────
    raw = barcode_text.strip().upper()
    member_id = None

    # ── 2. Database lookup (parameterized — no SQL injection) ──────────────────
    try:
        conn = get_db()
        c = conn.cursor()

        # Try looking up by card_code first
        c.execute("""
            SELECT m.id, m.name, m.end_date, m.freeze_date, m.section,
                   m.remaining_debt, m.sessions_remaining, m.package_id,
                   p.name AS package_name
            FROM   members m
            LEFT JOIN packages p ON m.package_id = p.id
            WHERE  UPPER(m.card_code) = ?
        """, (raw,))
        row = c.fetchone()

        # If not found by card_code, try parsing as member ID
        if not row:
            if raw.startswith("GYM"):
                try:
                    member_id = int(raw[3:])
                except ValueError:
                    pass
            elif raw.lstrip("-").isdigit() and int(raw) > 0:
                member_id = int(raw)

            if member_id is not None:
                c.execute("""
                    SELECT m.id, m.name, m.end_date, m.freeze_date, m.section,
                           m.remaining_debt, m.sessions_remaining, m.package_id,
                           p.name AS package_name
                    FROM   members m
                    LEFT JOIN packages p ON m.package_id = p.id
                    WHERE  m.id = ?
                """, (member_id,))
                row = c.fetchone()

        if not row:
            identifier = member_id if member_id is not None else raw
            return {"ok": False, "status": "not_found", "name": "",
                    "message": f"🔍 العضو {identifier} غير موجود في قاعدة البيانات",
                    "sub_message": "ربما تم حذف العضو أو الكود خاطئ",
                    "has_debt": False, "debt_amount": 0.0, "end_date": "—",
                    "package_name": "—"}

        member_id = row["id"]

        # ── 3. Edge case: member deleted or never existed ──────────────────────
        if not row:
            return {"ok": False, "status": "not_found", "name": "",
                    "message": f"🔍 العضو #{member_id} غير موجود في قاعدة البيانات",
                    "sub_message": "ربما تم حذف العضو أو الباركود خاطئ",
                    "has_debt": False, "debt_amount": 0.0, "end_date": "—",
                    "package_name": "—"}

        name         = row["name"]
        end_str      = row["end_date"]
        frozen       = row["freeze_date"]
        debt         = float(row["remaining_debt"] or 0.0)
        has_debt     = debt > 0.0
        debt_msg     = f"💳 متأخرات: {debt:.0f} ج.م" if has_debt else ""
        sessions_remaining = row["sessions_remaining"] or 0
        package_id   = row["package_id"]
        package_name = row["package_name"] or "—"

        # Fetch package details to check sessions_limit
        sessions_limit = 0
        if package_id:
            c.execute("SELECT sessions_limit FROM packages WHERE id = ?", (package_id,))
            pkg_row = c.fetchone()
            if pkg_row:
                sessions_limit = pkg_row["sessions_limit"] or 0

        def log_attempt(status_val, msg_val):
            try:
                now_str = datetime.now().isoformat(timespec="seconds")
                c.execute("""
                    INSERT INTO attendance (member_id, member_name, check_in, method, status, message)
                    VALUES (?, ?, ?, 'barcode', ?, ?)
                """, (member_id, name, now_str, status_val, msg_val))
                conn.commit()
            except Exception:
                pass

        # ── 4. Edge case: frozen subscription ─────────────────────────────────
        if frozen:
            msg = f"⏸ الاشتراك مجمد منذ {frozen[:10]}"
            log_attempt("frozen", msg)
            return {"ok": False, "status": "frozen", "name": name,
                    "message": msg,
                    "sub_message": debt_msg,
                    "has_debt": has_debt, "debt_amount": debt, "end_date": "—",
                    "member_id": member_id, "package_name": package_name}

        # ── 5. ISO date validation + expiry check ──────────────────────────────
        is_expired = False
        days_left = None
        end_display = end_str[:10] if end_str else "—"
        if end_str:
            try:
                end_date = datetime.strptime(end_str[:10], "%Y-%m-%d").date()
                is_expired = end_date < date.today()
                days_left = (end_date - date.today()).days
            except ValueError:
                # Corrupt date stored in DB — treat as expired
                is_expired = True
                end_display = f"{end_str} (تنسيق خاطئ)"

        # ── 6. Edge case: Double Trouble — expired AND has debt ────────────────
        if is_expired and has_debt:
            msg = f"❌ انتهى الاشتراك في {end_display}"
            log_attempt("expired_debt", msg)
            return {"ok": False, "status": "expired_debt", "name": name,
                    "message": msg,
                    "sub_message": f"💳 ولديه متأخرات: {debt:.0f} ج.م",
                    "has_debt": True, "debt_amount": debt,
                    "end_date": end_display,
                    "member_id": member_id, "package_name": package_name}

        # ── 7. Only expired (no debt) ──────────────────────────────────────────
        if is_expired:
            msg = f"❌ انتهى الاشتراك في {end_display}"
            log_attempt("expired", msg)
            return {"ok": False, "status": "expired", "name": name,
                    "message": msg,
                    "sub_message": "يرجى تجديد الاشتراك",
                    "has_debt": False, "debt_amount": 0.0,
                    "end_date": end_display,
                    "member_id": member_id, "package_name": package_name}

        # ── 7b. Sessions check (for sessions-based package) ───────────────────
        if sessions_limit > 0 and sessions_remaining <= 0:
            msg = "❌ انتهت حصص الاشتراك"
            log_attempt("sessions_expired", msg)
            return {"ok": False, "status": "sessions_expired", "name": name,
                    "message": msg,
                    "sub_message": "يرجى تجديد الاشتراك",
                    "has_debt": has_debt, "debt_amount": debt,
                    "end_date": end_display,
                    "member_id": member_id, "package_name": package_name}

        # ── 7c. Check if already checked in today (duplicate check-in) ────────
        c.execute("""
            SELECT COUNT(*) FROM attendance
            WHERE  member_id = ?
            AND    status = 'success'
            AND    date(check_in) = date('now', 'localtime')
        """, (member_id,))
        visits_today = c.fetchone()[0]

        if visits_today > 0:
            msg = f"⚠ تم تسجيل حضور {name} بالفعل اليوم"
            log_attempt("duplicate", msg)
            return {"ok": False, "status": "duplicate", "name": name,
                    "message": msg,
                    "sub_message": "زيارة مكررة اليوم",
                    "has_debt": has_debt, "debt_amount": debt,
                    "end_date": end_display,
                    "member_id": member_id, "package_name": package_name}

        # ── 8. Valid check-in — record attendance ──────────────────────────────
        now = datetime.now().isoformat(timespec="seconds")
        c.execute("""
            INSERT INTO attendance (member_id, member_name, check_in, method, status, message)
            VALUES (?, ?, ?, 'barcode', 'success', ?)
        """, (member_id, name, now, f"✅ أهلاً {name}!  زيارة رقم {visits_today + 1} اليوم"))

        new_sessions = sessions_remaining
        if sessions_limit > 0:
            new_sessions = max(sessions_remaining - 1, 0)
            c.execute("UPDATE members SET sessions_remaining = ? WHERE id = ?", (new_sessions, member_id))

        conn.commit()

        visits_today_new = visits_today + 1

        # ── 9. Successful — but warn about debt if any ─────────────────────────
        return {"ok": True, "status": "success", "name": name,
                "message": f"✅ أهلاً {name}!  زيارة رقم {visits_today_new} اليوم",
                "sub_message": debt_msg,
                "has_debt": has_debt, "debt_amount": debt,
                "end_date": end_display,
                "member_id": member_id,
                "days_left": days_left,
                "sessions_left": new_sessions if sessions_limit > 0 else None,
                "visits_today": visits_today_new,
                "package_name": package_name}

    except sqlite3.Error as db_err:
        return {"ok": False, "status": "invalid", "name": "",
                "message": "⚠ خطأ في قاعدة البيانات",
                "sub_message": str(db_err),
                "has_debt": False, "debt_amount": 0.0, "end_date": "—",
                "package_name": "—"}


# ─── BARCODE CHECK-IN WINDOW ──────────────────────────────────────────────────

class BarcodeCheckinWindow(ctk.CTkToplevel):
    """
    نافذة تسجيل الحضور بالباركود.
    السكانر بيبعت كـ keyboard input — بنربطه على Entry مخفي.
    """
    _SCAN_TIMEOUT_MS = 100    # ms بعدها نعتبر الإدخال اكتمل

    def __init__(self, parent):
        super().__init__(parent)
        self.title("📷  تسجيل الحضور — Barcode Check-in")
        try:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            w = min(sw - 80, 1300)
            h = min(sh - 80, 800)
            x = (sw - w) // 2
            y = (sh - h) // 2
            self.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            self.geometry("1200x750")
        self.configure(fg_color=BG_DEEP)
        self.resizable(True, True)
        self.lift(); self.focus()

        self._scan_buffer = ""
        self._scan_timer  = None
        self._history: list[dict] = []

        self.left_panel = None
        self.right_panel = None
        self.current_profile_view = None
        self.profile_placeholder = None

        self._build_ui()
        self._bind_scanner()
        self.after(200, self.focus_set)   # الفوكس على النافذة نفسها (مش hidden entry)

    # ── UI ────────────────────────────────────────────────────────────────────
    def _build_ui(self):
        # ── Header ──
        hdr = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=0,
                             border_width=0)
        hdr.pack(fill="x")

        ctk.CTkLabel(hdr, text="📷  تسجيل الحضور بالباركود",
                      font=FA_XL, text_color=CYAN).pack(side="right", padx=20, pady=14)

        # Status indicator
        self.status_dot = ctk.CTkLabel(hdr, text="●  جاهز للمسح",
                                        font=FA, text_color=NEON)
        self.status_dot.pack(side="left", padx=20)

        # ── مؤشر الفوكس (لا hidden entry — بنربط على مستوى النافذة) ──
        self._hidden_entry = None   # مش محتاجينه بعد كده

        # ── Main Container for Split UI ──
        main_container = ctk.CTkFrame(self, fg_color="transparent")
        main_container.pack(fill="both", expand=True, padx=16, pady=(12, 16))

        # LEFT PANEL (Inline Profile Display) - Dynamically scales
        self.left_panel = ctk.CTkFrame(main_container, fg_color=BG_PANEL,
                                        corner_radius=16, border_width=1,
                                        border_color=BORDER)
        self.left_panel.pack(side="left", fill="both", expand=True, padx=(0, 12))

        # Initial placeholder inside left panel
        self.profile_placeholder = ctk.CTkLabel(
            self.left_panel,
            text="📷  يرجى مسح الباركود أو البحث لعرض تفاصيل المشترك هنا",
            font=("Cairo", 15, "bold"),
            text_color=TEXT_DIM
        )
        self.profile_placeholder.pack(expand=True)

        # RIGHT PANEL (Scanner, Stats, Manual Input, Logs) - Fixed 450px width
        self.right_panel = ctk.CTkFrame(main_container, fg_color="transparent", width=450)
        self.right_panel.pack(side="right", fill="both", padx=(12, 0))
        self.right_panel.pack_propagate(False)

        # ── Result card inside Right Panel ──
        self.result_card = ctk.CTkFrame(self.right_panel, fg_color=BG_CARD, corner_radius=18,
                                         border_width=2, border_color=BORDER)
        self.result_card.pack(fill="x", pady=(0, 10))

        self.result_icon = ctk.CTkLabel(self.result_card, text="🏋",
                                         font=("Arial", 52))
        self.result_icon.pack(pady=(16, 6))

        # Member photo (shown when available)
        self._checkin_photo_lbl = tk.Label(self.result_card, bg=BG_CARD,
                                            width=1, height=1)
        self._checkin_photo_lbl.pack()
        self._checkin_photo_tk = None

        self.result_name = ctk.CTkLabel(self.result_card, text="في انتظار المسح...",
                                         font=FA_XL, text_color=TEXT_MID)
        self.result_name.pack()

        self.result_msg = ctk.CTkLabel(self.result_card, text="",
                                        font=FA_LG, text_color=TEXT_DIM)
        self.result_msg.pack(pady=(4, 0))

        self.result_date = ctk.CTkLabel(self.result_card, text="",
                                         font=FA_SM, text_color=TEXT_DIM)
        self.result_date.pack(pady=(2, 2))

        self.result_pkg = ctk.CTkLabel(self.result_card, text="",
                                        font=("Cairo", 12, "bold"), text_color=CYAN)
        self.result_pkg.pack(pady=(2, 6))

        # Debt warning row — shows even on successful check-in if debt exists
        self.result_debt = ctk.CTkLabel(self.result_card, text="",
                                         font=("Cairo", 13, "bold"),
                                         text_color=ORANGE,
                                         fg_color="transparent",
                                         corner_radius=6)
        self.result_debt.pack(pady=(0, 12), padx=16, fill="x")

        # ── Manual barcode entry row inside Right Panel ──
        manual = ctk.CTkFrame(self.right_panel, fg_color=BG_CARD, corner_radius=12,
                               border_width=1, border_color=BORDER)
        manual.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(manual, text="🔖  كود / رقم العضو",
                      font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(10,0))
        barcode_row = ctk.CTkFrame(manual, fg_color="transparent")
        barcode_row.pack(fill="x", padx=12, pady=(4, 10))

        self.manual_entry = ctk.CTkEntry(
            barcode_row, placeholder_text="GYM000042  أو  رقم العضو",
            font=FA, fg_color=BG_PANEL, border_color=BORDER,
            height=42, justify="center")
        self.manual_entry.pack(side="right", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(barcode_row, text="🔍  بحث", font=FA,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=10,
                       width=100, height=42,
                       command=self._manual_scan).pack(side="left")

        self.manual_entry.bind("<Return>", lambda _: self._manual_scan())
        # عند الضغط على حقل الباركود — لا ترجع الفوكس للمخفي
        self.manual_entry.bind("<FocusIn>",  lambda _: self.status_dot.configure(
            text="⌨  اكتب الكود واضغط Enter", text_color=GOLD))
        self.manual_entry.bind("<FocusOut>", lambda _: self.status_dot.configure(
            text="●  جاهز للمسح", text_color=NEON))

        # ── Search by name / phone inside Right Panel ──
        ctk.CTkLabel(manual, text="🔎  بحث بالاسم أو الموبايل",
                      font=FA_SM, text_color=TEXT_DIM).pack(anchor="e", padx=16, pady=(4,0))
        search_row = ctk.CTkFrame(manual, fg_color="transparent")
        search_row.pack(fill="x", padx=12, pady=(4, 12))

        self.search_entry = ctk.CTkEntry(
            search_row, placeholder_text="اكتب الاسم أو رقم الموبايل...",
            font=FA, fg_color=BG_PANEL, border_color=BORDER,
            height=42, justify="right")
        self.search_entry.pack(side="right", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(search_row, text="🔍  بحث", font=FA,
                       fg_color="#003a4a", hover_color="#005a6e",
                       text_color=CYAN, corner_radius=10,
                       width=100, height=42,
                       command=self._search_by_name).pack(side="left")

        self.search_entry.bind("<Return>", lambda _: self._search_by_name())
        self.search_entry.bind("<FocusIn>",  lambda _: self.status_dot.configure(
            text="⌨  اكتب للبحث واضغط Enter", text_color=GOLD))
        self.search_entry.bind("<FocusOut>", lambda _: self.status_dot.configure(
            text="●  جاهز للمسح", text_color=NEON))

        # نتائج البحث (تظهر فقط عند الحاجة داخل كارت manual)
        self._search_results_frame = ctk.CTkScrollableFrame(
            manual, fg_color=BG_PANEL, corner_radius=10,
            border_width=1, border_color=BORDER, height=120)
        # مش بنعرضه إلا لما يكون فيه نتائج

        # ── Today's stats inside Right Panel ──
        stats = ctk.CTkFrame(self.right_panel, fg_color=BG_CARD, corner_radius=12,
                              border_width=1, border_color=BORDER)
        stats.pack(fill="x", pady=(0, 6))
        stats.columnconfigure(0, weight=1)
        stats.columnconfigure(1, weight=1)
        stats.columnconfigure(2, weight=1)

        self.stat_total = ctk.CTkButton(
            stats, text="0\nزيارات اليوم", font=("Cairo", 13, "bold"),
            text_color=CYAN, fg_color="transparent", hover_color="#14243b",
            height=50, corner_radius=8, cursor="hand2",
            command=lambda: self._open_visits_popup("all")
        )
        self.stat_total.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)

        self.stat_ok = ctk.CTkButton(
            stats, text="0\nناجحة", font=("Cairo", 13, "bold"),
            text_color=NEON, fg_color="transparent", hover_color="#0c2810",
            height=50, corner_radius=8, cursor="hand2",
            command=lambda: self._open_visits_popup("success")
        )
        self.stat_ok.grid(row=0, column=1, sticky="nsew", padx=6, pady=6)

        self.stat_failed = ctk.CTkButton(
            stats, text="0\nمرفوضة", font=("Cairo", 13, "bold"),
            text_color=RED, fg_color="transparent", hover_color="#2a1010",
            height=50, corner_radius=8, cursor="hand2",
            command=lambda: self._open_visits_popup("failed")
        )
        self.stat_failed.grid(row=0, column=2, sticky="nsew", padx=6, pady=6)

        self._refresh_stats()

    # ── Scanner binding ───────────────────────────────────────────────────────
    def _bind_scanner(self):
        """
        السكانر بيبعت كـ keyboard events سريعة جداً على مستوى النافذة.
        لو الفوكس على حقل بحث → الحروف بتروحله هو.
        لو الفوكس على أي حاجة تانية → بنعتبرها scan وبنجمعها.
        """
        # نربط على مستوى النافذة (بدل hidden entry)
        self.bind("<KeyPress>", self._on_window_key)

        # أي ضغطة على النافذة (مش على الحقلين) تعيد الفوكس للنافذة نفسها
        def _maybe_refocus(e):
            if e.widget not in (getattr(self.manual_entry, "_entry", None), getattr(self.search_entry, "_entry", None)):
                self.focus_set()
        self.bind("<Button-1>", _maybe_refocus)

    def _focus_hidden_entry(self):
        """إرجاع الفوكس للنافذة (بدل hidden entry)."""
        self.focus_set()
        self.status_dot.configure(text="●  جاهز للمسح", text_color=NEON)

    def _on_window_key(self, event):
        """
        Window-level key handler:
        - لو الفوكس على حقل بحث → تجاهل (الحقل بياخد الضغطة بنفسه)
        - لو أي حاجة تانية → اعتبرها scan وجمّعها في البوفر
        """
        focused = self.focus_get()
        if focused in (getattr(self.manual_entry, "_entry", None), getattr(self.search_entry, "_entry", None)):
            return   # الحقل بياخد الضغطة بنفسه — لا تتدخل

        char = event.char
        if not char or char == "\r":
            return

        if self._scan_timer:
            self.after_cancel(self._scan_timer)

        self._scan_buffer += char

        # بعد 120ms بدون ضغطة جديدة = اكتمل الباركود
        self._scan_timer = self.after(self._SCAN_TIMEOUT_MS, self._process_scan)

    def _process_scan(self):
        barcode = self._scan_buffer.strip()
        self._scan_buffer = ""
        if barcode:
            self._do_checkin(barcode)

    def _manual_scan(self):
        barcode = self.manual_entry.get().strip()
        self.manual_entry.delete(0, "end")
        if barcode:
            self._do_checkin(barcode)
        self.focus_set()

    def _search_by_name(self):
        """بحث عن عضو بالاسم أو الموبايل أو الكود وعرض النتائج للاختيار منها."""
        query = self.search_entry.get().strip()
        if not query:
            return

        # امسح النتائج القديمة
        for w in self._search_results_frame.winfo_children():
            w.destroy()

        conn = get_db()
        c = conn.cursor()
        q = f"%{query}%"
        c.execute("""
            SELECT id, name, mobile, end_date
            FROM   members
            WHERE  name LIKE ? OR mobile LIKE ? OR card_code LIKE ?
            ORDER  BY name
            LIMIT  20
        """, (q, q, q))
        rows = c.fetchall()

        if not rows:
            ctk.CTkLabel(self._search_results_frame,
                          text="لا توجد نتائج",
                          font=FA_SM, text_color=TEXT_DIM).pack(pady=8)
            self._search_results_frame.pack(fill="x", padx=12, pady=(0, 10))
            return

        for row in rows:
            mid      = row["id"]
            name     = row["name"]
            mobile   = row["mobile"] or "—"
            end_date = row["end_date"] or "—"

            btn = ctk.CTkButton(
                self._search_results_frame,
                text=f"#{mid}  {name}  |  📱 {mobile}  |  📅 {end_date}",
                font=FA_SM,
                fg_color=BG_PANEL, hover_color=BG_CARD2,
                text_color="#ccc", anchor="e",
                corner_radius=8, height=36,
                command=lambda m=mid: self._checkin_by_id(m))
            btn.pack(fill="x", pady=2, padx=4)

        self._search_results_frame.pack(fill="x", padx=12, pady=(0, 10))

    def _checkin_by_id(self, member_id: int):
        """تسجيل حضور مباشرة من نتائج البحث."""
        # امسح نتائج البحث وأخفِ الـ frame
        for w in self._search_results_frame.winfo_children():
            w.destroy()
        self._search_results_frame.pack_forget()
        self.search_entry.delete(0, "end")
        self._do_checkin(str(member_id))
        self.focus_set()

    # ── Check-in logic (threaded) ─────────────────────────────────────────────
    def _do_checkin(self, barcode: str):
        self.status_dot.configure(text="⏳  جاري التحقق...", text_color=GOLD)
        self.result_name.configure(text="جاري البحث...", text_color=TEXT_MID)
        self.result_msg.configure(text="")
        self.result_date.configure(text="")

        def _work():
            return checkin_member(barcode)

        def _done(result: dict):
            self._show_result(result)
            self._refresh_stats()
            self._load_today_log()
            self.focus_set()

        threading.Thread(target=lambda: self.after(0, _done, _work()),
                         daemon=True).start()

    def _show_result(self, r: dict):
        status   = r.get("status", "invalid")
        has_debt = r.get("has_debt", False)
        sub_msg  = r.get("sub_message", "")
        mid      = r.get("member_id")

        # Load member photo and show inline profile if member exists (even if check-in fails/expired)
        if mid:
            if _ensure_pil():
                threading.Thread(target=self._load_checkin_photo,
                                 args=(mid,), daemon=True).start()
            else:
                self._clear_checkin_photo()
            self._show_inline_profile(mid)
        # Display package name
        pkg_name = r.get("package_name", "—")
        if status != "not_found" and mid:
            self.result_pkg.configure(text=f"📦 الاشتراك: {pkg_name}", text_color=CYAN)
        else:
            self.result_pkg.configure(text="")

        if r["ok"]:
            # ── Successful check-in ──────────────────────────────────────────
            visits_today = r.get("visits_today", 1)
            border = ORANGE if (has_debt or visits_today > 1) else NEON
            self.result_card.configure(border_color=border)
            self.result_icon.configure(text="✅")
            self.result_name.configure(text=r["name"], text_color=NEON)
            self.result_msg.configure(text=r["message"], text_color=NEON)
            
            # If it's a sessions-based package, display remaining sessions instead of date
            sessions_left = r.get("sessions_left")
            if sessions_left is not None:
                end_text = f"الحصص المتبقية: {sessions_left} حصة"
            else:
                end_text = f"الاشتراك سارٍ حتى: {r.get('end_date','—')}"
                
            self.result_date.configure(text=end_text, text_color=TEXT_DIM)
            self.status_dot.configure(text="✅  تم تسجيل الحضور", text_color=NEON)

            # Debt or duplicate check-in sub-warning
            warn_msg = []
            if visits_today > 1:
                warn_msg.append(f"زيارة مكررة اليوم (رقم {visits_today})")
            if has_debt and sub_msg:
                warn_msg.append(sub_msg)

            if warn_msg:
                self.result_debt.configure(
                    text="  |  ".join(f"⚠  {m}" for m in warn_msg),
                    text_color=ORANGE,
                    fg_color="#2A1500")
            else:
                self.result_debt.configure(text="", fg_color="transparent")

        elif status == "sessions_expired":
            # ── Sessions expired (no sessions left) ──────────────────────────
            self.result_card.configure(border_color=RED)
            self.result_icon.configure(text="🚫")
            self.result_name.configure(text=r.get("name",""), text_color=RED)
            self.result_msg.configure(text=r["message"], text_color=RED)
            self.result_date.configure(text="❌ انتهت حصص الاشتراك", text_color=RED)
            self.result_debt.configure(text="", fg_color="transparent")
            self.status_dot.configure(text="❌  مرفوض — انتهت الحصص", text_color=RED)

        elif status == "expired_debt":
            # ── Double Trouble — expired + debt ─────────────────────────────
            self.result_card.configure(border_color=RED)
            self.result_icon.configure(text="🚫")
            self.result_name.configure(text=r.get("name",""), text_color=RED)
            self.result_msg.configure(text=r["message"], text_color=RED)
            self.result_date.configure(
                text="⚠ تحذير مزدوج: انتهاء + متأخرات",
                text_color=ORANGE)
            self.result_debt.configure(
                text=sub_msg, text_color=ORANGE, fg_color="#2A1500")
            self.status_dot.configure(text="🚫  مرفوض — دين + انتهاء", text_color=RED)

        elif status == "duplicate":
            self.result_card.configure(border_color=ORANGE)
            self.result_icon.configure(text="⚠")
            self.result_name.configure(text=r.get("name",""), text_color=ORANGE)
            self.result_msg.configure(text=r["message"], text_color=ORANGE)
            self.result_date.configure(text="زيارة مكررة اليوم", text_color=ORANGE)
            self.result_debt.configure(text="", fg_color="transparent")
            self.status_dot.configure(text="⚠  مكرر اليوم", text_color=ORANGE)

        elif status == "not_found":
            self.result_card.configure(border_color="#555")
            self.result_icon.configure(text="🔍")
            self.result_name.configure(text="غير موجود", text_color=TEXT_DIM)
            self.result_msg.configure(text=r["message"], text_color=TEXT_MID)
            self.result_date.configure(text=sub_msg, text_color=TEXT_DIM)
            self.result_debt.configure(text="", fg_color="transparent")
            self.status_dot.configure(text="🔍  غير موجود", text_color=TEXT_DIM)

        else:
            self.result_card.configure(border_color=RED)
            self.result_icon.configure(text="🚫")
            self.result_name.configure(
                text=r.get("name","") or "غير معروف", text_color=RED)
            self.result_msg.configure(text=r["message"], text_color=RED)
            self.result_date.configure(text=sub_msg, text_color=ORANGE if sub_msg else RED)
            self.result_debt.configure(text="", fg_color="transparent")
            self.status_dot.configure(text="❌  مرفوض", text_color=RED)

        try:
            import voice
            if r["ok"]:
                voice.announce_success(r["name"], r.get("days_left"), r.get("sessions_left"), visits_today=r.get("visits_today", 1))
            elif status == "duplicate":
                voice.announce_duplicate(r.get("name", ""))
            elif status == "expired_debt":
                voice.announce_expired_debt(r.get("name", ""))
            elif status == "expired":
                voice.announce_expired(r.get("name", ""))
            elif status == "sessions_expired":
                voice.announce_sessions_expired(r.get("name", ""))
            elif status == "frozen":
                voice.announce_frozen(r.get("name", ""))
            elif status == "not_found":
                voice.announce_not_found()
        except Exception:
            pass

        if not r["ok"]:
            self._history.append(r)

        self.after(5000, self._reset_card)

    def _show_inline_profile(self, member_id: int):
        if self.profile_placeholder:
            self.profile_placeholder.destroy()
            self.profile_placeholder = None

        if self.current_profile_view:
            self.current_profile_view.destroy()
            self.current_profile_view = None

        try:
            self.current_profile_view = MemberProfileView(
                self.left_panel, member_id, app=getattr(self, "master", None), is_inline=True
            )
            self.current_profile_view.pack(fill="both", expand=True)
        except Exception as e:
            self.profile_placeholder = ctk.CTkLabel(
                self.left_panel, text=f"⚠ خطأ في تحميل البروفايل: {e}",
                font=("Cairo", 14), text_color=RED
            )
            self.profile_placeholder.pack(expand=True)

    def _reset_card(self):
        self.result_card.configure(border_color=BORDER)
        self.result_icon.configure(text="🏋")
        self.result_name.configure(text="في انتظار المسح...", text_color=TEXT_MID)
        self.result_msg.configure(text="")
        self.result_date.configure(text="")
        self.result_pkg.configure(text="")
        self.result_debt.configure(text="", fg_color="transparent")
        self.status_dot.configure(text="●  جاهز للمسح", text_color=NEON)
        self._clear_checkin_photo()

    def _load_checkin_photo(self, member_id: int):
        path = get_member_photo(member_id)
        if path:
            try:
                img = Image.open(path)
                img.thumbnail((120, 120), Image.LANCZOS)
                self.after(0, self._apply_checkin_photo, img)
            except Exception:
                self.after(0, self._clear_checkin_photo)
        else:
            self.after(0, self._clear_checkin_photo)

    def _apply_checkin_photo(self, img):
        self._checkin_photo_tk = ImageTk.PhotoImage(img)
        self._checkin_photo_lbl.configure(
            image=self._checkin_photo_tk,
            width=120, height=120, bg=BG_CARD)

    def _clear_checkin_photo(self):
        self._checkin_photo_lbl.configure(image="", width=1, height=1)
        self._checkin_photo_tk = None

    def _refresh_stats(self):
        conn = get_db()
        c    = conn.cursor()
        
        # Total attempts today
        c.execute("""SELECT COUNT(*) FROM attendance
                     WHERE date(check_in) = date('now','localtime')""")
        total = c.fetchone()[0]

        # Successful check-ins today
        c.execute("""SELECT COUNT(*) FROM attendance
                     WHERE date(check_in) = date('now','localtime') AND status = 'success'""")
        ok_count = c.fetchone()[0]

        # Failed attempts today
        c.execute("""SELECT COUNT(*) FROM attendance
                     WHERE date(check_in) = date('now','localtime') AND status != 'success'""")
        failed = c.fetchone()[0]

        self.stat_total.configure(text=f"{total}\nزيارات اليوم")
        self.stat_ok.configure(text=f"{ok_count}\nناجحة")
        self.stat_failed.configure(text=f"{failed}\nمرفوضة")

    def _open_visits_popup(self, filter_type):
        popup = DailyVisitsPopup(self, filter_type)
        popup.update_idletasks()
        width = 650
        height = 550
        x = (popup.winfo_screenwidth() // 2) - (width // 2)
        y = (popup.winfo_screenheight() // 2) - (height // 2)
        popup.geometry(f"{width}x{height}+{x}+{y}")

    def _load_today_log(self):
        pass

class DailyVisitsPopup(ctk.CTkToplevel):
    def __init__(self, parent, filter_type):
        super().__init__(parent)
        self.filter_type = filter_type
        
        filter_names = {
            "all": "كل زيارات اليوم",
            "success": "الزيارات الناجحة اليوم",
            "failed": "المحاولات المرفوضة اليوم"
        }
        title_text = filter_names.get(filter_type, "سجل الحضور")
        self.title(f"📋 {title_text}")
        
        self.geometry("650x550")
        try:
            self.transient(parent)
            self.resizable(True, True)
            
            def bring_to_front():
                self.deiconify()
                self.lift()
                self.focus_force()
                self.attributes("-topmost", True)
                self.after(150, lambda: self.attributes("-topmost", False))
                
            self.after(200, bring_to_front)
        except Exception:
            pass
            
        self.configure(fg_color="#050510")
        
        ctk.CTkLabel(
            self, text=title_text, font=("Cairo", 16, "bold"), text_color="#FFD700"
        ).pack(pady=12)
        
        self.scroll = ctk.CTkScrollableFrame(
            self, fg_color="#0a0a1a", border_width=1, border_color="#1a1a33"
        )
        self.scroll.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        
        self._load_logs()

    def _load_logs(self):
        conn = get_db()
        c    = conn.cursor()
        
        query = """SELECT a.member_name, a.check_in, a.status, a.message, p.name AS package_name
                   FROM attendance a
                   LEFT JOIN members m ON a.member_id = m.id
                   LEFT JOIN packages p ON m.package_id = p.id
                   WHERE date(a.check_in) = date('now','localtime')"""
        
        if self.filter_type == "success":
            query += " AND a.status = 'success'"
        elif self.filter_type == "failed":
            query += " AND a.status != 'success'"
            
        query += " ORDER BY a.check_in DESC"
        
        c.execute(query)
        rows = c.fetchall()

        if not rows:
            ctk.CTkLabel(
                self.scroll, text="لا توجد نتائج مسجلة اليوم بعد",
                font=("Cairo", 13), text_color="#777"
            ).pack(pady=60)
            return

        STATUS_AR = {
            "success": "ناجح",
            "expired": "مرفوض — منتهي",
            "frozen": "مرفوض — مجمد",
            "expired_debt": "مرفوض — منتهي + دين",
            "sessions_expired": "مرفوض — انتهت الحصص",
            "duplicate": "مكرر اليوم",
            "invalid": "غير صالح"
        }

        for name, ts, status, msg, pkg_name in rows:
            is_success = (status == "success")
            row_bg = "#0a2a0a" if is_success else "#2a0a0a"
            row_border = "#1a3a1a" if is_success else "#4a1a1a"
            text_color = "#e0e0e0" if is_success else "#ff8888"
            
            row = ctk.CTkFrame(self.scroll, fg_color=row_bg,
                                corner_radius=8, border_width=1,
                                border_color=row_border)
            row.pack(fill="x", pady=4, padx=4)
            
            time_str = ts[11:19] if len(ts) >= 19 else ts
            ctk.CTkLabel(row, text=time_str, font=("Courier New", 12, "bold"),
                          text_color="#00ffff").pack(side="left", padx=12, pady=8)
            
            status_desc = STATUS_AR.get(status, "مرفوض")
            tag_color = "#55ff55" if is_success else "#ff5555"
            ctk.CTkLabel(row, text=f"[{status_desc}]", font=("Cairo", 11, "bold"),
                          text_color=tag_color).pack(side="left", padx=5)
            
            pkg_disp = pkg_name if pkg_name else "بدون باقة"
            ctk.CTkLabel(row, text=f"({pkg_disp})", font=("Cairo", 10),
                          text_color=TEXT_MID).pack(side="right", padx=6)
            
            ctk.CTkLabel(row, text=name, font=("Cairo", 12, "bold"),
                          text_color=text_color).pack(side="right", padx=12)


# ─── MEMBER PROFILE DIALOG ────────────────────────────────────────────────────
class MemberProfileDialog(ctk.CTkToplevel):
    """
    نافذة مستقلة لعرض ملف العضو الشخصي بالتفصيل (بيانات + قياسات + رسم بياني).
    """
    def __init__(self, parent, member_id: int, app=None):
        super().__init__(parent)
        self.title("👤  الملف الشخصي للمشترك — Member Profile")
        try:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            w = min(sw - 100, 1100)
            h = min(sh - 100, 750)
            x = (sw - w) // 2
            y = (sh - h) // 2
            self.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            self.geometry("1100x750")
        self.configure(fg_color=BG_DEEP)
        self.resizable(True, True)
        self.lift(); self.focus()

        # Load MemberProfileView inside it (with is_inline=False)
        self.profile_view = MemberProfileView(self, member_id, app=app, is_inline=False)
        self.profile_view.pack(fill="both", expand=True)


# ─── MEMBER PROFILE VIEW (Enhanced & Reusable) ──────────────────────────────────
class MemberProfileView(ctk.CTkFrame):
    """
    بروفايل محسّن للعضو: بيانات + صورة + قياسات + رسم بياني للتقدم + PDF.
    يمكن استخدامه داخل نافذة مستقلة أو مضمناً (Inline) داخل نافذة الحضور.
    """
    def __init__(self, parent, member_id: int, app=None, is_inline=False):
        super().__init__(parent, fg_color="transparent")
        self.member_id = member_id
        self.app = app
        self.is_inline = is_inline
        self._photo_tk = None  # keep reference for GC

        self._load_data()
        self._build_ui()

    def _load_data(self):
        conn = get_db()
        c = conn.cursor()

        c.execute("""SELECT id, name, mobile, age, weight, goal,
                            start_date, end_date, total_price, amount_paid,
                            remaining_debt, section, freeze_date, freeze_remaining,
                            created_at, trainer_id, sessions_remaining, loyalty_points,
                            card_code, created_by, package_id
                     FROM members WHERE id=?""", (self.member_id,))
        self.member = c.fetchone()

        self.package_name = "—"
        if self.member and self.member["package_id"]:
            c.execute("SELECT name FROM packages WHERE id = ?", (self.member["package_id"],))
            pkg_row = c.fetchone()
            if pkg_row:
                self.package_name = pkg_row["name"] or "—"

        c.execute("""SELECT * FROM member_measurements
                     WHERE member_id=? ORDER BY recorded_at DESC""",
                  (self.member_id,))
        self.measurements = c.fetchall()

        c.execute("SELECT COUNT(*) FROM attendance WHERE member_id=? AND status = 'success'",
                  (self.member_id,))
        self.total_visits = c.fetchone()[0]

        c.execute("""SELECT paid_at, amount, note FROM payments
                     WHERE member_id=? ORDER BY paid_at DESC LIMIT 10""",
                  (self.member_id,))
        self.payments = c.fetchall()

        c.execute("SELECT sessions_total, sessions_done FROM sauna_sessions WHERE member_id=?", (self.member_id,))
        sauna_row = c.fetchone()
        self.sauna_info = f"{sauna_row['sessions_total'] - sauna_row['sessions_done']} / {sauna_row['sessions_total']}" if sauna_row else "0 / 0"

        c.execute("SELECT sessions_total, sessions_done FROM jacuzzi_sessions WHERE member_id=?", (self.member_id,))
        jac_row = c.fetchone()
        self.jacuzzi_info = f"{jac_row['sessions_total'] - jac_row['sessions_done']} / {jac_row['sessions_total']}" if jac_row else "0 / 0"

        c.execute("SELECT sessions_total, sessions_done FROM invitation_sessions WHERE member_id=?", (self.member_id,))
        inv_row = c.fetchone()
        self.invitation_info = f"{inv_row['sessions_total'] - inv_row['sessions_done']} / {inv_row['sessions_total']}" if inv_row else "0 / 0"

        c.execute("SELECT sessions_total, sessions_done FROM boxing_sessions WHERE member_id=?", (self.member_id,))
        box_row = c.fetchone()
        self.boxing_info = f"{box_row['sessions_total'] - box_row['sessions_done']} / {box_row['sessions_total']}" if box_row else "0 / 0"

    def _build_ui(self):
        if not self.member:
            ctk.CTkLabel(self, text="⚠ العضو غير موجود",
                         font=FA_XL, text_color=RED).pack(expand=True)
            return

        m = self.member

        if self.is_inline:
            # ── Split-panel inline simplified UI ──
            container = ctk.CTkScrollableFrame(self, fg_color=BG_PANEL,
                                                corner_radius=16, border_width=1,
                                                border_color=BORDER)
            container.pack(fill="both", expand=True, padx=10, pady=10)

            # Header row inside container: photo on the left, name & basic status info on the right
            header_row = ctk.CTkFrame(container, fg_color="transparent")
            header_row.pack(fill="x", padx=10, pady=10)
            
            # Determine status color for glowing border
            status_text, status_color = self._get_status()
            debt = float(m["remaining_debt"] or 0.0)
            if debt > 0.0:
                glow_color = "#FF9100"  # Orange for Debt
            elif status_color == RED:
                glow_color = "#FF1744"  # Red for Expired
            else:
                glow_color = "#00E676"  # Green for Active

            # Photo frame container
            photo_border = ctk.CTkFrame(
                header_row,
                fg_color="transparent",
                border_width=4,
                border_color=glow_color,
                corner_radius=14,
                width=228,
                height=228
            )
            photo_border.pack(side="left", padx=(10, 20), pady=10)
            photo_border.pack_propagate(False)
            
            self._photo_label = ctk.CTkLabel(photo_border, text="", fg_color=BG_PANEL, width=220, height=220)
            self._photo_label.pack(fill="both", expand=True, padx=4, pady=4)
            self._load_photo()

            # Right side of header: Info details (Name, Code, Status Badge)
            info_side = ctk.CTkFrame(header_row, fg_color="transparent")
            info_side.pack(side="right", fill="both", expand=True, padx=(0, 10), pady=10)
            
            ctk.CTkLabel(
                info_side, text=m["name"],
                font=("Cairo", 22, "bold"), text_color=CYAN, anchor="e"
            ).pack(fill="x", pady=(10, 5))
            
            card_code = m["card_code"] if m["card_code"] else "لا يوجد"
            ctk.CTkLabel(
                info_side, text=f"💳 كود الكارت: {card_code}",
                font=("Cairo", 15, "bold"), text_color=GOLD, anchor="e"
            ).pack(fill="x", pady=2)
            
            ctk.CTkLabel(
                info_side, text=f"🏷 القسم: {m['section'] or 'gym'}",
                font=FA_SM, text_color=TEXT_DIM, anchor="e"
            ).pack(fill="x", pady=2)
            
            # Status badge
            sf = ctk.CTkFrame(info_side, fg_color=BG_CARD, corner_radius=10, border_width=1, border_color=status_color)
            sf.pack(fill="x", pady=8)
            ctk.CTkLabel(sf, text=status_text, font=("Cairo", 14, "bold"), text_color=status_color).pack(pady=6)

            # Quick Renew Button
            ctk.CTkButton(
                info_side, text="🔄 تجديد الاشتراك السريع", font=("Cairo", 13, "bold"),
                fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000",
                corner_radius=10, height=38,
                command=self._quick_renew
            ).pack(fill="x", pady=(4, 6))

            # WhatsApp buttons
            if m["mobile"]:
                wa_frame = ctk.CTkFrame(info_side, fg_color="transparent")
                wa_frame.pack(fill="x", pady=(2, 10))
                wa_frame.columnconfigure((0, 1), weight=1)
                
                ctk.CTkButton(
                    wa_frame, text="📱 إرسال التفاصيل", font=("Cairo", 11, "bold"),
                    fg_color="#075e54", hover_color="#128c7e", text_color="#fff",
                    corner_radius=8, height=34,
                    command=self._send_details_wa
                ).grid(row=0, column=0, padx=(0, 4), sticky="nsew")
                
                ctk.CTkButton(
                    wa_frame, text="🎫 إرسال الكود", font=("Cairo", 11, "bold"),
                    fg_color="#075e54", hover_color="#128c7e", text_color="#fff",
                    corner_radius=8, height=34,
                    command=self._send_card_code_wa
                ).grid(row=0, column=1, padx=(4, 0), sticky="nsew")

            # Details grid/cards below the header
            details_frame = ctk.CTkFrame(container, fg_color="transparent")
            details_frame.pack(fill="x", padx=10, pady=10)
            
            details_frame.columnconfigure(0, weight=1)
            details_frame.columnconfigure(1, weight=1)
            
            cards_data = [
                ("📱 الموبايل", m["mobile"] or "—"),
                ("👤 كود العضو (الـ ID)", str(m["id"])),
                ("📦 نوع الاشتراك", self.package_name),
                ("🎂 السن", str(m["age"] or "—")),
                ("⚖ الوزن", f"{m['weight'] or '—'} كجم"),
                ("🎯 الهدف", m["goal"] or "—"),
                ("📅 بداية الاشتراك", m["start_date"] or "—"),
                ("📅 نهاية الاشتراك", m["end_date"] or "—"),
                ("🏃 عدد الزيارات", str(self.total_visits)),
                ("🧖 جلسات السونا المتبقية", self.sauna_info),
                ("🛁 جلسات الجاكوزي المتبقية", self.jacuzzi_info),
                ("✉ الدعوات المتبقية", self.invitation_info),
                ("🥊 حصص الملاكمة المتبقية", self.boxing_info),
                ("💳 متأخرات مالية", f"{debt:.0f} ج.م" if debt > 0 else "لا يوجد"),
                ("👤 الموظف المسؤول", m["created_by"] or "—")
            ]
            
            for idx, (label, val) in enumerate(cards_data):
                row_idx = idx // 2
                col_idx = idx % 2
                
                f = ctk.CTkFrame(details_frame, fg_color=BG_CARD, corner_radius=10, border_width=1, border_color=BORDER)
                f.grid(row=row_idx, column=col_idx, sticky="nsew", padx=6, pady=6)
                
                ctk.CTkLabel(f, text=label, font=FA_SM, text_color=TEXT_DIM).pack(side="right", padx=12, pady=8)
                
                # Highlight debt/expired with Orange/Red
                text_color = "#ddd"
                if label == "💳 متأخرات مالية" and debt > 0:
                    text_color = ORANGE
                elif label == "📅 نهاية الاشتراك" and status_color == RED:
                    text_color = RED
                
                ctk.CTkLabel(f, text=str(val), font=("Cairo", 12, "bold"), text_color=text_color).pack(side="left", padx=12, pady=8)
            
            return

        # ── Full Profile Dialog layout (Original) ──
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=12)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        # LEFT COLUMN
        left = ctk.CTkScrollableFrame(body, fg_color=BG_PANEL,
                                       corner_radius=14, border_width=1,
                                       border_color=BORDER)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        self._photo_label = ctk.CTkLabel(left, text="", fg_color=BG_PANEL, width=150, height=150)
        self._photo_label.pack(pady=(16, 8))
        self._load_photo()

        ctk.CTkLabel(left, text=m["name"], font=("Cairo", 20, "bold"), text_color=CYAN).pack()

        card_code = m["card_code"] if m["card_code"] else "لا يوجد"
        ctk.CTkLabel(left, text=f"كود الكارت: {card_code}", font=("Cairo", 15, "bold"), text_color=GOLD).pack(pady=(4, 2))

        ctk.CTkLabel(left, text=f"{m['section'] or 'gym'}", font=FA_SM, text_color=TEXT_DIM).pack(pady=(0, 10))

        status_text, status_color = self._get_status()
        sf = ctk.CTkFrame(left, fg_color=BG_CARD, corner_radius=10, border_width=1, border_color=status_color)
        sf.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(sf, text=status_text, font=FA, text_color=status_color).pack(pady=8)

        ctk.CTkButton(left, text="🔄 تجديد الاشتراك", font=FA_SM,
                      fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000",
                      corner_radius=8, height=34, width=170,
                      command=self._quick_renew).pack(pady=(6, 6))

        ctk.CTkButton(left, text="📝 تعديل البيانات الشخصية", font=FA_SM,
                      fg_color="#005b6e", hover_color="#007d99", text_color="#fff",
                      corner_radius=8, height=34, width=170,
                      command=self._edit_personal_data).pack(pady=(6, 6))

        if m["mobile"]:
            ctk.CTkButton(left, text="📱 إرسال التفاصيل واتساب", font=FA_SM,
                          fg_color="#075e54", hover_color="#128c7e", text_color="#fff",
                          corner_radius=8, height=34, width=170,
                          command=self._send_details_wa).pack(pady=(6, 6))

            ctk.CTkButton(left, text="🎫 إرسال كود الكارت واتساب", font=FA_SM,
                          fg_color="#075e54", hover_color="#128c7e", text_color="#fff",
                          corner_radius=8, height=34, width=170,
                          command=self._send_card_code_wa).pack(pady=(6, 6))

        self._info_card(left, "📱 الموبايل", m["mobile"] or "—")
        self._info_card(left, "👤 كود العضو (الـ ID)", str(m["id"]))
        self._info_card(left, "📦 نوع الاشتراك", self.package_name)
        self._info_card(left, "👤 الموظف المسؤول", m["created_by"] or "—")
        self._info_card(left, "🎂 السن", str(m["age"] or "—"))
        self._info_card(left, "⚖ الوزن", f"{m['weight'] or '—'} كجم")
        self._info_card(left, "🎯 الهدف", m["goal"] or "—")
        self._info_card(left, "📅 بداية الاشتراك", m["start_date"] or "—")
        self._info_card(left, "📅 نهاية الاشتراك", m["end_date"] or "—")
        self._info_card(left, "🏃 عدد الزيارات", str(self.total_visits))
        self._info_card(left, "🧖 جلسات السونا المتبقية", self.sauna_info)
        self._info_card(left, "🛁 جلسات الجاكوزي المتبقية", self.jacuzzi_info)
        self._info_card(left, "✉ الدعوات المتبقية", self.invitation_info)
        self._info_card(left, "🥊 حصص الملاكمة المتبقية", self.boxing_info)

        # RIGHT COLUMN
        right = ctk.CTkFrame(body, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        right.rowconfigure(0, weight=3)
        right.rowconfigure(1, weight=0)
        right.rowconfigure(2, weight=2)
        right.columnconfigure(0, weight=1)

        meas_frame = ctk.CTkFrame(right, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER)
        meas_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 8))

        meas_hdr = ctk.CTkFrame(meas_frame, fg_color="transparent")
        meas_hdr.pack(fill="x", padx=12, pady=(10, 4))
        ctk.CTkLabel(meas_hdr, text="📋  سجل القياسات", font=("Cairo", 14, "bold"), text_color=CYAN).pack(side="right")
        
        cols = ("التاريخ", "الوزن", "الطول", "دهون%", "عضلة%", "صدر", "خصر", "أرداف", "ملاحظات")
        tree_frame = ctk.CTkFrame(meas_frame, fg_color=BG_PANEL, corner_radius=8)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=(4, 10))

        self.meas_tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=6, style="Mem.Treeview")
        for c in cols:
            self.meas_tree.heading(c, text=c)
            self.meas_tree.column(c, width=70, anchor="center")
        self.meas_tree.pack(side="right", fill="both", expand=True)
        self._populate_measurements()

        btn_frame = ctk.CTkFrame(meas_frame, fg_color="transparent")
        btn_frame.pack(fill="x", padx=10, pady=(0, 10))

        # Delete button
        ctk.CTkButton(btn_frame, text="🗑 حذف القياس", font=FA_SM,
                      fg_color=RED_DIM, hover_color="#5a0a0a", text_color="#fff",
                      corner_radius=6, height=30, width=90,
                      command=self._delete_measurement).pack(side="left", padx=4)

        # Edit button
        ctk.CTkButton(btn_frame, text="✏ تعديل القياس", font=FA_SM,
                      fg_color="#005b6e", hover_color="#007d99", text_color="#fff",
                      corner_radius=6, height=30, width=95,
                      command=self._edit_measurement).pack(side="right", padx=4)

        # Add button
        ctk.CTkButton(btn_frame, text="➕ إضافة قياس جديد", font=FA_SM,
                      fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000",
                      corner_radius=6, height=30, width=120,
                      command=self._add_measurement).pack(side="right", padx=4)

        self.chart_canvas = tk.Canvas(right, bg=BG_PANEL, highlightthickness=0)
        self.chart_canvas.grid(row=2, column=0, sticky="nsew")
        self.chart_canvas.bind("<Configure>", lambda e: self._draw_chart())

    def _info_card(self, parent, label, value):
        f = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=8,
                         border_width=1, border_color=BORDER)
        f.pack(fill="x", padx=12, pady=3)
        ctk.CTkLabel(f, text=label, font=FA_SM,
                     text_color=TEXT_DIM).pack(side="right", padx=10, pady=5)
        ctk.CTkLabel(f, text=str(value), font=FA_SM,
                     text_color="#ddd").pack(side="left", padx=10)

    def _get_status(self):
        m = self.member
        if m["freeze_date"]: return f"⏸ مجمد منذ {m['freeze_date'][:10]}", ORANGE
        end = m["end_date"]
        if not end: return "غير محدد", TEXT_MID
        try:
            dl = (datetime.strptime(end[:10], "%Y-%m-%d").date() - date.today()).days
            if dl > 7: return f"✅ نشط — {dl} يوم متبقي", NEON
            elif dl >= 0: return f"⚠ ينتهي خلال {dl} أيام", ORANGE
            else: return f"❌ منتهي منذ {abs(dl)} يوم", RED
        except ValueError: return "غير معروف", TEXT_MID

    def _load_photo(self):
        if not _ensure_pil(): return
        path = get_member_photo(self.member_id)
        photo_size = 220 if self.is_inline else 150
        
        # Bind click to edit photo
        self._photo_label.bind("<Button-1>", self._on_photo_clicked)
        self._photo_label.configure(cursor="hand2")
        
        if path:
            try:
                img = Image.open(path)
                photo = ctk.CTkImage(light_image=img, dark_image=img, size=(photo_size, photo_size))
                self._photo_tk = photo
                self._photo_label.configure(image=photo, text="", width=photo_size, height=photo_size)
            except Exception:
                self._show_default_photo_placeholder(photo_size)
        else:
            self._show_default_photo_placeholder(photo_size)

    def _on_photo_clicked(self, event=None):
        from permissions import require_permission
        def proceed():
            from reports import MemberPhotoDialog
            dialog = MemberPhotoDialog(self.winfo_toplevel(), self.member_id, self.member["name"])
            self.wait_window(dialog)
            self._load_photo()
        require_permission(self.app, "can_edit_member", proceed, parent=self.winfo_toplevel())

    def _show_default_photo_placeholder(self, size):
        self._photo_label.configure(
            image=None,
            text="👤",
            font=("Arial", size // 3),
            text_color="#888899",
            fg_color="#12122c",
            width=size,
            height=size
        )

    def _populate_measurements(self):
        for item in self.meas_tree.get_children(): self.meas_tree.delete(item)
        for row in self.measurements:
            self.meas_tree.insert("", "end", iid=str(row["id"]), values=(
                (row["recorded_at"] or "—")[:10], row["weight"] or "—", row["height"] or "—",
                row["fat_pct"] or "—", row["muscle_pct"] or "—", row["chest"] or "—",
                row["waist"] or "—", row["hips"] or "—", row["notes"] or ""))

    def _edit_personal_data(self):
        from permissions import require_permission
        def proceed():
            MemberEditDialog(self.winfo_toplevel(), self.member_id, app=self.app, on_save=self._on_personal_data_saved)
        require_permission(self.app, "can_edit_member", proceed, parent=self.winfo_toplevel())

    def _on_personal_data_saved(self):
        self._load_data()
        for child in self.winfo_children():
            child.destroy()
        self._build_ui()
        if self.app:
            self.app.refresh_page("members")

    def _quick_renew(self):
        from pages import RenewDialog
        if self.app:
            end_date = self.member["end_date"] if self.member else ""
            name = self.member["name"] if self.member else ""
            
            def on_done():
                self._load_data()
                for child in self.winfo_children():
                    child.destroy()
                self._build_ui()
                if self.app:
                    self.app.refresh_page("members")
                    
            dlg = RenewDialog(self.app, self.member_id, name, end_date, on_done=on_done)
            self.app.wait_window(dlg)

    def _send_details_wa(self):
        m = self.member
        if not m or not m["mobile"]:
            messagebox.showwarning("تنبيه", "لا يوجد رقم موبايل مسجل للعضو", parent=self.winfo_toplevel())
            return
        
        gym_name = get_gym_info().get("name", "الجيم")
        debt = float(m["remaining_debt"] or 0.0)
        
        msg_text = (
            f"مرحباً {m['name']} 👋\n"
            f"تفاصيل اشتراكك في {gym_name}:\n"
            f"👤 كود المشترك (ID): {m['id']}\n"
            f"💳 كود الكارت: {m['card_code'] or 'غير مسجل'}\n"
            f"📅 نهاية الاشتراك: {m['end_date'][:10] if m['end_date'] else '—'}\n"
            f"💳 المتبقي (دين): {debt:.0f} ج.م\n"
            f"🧖 جلسات السونا المتبقية: {self.sauna_info}\n"
            f"🛁 جلسات الجاكوزي المتبقية: {self.jacuzzi_info}\n"
            f"✉ الدعوات المتبقية: {self.invitation_info}\n"
            f"🥊 حصص الملاكمة المتبقية: {self.boxing_info}\n"
            f"نسعد دائماً بوجودك معنا في {gym_name} 💪"
        )
        
        from whatsapp import send_whatsapp, record_wa_sent
        ok, res = send_whatsapp(m["mobile"], msg_text)
        record_wa_sent(m["id"], m["mobile"], "details", self.app.current_staff if self.app else "system")
        messagebox.showinfo("واتساب", res, parent=self.winfo_toplevel())

    def _send_card_code_wa(self):
        m = self.member
        if not m or not m["mobile"]:
            messagebox.showwarning("تنبيه", "لا يوجد رقم موبايل مسجل للعضو", parent=self.winfo_toplevel())
            return
        if not m["card_code"]:
            messagebox.showwarning("تنبيه", "لم يتم تسجيل كود كارت (باركود) لهذا العضو بعد", parent=self.winfo_toplevel())
            return
        
        gym_name = get_gym_info().get("name", "الجيم")
        
        msg_text = (
            f"مرحباً {m['name']} 👋\n"
            f"كود الكارت الخاص بك في {gym_name} هو:\n"
            f"🎫 {m['card_code']}\n"
            f"يمكنك استخدام هذا الكود لتسجيل الحضور والدخول 🏋"
        )
        
        from whatsapp import send_whatsapp, record_wa_sent
        ok, res = send_whatsapp(m["mobile"], msg_text)
        record_wa_sent(m["id"], m["mobile"], "card_code", self.app.current_staff if self.app else "system")
        messagebox.showinfo("واتساب", res, parent=self.winfo_toplevel())

    def _add_measurement(self):
        MeasurementEditDialog(self.winfo_toplevel(), self.member_id, on_save=self._on_measurements_saved)

    def _edit_measurement(self):
        sel = self.meas_tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر قياساً لتعديله", parent=self.winfo_toplevel())
            return
        meas_id = int(sel[0])
        MeasurementEditDialog(self.winfo_toplevel(), self.member_id, measurement_id=meas_id, on_save=self._on_measurements_saved)

    def _on_measurements_saved(self):
        self._load_data()
        self._populate_measurements()
        self._draw_chart()
        if self.app:
            self.app.refresh_page("members")

    def _delete_measurement(self):
        sel = self.meas_tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر قياساً للحذف", parent=self)
            return
        if not messagebox.askyesno("تأكيد", "حذف هذا القياس؟", parent=self):
            return
        from database import get_db
        conn = get_db()
        c = conn.cursor()
        for iid in sel:
            c.execute("DELETE FROM member_measurements WHERE id=?", (int(iid),))
        conn.commit()

        self._load_data()
        self._populate_measurements()
        self._draw_chart()
        if self.app:
            self.app.refresh_page("members")

    # ── Weight chart ─────────────────────────────────────────────────────────
    def _draw_chart(self):
        canvas = self.chart_canvas
        canvas.delete("all")
        w = canvas.winfo_width()
        h = canvas.winfo_height()
        if w < 60 or h < 60:
            return

        # Collect weight data points (oldest → newest)
        points = []
        for row in reversed(self.measurements):
            wt = row["weight"]
            dt = (row["recorded_at"] or "")[:10]
            if wt and dt:
                points.append((dt, float(wt)))

        if len(points) < 2:
            canvas.create_text(w // 2, h // 2,
                               text="بيانات غير كافية للرسم (يحتاج 2+ قياسات)",
                               fill=TEXT_DIM, font=FA_SM)
            return

        pad_x, pad_y = 50, 30
        min_w = min(p[1] for p in points)
        max_w = max(p[1] for p in points)
        rng = max_w - min_w or 1

        plot_w = w - 2 * pad_x
        plot_h = h - 2 * pad_y

        # Grid lines
        for i in range(5):
            y = pad_y + plot_h * i / 4
            val = max_w - rng * i / 4
            canvas.create_line(pad_x, y, w - pad_x, y,
                               fill="#1a1a35", dash=(2, 4))
            canvas.create_text(pad_x - 6, y, text=f"{val:.0f}",
                               fill=TEXT_DIM, font=("Cairo", 9), anchor="e")

        # Data points + line
        coords = []
        for i, (dt, wt) in enumerate(points):
            x = pad_x + plot_w * i / (len(points) - 1)
            y = pad_y + plot_h * (1 - (wt - min_w) / rng)
            coords.append((x, y))

            # Date label (show max 8)
            if len(points) <= 8 or i % max(1, len(points) // 8) == 0:
                canvas.create_text(x, h - 8, text=dt[5:],
                                   fill=TEXT_DIM, font=("Cairo", 8),
                                   angle=0)

        # Line
        if len(coords) >= 2:
            flat = [c for pt in coords for c in pt]
            canvas.create_line(*flat, fill=CYAN, width=2, smooth=True)

        # Dots
        for x, y in coords:
            canvas.create_oval(x - 4, y - 4, x + 4, y + 4,
                               fill=NEON, outline=CYAN)

        # Y-axis label
        canvas.create_text(14, h // 2, text="كجم", fill=TEXT_DIM,
                           font=("Cairo", 10), angle=90)

    # ── PDF export ───────────────────────────────────────────────────────────
    def _export_pdf(self):
        path = filedialog.asksaveasfilename(
            parent=self,
            title="حفظ بروفايل PDF",
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")],
            initialfile=f"profile_{self.member_id}.pdf")
        if not path:
            return
        try:
            export_member_pdf(self.member_id, path)
            messagebox.showinfo("تم", f"تم حفظ البروفايل:\n{path}", parent=self)
            try:
                os.startfile(path)
            except Exception:
                pass
        except Exception as exc:
            messagebox.showerror("خطأ", str(exc), parent=self)

    def _send_qr(self):
        m = self.member
        mobile = m["mobile"]
        if not mobile or mobile == "—":
            messagebox.showerror("خطأ", "هذا العضو ليس لديه رقم موبايل مسجل!", parent=self); return
            
        from permissions import require_permission
        def proceed():
            def _send():
                try:
                    from reports import generate_member_qr
                    from whatsapp import send_whatsapp
                    qr_path = generate_member_qr(self.member_id, m["card_code"] or "")
                    from auth import get_gym_info
                    gym_name = get_gym_info().get("gym_name", "الجيم")
                    msg = f"أهلاً بك كابتن {m['name']} في {gym_name} 💪\nمرفق كارت الدخول الخاص بك (QR Code) لتسجيل الحضور."
                    
                    ok, info = send_whatsapp(mobile, msg, file_path=str(qr_path))
                    if ok:
                        messagebox.showinfo("✅ تم الإرسال", f"تم إرسال كارت الـ QR للعضو '{m['name']}' بنجاح!\n{info}", parent=self)
                    else:
                        messagebox.showerror("❌ فشل الإرسال", f"تعذر إرسال الـ QR:\n{info}", parent=self)
                except Exception as e:
                    messagebox.showerror("خطأ", f"حدث خطأ أثناء توليد أو إرسال الـ QR:\n{e}", parent=self)
            
            import threading
            threading.Thread(target=_send, daemon=True).start()
            
        require_permission(self.app, "can_send_whatsapp", proceed, parent=self)


# ─── MEMBER PHOTO DIALOG ──────────────────────────────────────────────────────
class MemberPhotoDialog(ctk.CTkToplevel):
    """View, upload, or delete a member's profile photo."""
    def __init__(self, parent, member_id: int, member_name: str, app=None):
        super().__init__(parent)
        self.title(f"📸  صورة العضو — {member_name}")
        self.geometry("400x460")
        self.configure(fg_color=BG_DEEP)
        self.resizable(False, False)
        self.grab_set(); self.lift()
        self.member_id   = member_id
        self.member_name = member_name
        self._photo_tk   = None
        
        # كشف كائن التطبيق الرئيسي بشكل مرن
        self.app = app
        if not self.app:
            if hasattr(parent, "run_async"):
                self.app = parent
            else:
                self.app = getattr(parent, "app", getattr(parent, "master", None))
                if not self.app:
                    curr = parent
                    while curr:
                        if hasattr(curr, "app") and curr.app:
                            self.app = curr.app
                            break
                        if hasattr(curr, "run_async"):
                            self.app = curr
                            break
                        curr = getattr(curr, "master", None)
                        
        self._build()

    def _build(self):
        ctk.CTkLabel(self, text="📸  صورة العضو",
                      font=FA_XL, text_color=GOLD).pack(pady=(18, 4))
        ctk.CTkLabel(self, text=self.member_name,
                      font=FA_LG, text_color=TEXT_MID).pack()

        # Photo display area
        self._photo_frame = ctk.CTkFrame(self, fg_color=BG_CARD,
                                          corner_radius=12,
                                          border_width=1, border_color=BORDER,
                                          width=220, height=220)
        self._photo_frame.pack(pady=14)
        self._photo_frame.pack_propagate(False)

        self._photo_lbl = tk.Label(self._photo_frame, bg=BG_CARD,
                                    text="لا توجد صورة", fg="#666",
                                    font=("Cairo", 12))
        self._photo_lbl.pack(expand=True)

        # Buttons
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=24, pady=(0, 10))

        ctk.CTkButton(btn_row, text="📷  كاميرا", font=FA,
                       fg_color="#005b6e", hover_color="#007d99",
                       text_color="#fff", corner_radius=10, height=40,
                       command=self._capture).pack(side="right", fill="x",
                                                   expand=True, padx=(2, 0))

        ctk.CTkButton(btn_row, text="📂  ملف", font=FA,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=10, height=40,
                       command=self._upload).pack(side="right", fill="x",
                                                   expand=True, padx=(2, 2))

        ctk.CTkButton(btn_row, text="🗑  حذف", font=FA,
                       fg_color=RED_DIM, hover_color="#5a0a0a",
                       text_color="#fff", corner_radius=10, height=40, width=80,
                       command=self._delete).pack(side="left", padx=(0, 2))

        self.err_lbl = ctk.CTkLabel(self, text="", font=FA_SM, text_color=RED)
        self.err_lbl.pack()

        # Load existing photo in background
        threading.Thread(target=self._load_photo, daemon=True).start()

    def _load_photo(self):
        path = get_member_photo(self.member_id)
        if path and _ensure_pil():
            try:
                img = Image.open(path)
                img.thumbnail((210, 210), Image.LANCZOS)
                self.after(0, self._apply_photo, img)
            except Exception as e:
                self.after(0, lambda: self.err_lbl.configure(text=f"خطأ: {e}"))

    def _apply_photo(self, img):
        self._photo_tk = ImageTk.PhotoImage(img)
        self._photo_lbl.configure(image=self._photo_tk, text="")

    def _upload(self):
        if not _ensure_pil():
            messagebox.showerror("خطأ", "pip install pillow"); return
        path = filedialog.askopenfilename(
            title="اختر صورة العضو",
            filetypes=[("صور", "*.jpg *.jpeg *.png *.webp"), ("All", "*.*")])
        if not path: return
        try:
            dest = save_member_photo(self.member_id, path)
            img  = Image.open(dest)
            img.thumbnail((210, 210), Image.LANCZOS)
            self._apply_photo(img)
            messagebox.showinfo("✅", "تم حفظ الصورة بنجاح")
        except Exception as e:
            messagebox.showerror("خطأ", str(e))

    def _delete(self):
        if not messagebox.askyesno("حذف صورة", "هل تريد حذف صورة هذا العضو؟"): return
        for ext in ("jpg","jpeg","png","webp"):
            p = PHOTOS_DIR / f"member_{self.member_id:06d}.{ext}"
            p.unlink(missing_ok=True)
        conn = get_db(); c = conn.cursor()
        c.execute("UPDATE members SET photo_path=NULL WHERE id=?", (self.member_id,))
        conn.commit(); conn.close()
        self._photo_lbl.configure(image="", text="لا توجد صورة")
        self._photo_tk = None

    def _capture(self):
        """التقاط صورة للعضو مباشرة من الكاميرا وحفظها"""
        try:
            import cv2
            from PIL import Image, ImageTk
            from database import set_setting, get_setting
            import os
            import tempfile

            def _init_cam():
                pref_cam_str = get_setting("preferred_camera", "0")
                try:
                    preferred_camera = int(pref_cam_str)
                except ValueError:
                    preferred_camera = 0

                # فتح الكاميرا المفضلة مباشرة بدون فحص متكرر لتسريع التشغيل وتجنب تجميد الواجهة
                backend = cv2.CAP_DSHOW if os.name == 'nt' else cv2.CAP_ANY
                cap = cv2.VideoCapture(preferred_camera, backend)
                if not cap.isOpened():
                    # محاولة احتياطية للكاميرا رقم 0
                    if preferred_camera != 0:
                        cap = cv2.VideoCapture(0, backend)
                        preferred_camera = 0
                
                # قائمة الكاميرات المتاحة في الاختيارات بدون الفحص البطيء
                available_cameras = [preferred_camera]
                for i in [0, 1, 2]:
                    if i != preferred_camera:
                        available_cameras.append(i)
                available_cameras = sorted(list(set(available_cameras)))
                
                return available_cameras, preferred_camera, cap

            def _show_ui(result):
                available_cameras, preferred_camera, cap = result
                if not cap.isOpened():
                    messagebox.showwarning("تنبيه", "لم يتم العثور على كاميرا متصلة", parent=self)
                    return

                cam_win = ctk.CTkToplevel(self)
                cam_win.title("📷 التقاط صورة")
                cam_win.geometry("640x580")
                cam_win.grab_set()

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
                    backend = cv2.CAP_DSHOW if os.name == 'nt' else cv2.CAP_ANY
                    cap_ref[0] = cv2.VideoCapture(idx, backend)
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

                def _do_cap():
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
                        try:
                            dest = save_member_photo(self.member_id, captured[0])
                            img  = Image.open(dest)
                            img.thumbnail((210, 210), Image.LANCZOS)
                            self._apply_photo(img)
                            messagebox.showinfo("✅", "تم حفظ الصورة بنجاح", parent=self)
                        except Exception as e:
                            messagebox.showerror("خطأ", str(e), parent=self)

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
                              command=_do_cap).pack(side="left", padx=6)
                ctk.CTkButton(btn_fr, text="إلغاء", font=FA,
                              fg_color="transparent", text_color=TEXT_DIM,
                              border_width=1, border_color=BORDER,
                              corner_radius=8, height=40,
                              command=_close).pack(side="left", padx=6)
                _update()

            if self.app:
                self.app.run_async(_init_cam, _show_ui)
            else:
                import threading
                def _worker():
                    res = _init_cam()
                    self.after(0, lambda: _show_ui(res))
                threading.Thread(target=_worker, daemon=True).start()

        except ImportError:
            messagebox.showwarning("تنبيه",
                "مكتبة OpenCV غير مثبتة.\nاستخدم زر 'ملف' لاختيار صورة من الجهاز.", parent=self)
        except Exception as e:
            messagebox.showerror("خطأ", str(e), parent=self)


# ─── BARCODE PRINT DIALOG (from Members list) ─────────────────────────────────

class BarcodePrintDialog(ctk.CTkToplevel):
    """عرض وطباعة باركود العضو — بيظهر من صفحة المشتركين."""

    def __init__(self, parent, member_id: int, member_name: str):
        super().__init__(parent)
        self.title(f"🔖  باركود العضو — {member_name}")
        self.geometry("480x360")
        self.configure(fg_color=BG_DEEP)
        self.resizable(False, False)
        self.grab_set(); self.lift()

        self.member_id   = member_id
        self.member_name = member_name
        self._img_tk     = None

        # Fetch card_code from database
        self.card_code   = ""
        try:
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT card_code FROM members WHERE id=?", (self.member_id,))
            row = c.fetchone()
            if row and row["card_code"]:
                self.card_code = row["card_code"].strip()
        except Exception:
            pass

        self._build()

    def _build(self):
        ctk.CTkLabel(self, text="🔖  باركود العضو",
                      font=FA_XL, text_color=GOLD).pack(pady=(18, 4))
        ctk.CTkLabel(self, text=self.member_name,
                      font=FA_LG, text_color=TEXT_MID).pack()
        
        display_code = self.card_code if self.card_code else member_barcode_id(self.member_id)
        ctk.CTkLabel(self, text=f"كود: {display_code}",
                      font=MONO, text_color=CYAN).pack(pady=(2, 10))

        self._img_frame = ctk.CTkFrame(self, fg_color="white",
                                        corner_radius=8)
        self._img_frame.pack(padx=40, pady=(0, 10))

        self._img_label = tk.Label(self._img_frame, bg="white")
        self._img_label.pack(padx=16, pady=12)

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=30, pady=(0, 16))

        ctk.CTkButton(btn_row, text="💾  حفظ PNG", font=FA,
                       fg_color=NEON_DIM, hover_color="#256b0a",
                       text_color="#000", corner_radius=10, height=40,
                       command=self._save).pack(side="right", padx=4, fill="x", expand=True)

        ctk.CTkButton(btn_row, text="🖨  طباعة", font=FA,
                       fg_color=BORDER_LIT, hover_color="#2a2a55",
                       text_color="#fff", corner_radius=10, height=40,
                       command=self._print).pack(side="left", padx=4, fill="x", expand=True)

        self.err_lbl = ctk.CTkLabel(self, text="", font=FA_SM, text_color=RED)
        self.err_lbl.pack()

        threading.Thread(target=self._generate, daemon=True).start()

    def _generate(self):
        """
        Run PNG generation in background thread (heavy I/O).
        CRITICAL: ImageTk.PhotoImage MUST be created on the main thread —
        we pass the raw PIL Image back and convert it inside self.after().
        """
        try:
            # Always regenerate — never reuse a cached file from a recycled ID
            path = generate_barcode_png(self.member_id, self.member_name,
                                         force=True, card_code=self.card_code)
            self._barcode_path = path
            # Load raw PIL image in thread (safe)
            img = Image.open(path)
            img.thumbnail((380, 120), Image.LANCZOS)
            # Schedule ImageTk conversion on main thread (required by tkinter)
            self.after(0, self._apply_image, img)
        except Exception as e:
            self.after(0, lambda err=e: self.err_lbl.configure(text=f"خطأ: {err}"))

    def _apply_image(self, img):
        """Convert PIL image → PhotoImage on the main thread (tkinter-safe)."""
        try:
            self._img_tk = ImageTk.PhotoImage(img)
            self._img_label.configure(image=self._img_tk)
        except Exception as e:
            self.err_lbl.configure(text=f"خطأ عرض الصورة: {e}")

    def _save(self):
        if not hasattr(self, "_barcode_path"):
            self.err_lbl.configure(text="⚠ الباركود لم يُنشأ بعد، انتظر لحظة")
            return
        barcode_code = self.card_code if self.card_code else member_barcode_id(self.member_id)
        dest = filedialog.asksaveasfilename(
            title="حفظ صورة الباركود",
            defaultextension=".png",
            initialfile=f"barcode_{barcode_code}.png",
            filetypes=[("PNG", "*.png")])
        if dest:
            shutil.copy2(self._barcode_path, dest)
            messagebox.showinfo("✅", f"تم الحفظ في:\n{dest}")

    def _print(self):
        if not hasattr(self, "_barcode_path"):
            self.err_lbl.configure(text="⚠ الباركود لم يُنشأ بعد، انتظر لحظة")
            return
        import subprocess, sys
        try:
            if sys.platform == "win32":
                os.startfile(str(self._barcode_path), "print")
            else:
                subprocess.run(["lpr", str(self._barcode_path)], check=True)
            messagebox.showinfo("🖨", "تم إرسال الطباعة")
        except Exception as e:
            messagebox.showerror("خطأ طباعة", str(e))


# ─── MEMBER EDIT DIALOG ───────────────────────────────────────────────────────
class MemberEditDialog(ctk.CTkToplevel):
    def __init__(self, parent, member_id: int, app=None, on_save=None):
        super().__init__(parent)
        self.member_id = member_id
        self.app = app
        self.on_save = on_save
        self.title("📝 تعديل البيانات الشخصية")
        self.geometry("500x710")
        self.configure(fg_color=BG_DEEP)
        self.resizable(False, False)
        self.grab_set(); self.focus_force()
        self.lift()
        
        # Center window
        self.update_idletasks()
        w, h = 500, 710
        x = (self.winfo_screenwidth() // 2) - (w // 2)
        y = (self.winfo_screenheight() // 2) - (h // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")
        
        self._load_data()
        self._build_ui()

    def _load_data(self):
        from database import get_db
        conn = get_db()
        c = conn.cursor()
        c.execute("""SELECT name, mobile, age, goal, card_code, section, trainer_id, end_date 
                     FROM members WHERE id=?""", (self.member_id,))
        self.member = c.fetchone()
        
        # Calculate current remaining days
        m = self.member
        self.current_remaining_days = 0
        if m and m["end_date"]:
            try:
                from datetime import datetime, date
                end_dt = datetime.strptime(m["end_date"][:10], "%Y-%m-%d").date()
                days = (end_dt - date.today()).days
                self.current_remaining_days = max(days, 0)
            except Exception:
                pass
        
        # Fetch trainers
        c.execute("SELECT id, name FROM trainers ORDER BY name")
        db_trainers = c.fetchall()
        self.trainers = [("بدون مدرب", None)] + [(r["name"], r["id"]) for r in db_trainers]
        self.trainer_names = [t[0] for t in self.trainers]
        self.trainer_mapping = {t[0]: t[1] for t in self.trainers}
        self.trainer_id_to_name = {t[1]: t[0] for t in self.trainers}

    def _build_ui(self):
        m = self.member
        if not m:
            ctk.CTkLabel(self, text="⚠ العضو غير موجود", font=FA_XL, text_color=RED).pack(expand=True)
            return

        ctk.CTkLabel(self, text="📝  تعديل البيانات الشخصية", font=FA_XL, text_color=GOLD).pack(pady=(20, 10))

        form = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
        form.pack(fill="both", expand=True, padx=20, pady=10)

        def add_field(label, default_val="", placeholder=""):
            fr = ctk.CTkFrame(form, fg_color="transparent")
            fr.pack(fill="x", padx=16, pady=8)
            ctk.CTkLabel(fr, text=label, font=FA, text_color=TEXT_DIM, width=110, anchor="e").pack(side="right")
            e = ctk.CTkEntry(fr, font=FA, fg_color=BG_PANEL, border_color=BORDER,
                             text_color="#fff", justify="right", height=36, placeholder_text=placeholder)
            if default_val is not None:
                e.insert(0, str(default_val))
            e.pack(side="right", fill="x", expand=True, padx=(0, 10))
            return e

        self.e_name = add_field("الاسم *", m["name"])
        self.e_mob  = add_field("الموبايل *", m["mobile"] or "")
        self.e_age  = add_field("السن", m["age"] or "")
        self.e_goal = add_field("الهدف", m["goal"] or "")
        self.e_card_code = add_field("كود الكارت", m["card_code"] or "", "اختياري")
        self.e_days = add_field("الأيام المتبقية", str(self.current_remaining_days), "مثال: 30")

        # Section Combo
        fr_sec = ctk.CTkFrame(form, fg_color="transparent")
        fr_sec.pack(fill="x", padx=16, pady=8)
        ctk.CTkLabel(fr_sec, text="القسم", font=FA, text_color=TEXT_DIM, width=110, anchor="e").pack(side="right")
        self.section_var = ctk.StringVar(value=m["section"] or "gym")
        self.section_combo = ctk.CTkComboBox(fr_sec, values=["gym", "physio"], variable=self.section_var,
                                              font=FA, fg_color=BG_PANEL, border_color=BORDER,
                                              button_color=BORDER, dropdown_fg_color=BG_CARD,
                                              text_color="#fff", dropdown_text_color="#fff",
                                              justify="right", height=36)
        self.section_combo.pack(side="right", fill="x", expand=True, padx=(0, 10))

        # Trainer Combo
        fr_tr = ctk.CTkFrame(form, fg_color="transparent")
        fr_tr.pack(fill="x", padx=16, pady=8)
        ctk.CTkLabel(fr_tr, text="المدرب", font=FA, text_color=TEXT_DIM, width=110, anchor="e").pack(side="right")
        
        current_trainer_name = self.trainer_id_to_name.get(m["trainer_id"], "بدون مدرب")
        self.trainer_var = ctk.StringVar(value=current_trainer_name)
        self.trainer_combo = ctk.CTkComboBox(fr_tr, values=self.trainer_names, variable=self.trainer_var,
                                              font=FA, fg_color=BG_PANEL, border_color=BORDER,
                                              button_color=BORDER, dropdown_fg_color=BG_CARD,
                                              text_color="#fff", dropdown_text_color="#fff",
                                              justify="right", height=36)
        self.trainer_combo.pack(side="right", fill="x", expand=True, padx=(0, 10))

        # Buttons
        btn_fr = ctk.CTkFrame(self, fg_color="transparent")
        btn_fr.pack(fill="x", padx=20, pady=16)

        ctk.CTkButton(btn_fr, text="💾 حفظ التعديلات", font=FA,
                      fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000",
                      corner_radius=8, height=40,
                      command=self._save).pack(side="right", fill="x", expand=True, padx=(5, 0))

        ctk.CTkButton(btn_fr, text="❌ إلغاء", font=FA,
                      fg_color="transparent", hover_color=BG_CARD, text_color=TEXT_DIM,
                      border_width=1, border_color=BORDER,
                      corner_radius=8, height=40,
                      command=self.destroy).pack(side="right", fill="x", expand=True, padx=(0, 5))

    def _save(self):
        name = self.e_name.get().strip()
        mobile = self.e_mob.get().strip()
        age = self.e_age.get().strip()
        goal = self.e_goal.get().strip()
        card_code = self.e_card_code.get().strip() or None
        section = self.section_var.get()
        trainer_id = self.trainer_mapping.get(self.trainer_var.get())
        days_str = self.e_days.get().strip()

        if not name or not mobile:
            messagebox.showerror("خطأ", "الاسم ورقم الموبايل مطلوبان!", parent=self)
            return

        try:
            age_val = int(age) if age else None
        except ValueError:
            messagebox.showerror("خطأ", "السن يجب أن يكون رقماً صحيحاً!", parent=self)
            return

        try:
            new_days = int(days_str) if days_str else 0
            if new_days < 0:
                raise ValueError()
        except ValueError:
            messagebox.showerror("خطأ", "عدد الأيام المتبقية يجب أن يكون رقماً صحيحاً موجباً أو صفراً!", parent=self)
            return

        # Calculate new end_date
        from datetime import date, timedelta
        new_end_date = (date.today() + timedelta(days=new_days)).strftime("%Y-%m-%d")

        from database import get_db
        conn = get_db()
        c = conn.cursor()
        try:
            # Check unique mobile
            c.execute("SELECT id FROM members WHERE mobile=? AND id!=?", (mobile, self.member_id))
            if c.fetchone():
                messagebox.showerror("خطأ", "رقم الموبايل هذا مستخدم بالفعل لعضو آخر!", parent=self)
                return

            if card_code:
                c.execute("SELECT id FROM members WHERE card_code=? AND id!=?", (card_code, self.member_id))
                if c.fetchone():
                    messagebox.showerror("خطأ", "كود الكارت هذا مستخدم بالفعل لعضو آخر!", parent=self)
                    return

            c.execute("""UPDATE members 
                         SET name=?, mobile=?, age=?, goal=?, card_code=?, section=?, trainer_id=?, end_date=?
                         WHERE id=?""", (name, mobile, age_val, goal, card_code, section, trainer_id, new_end_date, self.member_id))
            conn.commit()
            messagebox.showinfo("تم", "تم تحديث البيانات الشخصية بنجاح!", parent=self)
            if self.on_save:
                self.on_save()
            self.destroy()
        except Exception as e:
            messagebox.showerror("خطأ", f"تعذر تحديث البيانات:\n{e}", parent=self)


# ─── MEASUREMENT EDIT DIALOG ─────────────────────────────────────────────────
class MeasurementEditDialog(ctk.CTkToplevel):
    def __init__(self, parent, member_id: int, measurement_id: int = None, on_save=None):
        super().__init__(parent)
        self.member_id = member_id
        self.measurement_id = measurement_id
        self.on_save = on_save
        self.title("✏ تعديل القياس" if measurement_id else "➕ إضافة قياس جديد")
        self.geometry("500x600")
        self.configure(fg_color=BG_DEEP)
        self.resizable(False, False)
        self.grab_set(); self.focus_force()
        self.lift()
        
        # Center window
        self.update_idletasks()
        w, h = 500, 600
        x = (self.winfo_screenwidth() // 2) - (w // 2)
        y = (self.winfo_screenheight() // 2) - (h // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")
        
        self._load_data()
        self._build_ui()

    def _load_data(self):
        self.data = {
            "weight": "", "height": "", "fat_pct": "", "muscle_pct": "",
            "chest": "", "waist": "", "hips": "", "notes": ""
        }
        if self.measurement_id:
            from database import get_db
            conn = get_db()
            c = conn.cursor()
            c.execute("""SELECT weight, height, fat_pct, muscle_pct, chest, waist, hips, notes 
                         FROM member_measurements WHERE id=?""", (self.measurement_id,))
            row = c.fetchone()
            if row:
                self.data = {
                    "weight": str(row["weight"]) if row["weight"] is not None else "",
                    "height": str(row["height"]) if row["height"] is not None else "",
                    "fat_pct": str(row["fat_pct"]) if row["fat_pct"] is not None else "",
                    "muscle_pct": str(row["muscle_pct"]) if row["muscle_pct"] is not None else "",
                    "chest": str(row["chest"]) if row["chest"] is not None else "",
                    "waist": str(row["waist"]) if row["waist"] is not None else "",
                    "hips": str(row["hips"]) if row["hips"] is not None else "",
                    "notes": row["notes"] or ""
                }

    def _build_ui(self):
        title_text = "✏  تعديل القياس المحدد" if self.measurement_id else "➕  إضافة قياس جديد"
        ctk.CTkLabel(self, text=title_text, font=FA_XL, text_color=GOLD).pack(pady=(20, 10))

        form = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
        form.pack(fill="both", expand=True, padx=20, pady=10)

        def add_field(label, val):
            fr = ctk.CTkFrame(form, fg_color="transparent")
            fr.pack(fill="x", padx=16, pady=6)
            ctk.CTkLabel(fr, text=label, font=FA, text_color=TEXT_DIM, width=120, anchor="e").pack(side="right")
            e = ctk.CTkEntry(fr, font=FA, fg_color=BG_PANEL, border_color=BORDER,
                             text_color="#fff", justify="right", height=34)
            if val:
                e.insert(0, val)
            e.pack(side="right", fill="x", expand=True, padx=(0, 10))
            return e

        self.e_weight = add_field("الوزن (كجم) *", self.data["weight"])
        self.e_height = add_field("الطول (سم)", self.data["height"])
        self.e_fat    = add_field("نسبة الدهون %", self.data["fat_pct"])
        self.e_muscle = add_field("نسبة العضل %", self.data["muscle_pct"])
        self.e_chest  = add_field("مقاس الصدر (سم)", self.data["chest"])
        self.e_waist  = add_field("مقاس الخصر (سم)", self.data["waist"])
        self.e_hips   = add_field("مقاس الأرداف (سم)", self.data["hips"])
        self.e_notes  = add_field("ملاحظات", self.data["notes"])

        # Buttons
        btn_fr = ctk.CTkFrame(self, fg_color="transparent")
        btn_fr.pack(fill="x", padx=20, pady=16)

        ctk.CTkButton(btn_fr, text="💾 حفظ القياس", font=FA,
                      fg_color=NEON_DIM, hover_color="#256b0a", text_color="#000",
                      corner_radius=8, height=40,
                      command=self._save).pack(side="right", fill="x", expand=True, padx=(5, 0))

        ctk.CTkButton(btn_fr, text="❌ إلغاء", font=FA,
                      fg_color="transparent", hover_color=BG_CARD, text_color=TEXT_DIM,
                      border_width=1, border_color=BORDER,
                      corner_radius=8, height=40,
                      command=self.destroy).pack(side="right", fill="x", expand=True, padx=(0, 5))

    def _save(self):
        def _get(e):
            val = e.get().strip()
            return float(val) if val else None

        try:
            wt = _get(self.e_weight)
            ht = _get(self.e_height)
            fat = _get(self.e_fat)
            mus = _get(self.e_muscle)
            chest = _get(self.e_chest)
            waist = _get(self.e_waist)
            hips = _get(self.e_hips)
        except ValueError:
            messagebox.showerror("خطأ", "القيم المقاسة يجب أن تكون أرقاماً!", parent=self)
            return

        if wt is None:
            messagebox.showerror("خطأ", "الوزن مطلوب لتسجيل القياس!", parent=self)
            return

        notes = self.e_notes.get().strip()

        from database import get_db
        conn = get_db()
        c = conn.cursor()
        try:
            if self.measurement_id:
                c.execute("""UPDATE member_measurements 
                             SET weight=?, height=?, fat_pct=?, muscle_pct=?, chest=?, waist=?, hips=?, notes=?
                             WHERE id=?""", (wt, ht, fat, mus, chest, waist, hips, notes, self.measurement_id))
            else:
                c.execute("""INSERT INTO member_measurements 
                             (member_id, recorded_at, weight, height, fat_pct, muscle_pct, chest, waist, hips, notes)
                             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", 
                          (self.member_id, datetime.now().strftime("%Y-%m-%d %H:%M"), wt, ht, fat, mus, chest, waist, hips, notes))
            conn.commit()
            messagebox.showinfo("تم", "تم حفظ القياسات بنجاح!", parent=self)
            if self.on_save:
                self.on_save()
            self.destroy()
        except Exception as e:
            messagebox.showerror("خطأ", f"تعذر حفظ القياسات:\n{e}", parent=self)