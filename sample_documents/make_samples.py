"""
Generates DUMMY sample documents for testing SecureDoc AI.

Every name, number, e-mail and address here is fictitious and made up for
testing. No real Aadhaar, PAN or personal data is used.

Run:  python sample_documents/make_samples.py
"""
import os

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HERE = os.path.dirname(os.path.abspath(__file__))

FORM_TEXT = """GOVERNMENT OF SAMPLE STATE - DEPARTMENT OF REVENUE (DUMMY DOCUMENT)
Application for Income Certificate          Application No: APP/2026/48213

Applicant Name : Test Citizen One
Father's Name  : Test Parent
Date of Birth  : 15/08/1990
Mobile Number  : 9876543210
Alternate No.  : +91 91234 56789
Email          : test.citizen@example.com
Aadhaar No.    : 2345 6789 0123
PAN            : ABCPE1234F
Address        : 12, Sample Street, Anna Nagar, Chennai - 600040
Office Address : Block B, Demo Complex, Coimbatore, 641001

Declaration: I declare that the information given above is true.
Fee paid: Rs. 125000 vide receipt 482913 dated 01/02/2026.
Issued on 05/02/2026 by the Tahsildar (dummy).

Contact for queries: helpdesk@example.org or 0 9123456780
Co-applicant DOB: 3rd March 1985, Aadhaar 345678901234, PAN ABCDE1234F
"""

NO_PII_TEXT = """Circular No. 17/2026 (DUMMY)
Subject: Office timings during the festival week.
All sections will function from 10:00 to 17:00. Invoice 600123 and
reference 482913 are attached for accounts. Budget: Rs. 450000.
Issued on 10/11/2026.
"""

FALSE_POSITIVE_TEXT = """Numbers that should NOT be flagged (DUMMY):
Invoice amount 560034 rupees.            (6 digits without address context)
Order ref 1234567                         (7 digits)
Serial 98765432101234                     (14 digits - too long)
Meeting date 15/08/2026                   (date without birth context)
Phone extension 5123456789                (starts with 5 - not a mobile)
Code ABCD12345                            (not PAN format)
"""


def write_txt(name, text):
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as fh:
        fh.write(text)


def write_pdf(name, lines_per_page):
    c = canvas.Canvas(os.path.join(HERE, name), pagesize=A4)
    w, h = A4
    for lines in lines_per_page:
        y = h - 60
        c.setFont("Helvetica-Bold", 13)
        c.drawString(50, y, lines[0])
        c.setFont("Helvetica", 10.5)
        for line in lines[1:]:
            y -= 18
            c.drawString(50, y, line)
        c.showPage()
    c.save()


def main():
    write_txt("sample_government_form.txt", FORM_TEXT)
    write_txt("sample_no_pii.txt", NO_PII_TEXT)
    write_txt("sample_false_positive_check.txt", FALSE_POSITIVE_TEXT)
    write_txt("sample_whitespace_only.txt", "   \n\n   \t \n")
    open(os.path.join(HERE, "sample_empty.txt"), "wb").close()  # 0 bytes

    page1 = ["BIRTH-CUM-RESIDENCE VERIFICATION (DUMMY)",
             "Certificate No: CERT-2026-0045",
             "Name: Test Resident Two",
             "DOB: 1992-11-23",
             "Phone: 9988776655",
             "E-mail: resident.two@example.in",
             "Aadhaar: 4567-8901-2345",
             "PAN: BXYPK4321L",
             "PIN Code: 560001"]
    page2 = ["PAGE 2 - GUARDIAN DETAILS (DUMMY)",
             "Guardian: Test Guardian",
             "Born on August 15, 1965",
             "Contact: +91-8877665544",
             "Mail: guardian.test@example.co.in",
             "Address: 7 Demo Road, Madurai-625001",
             "Verified on 12/03/2026 (not a DOB)"]
    write_pdf("sample_certificate.pdf", [page1, page2])

    # Image-only style PDF: shapes but no text layer (simulates a scan)
    c = canvas.Canvas(os.path.join(HERE, "sample_scanned_no_text.pdf"), pagesize=A4)
    c.setFillGray(0.85)
    for i in range(8):
        c.rect(60, 700 - i * 40, 400, 18, fill=1, stroke=0)
    c.showPage()
    c.save()

    # Invalid uploads
    write_txt("invalid_fake.pdf", "This is plain text pretending to be a PDF.")
    write_txt("invalid_type.csv", "name,phone\nTest,9876543210\n")
    with open(os.path.join(HERE, "invalid_binary.txt"), "wb") as fh:
        fh.write(b"MZ\x90\x00\x03\x00\x00\x00binary\x00\x00data")
    print("Sample documents written to", HERE)


if __name__ == "__main__":
    main()
