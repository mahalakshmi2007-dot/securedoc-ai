# SecureDoc AI – Test Report

**Date:** 28 Nov 2026 · **Python:** 3.13.18 · **Flask:** 3.1.3 · **pandas:** 3.0.5 · **pdfplumber:** 0.11.10 · **ReportLab:** 5.0.1
**Command:** `python -m unittest -v tests.test_detection_masking tests.test_api`
**Result:** **39 tests run, 39 passed, 0 failed** (full log: `docs/test_output.txt`)

## Environment limitation (read first)

The build environment had **no MySQL server and no PyMySQL driver**, and package installation was blocked.
So:

- **Verified against real code paths:** detection, masking, file validation, PDF/TXT extraction, masked file
  generation, all Flask endpoints, HTTP status codes, downloads, page rendering and the frontend (in Chromium).
- **Verified with a test-only stand-in:** database inserts and reads ran through `tests/sqlite_standin.py`
  (SQLite that copies the PyMySQL methods the app uses, with `%s` placeholders). This checks the SQL statements and data flow,
  **not** MySQL-specific behaviour.
- **Not verified here:** `schema.sql` was **not executed on a real MySQL server** (ENUM types,
  `ON UPDATE CURRENT_TIMESTAMP`, InnoDB foreign keys, PyMySQL connection). Run steps 2–4 of the README and
  `python database.py` to confirm on your machine.
- **Real-app behaviour without MySQL (verified):** `python app.py` with no database → `/api/health`,
  `/api/documents` and `/api/upload` return **HTTP 503** with a clear message, the upload leaves no orphan file, and the UI
  shows "Database offline" (`docs/screenshots/00_real_app_mysql_unavailable.png`).

## 1. Detection (unit tests, `tests/test_detection_masking.py`)

| Test | What it checks | Result |
|---|---|---|
| Mobile – plain / prefixed / spaced | `9876543210`, `+91 98765 43210`, `+91-8877665544`, `09123456789` detected | Pass |
| Mobile – rejects | starts with 5, 14 digits, 9 digits not detected | Pass |
| Email – valid / invalid | `example@gmail.com`, `guardian.test@example.co.in`; "user at example dot com" ignored | Pass |
| Aadhaar – formats | `2345 6789 0123`, `4567-8901-2345`, `345678901234` | Pass |
| Aadhaar – mixed separators | `2345-6789 0123` rejected | Pass |
| Aadhaar – confidence | starts with 1 → low; Verhoeff-valid → high | Pass |
| PAN – valid / invalid | `ABCDE1234F` (medium), `ABCPE1234F` (high); `ABCD12345`, lowercase rejected | Pass |
| PIN – with / without context | `PIN Code: 600028`, `Coimbatore, 641001`, `Madurai-625001` detected; `Invoice amount 560034`, `PIN 012345` ignored | Pass |
| DOB – 8 format variants | all detected after "Date of Birth:" | Pass |
| DOB – context rule | `Meeting date 15/08/2026` ignored; issue date after a DOB ignored | Pass |
| DOB – invalid dates | `31/02/1990`, future year ignored | Pass |

Sample-file checks (manual run of the engine):

| File | Detected | Expected |
|---|---|---|
| `sample_government_form.txt` | 13 (Mobile 3, Email 2, Aadhaar 2, PAN 2, PIN 2, DOB 2) | 13, matches |
| `sample_certificate.pdf` (2 pages) | 10 (Mobile 2, Email 2, Aadhaar 1, PAN 1, PIN 2, DOB 2) | 10, matches |
| `sample_false_positive_check.txt` | 0 | 0, matches |
| `sample_no_pii.txt` | 0 (receipt `482913`, `Rs. 450000`, issue date not flagged) | 0, matches |

## 2. Masking

| Test | Result |
|---|---|
| Spec examples: `9876543210→XXXXXXX210`, `example@gmail.com→e******@gmail.com`, `123456789012→XXXX XXXX 9012`, `ABCDE1234F→XXXXX1234X` | Pass |
| `+91 98765 43210→+91 XXXXXXX210`, `09123456789→0XXXXXXX789`, `2345-6789-0123→XXXX XXXX 0123`, `600028→60XXXX`, `15 August 1990→XX XXXXXX XXXX` | Pass |
| No original value remains in masked government form; non-PII text untouched | Pass |
| Pandas category summary counts | Pass |

## 3. File handling

| Test | Result |
|---|---|
| `../../etc/passwd.txt` saved as random UUID name; display name sanitised to `etc_passwd.txt` | Pass |
| Rejections: `.exe` (415), fake PDF (415), empty (400), oversize (413), binary TXT (415), no extension (415) | Pass |
| `safe_join` blocks `../x`, `a/b`, `..`, empty | Pass |
| PDF extraction: 2 pages; masked PDF regenerated and re-read: contains `XXXXXXX655`, not `9988776655` | Pass |
| Scanned (image-only) PDF yields empty text | Pass |

## 4. API integration (`tests/test_api.py`, test-only DB stand-in)

| # | Test | Result |
|---|---|---|
| 01 | TXT upload → detect (13 items, correct category counts) → mask → download; download contains no originals; original upload preserved | Pass |
| 02 | PDF pipeline: 10 items, layout note returned, download is `application/pdf` starting with `%PDF-` | Pass |
| 03 | Database rows (`documents`, `detection_results`) contain no original sensitive values; status `masked`, 13 rows | Pass |
| 04 | `/api/documents/<id>?include_preview=1` returns 10 spans, masked preview has no originals; internal filename hidden; list contains doc | Pass |
| 05 | Invalid uploads via API: fake PDF 415, CSV 415, binary TXT 415, empty 400, missing file 400 | Pass |
| 06 | Oversize upload → 413 | Pass |
| 07 | Whitespace-only TXT and scanned PDF → `no_text`; mask → 422; download → 409 | Pass |
| 08 | Document without PII → total 0, mask succeeds | Pass |
| 09 | Unknown/invalid IDs → 404 / 400 on detect, mask, documents, download | Pass |
| 10 | Download before masking → 409 | Pass |
| 11 | Dashboard keys present; category sum equals total PII | Pass |
| 12 | All pages render (200); unknown page 404 | Pass |
| 13 | Security headers (nosniff, no-store, CSP) present | Pass |
| 14 | Simulated DB outage → 503 on `/api/documents` and `/api/health` | Pass |

## 5. Browser end-to-end (Playwright + Chromium, `tests/capture_screenshots.py`)

Run against `tests/run_demo_without_mysql.py` (stand-in DB, labelled in the UI as "Test stand-in (not MySQL)").

| Scenario | Result |
|---|---|
| Upload TXT through the drag-and-drop page → 3 steps complete, summary with category chips | Pass (`02_upload_success.png`) |
| Upload PDF, no-PII TXT and scanned PDF through the UI | Pass |
| Client-side rejection of `.csv` | Pass (`03_upload_invalid_type.png`) |
| Server-side rejection of fake PDF shown in step list | Pass (`04_upload_fake_pdf_rejected.png`) |
| Dashboard KPIs and charts render with data | Pass (`01_dashboard.png`) |
| Results page: highlighted original, masked preview, item table (TXT and PDF) | Pass (`05`, `06`) |
| "Download masked" button delivers `masked_sample_government_form.txt` | Pass (`docs/masked_sample_government_form.txt`) |
| History table, About page, mobile layout and menu at 390 px | Pass (`07`–`10`) |
| JavaScript errors in console | None. Only failed Google Fonts requests (no internet in the sandbox; the system font fallback was used) and the expected 415 response |
| Server logs checked for leaked sample values (`9876543210`, `example.com`) | 0 occurrences |

## Bugs found and fixed during testing

1. An issue date on the same line as a DOB was flagged as a DOB → added the "keyword within 25 chars, no number in between" rule.
2. `09123456789` masked as `0 XXXXXXX789` → trunk prefix `0` now joins without a space.
3. Mobile layout: chart text too small and one card overflowed horizontally → charts now sized to their container; grid children get `min-width: 0`.
4. Menu button visible on desktop (CSS order issue) → fixed selector specificity.
5. Sidebar showed "MySQL connected" in stand-in demo screenshots → status pill now shows the real backend label.
