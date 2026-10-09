"""Text extraction and page-aware chunking for ordinary text PDFs."""

from __future__ import annotations

import io
import re
from collections.abc import Sequence

from pypdf import PdfReader

from app.rag.models import DocumentChunk, PageText


class DocumentError(ValueError):
    """A PDF cannot be safely processed as a text document."""


def extract_pdf_pages(data: bytes) -> list[PageText]:
    """Extract non-empty page text from an in-memory PDF byte string."""

    if not data.startswith(b"%PDF-"):
        raise DocumentError("This file is not a valid PDF. Choose a PDF document.")
    try:
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise DocumentError("Password-protected PDFs are not supported.")
        if not reader.pages:
            raise DocumentError("This PDF does not contain any pages.")
        pages: list[PageText] = []
        for number, page in enumerate(reader.pages, start=1):
            extracted = page.extract_text() or ""
            cleaned = re.sub(r"[\t\r\f\v ]+", " ", extracted)
            cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
            pages.append(PageText(page_number=number, text=cleaned))
    except DocumentError:
        raise
    except Exception:
        raise DocumentError("JARVIS could not read this PDF. Try another text-based PDF.") from None
    if not any(page.text for page in pages):
        raise DocumentError(
            "No selectable text was found. Scanned/image-only PDFs need OCR and are not supported."
        )
    return pages


def chunk_pages(
    pages: Sequence[PageText], *, chunk_size: int = 1000, overlap: int = 150
) -> list[tuple[int, str]]:
    """Split each page independently so every chunk keeps its source page."""

    if chunk_size < 100 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Invalid chunk_size or overlap")
    result: list[tuple[int, str]] = []
    stride = chunk_size - overlap
    for page in pages:
        text = page.text.strip()
        if not text:
            continue
        for start in range(0, len(text), stride):
            piece = text[start : start + chunk_size].strip()
            if piece:
                result.append((page.page_number, piece))
            if start + chunk_size >= len(text):
                break
    return result
