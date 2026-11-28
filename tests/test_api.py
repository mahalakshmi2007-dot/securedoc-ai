"""
API integration tests (Flask test client).

NOTE: these run against the TEST-ONLY SQLite stand-in (tests/sqlite_standin.py)
because no MySQL server is available in the build environment. They verify
the API, file handling and SQL statements, not MySQL-specific behaviour.
"""
import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import database  # noqa: E402
import sqlite_standin  # noqa: E402
from config import Config  # noqa: E402

SAMPLES = os.path.join(ROOT, "sample_documents")


class APITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        Config.UPLOAD_FOLDER = os.path.join(cls.tmp, "uploads")
        Config.PROCESSED_FOLDER = os.path.join(cls.tmp, "processed")
        database.connection_factory = sqlite_standin.make_factory(os.path.join(cls.tmp, "test.db"))
        import app as app_module
        cls.app_module = app_module
        cls.client = app_module.create_app().test_client()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # helpers
    def upload(self, name, data=None):
        if data is None:
            with open(os.path.join(SAMPLES, name), "rb") as fh:
                data = fh.read()
        return self.client.post("/api/upload", data={"file": (io.BytesIO(data), name)},
                                content_type="multipart/form-data")

    def full_pipeline(self, name):
        r = self.upload(name)
        self.assertEqual(r.status_code, 201, r.get_json())
        doc_id = r.get_json()["data"]["document_id"]
        det = self.client.post("/api/detect", json={"document_id": doc_id})
        mask = self.client.post("/api/mask", json={"document_id": doc_id})
        return doc_id, det, mask

    # ---- tests
    def test_01_txt_pipeline(self):
        doc_id, det, mask = self.full_pipeline("sample_government_form.txt")
        self.assertEqual(det.status_code, 200)
        d = det.get_json()["data"]
        self.assertEqual(d["total"], 13)
        self.assertEqual(d["by_category"], {"MOBILE": 3, "EMAIL": 2, "AADHAAR": 2, "PAN": 2, "PIN": 2, "DOB": 2})
        self.assertNotIn("value", d["detections"][0])  # originals not returned by /detect
        self.assertEqual(mask.status_code, 200)

        dl = self.client.get(f"/api/download/{doc_id}")
        self.assertEqual(dl.status_code, 200)
        self.assertIn("attachment", dl.headers["Content-Disposition"])
        body = dl.data.decode()
        for secret in ["9876543210", "test.citizen@example.com", "2345 6789 0123", "ABCPE1234F", "600040", "15/08/1990"]:
            self.assertNotIn(secret, body)
        self.assertIn("XXXXXXX210", body)
        dl.close()

        # original preserved unchanged
        stored = os.listdir(Config.UPLOAD_FOLDER)
        originals = []
        for f in stored:
            if f.endswith(".txt"):
                with open(os.path.join(Config.UPLOAD_FOLDER, f), encoding="utf-8") as fh:
                    originals.append(fh.read())
        self.assertTrue(any("9876543210" in o for o in originals))

    def test_02_pdf_pipeline(self):
        doc_id, det, mask = self.full_pipeline("sample_certificate.pdf")
        self.assertEqual(det.get_json()["data"]["total"], 10)
        self.assertEqual(mask.status_code, 200)
        self.assertIn("layout", mask.get_json()["data"]["note"])
        dl = self.client.get(f"/api/download/{doc_id}")
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.mimetype, "application/pdf")
        self.assertTrue(dl.data.startswith(b"%PDF-"))
        dl.close()

    def test_03_database_has_no_original_values(self):
        doc_id, _, _ = self.full_pipeline("sample_government_form.txt")
        with database.get_cursor() as cur:
            cur.execute("SELECT * FROM documents WHERE id = %s", (doc_id,))
            doc = cur.fetchone()
            cur.execute("SELECT * FROM detection_results WHERE document_id = %s", (doc_id,))
            rows = cur.fetchall()
        dump = repr(doc) + repr(rows)
        for secret in ["9876543210", "test.citizen@example.com", "2345 6789 0123", "ABCPE1234F"]:
            self.assertNotIn(secret, dump)
        self.assertEqual(doc["status"], "masked")
        self.assertEqual(doc["total_pii"], 13)
        self.assertEqual(len(rows), 13)

    def test_04_document_detail_and_list(self):
        doc_id, _, _ = self.full_pipeline("sample_certificate.pdf")
        r = self.client.get(f"/api/documents/{doc_id}?include_preview=1")
        self.assertEqual(r.status_code, 200)
        d = r.get_json()["data"]
        self.assertTrue(d["downloadable"])
        self.assertNotIn("stored_filename", d)
        self.assertEqual(len(d["preview"]["spans"]), 10)
        self.assertNotIn("9988776655", d["preview"]["masked_text"])
        lst = self.client.get("/api/documents").get_json()["data"]
        self.assertTrue(any(x["id"] == doc_id for x in lst))

    def test_05_invalid_uploads(self):
        expectations = {"invalid_fake.pdf": 415, "invalid_type.csv": 415, "invalid_binary.txt": 415, "sample_empty.txt": 400}
        for name, status in expectations.items():
            r = self.upload(name)
            self.assertEqual(r.status_code, status, name)
            self.assertFalse(r.get_json()["success"])
        r = self.client.post("/api/upload", data={}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)

    def test_06_oversize_upload(self):
        r = self.upload("big.txt", b"a" * (Config.MAX_CONTENT_LENGTH + 10))
        self.assertEqual(r.status_code, 413)

    def test_07_empty_and_scanned(self):
        for name in ["sample_whitespace_only.txt", "sample_scanned_no_text.pdf"]:
            doc_id, det, mask = self.full_pipeline(name)
            self.assertEqual(det.status_code, 200)
            self.assertEqual(det.get_json()["data"]["status"], "no_text")
            self.assertEqual(mask.status_code, 422)
            self.assertEqual(self.client.get(f"/api/download/{doc_id}").status_code, 409)

    def test_08_no_pii_document(self):
        doc_id, det, mask = self.full_pipeline("sample_no_pii.txt")
        self.assertEqual(det.get_json()["data"]["total"], 0)
        self.assertEqual(mask.status_code, 200)

    def test_09_bad_ids(self):
        self.assertEqual(self.client.post("/api/detect", json={"document_id": 99999}).status_code, 404)
        self.assertEqual(self.client.post("/api/detect", json={"document_id": "abc"}).status_code, 400)
        self.assertEqual(self.client.post("/api/mask", json={}).status_code, 400)
        self.assertEqual(self.client.get("/api/documents/99999").status_code, 404)
        self.assertEqual(self.client.get("/api/download/99999").status_code, 404)

    def test_10_download_before_mask(self):
        r = self.upload("sample_government_form.txt")
        doc_id = r.get_json()["data"]["document_id"]
        self.assertEqual(self.client.get(f"/api/download/{doc_id}").status_code, 409)

    def test_11_dashboard(self):
        d = self.client.get("/api/dashboard").get_json()["data"]
        for key in ["total_documents", "total_pii", "masked_documents", "by_category", "daily", "recent"]:
            self.assertIn(key, d)
        self.assertGreaterEqual(d["total_documents"], 1)
        self.assertEqual(sum(d["by_category"].values()), d["total_pii"])

    def test_12_pages_render(self):
        for path in ["/", "/dashboard", "/upload", "/result", "/result/1", "/history", "/about"]:
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertIn(b"SecureDoc", r.data)
        self.assertEqual(self.client.get("/nope").status_code, 404)

    def test_13_security_headers(self):
        r = self.client.get("/api/dashboard")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])

    def test_14_db_unavailable_returns_503(self):
        original = database.connection_factory

        def broken():
            raise database.DatabaseUnavailable("simulated outage")
        database.connection_factory = broken
        try:
            r = self.client.get("/api/documents")
            self.assertEqual(r.status_code, 503)
            self.assertEqual(self.client.get("/api/health").status_code, 503)
        finally:
            database.connection_factory = original


if __name__ == "__main__":
    unittest.main(verbosity=2)
