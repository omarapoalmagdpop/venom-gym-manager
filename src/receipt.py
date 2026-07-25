"""
receipt.py — إدارة وطباعة الإيصالات الحرارية (Thermal Receipts) للمشتركين والـ POS.
يدعم تنسيق 80mm و 58mm وتوليد ملفات HTML للطباعة.
"""
import os
import tempfile
import webbrowser
from datetime import datetime
from database import get_setting, set_setting
from auth import get_gym_info

class ReceiptPrinter:
    @staticmethod
    def get_settings():
        """تحميل إعدادات الطابعة من قاعدة البيانات"""
        return {
            "printer_name": get_setting("receipt_printer_name", ""),
            "paper_width": get_setting("receipt_paper_width", "80mm"),
            "print_auto": get_setting("receipt_print_auto", "0") == "1"
        }

    @staticmethod
    def save_settings(printer_name: str, paper_width: str, print_auto: bool):
        """حفظ إعدادات الطابعة في قاعدة البيانات"""
        set_setting("receipt_printer_name", printer_name)
        set_setting("receipt_paper_width", paper_width)
        set_setting("receipt_print_auto", "1" if print_auto else "0")

    @classmethod
    def generate_html_receipt(cls, data: dict) -> str:
        """توليد كود HTML للإيصال بناءً على البيانات المرسلة"""
        settings = cls.get_settings()
        width_css = "300px" if settings["paper_width"] == "80mm" else "220px"
        font_size = "12px" if settings["paper_width"] == "80mm" else "10px"
        
        gym_info = get_gym_info()
        gym_name = gym_info.get("gym_name", "Venom Gym")
        gym_phone = gym_info.get("gym_phone", "—")
        gym_address = gym_info.get("gym_address", "—")
        
        date_str = data.get("date", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        receipt_no = data.get("receipt_no", datetime.now().strftime("%y%m%d%H%M%S"))
        title = data.get("title", "إيصال دفع")
        member_name = data.get("member_name")
        member_id = data.get("member_id")
        card_code = data.get("card_code")
        
        # Details rows (table)
        details = data.get("details", [])
        details_html = ""
        for item in details:
            details_html += f"""
            <tr>
                <td style="padding: 4px 0; text-align: right;">{item['label']}</td>
                <td style="padding: 4px 0; text-align: left; font-weight: bold;">{item['value']}</td>
            </tr>
            """
            
        # Items table for POS if any
        items = data.get("items", [])
        items_html = ""
        if items:
            items_html = """
            <table style="width: 100%; border-collapse: collapse; margin-top: 10px; border-bottom: 1px dashed #000;">
                <thead>
                    <tr style="border-bottom: 1px dashed #000;">
                        <th style="text-align: right; padding-bottom: 4px;">المنتج</th>
                        <th style="text-align: center; padding-bottom: 4px;">الكمية</th>
                        <th style="text-align: left; padding-bottom: 4px;">الإجمالي</th>
                    </tr>
                </thead>
                <tbody>
            """
            for itm in items:
                items_html += f"""
                <tr>
                    <td style="padding: 4px 0; text-align: right;">{itm['name']}</td>
                    <td style="padding: 4px 0; text-align: center;">{itm['qty']}</td>
                    <td style="padding: 4px 0; text-align: left;">{itm['total']:.0f}</td>
                </tr>
                """
            items_html += "</tbody></table>"

        html_content = f"""
        <!DOCTYPE html>
        <html dir="rtl" lang="ar">
        <head>
            <meta charset="UTF-8">
            <title>Receipt {receipt_no}</title>
            <style>
                @media print {{
                    body {{ margin: 0; padding: 0; }}
                    #print-btn {{ display: none; }}
                }}
                body {{
                    font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                    width: {width_css};
                    margin: 0 auto;
                    padding: 10px;
                    font-size: {font_size};
                    color: #000;
                    background-color: #fff;
                }}
                .center {{ text-align: center; }}
                .gym-title {{ font-size: 1.4em; font-weight: bold; margin-bottom: 2px; }}
                .receipt-title {{ font-size: 1.1em; font-weight: bold; border-top: 1px dashed #000; border-bottom: 1px dashed #000; padding: 4px 0; margin: 10px 0; }}
                .footer {{ border-top: 1px dashed #000; padding-top: 8px; margin-top: 15px; font-size: 0.9em; }}
                table.info-table {{ width: 100%; margin-top: 8px; }}
                .btn {{
                    display: block;
                    width: 100%;
                    padding: 8px;
                    background-color: #007bff;
                    color: white;
                    border: none;
                    border-radius: 4px;
                    text-align: center;
                    cursor: pointer;
                    margin-bottom: 15px;
                    font-weight: bold;
                }}
            </style>
        </head>
        <body>
            <button id="print-btn" class="btn" onclick="window.print()">🖨 طباعة الإيصال</button>
            
            <div class="center">
                <div class="gym-title">{gym_name}</div>
                <div>{gym_address}</div>
                <div>الهاتف: {gym_phone}</div>
                <div class="receipt-title">{title}</div>
            </div>
            
            <table class="info-table">
                <tr>
                    <td style="text-align: right; color: #555;">رقم الإيصال:</td>
                    <td style="text-align: left;">{receipt_no}</td>
                </tr>
                <tr>
                    <td style="text-align: right; color: #555;">التاريخ:</td>
                    <td style="text-align: left;">{date_str}</td>
                </tr>
                {f'''<tr>
                    <td style="text-align: right; color: #555;">المشترك:</td>
                    <td style="text-align: left; font-weight: bold;">{member_name} (#{member_id})</td>
                </tr>''' if member_name else ''}
                {f'''<tr>
                    <td style="text-align: right; color: #555;">كود الكارت:</td>
                    <td style="text-align: left;">{card_code}</td>
                </tr>''' if card_code else ''}
            </table>
            
            {items_html}
            
            <table class="info-table" style="margin-top: 10px; border-top: 1px dashed #000; padding-top: 6px;">
                {details_html}
            </table>
            
            <div class="center footer">
                <strong>شكراً لزيارتكم 💪 Venom System</strong>
                <div style="font-size: 0.8em; color: #666; margin-top: 4px;">Powered by Venom System v4.0</div>
            </div>
            
            <script>
                // Auto print if configured or in headless environment
                window.onload = function() {{
                    const urlParams = new URLSearchParams(window.location.search);
                    if (urlParams.get('autoprint') === '1') {{
                        window.print();
                        // Close window after printing if opened as popup
                        setTimeout(function() {{ window.close(); }}, 2000);
                    }}
                }}
            </script>
        </body>
        </html>
        """
        return html_content

    @classmethod
    def print_receipt(cls, data: dict, force_show: bool = False):
        """تجهيز الإيصال وطباعته أو عرضه للمستخدم"""
        settings = cls.get_settings()
        html = cls.generate_html_receipt(data)
        
        # Save html to temporary file
        fd, path = tempfile.mkstemp(suffix=".html", prefix="venom_receipt_")
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(html)
            
        auto = settings["print_auto"]
        
        if auto and not force_show:
            # Try to print silently using browser parameters
            # On windows, startfile 'print' will print to default printer
            # But standard way to let user review is to open it
            url = f"file:///{path.replace(chr(92), '/')}?autoprint=1"
            webbrowser.open(url)
        else:
            url = f"file:///{path.replace(chr(92), '/')}"
            webbrowser.open(url)
            
        return path
