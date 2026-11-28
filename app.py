"""
SecureDoc AI - Flask application (pages + REST API).

Run:  python app.py      then open http://127.0.0.1:5000
"""
import logging
import os
from datetime import date, datetime

from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

import database as db
from config import Config
from detector import CATEGORIES, CATEGORY_LABELS, detect_pii, summarize
from document_processor import (DocumentError, extract_text, safe_join, validate_and_save,
                                write_masked_pdf, write_masked_txt)
from masker import mask_text

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("securedoc")  # NOTE: never log document text or detected values


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
    os.makedirs(Config.PROCESSED_FOLDER, exist_ok=True)

    # ------------------------------------------------------------ helpers
    def ok(data=None, status=200, message=None):
        body = {"success": True}
        if message:
            body["message"] = message
        if data is not None:
            body["data"] = data
        return jsonify(body), status

    def fail(message, status=400, code=None):
        return jsonify({"success": False, "error": {"code": code or status, "message": message}}), status

    def serialize(row):
        if row is None:
            return None
        out = {}
        for k, v in dict(row).items():
            if k == "stored_filename":
                continue  # internal path detail, not exposed
            out[k] = v.isoformat() if isinstance(v, (datetime, date)) else v
        out["by_category"] = {c: int(out.get(db.COUNT_COLUMNS[c]) or 0) for c in CATEGORIES}
        out["downloadable"] = bool(out.get("masked_filename"))
        out.pop("masked_filename", None)
        return out

    def get_doc_id():
        payload = request.get_json(silent=True) or request.form
        raw = payload.get("document_id") if payload else None
        try:
            doc_id = int(raw)
            if doc_id <= 0:
                raise ValueError
            return doc_id
        except (TypeError, ValueError):
            raise DocumentError("A valid numeric 'document_id' is required.", 400)

    def load_doc_or_404(doc_id):
        doc = db.get_document(doc_id)
        if not doc:
            raise DocumentError(f"Document {doc_id} was not found.", 404)
        return doc

    def run_detection(doc):
        """Extract text from the preserved original and detect PII."""
        path = safe_join(Config.UPLOAD_FOLDER, doc["stored_filename"])
        if not os.path.exists(path):
            raise DocumentError("The original file is missing on the server.", 410)
        text, pages = extract_text(path, doc["file_type"])
        detections = detect_pii(text)
        return text, pages, detections

    # ------------------------------------------------------------ errors
    @app.errorhandler(DocumentError)
    def handle_doc_error(e):
        return fail(e.message, e.status)

    @app.errorhandler(db.DatabaseUnavailable)
    def handle_db_error(e):
        log.error("Database unavailable: %s", e)
        return fail("Database unavailable. Check that MySQL is running and the .env settings are correct.", 503)

    @app.errorhandler(RequestEntityTooLarge)
    def handle_too_large(e):
        return fail(f"File is too large. Maximum size is {Config.MAX_UPLOAD_MB} MB.", 413)

    @app.errorhandler(HTTPException)
    def handle_http(e):
        if request.path.startswith("/api/"):
            return fail(e.description, e.code)
        return render_template("base.html", page="error", error_code=e.code, error_text=e.description), e.code

    @app.errorhandler(Exception)
    def handle_unexpected(e):
        log.exception("Unexpected error on %s", request.path)
        if request.path.startswith("/api/"):
            return fail("Internal server error.", 500)
        return render_template("base.html", page="error", error_code=500, error_text="Internal server error."), 500

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
            "script-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.context_processor
    def inject_globals():
        return {"categories": CATEGORIES, "category_labels": CATEGORY_LABELS,
                "max_upload_mb": Config.MAX_UPLOAD_MB}

    # ------------------------------------------------------------ pages
    @app.get("/")
    @app.get("/dashboard")
    def page_dashboard():
        return render_template("dashboard.html", page="dashboard")

    @app.get("/upload")
    def page_upload():
        return render_template("upload.html", page="upload")

    @app.get("/result")
    @app.get("/result/<int:doc_id>")
    def page_result(doc_id=None):
        return render_template("result.html", page="result", doc_id=doc_id or "")

    @app.get("/history")
    def page_history():
        return render_template("history.html", page="history")

    @app.get("/about")
    def page_about():
        return render_template("index.html", page="about")

    # ------------------------------------------------------------ API
    @app.post("/api/upload")
    def api_upload():
        f = request.files.get("file")
        original, stored, ext, size = validate_and_save(
            f, Config.UPLOAD_FOLDER, Config.ALLOWED_EXTENSIONS, Config.MAX_CONTENT_LENGTH)
        try:
            doc_id = db.create_document(original, stored, ext, size)
        except Exception:
            # don't leave orphan files behind if the DB insert fails
            os.remove(os.path.join(Config.UPLOAD_FOLDER, stored))
            raise
        log.info("Uploaded document id=%s type=%s size=%s", doc_id, ext, size)
        return ok({"document_id": doc_id, "filename": original, "file_type": ext,
                   "size_bytes": size, "status": "uploaded"}, 201, "File uploaded successfully.")

    @app.post("/api/detect")
    def api_detect():
        doc_id = get_doc_id()
        doc = load_doc_or_404(doc_id)
        try:
            text, pages, detections = run_detection(doc)
        except DocumentError as e:
            db.mark_failed(doc_id, e.message)
            raise
        if not text.strip():
            empty = summarize([])
            db.save_detections(doc_id, [], empty, pages, "no_text")
            log.info("Document id=%s has no extractable text", doc_id)
            return ok({"document_id": doc_id, "status": "no_text", "total": 0,
                       "by_category": empty["by_category"], "detections": []},
                      message="No extractable text found. The file is empty or is a scanned/image-only PDF.")
        _, enriched = mask_text(text, detections)
        counts = summarize(enriched)
        db.save_detections(doc_id, enriched, counts, pages, "detected")
        log.info("Detection done id=%s total=%s", doc_id, counts["total"])
        return ok({
            "document_id": doc_id, "status": "detected", "page_count": pages,
            "total": counts["total"], "by_category": counts["by_category"],
            "detections": [{"category": d["category"], "label": d["label"], "start": d["start"],
                            "end": d["end"], "masked_value": d["masked_value"], "confidence": d["confidence"]}
                           for d in enriched],
        }, message=f"Detected {counts['total']} sensitive item(s).")

    @app.post("/api/mask")
    def api_mask():
        doc_id = get_doc_id()
        doc = load_doc_or_404(doc_id)
        if doc["status"] == "no_text":
            raise DocumentError("This document has no extractable text, so there is nothing to mask.", 422)
        text, pages, detections = run_detection(doc)  # re-run on the preserved original
        if not text.strip():
            raise DocumentError("This document has no extractable text, so there is nothing to mask.", 422)
        masked, enriched = mask_text(text, detections)
        counts = summarize(enriched)
        db.save_detections(doc_id, enriched, counts, pages, "detected")

        out_name = f"{doc_id}_masked.{doc['file_type']}"
        out_path = safe_join(Config.PROCESSED_FOLDER, out_name)
        if doc["file_type"] == "pdf":
            write_masked_pdf(masked, out_path, doc["original_filename"])
        else:
            write_masked_txt(masked, out_path)
        db.mark_masked(doc_id, out_name)
        log.info("Masked document id=%s items=%s", doc_id, counts["total"])
        note = ("PDF output contains the masked extracted text. Original layout and formatting are not preserved."
                if doc["file_type"] == "pdf" else None)
        return ok({"document_id": doc_id, "status": "masked", "total_masked": counts["total"],
                   "download_url": f"/api/download/{doc_id}", "note": note},
                  message="Document masked successfully.")

    @app.get("/api/documents")
    def api_documents():
        return ok([serialize(r) for r in db.list_documents()])

    @app.get("/api/documents/<int:doc_id>")
    def api_document(doc_id):
        doc = load_doc_or_404(doc_id)
        data = serialize(doc)
        data["detections"] = db.get_detections(doc_id)
        if request.args.get("include_preview") == "1" and doc["status"] in ("detected", "masked"):
            # Previews are generated on demand from the preserved original file;
            # the original text is never stored in the database.
            text, _, detections = run_detection(doc)
            masked, enriched = mask_text(text, detections)
            limit = Config.PREVIEW_CHAR_LIMIT
            data["preview"] = {
                "truncated": len(text) > limit,
                "original_text": text[:limit],
                "spans": [{"start": d["start"], "end": d["end"], "category": d["category"],
                           "masked_value": d["masked_value"]} for d in enriched if d["end"] <= limit],
                "masked_text": masked[:limit],
            }
        return ok(data)

    @app.get("/api/download/<int:doc_id>")
    def api_download(doc_id):
        doc = load_doc_or_404(doc_id)
        if not doc.get("masked_filename"):
            raise DocumentError("This document has not been masked yet. Run /api/mask first.", 409)
        path = safe_join(Config.PROCESSED_FOLDER, doc["masked_filename"])
        if not os.path.exists(path):
            raise DocumentError("The masked file is missing on the server. Please mask the document again.", 410)
        stem = doc["original_filename"].rsplit(".", 1)[0]
        mimetype = "application/pdf" if doc["file_type"] == "pdf" else "text/plain; charset=utf-8"
        return send_file(path, as_attachment=True, download_name=f"masked_{stem}.{doc['file_type']}",
                         mimetype=mimetype, max_age=0)

    @app.get("/api/dashboard")
    def api_dashboard():
        return ok(db.dashboard_stats())

    @app.get("/api/health")
    def api_health():
        try:
            db.ping()
            return ok({"database": "connected", "backend": db.BACKEND_LABEL})
        except db.DatabaseUnavailable as e:
            return fail(str(e), 503)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=Config.DEBUG)
