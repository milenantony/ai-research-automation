from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError


WORDS_PER_PASSAGE = 220
OVERLAP_WORDS = 30
MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 200


@dataclass(frozen=True)
class PaperPassage:
    text: str
    # Physical PDF pages are one-based. An abstract has no source page.
    page_number: int | None


def _extract_pdf_passages(pdf: bytes) -> list[PaperPassage]:
    if len(pdf) > MAX_PDF_BYTES:
        return []

    passages = []
    with PdfReader(BytesIO(pdf)) as reader:
        if reader.is_encrypted or len(reader.pages) > MAX_PDF_PAGES:
            return []

        for page_number, page in enumerate(reader.pages, start=1):
            words = page.extract_text().replace("\x00", "").split()
            for start in range(0, len(words), WORDS_PER_PASSAGE - OVERLAP_WORDS):
                end = start + WORDS_PER_PASSAGE
                passages.append(PaperPassage(" ".join(words[start:end]), page_number))
                if end >= len(words):
                    break

    return passages


def build_paper_passages(pdf: bytes | None, abstract: str | None) -> list[PaperPassage]:
    """Use text from the PDF when available, otherwise use the paper's abstract."""
    if pdf:
        try:
            passages = _extract_pdf_passages(pdf)
        except (PdfReadError, ValueError):
            passages = []
        if passages:
            return passages

    abstract = (abstract or "").strip()
    return [PaperPassage(abstract, None)] if abstract else []
