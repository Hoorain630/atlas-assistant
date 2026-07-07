"""Notes plugin tests: CRUD + search against a temporary SQLite database."""

from __future__ import annotations

import pytest

from assistant.database.engine import Database
from assistant.database.repositories import NotesRepository
from assistant.plugins.builtin.notes import NotesPlugin


@pytest.fixture
def notes(db: Database) -> NotesPlugin:
    return NotesPlugin(NotesRepository(db))


async def test_add_get_list_roundtrip(notes: NotesPlugin) -> None:
    assert await notes.execute({"action": "list"}) == "No notes yet."

    reply = await notes.execute({"action": "add", "text": "buy oat milk"})
    assert reply == "Saved note #1."
    await notes.execute({"action": "add", "text": "ship Atlas phase 5"})

    listing = await notes.execute({"action": "list"})
    assert "buy oat milk" in listing
    assert "ship Atlas phase 5" in listing

    got = await notes.execute({"action": "get", "id": 1})
    assert got.startswith("#1 ") and "buy oat milk" in got


async def test_update_and_delete(notes: NotesPlugin) -> None:
    await notes.execute({"action": "add", "text": "original"})

    assert await notes.execute({"action": "update", "id": 1, "text": "revised"}) == (
        "Updated note #1."
    )
    assert "revised" in await notes.execute({"action": "get", "id": 1})

    assert await notes.execute({"action": "delete", "id": 1}) == "Deleted note #1."
    assert (await notes.execute({"action": "get", "id": 1})).startswith("ERROR:")
    assert await notes.execute({"action": "list"}) == "No notes yet."


async def test_search_matches_substrings_and_escapes_wildcards(notes: NotesPlugin) -> None:
    await notes.execute({"action": "add", "text": "call the dentist"})
    await notes.execute({"action": "add", "text": "buy 100% oat milk"})

    found = await notes.execute({"action": "search", "query": "dentist"})
    assert "call the dentist" in found
    assert "oat milk" not in found

    # '%' in the query must be literal, not a LIKE wildcard.
    found = await notes.execute({"action": "search", "query": "100%"})
    assert "buy 100% oat milk" in found
    wildcard_only = await notes.execute({"action": "search", "query": "%"})
    assert "oat milk" in wildcard_only  # literal % matches this note...
    assert "dentist" not in wildcard_only  # ...but is not a match-everything wildcard

    assert (await notes.execute({"action": "search", "query": "zzz"})).startswith("No notes")


@pytest.mark.parametrize(
    ("arguments", "fragment"),
    [
        ({"action": "add"}, "'text' is required"),
        ({"action": "add", "text": "x" * 5000}, "exceeds"),
        ({"action": "get"}, "numeric 'id'"),
        ({"action": "get", "id": "seven"}, "numeric 'id'"),
        ({"action": "get", "id": 99}, "not found"),
        ({"action": "update", "id": 1}, "required"),
        ({"action": "update", "id": 99, "text": "x"}, "not found"),
        ({"action": "delete", "id": 99}, "not found"),
        ({"action": "search"}, "'query' is required"),
        ({"action": "explode"}, "action must be one of"),
    ],
)
async def test_invalid_input_is_an_error_string(
    notes: NotesPlugin, arguments: dict, fragment: str
) -> None:
    result = await notes.execute(arguments)
    assert result.startswith("ERROR:")
    assert fragment in result
