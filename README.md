# SecureDoc AI

**AI-Based Government Document Personal Information Detection and Automatic Redaction System**

SecureDoc AI scans uploaded **PDF** and **TXT** documents for personally identifiable information (PII), masks it
automatically, and keeps a privacy-safe processing history in **MySQL**. The original file is preserved and never
overwritten.

> **Honest scope:** detection is **rule-based** (Python regular expressions plus context rules and checksum-based
> confidence). No machine-learning model is used. A match means the text has the *format* of an identifier. It
> does not prove the identifier is genuine or belongs to a real person.

![Dashboard](docs/screenshots/01_dashboard.png)

---

## Features

| Area | What it does |
|---|---|
| Upload | PDF/TXT only; extension, size (10 MB default), empty-file and file-signature checks; random server-side filenames |
| Detection | Indian mobile, email, Aadhaar-like (12-digit), PAN-like, PIN code, date of birth |
| Masking | `9876543210 → XXXXXXX210`, `example@gmail.com → e******@gmail.com`, `123456789012 → XXXX XXXX 9012`, `ABCDE1234F → XXXXX1234X`, `600028 → 60XXXX`, `15/08/1990 → XX/XX/XXXX` |
| Results | Total and per-category counts, original text with highlights, masked preview, item table with confidence |
| Download | Masked TXT, or a readable masked PDF of the extracted text (original PDF layout is **not** preserved) |
| History | MySQL record of every document: counts, status, timestamps. **No original sensitive text is stored.** |
| Dashboard | KPIs, category bar chart, category donut, daily activity, recent documents (vanilla JS SVG charts) |

### Detection rules

| Category | Rule | Confidence |
|---|---|---|
| MOBILE | 10 digits starting 6–9; optional `+91`, `91`, `0091`, `0`; optional 5-5 split | high with prefix, medium without |
| EMAIL | `local@domain.tld` | high |
| AADHAAR | 12 digits, optional 4-4-4 grouping with a consistent space/hyphen | high if Verhoeff checksum passes, medium otherwise, low if it starts with 0/1 |
| PAN | `AAAAA9999A` | high if the 4th letter is a valid entity code, else medium |
| PIN | 6 digits (not starting with 0) **only** with address context: keyword (`PIN`, `Address`, `Postal`…) within 40 chars, or `City - 600028` / `City, 641001` | high / medium |
| DOB | Real calendar date, 1900–today, in 5 formats (`15/08/1990`, `15-08-1990`, `15.08.1990`, `1990-08-15`, `15 Aug 1990`, `August 15, 1990`) within 25 chars after `DOB`, `Date of Birth`, `born`… with no other number between | high |

When matches overlap, the higher-priority category wins (EMAIL > PAN > DOB > AADHAAR > MOBILE > PIN).
Context rules stop false positives such as amounts (`Rs. 125000`), receipt numbers and issue dates.

---

## Project structure

```
securedoc-ai/
  app.py                 Flask app: page routes + REST API + error handling + security headers
  config.py              Settings from environment variables (.env)
  database.py            MySQL access with PyMySQL (parameterised queries) + Pandas dashboard stats
  detector.py            Regex + rule-based PII detection
  masker.py              Category-specific masking
  document_processor.py  Upload validation, text extraction (pdfplumber/pypdf), masked TXT/PDF output (ReportLab)
  schema.sql             MySQL schema (database securedoc_ai, tables documents + detection_results)
  requirements.txt  .env.example  API.md  TEST_REPORT.md
  templates/             base, macros (icons), dashboard, upload, result, history, index (About Project)
  static/css/style.css   Design system
  static/js/script.js    Frontend logic + SVG charts
  uploads/  processed/   Original files / masked outputs (created automatically)
  sample_documents/      Dummy test files + make_samples.py generator
  tests/                 Unit + API tests, test-only DB stand-in, demo runner, screenshot script
  docs/screenshots/      Screenshots of the running application
```

---

## Setup (Windows / macOS / Linux)

**Requirements:** Python 3.11+, MySQL 8.0+ (or MariaDB 10.5+).

### 1. Create a virtual environment and install packages

```bash
cd securedoc-ai
python -m venv venv
# Windows: venv\Scripts\activate      macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
```

### 2. Create the MySQL database

```bash
mysql -u root -p < schema.sql
```

Then create a least-privilege user (in the MySQL shell):

```sql
CREATE USER 'securedoc_user'@'localhost' IDENTIFIED BY 'choose-a-strong-password';
GRANT SELECT, INSERT, UPDATE, DELETE ON securedoc_ai.* TO 'securedoc_user'@'localhost';
FLUSH PRIVILEGES;
```

(Alternative: `python database.py --init` runs `schema.sql` with the credentials in `.env`. That user needs CREATE rights.)

### 3. Configure environment variables

```bash
cp .env.example .env        # Windows: copy .env.example .env
```

Edit `.env` and set `DB_PASSWORD` and a random `FLASK_SECRET_KEY`. Check the connection:

```bash
python database.py          # prints: MySQL reachable: True
```

### 4. Run

```bash
python app.py
```

Open **http://127.0.0.1:5000**. The sidebar pill shows **MySQL connected** when the database is reachable.

### 5. Try it

Generate dummy files (already included) with `python sample_documents/make_samples.py`, then upload
`sample_documents/sample_government_form.txt` or `sample_certificate.pdf` on the **Upload Document** page.

---

## Running the tests

```bash
python -m unittest -v tests.test_detection_masking tests.test_api
```

`tests/test_api.py` uses `tests/sqlite_standin.py`, a **test-only** SQLite object that copies the few PyMySQL
methods the app uses. It lets the API tests run without a MySQL server. It is never imported by the application. See
[TEST_REPORT.md](TEST_REPORT.md) for what was and was not verified.

Offline UI demo without MySQL (for screenshots only): `python tests/run_demo_without_mysql.py 5050`.
The sidebar then shows **"Test stand-in (not MySQL) connected"** so it can't be mistaken for the real setup.

---

## Security measures

- Extension allow-list, size limit (`MAX_CONTENT_LENGTH` → 413), empty-file check, PDF signature check, binary-TXT check
- `secure_filename()` for display names; files stored as random UUID names; `safe_join()` blocks directory traversal
- Uploaded files are only parsed as data, never executed or rendered as HTML
- Frontend inserts document text with `textContent` only (no HTML injection)
- Parameterised SQL everywhere (`%s` placeholders); credentials only in environment variables
- Logs contain document IDs and counts only, never document text or detected values
- Database stores counts, offsets and **masked** values only
- Headers: Content-Security-Policy, X-Frame-Options DENY, nosniff, `Cache-Control: no-store` on the API
- All test data is fictitious (`example.com` addresses, made-up numbers)

## Limitations

- Rule-based, not ML. Names and free-text addresses are not detected.
- Masked PDFs contain extracted text only. Layout, images and fonts are not reproduced.
- Scanned/image-only PDFs need OCR (not included); they are reported as **No text**.
- Password-protected PDFs are rejected.
- No user authentication. Add login before any real deployment.

See [API.md](API.md) for endpoint details.
