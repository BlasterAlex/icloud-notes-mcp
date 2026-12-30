from types import SimpleNamespace

import pytest

from icloud_notes_mcp.session import NotesMcpError, get_attachment, reset_session


class FakeNotes:
    def __init__(self, note, downloaded: str | None = None):
        self.note = note
        self.downloaded = downloaded
        self.downloads = 0

    def get(self, note_id: str, with_attachments: bool = False):
        assert note_id == self.note.id
        assert with_attachments is True
        return self.note

    def download_attachment_to(self, attachment, directory: str) -> str:
        self.downloads += 1
        assert self.downloaded
        return self.downloaded


def _note(**kwargs):
    attachment = SimpleNamespace(
        id="ATT-1",
        filename=None,
        uti="com.apple.paper.doc.pdf",
        size=None,
        download_url="https://example.invalid/file",
        preview_url=None,
        thumbnail_url=None,
    )
    payload = {
        "id": "NOTE-1",
        "title": "Документ",
        "is_deleted": False,
        "is_locked": False,
        "attachments": [attachment],
    }
    payload.update(kwargs)
    return SimpleNamespace(**payload)


def test_get_attachment_downloads_and_reads_pdf(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ICLOUD_NOTES_MCP_HOME", str(tmp_path))
    reset_session()
    raw = tmp_path / "raw-download"
    raw.write_bytes(
        b"""%PDF-1.1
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
    )
    notes = FakeNotes(_note(), downloaded=str(raw))
    monkeypatch.setattr("icloud_notes_mcp.session._notes", lambda: notes)

    result = get_attachment("NOTE-1", "ATT-1")
    assert result["ok"] is True
    assert result["attachment"]["mime"] == "application/pdf"
    assert "Glucose 5.4" in (result["attachment"]["text"] or "")
    assert result["attachment"]["pages"]
    assert notes.downloads == 1

    cached = get_attachment("NOTE-1", "ATT-1")
    assert cached["ok"] is True
    assert notes.downloads == 1


def test_get_attachment_rejects_unknown_id(monkeypatch) -> None:
    reset_session()
    notes = FakeNotes(_note())
    monkeypatch.setattr("icloud_notes_mcp.session._notes", lambda: notes)
    with pytest.raises(NotesMcpError, match="не найдено"):
        get_attachment("NOTE-1", "MISSING")
