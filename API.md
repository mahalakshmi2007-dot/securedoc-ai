# SecureDoc AI – REST API Documentation

Base URL: `http://127.0.0.1:5000`

Every JSON response has the same envelope:

```json
{ "success": true,  "message": "optional text", "data": { ... } }
{ "success": false, "error": { "code": 415, "message": "Unsupported file type. Only PDF and TXT files are allowed." } }
```

All `/api/*` responses carry `Cache-Control: no-store`.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/upload` | Upload and validate a PDF/TXT file |
| POST | `/api/detect` | Extract text and detect PII |
| POST | `/api/mask` | Generate the masked document |
| GET | `/api/documents` | List document history |
| GET | `/api/documents/<id>` | Document details (+ optional previews) |
| GET | `/api/download/<id>` | Download the masked file |
| GET | `/api/dashboard` | Aggregate statistics |
| GET | `/api/health` | Database connectivity check (extra) |

---

## POST /api/upload

`multipart/form-data` with field `file`.

Validation: extension must be `.pdf` or `.txt`; size ≤ `MAX_UPLOAD_MB` (default 10 MB); not empty; a `.pdf`
must start with `%PDF-`; a `.txt` must not contain binary NUL bytes. The file is saved under a random UUID name
(the client filename is never used as a path).

```bash
curl -F "file=@sample_documents/sample_government_form.txt" http://127.0.0.1:5000/api/upload
```

**201 Created**
```json
{ "success": true, "message": "File uploaded successfully.",
  "data": { "document_id": 1, "filename": "sample_government_form.txt", "file_type": "txt", "size_bytes": 824, "status": "uploaded" } }
```

Errors: `400` no file or empty file · `413` too large · `415` wrong type or content · `503` database unavailable.

---

## POST /api/detect

JSON body: `{ "document_id": 1 }`

Re-reads the preserved original, extracts text and runs detection. Saves counts and **masked** values to MySQL.
Original values are not returned or stored.

**200 OK**
```json
{ "success": true, "message": "Detected 13 sensitive item(s).",
  "data": { "document_id": 1, "status": "detected", "page_count": 1, "total": 13,
            "by_category": { "MOBILE": 3, "EMAIL": 2, "AADHAAR": 2, "PAN": 2, "PIN": 2, "DOB": 2 },
            "detections": [ { "category": "DOB", "label": "Date of Birth", "start": 224, "end": 234,
                              "masked_value": "XX/XX/XXXX", "confidence": "high" } ] } }
```

If the file has no extractable text (empty or scanned PDF): `200` with `"status": "no_text"` and `total: 0`.

Errors: `400` missing or non-numeric `document_id` · `404` unknown document · `422` unreadable/encrypted PDF.

---

## POST /api/mask

JSON body: `{ "document_id": 1 }`

Writes `processed/<id>_masked.txt` or `processed/<id>_masked.pdf`. The original upload is never modified.

**200 OK**
```json
{ "success": true, "message": "Document masked successfully.",
  "data": { "document_id": 2, "status": "masked", "total_masked": 10, "download_url": "/api/download/2",
            "note": "PDF output contains the masked extracted text. Original layout and formatting are not preserved." } }
```

Errors: `400`, `404`, `422` (no extractable text).

---

## GET /api/documents

Returns history rows, newest first (max 200). Each row contains `id`, `original_filename`, `file_type`,
`file_size_bytes`, `page_count`, `status` (`uploaded | detected | masked | no_text | failed`), `total_pii`,
`<category>_count` columns, `by_category`, `downloadable`, `error_message`, `uploaded_at`, `processed_at`, `updated_at`.

---

## GET /api/documents/<id>

The same fields plus `detections` (masked values, offsets, confidence).

Add `?include_preview=1` to get `preview`: `original_text`, `masked_text`, highlight `spans` and `truncated`.
The preview is generated on demand from the preserved original file. It is **not** read from the database.

Errors: `404`.

---

## GET /api/download/<id>

Returns the masked file as an attachment named `masked_<original name>`.
Errors: `404` unknown document · `409` not masked yet · `410` masked file missing on disk.

---

## GET /api/dashboard

```json
{ "success": true, "data": {
  "total_documents": 4, "total_pii": 23, "masked_documents": 3, "documents_with_pii": 2,
  "by_category": { "MOBILE": 5, "EMAIL": 4, "AADHAAR": 3, "PAN": 3, "PIN": 4, "DOB": 4 },
  "by_status": { "masked": 3, "no_text": 1 }, "by_file_type": { "pdf": 2, "txt": 2 },
  "daily": [ { "date": "2026-11-28", "documents": 4, "pii": 23 } ],
  "recent": [ { "id": 4, "original_filename": "sample_scanned_no_text.pdf", "status": "no_text", "total_pii": 0, "uploaded_at": "..." } ] } }
```

## GET /api/health

`200 {"data": {"database": "connected", "backend": "MySQL"}}` or `503` with the connection problem.
