"""
Drives the running app in a real browser (Playwright/Chromium), exercising
the UI end-to-end and saving screenshots to docs/screenshots/.

Start the server first (e.g. tests/run_demo_without_mysql.py 5050), then:
    python tests/capture_screenshots.py http://127.0.0.1:5050
"""
import os
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "sample_documents")
OUT = os.path.join(ROOT, "docs", "screenshots")
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5050"
os.makedirs(OUT, exist_ok=True)

console_errors = []


def upload_via_ui(page, filename):
    page.goto(f"{BASE}/upload")
    page.set_input_files("#fileInput", os.path.join(SAMPLES, filename))
    page.click("#processBtn")
    page.wait_for_selector("#resultSummary:not(.hidden), #uploadError:not(.hidden)", timeout=20000)


with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
    page = ctx.new_page()
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: console_errors.append(str(e)))

    # 1. Upload TXT through the UI
    upload_via_ui(page, "sample_government_form.txt")
    page.screenshot(path=os.path.join(OUT, "02_upload_success.png"), full_page=True)
    txt_result = page.get_attribute("#rsView", "href")

    # 2. More documents for realistic statistics
    for f in ["sample_certificate.pdf", "sample_no_pii.txt", "sample_scanned_no_text.pdf"]:
        upload_via_ui(page, f)

    # 3. Invalid upload error message (client + server side)
    page.goto(f"{BASE}/upload")
    page.set_input_files("#fileInput", os.path.join(SAMPLES, "invalid_type.csv"))
    page.wait_for_selector("#uploadError:not(.hidden)")
    page.screenshot(path=os.path.join(OUT, "03_upload_invalid_type.png"))
    page.set_input_files("#fileInput", os.path.join(SAMPLES, "invalid_fake.pdf"))
    page.click("#processBtn")
    page.wait_for_selector("#steps li.error")
    page.screenshot(path=os.path.join(OUT, "04_upload_fake_pdf_rejected.png"))

    # 4. Dashboard
    page.goto(f"{BASE}/dashboard")
    page.wait_for_selector("#categoryChart svg")
    page.wait_for_timeout(400)
    page.screenshot(path=os.path.join(OUT, "01_dashboard.png"), full_page=True)

    # 5. Results (TXT) and PDF
    page.goto(f"{BASE}{txt_result}")
    page.wait_for_selector("#originalPreview mark")
    page.screenshot(path=os.path.join(OUT, "05_results_txt.png"), full_page=True)
    page.goto(f"{BASE}/result/2")
    page.wait_for_selector("#originalPreview mark")
    page.screenshot(path=os.path.join(OUT, "06_results_pdf.png"), full_page=True)

    # 6. Download via the UI button
    page.goto(f"{BASE}{txt_result}")
    page.wait_for_selector("#downloadBtn:not(.disabled)")
    with page.expect_download() as dl_info:
        page.click("#downloadBtn")
    dl = dl_info.value
    saved = os.path.join(OUT, "..", dl.suggested_filename)
    dl.save_as(saved)
    print("Downloaded via UI:", dl.suggested_filename)

    # 7. History, About
    page.goto(f"{BASE}/history")
    page.wait_for_selector("#historyBody .badge")
    page.screenshot(path=os.path.join(OUT, "07_history.png"), full_page=True)
    page.goto(f"{BASE}/about")
    page.screenshot(path=os.path.join(OUT, "08_about.png"), full_page=True)

    # 8. Mobile layout
    m = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True)
    mp = m.new_page()
    mp.goto(f"{BASE}/dashboard")
    mp.wait_for_selector("#categoryChart svg")
    mp.screenshot(path=os.path.join(OUT, "09_mobile_dashboard.png"), full_page=True)
    mp.click("#menuBtn")
    mp.wait_for_timeout(300)
    mp.screenshot(path=os.path.join(OUT, "10_mobile_menu.png"))
    browser.close()

print("Console errors:", console_errors or "none")
print("Screenshots saved to", OUT)
