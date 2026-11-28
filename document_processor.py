"""
SecureDoc AI - file validation, text extraction and masked-file generation.

Uploaded files are only ever *read* as data (text extraction). They are never
executed, imported or rendered as HTML.
"""
import os
import uuid

import pdfplumber
from pypdf import PdfReader
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Preformatted, SimpleDocTemplate, Spacer
from werkzeug.utils import secure_filename


class DocumentError(Exception):
    """Raised for user-facing problems with an uploaded file."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


# ------------------------------------------------------------ validation
def allowed_extension(filename, allowed):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed


def validate_and_save(file_storage, upload_dir, allowed, max_bytes):
    """Validate an uploaded file and store it under a random server-side name.

    Returns (original_safe_name, stored_name, file_type, size_bytes).
    The user-supplied filename is never used as a path, which prevents
    directory traversal (e.g. "../../app.py").
    """
    if file_storage is None or not file_storage.filename:
        raise DocumentError("No file selected. Please choose a PDF or TXT file.")

    original = secure_filename(file_storage.filename) or "document"
    if not allowed_extension(file_storage.filename, allowed):
        raise DocumentError("Unsupported file type. Only PDF and TXT files are allowed.", 415)
    ext = file_storage.filename.rsplit(".", 1)[1].lower()

    data = file_storage.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise DocumentError(f"File is too large. Maximum size is {max_bytes // (1024 * 1024)} MB.", 413)
    if len(data) == 0:
        raise DocumentError("The file is empty (0 bytes).")

    # Content checks: the extension alone is not trusted.
    if ext == "pdf" and not data.lstrip()[:5].startswith(b"%PDF-"):
        raise DocumentError("This file has a .pdf extension but is not a valid PDF.", 415)
    if ext == "txt":
        if b"\x00" in data[:8192] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
            raise DocumentError("This file has a .txt extension but contains binary data.", 415)

    stored = f"{uuid.uuid4().hex}.{ext}"
    path = os.path.join(upload_dir, stored)
    # Safety net: resolved path must stay inside the upload directory.
    if os.path.commonpath([os.path.realpath(path), os.path.realpath(upload_dir)]) != os.path.realpath(upload_dir):
        raise DocumentError("Invalid file path.")
    with open(path, "xb") as fh:  # 'x' = never overwrite an existing file
        fh.write(data)
    return original, stored, ext, len(data)


def safe_join(directory, name):
    """Join a server-generated filename to a directory, refusing traversal."""
    if not name or os.path.basename(name) != name:
        raise DocumentError("Invalid file reference.", 400)
    path = os.path.realpath(os.path.join(directory, name))
    if os.path.commonpath([path, os.path.realpath(directory)]) != os.path.realpath(directory):
        raise DocumentError("Invalid file reference.", 400)
    return path


# ------------------------------------------------------------ extraction
def _decode_text(data):
    for enc in ("utf-8-sig", "utf-16"):
        try:
            if enc == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")  # never fails; keeps processing robust


def extract_text(path, file_type):
    """Return (text, page_count). Raises DocumentError if unreadable."""
    if file_type == "txt":
        with open(path, "rb") as fh:
            text = _decode_text(fh.read())
        return text.replace("\r\n", "\n").replace("\r", "\n"), 1

    if file_type == "pdf":
        try:
            pages = []
            with pdfplumber.open(path) as pdf:
                for page in pdf.pages:
                    pages.append(page.extract_text() or "")
            text = "\n\n".join(pages)
            count = len(pages)
        except Exception:
            # Fallback parser
            try:
                reader = PdfReader(path)
                if reader.is_encrypted:
                    raise DocumentError("Password-protected PDFs are not supported.", 422)
                pages = [(p.extract_text() or "") for p in reader.pages]
                text, count = "\n\n".join(pages), len(pages)
            except DocumentError:
                raise
            except Exception:
                raise DocumentError("The PDF could not be read. It may be corrupted.", 422)
        return text, count

    raise DocumentError("Unsupported file type.", 415)


# ------------------------------------------------------------ output
def write_masked_txt(masked_text, out_path):
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(masked_text)


def _xml_escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def write_masked_pdf(masked_text, out_path, original_name):
    """Create a readable PDF of the masked *extracted text*.

    The original PDF's layout, fonts and images are not reproduced.
    """
    doc = SimpleDocTemplate(out_path, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm,
                            title=f"Masked - {original_name}", author="SecureDoc AI")
    title = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=15, textColor=HexColor("#3b1f8f"), spaceAfter=4)
    note = ParagraphStyle("n", fontName="Helvetica", fontSize=8.5, textColor=HexColor("#5b5675"), leading=11)
    body = ParagraphStyle("b", fontName="Courier", fontSize=9.5, leading=13)
    story = [
        Paragraph("SecureDoc AI &mdash; Protected Document", title),
        Paragraph(_xml_escape(f"Source file: {original_name}"), note),
        Paragraph("Sensitive information has been masked automatically. This PDF contains the masked "
                  "extracted text only; the original layout, formatting and images are not preserved.", note),
        Spacer(1, 8),
    ]
    # Courier only supports Latin-1; replace anything else so the PDF always builds.
    safe = masked_text.encode("latin-1", "replace").decode("latin-1")
    story.append(Preformatted(safe if safe.strip() else "(no text)", body, maxLineLength=95))
    doc.build(story)
