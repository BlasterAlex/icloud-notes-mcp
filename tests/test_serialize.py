from datetime import datetime, timezone

from pyicloud.services.notes.models.dto import Note, NoteFolder, NoteSummary

from icloud_notes_mcp.serialize import folder_dict, matches_query, note_dict, summary_dict


def _summary(**overrides) -> NoteSummary:
    data = {
        "id": "note-1",
        "title": "Список покупок",
        "snippet": "молоко и хлеб",
        "modified_at": datetime(2026, 12, 30, 9, 0, tzinfo=timezone.utc),
        "folder_id": "folder-1",
        "folder_name": "Дом",
        "is_deleted": False,
        "is_locked": False,
    }
    data.update(overrides)
    return NoteSummary(**data)


def test_summary_hides_locked_snippet() -> None:
    locked = _summary(is_locked=True, snippet="секрет")
    payload = summary_dict(locked)
    assert payload["locked"] is True
    assert payload["snippet"] is None
    assert payload["title"] == "Список покупок"


def test_note_dict_truncates_text() -> None:
    note = Note(
        **_summary().model_dump(),
        text="абвгдеж",
        attachments=[],
    )
    payload = note_dict(note, max_chars=3)
    assert payload["text"] == "абв"
    assert payload["truncated"] is True


def test_search_matches_title_snippet_and_body() -> None:
    note = _summary()
    assert matches_query(note, "покупок")
    assert matches_query(note, "МОЛОКО")
    assert matches_query(note, "сыр", body="купить сыр")
    assert not matches_query(note, "сыр")
    locked = _summary(is_locked=True)
    assert not matches_query(locked, "молоко")
    assert matches_query(locked, "Список")


def test_folder_dict() -> None:
    folder = NoteFolder(
        id="folder-1",
        name="Дом",
        has_subfolders=False,
        count=None,
        parent_id=None,
    )
    assert folder_dict(folder)["name"] == "Дом"
