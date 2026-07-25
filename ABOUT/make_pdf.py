import os
import sys
from playwright.sync_api import sync_playwright

html_path = r"c:\Users\vip\Desktop\gym_manager_v4\ABOUT\Venom_System_Brochure.html"
pdf_path = r"c:\Users\vip\Desktop\gym_manager_v4\ABOUT\Venom_System_Brochure.pdf"

print("Starting Playwright PDF conversion...")

try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        
        # We need the absolute file URI
        file_uri = f"file:///{html_path.replace(chr(92), '/')}"
        
        print(f"Loading page: {file_uri}")
        # Wait for network idle to ensure fonts/images load
        page.goto(file_uri, wait_until="networkidle")
        
        # Also wait an extra bit for local rendering
        page.wait_for_timeout(2000)
        
        page.emulate_media(media="print")
        
        print("Saving PDF...")
        page.pdf(
            path=pdf_path,
            format="A4",
            print_background=True,
            margin={"top": "0", "right": "0", "bottom": "0", "left": "0"}
        )
        
        browser.close()
        print("PDF created successfully!")
        sys.exit(0)
except Exception as e:
    print(f"Error during PDF conversion: {e}")
    sys.exit(1)
