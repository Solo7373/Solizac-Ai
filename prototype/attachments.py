"""Attachment ingestion with local text extraction.

Design rules:

* Attachments are analysis-only. Nothing is edited, executed or written back.
* Documents are decoded and text-extracted in memory; the original bytes are
  never stored. Only the extracted text lives in SQLite, for a short window.
* A file is identified by extension *and* content checks, never by the
  client-supplied MIME type alone.
* Images are analysed through the multimodal teacher; small images are
  upscaled to the 1080p floor first. Audio clips are stored for cloud
  transcription through the same multimodal teacher; the transcribed reply
  is spoken back through the assistant's text-to-speech layer. Video still needs a
  multimodal consent path and is rejected for now.
* Audit rows carry format, size and character counts, never file text.
"""
from __future__ import annotations

import base64
import hashlib
import io
import re
import uuid
import zipfile
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from PIL import Image

from . import config, consent, db

MAX_NAME_CHARS = 120

_TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".csv",
    ".tsv",
    ".json",
    ".log",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".xml",
    ".html",
    ".htm",
}
_MEDIA_EXTENSIONS = {
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".gif": "image",
    ".bmp": "image",
    ".heic": "image",
    ".heif": "image",
    ".mp3": "audio",
    ".wav": "audio",
    ".m4a": "audio",
    ".ogg": "audio",
    ".flac": "audio",
    ".aac": "audio",
    ".mp4": "video",
    ".mov": "video",
    ".mkv": "video",
    ".webm": "video",
    ".avi": "video",
}


class AttachmentError(ValueError):
    """A user-readable attachment problem."""


class _HTMLText(HTMLParser):
    _BLOCKS = {
        "p",
        "div",
        "br",
        "li",
        "tr",
        "td",
        "th",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "section",
        "article",
        "header",
        "footer",
        "table",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._skip += 1
        elif tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip:
            self._skip -= 1
        elif tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip and data.strip():
            self.parts.append(data)


def _ensure_1080p(data: bytes, mime: str | None = None) -> bytes:
    """Upscale small images so the editing/analysis floor is 1080p."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            width, height = img.size
            if max(width, height) >= config.ATTACHMENT_MIN_EDIT_PX:
                return data
            scale = config.ATTACHMENT_MIN_EDIT_PX / max(width, height)
            resized = img.resize(
                (max(1, int(round(width * scale))), max(1, int(round(height * scale)))),
                Image.LANCZOS,
            )
            out = io.BytesIO()
            if (mime or "").lower().endswith("png") or img.format == "PNG":
                resized.save(out, format="PNG")
            else:
                resized.save(out, format="JPEG", quality=90)
            return out.getvalue()
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError("That file is not a readable image.") from exc


def display_name(filename: str) -> str:
    """Strip paths and control characters so a filename is safe to display."""
    raw = str(filename or "").replace("\\", "/").split("/")[-1]
    raw = "".join(ch for ch in raw if ch >= " " and ch != "\x7f").strip()
    raw = re.sub(r"\s+", " ", raw)
    if not raw:
        raw = "document.txt"
    if len(raw) > MAX_NAME_CHARS:
        suffix = Path(raw).suffix
        stem = raw[: -len(suffix)] if suffix else raw
        raw = stem[: max(1, MAX_NAME_CHARS - len(suffix))] + suffix
    return raw


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    if b"\x00" in data[:2048]:
        raise AttachmentError(
            "That looks like a binary file. I can read text documents, PDFs "
            "and Word .docx files."
        )
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


def _normalise(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    cleaned: list[str] = []
    blank = False
    for line in lines:
        if line:
            cleaned.append(line)
            blank = False
        elif not blank:
            cleaned.append("")
            blank = True
    return "\n".join(cleaned).strip()


def _from_html(data: bytes) -> str:
    parser = _HTMLText()
    parser.feed(_decode(data))
    return "".join(parser.parts)


def _from_docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            xml = archive.read("word/document.xml")
    except KeyError as exc:
        raise AttachmentError(
            "That .docx file is missing its document body. It may be damaged."
        ) from exc
    except zipfile.BadZipFile as exc:
        raise AttachmentError(
            "That .docx file is not a valid Word document."
        ) from exc
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise AttachmentError("I couldn't read the text inside that .docx file.") from exc
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs: list[str] = []
    for paragraph in root.iter(namespace + "p"):
        line = "".join(node.text or "" for node in paragraph.iter(namespace + "t"))
        if line.strip():
            paragraphs.append(line)
    return "\n".join(paragraphs)


def _from_pdf(data: bytes) -> str:
    if not data.startswith(b"%PDF"):
        raise AttachmentError("That file does not look like a PDF.")
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise AttachmentError(
            "PDF extraction is not installed on this server. Save the PDF as "
            "text, or ask the operator to install pypdf."
        ) from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages]
    except Exception as exc:  # pypdf raises several document-specific errors
        raise AttachmentError(
            "I couldn't read that PDF. It may be encrypted or damaged."
        ) from exc
    return "\n\n".join(page for page in pages if page.strip())


def extract_text(filename: str, data: bytes) -> tuple[str, bool]:
    """Return normalised text and whether it hit the character limit."""
    extension = Path(filename).suffix.lower()
    if extension == ".pdf":
        text = _from_pdf(data)
    elif extension == ".docx":
        text = _from_docx(data)
    elif extension in {".html", ".htm"}:
        text = _from_html(data)
    else:
        text = _decode(data)

    text = _normalise(text)
    if not text:
        raise AttachmentError("I couldn't find any readable text in that file.")

    limit = max(500, config.ATTACHMENT_MAX_CHARS)
    truncated = len(text) > limit
    if truncated:
        text = text[:limit].rsplit("\n", 1)[0] or text[:limit]
        text += f"\n\n[Extract truncated at {limit:,} characters.]"
    return text, truncated


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    return parsed


def public(row: dict[str, Any]) -> dict[str, Any]:
    """Safe attachment metadata; the extracted text never leaves the server."""
    return {
        "id": row["id"],
        "name": row["name"],
        "extension": row["extension"],
        "kind": row["kind"],
        "size_bytes": row["size_bytes"],
        "chars": row["chars"],
        "truncated": bool(row["truncated"]),
        "status": row["status"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "analyzed_at": row["analyzed_at"],
    }


def cleanup_expired() -> int:
    """Blank expired extracts. The row stays as a tombstone for old messages."""
    now = datetime.now().astimezone()
    rows = db.fetchall(
        "SELECT id, session_id, kind, extension, expires_at FROM attachments "
        "WHERE status != 'deleted'"
    )
    expired = [row for row in rows if (_parse(row["expires_at"]) or now) <= now]
    for row in expired:
        db.execute(
            "UPDATE attachments SET status = 'deleted', text = '', data_b64 = '', "
            "deleted_at = ? WHERE id = ?",
            (db.now_iso(), row["id"]),
        )
        consent.audit(
            row["session_id"],
            "attachment.expired",
            scope="attachment.local",
            target=row["kind"],
            detail={"format": row["extension"].lstrip("."), "reason": "retention"},
        )
    return len(expired)


def save(
    session_id: str,
    filename: str,
    data: bytes,
    mime: str | None = None,
) -> dict[str, Any]:
    cleanup_expired()

    if not data:
        raise AttachmentError("That file is empty.")
    limit = config.ATTACHMENT_MAX_BYTES
    if len(data) > limit:
        raise AttachmentError(
            f"That file is too large. The limit is {limit // (1024 * 1024)} MB."
        )

    name = display_name(filename)
    extension = Path(name).suffix.lower()
    media_kind = _MEDIA_EXTENSIONS.get(extension)
    is_document = (
        extension in _TEXT_EXTENSIONS or extension in {".pdf", ".docx"}
    )
    if media_kind == "video":
        raise AttachmentError(
            "Video analysis needs the cloud multimodal path, which is not enabled yet."
        )
    if not is_document and media_kind not in {"image", "audio"}:
        raise AttachmentError(
            "That format is not supported yet. Use a text file, CSV, JSON, Markdown, "
            "HTML, PDF, Word .docx, an image or an audio clip."
        )

    text, truncated = extract_text(name, data) if is_document else ("", False)
    data_b64 = ""
    kind = "document"
    if media_kind == "image":
        data = _ensure_1080p(data, mime)
        data_b64 = base64.b64encode(data).decode("ascii")
        kind = "image"
        text, truncated = "", False
    elif media_kind == "audio":
        data_b64 = base64.b64encode(data).decode("ascii")
        kind = "audio"
        text, truncated = "", False
    now = datetime.now().astimezone()
    attachment_id = "att_" + uuid.uuid4().hex[:12]
    db.execute(
        "INSERT INTO attachments "
        "(id, session_id, name, extension, mime, kind, size_bytes, sha256, "
        "chars, text, truncated, data_b64, status, created_at, expires_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?, ?)",
        (
            attachment_id,
            session_id,
            name,
            extension,
            (mime or "application/octet-stream")[:120],
            kind,
            len(data),
            hashlib.sha256(data).hexdigest(),
            len(text),
            text,
            1 if truncated else 0,
            data_b64,
            now.isoformat(timespec="seconds"),
            (now + timedelta(minutes=config.ATTACHMENT_TTL_MINUTES)).isoformat(
                timespec="seconds"
            ),
        ),
    )
    consent.audit(
        session_id,
        "attachment.uploaded",
        scope="attachment.local",
        target="document",
        detail={
            "format": extension.lstrip("."),
            "size_bytes": len(data),
            "chars": len(text),
            "truncated": truncated,
        },
    )
    return get(session_id, attachment_id)


def get(session_id: str, attachment_id: str) -> dict[str, Any]:
    row = db.fetchone(
        "SELECT * FROM attachments WHERE id = ? AND session_id = ?",
        (attachment_id, session_id),
    )
    if not row:
        raise AttachmentError("That attachment was not found. Attach it again.")
    if row["status"] == "deleted":
        raise AttachmentError(
            "That attachment has been deleted under the retention rule. "
            "Attach it again if you still need it."
        )
    return row


def get_any(session_id: str, attachment_id: str) -> dict[str, Any] | None:
    return db.fetchone(
        "SELECT * FROM attachments WHERE id = ? AND session_id = ?",
        (attachment_id, session_id),
    )


def mark_analyzed(
    session_id: str, attachment_id: str, provider: str
) -> dict[str, Any]:
    get(session_id, attachment_id)
    db.execute(
        "UPDATE attachments SET status = 'analyzed', provider = ?, analyzed_at = ? "
        "WHERE id = ? AND session_id = ?",
        (provider[:40], db.now_iso(), attachment_id, session_id),
    )
    return get(session_id, attachment_id)


def delete(session_id: str, attachment_id: str, reason: str = "user") -> dict[str, Any]:
    row = get_any(session_id, attachment_id)
    if not row:
        raise AttachmentError("That attachment was not found.")
    if row["status"] != "deleted":
        db.execute(
            "UPDATE attachments SET status = 'deleted', text = '', data_b64 = '', "
            "deleted_at = ? WHERE id = ? AND session_id = ?",
            (db.now_iso(), attachment_id, session_id),
        )
        consent.audit(
            session_id,
            "attachment.deleted",
            scope="attachment.local",
            target=row["kind"],
            detail={"format": row["extension"].lstrip("."), "reason": reason},
        )
    return {"id": attachment_id, "deleted": True}
