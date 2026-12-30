from pathlib import Path

from icloud_notes_mcp.attachments import (
    detect_type,
    extract_pdf_text,
    readable_payload,
    render_pdf_pages,
    safe_id,
    store_download,
    text_looks_readable,
)
from icloud_notes_mcp.serialize import attachment_dict


MINI_PDF = b"""%PDF-1.1
1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj
2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj
3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R /Resources<< /Font<< /F1 5 0 R >> >> >>endobj
4 0 obj<< /Length 96 >>stream
BT /F1 12 Tf 20 120 Td (Glucose 5.4 mmol lab report result range) Tj ET
endstream
endobj
5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj
trailer<< /Root 1 0 R >>
%%EOF
"""

SCAN_PDF = b"""%PDF-1.1
1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj
2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj
3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R >>endobj
4 0 obj<< /Length 0 >>stream
endstream
endobj
trailer<< /Root 1 0 R >>
%%EOF
"""


class FakeAttachment:
    def __init__(self, **kwargs):
        self.id = kwargs.get("id", "ATT")
        self.filename = kwargs.get("filename")
        self.uti = kwargs.get("uti")
        self.size = kwargs.get("size")
        self.download_url = kwargs.get("download_url")
        self.preview_url = kwargs.get("preview_url")
        self.thumbnail_url = kwargs.get("thumbnail_url")


def test_safe_id_rejects_path_traversal() -> None:
    try:
        safe_id("../secret", field="note_id")
    except Exception as exc:
        assert "note_id" in str(exc)
    else:
        raise AssertionError("path traversal must fail")


def test_detects_pdf_and_png(tmp_path: Path) -> None:
    pdf = tmp_path / "a.bin"
    pdf.write_bytes(MINI_PDF)
    png = tmp_path / "b.bin"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8)
    assert detect_type(pdf)[0] == "application/pdf"
    assert detect_type(png)[0] == "image/png"


def test_store_download_renames_by_magic(tmp_path: Path) -> None:
    raw = tmp_path / "icloud-asset-xyz"
    raw.write_bytes(MINI_PDF)
    stored = store_download(str(raw), tmp_path)
    assert stored.name == "file.pdf"
    assert stored.read_bytes().startswith(b"%PDF-")


def test_extracts_pdf_text(tmp_path: Path) -> None:
    pdf = tmp_path / "file.pdf"
    pdf.write_bytes(MINI_PDF)
    text = extract_pdf_text(pdf)
    assert "Glucose 5.4" in text
    assert text_looks_readable(text)
    assert not text_looks_readable("l\x11hj snv btujpjyzsqr yjrwv extra words here now")


def test_scan_pdf_renders_pages(tmp_path: Path) -> None:
    pdf = tmp_path / "file.pdf"
    pdf.write_bytes(SCAN_PDF)
    payload = readable_payload(pdf, tmp_path, max_chars=1000)
    assert payload["mime"] == "application/pdf"
    assert payload["pages"]
    assert Path(payload["pages"][0]).is_file()
    assert render_pdf_pages(pdf, tmp_path)


def test_attachment_dict_marks_downloadable() -> None:
    ready = FakeAttachment(download_url="https://example.invalid/file")
    empty = FakeAttachment()
    assert attachment_dict(ready)["downloadable"] is True
    assert attachment_dict(empty)["downloadable"] is False
    assert "download_url" not in attachment_dict(ready)
