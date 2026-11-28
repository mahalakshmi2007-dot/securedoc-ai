"""Unit tests: detection engine, masking rules, file processing (no database)."""
import io
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from werkzeug.datastructures import FileStorage  # noqa: E402

from detector import detect_pii, summarize, verhoeff_valid  # noqa: E402
from document_processor import (DocumentError, extract_text, safe_join,  # noqa: E402
                                validate_and_save, write_masked_pdf)
from masker import mask_text, mask_value  # noqa: E402

SAMPLES = os.path.join(ROOT, "sample_documents")


def cats(text):
    return [(d["category"], d["value"]) for d in detect_pii(text)]


class TestMobile(unittest.TestCase):
    def test_plain_10_digit(self):
        self.assertIn(("MOBILE", "9876543210"), cats("Call 9876543210 now"))

    def test_prefixed_and_spaced(self):
        self.assertIn(("MOBILE", "+91 98765 43210"), cats("Mob: +91 98765 43210"))
        self.assertIn(("MOBILE", "+91-8877665544"), cats("Contact: +91-8877665544"))
        self.assertIn(("MOBILE", "09123456789"), cats("Tel 09123456789"))

    def test_rejects_invalid_start_and_length(self):
        self.assertEqual(cats("Ext 5123456789"), [])          # starts with 5
        self.assertEqual(cats("Serial 98765432101234"), [])   # 14 digits
        self.assertEqual(cats("Ref 987654321"), [])           # 9 digits


class TestEmail(unittest.TestCase):
    def test_emails(self):
        self.assertIn(("EMAIL", "example@gmail.com"), cats("mail example@gmail.com."))
        self.assertIn(("EMAIL", "guardian.test@example.co.in"), cats("x guardian.test@example.co.in y"))

    def test_not_email(self):
        self.assertEqual(cats("user at example dot com"), [])


class TestAadhaar(unittest.TestCase):
    def test_formats(self):
        for v in ["2345 6789 0123", "4567-8901-2345", "345678901234"]:
            self.assertIn(("AADHAAR", v), cats(f"Aadhaar: {v}"), v)

    def test_mixed_separators_rejected(self):
        self.assertNotIn("AADHAAR", [c for c, _ in cats("No 2345-6789 0123")])

    def test_confidence_rules(self):
        low = detect_pii("123456789012")[0]
        self.assertEqual(low["confidence"], "low")  # starts with 1

    def test_verhoeff(self):
        # Construct a Verhoeff-valid number by searching the last digit
        base = "23456789012"
        valid = next(base + str(d) for d in range(10) if verhoeff_valid(base + str(d)))
        self.assertTrue(verhoeff_valid(valid))
        self.assertEqual(detect_pii(valid)[0]["confidence"], "high")


class TestPAN(unittest.TestCase):
    def test_pan(self):
        self.assertIn(("PAN", "ABCDE1234F"), cats("PAN ABCDE1234F"))
        self.assertEqual(detect_pii("ABCPE1234F")[0]["confidence"], "high")
        self.assertEqual(detect_pii("ABCDE1234F")[0]["confidence"], "medium")

    def test_not_pan(self):
        self.assertEqual(cats("Code ABCD12345 and abcde1234f"), [])


class TestPIN(unittest.TestCase):
    def test_with_context(self):
        self.assertIn(("PIN", "600028"), cats("PIN Code: 600028"))
        self.assertIn(("PIN", "641001"), cats("Coimbatore, 641001"))
        self.assertIn(("PIN", "625001"), cats("Madurai-625001"))

    def test_without_context_ignored(self):
        self.assertEqual(cats("Invoice amount 560034 rupees"), [])
        self.assertEqual(cats("PIN 012345"), [])  # PIN codes don't start with 0


class TestDOB(unittest.TestCase):
    def test_formats(self):
        for v in ["15/08/1990", "15-08-1990", "15.08.1990", "1990-08-15", "15 August 1990",
                  "15-Aug-1990", "3rd March 1985", "August 15, 1990"]:
            self.assertIn(("DOB", v), cats(f"Date of Birth: {v}"), v)

    def test_requires_birth_context(self):
        self.assertEqual(cats("Meeting date 15/08/2026"), [])
        self.assertEqual(cats("DOB: 15/08/1990 Issued on 01/01/2020"), [("DOB", "15/08/1990")])

    def test_invalid_dates(self):
        self.assertEqual(cats("DOB: 31/02/1990"), [])
        self.assertEqual(cats("DOB: 01/01/2999"), [])  # future


class TestMasking(unittest.TestCase):
    def test_spec_examples(self):
        self.assertEqual(mask_value("MOBILE", "9876543210"), "XXXXXXX210")
        self.assertEqual(mask_value("EMAIL", "example@gmail.com"), "e******@gmail.com")
        self.assertEqual(mask_value("AADHAAR", "123456789012"), "XXXX XXXX 9012")
        self.assertEqual(mask_value("PAN", "ABCDE1234F"), "XXXXX1234X")

    def test_other_rules(self):
        self.assertEqual(mask_value("MOBILE", "+91 98765 43210"), "+91 XXXXXXX210")
        self.assertEqual(mask_value("MOBILE", "09123456789"), "0XXXXXXX789")
        self.assertEqual(mask_value("AADHAAR", "2345-6789-0123"), "XXXX XXXX 0123")
        self.assertEqual(mask_value("PIN", "600028"), "60XXXX")
        self.assertEqual(mask_value("DOB", "15 August 1990"), "XX XXXXXX XXXX")

    def test_mask_text_no_leak(self):
        with open(os.path.join(SAMPLES, "sample_government_form.txt"), encoding="utf-8") as fh:
            text = fh.read()
        dets = detect_pii(text)
        masked, enriched = mask_text(text, dets)
        for d in dets:
            self.assertNotIn(d["value"], masked, d["category"])
        self.assertEqual(len(enriched), len(dets))
        self.assertIn("Application No: APP/2026/48213", masked)  # non-PII untouched

    def test_summary_counts(self):
        s = summarize(detect_pii("9876543210 a@b.co 9876543211"))
        self.assertEqual(s["total"], 3)
        self.assertEqual(s["by_category"]["MOBILE"], 2)
        self.assertEqual(s["by_category"]["PAN"], 0)


class TestProcessor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def _fs(self, name, data):
        return FileStorage(stream=io.BytesIO(data), filename=name)

    def test_valid_save_uses_random_name(self):
        orig, stored, ext, size = validate_and_save(self._fs("../../etc/passwd.txt", b"hello"), self.tmp, {"pdf", "txt"}, 1024)
        self.assertEqual(orig, "etc_passwd.txt")
        self.assertNotIn("/", stored)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, stored)))

    def test_rejections(self):
        cases = [("a.exe", b"MZ", 415), ("a.pdf", b"not a pdf", 415), ("a.txt", b"", 400),
                 ("a.txt", b"x" * 2048, 413), ("a.txt", b"ab\x00\x00cd", 415), ("noext", b"x", 415)]
        for name, data, status in cases:
            with self.assertRaises(DocumentError) as cm:
                validate_and_save(self._fs(name, data), self.tmp, {"pdf", "txt"}, 1024)
            self.assertEqual(cm.exception.status, status, name)

    def test_safe_join_blocks_traversal(self):
        for bad in ["../x", "a/b", "", ".."]:
            with self.assertRaises(DocumentError):
                safe_join(self.tmp, bad)

    def test_pdf_extraction_and_output(self):
        text, pages = extract_text(os.path.join(SAMPLES, "sample_certificate.pdf"), "pdf")
        self.assertEqual(pages, 2)
        self.assertIn("9988776655", text)
        out = os.path.join(self.tmp, "m.pdf")
        masked, _ = mask_text(text, detect_pii(text))
        write_masked_pdf(masked, out, "sample_certificate.pdf")
        t2, _ = extract_text(out, "pdf")
        self.assertIn("XXXXXXX655", t2)
        self.assertNotIn("9988776655", t2)

    def test_scanned_pdf_has_no_text(self):
        text, _ = extract_text(os.path.join(SAMPLES, "sample_scanned_no_text.pdf"), "pdf")
        self.assertEqual(text.strip(), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
