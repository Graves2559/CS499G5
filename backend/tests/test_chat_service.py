import pytest

from CommonErrors.Errors import NotFoundError, PayloadTooLargeError, ValidationError
from Fakes import FakeChats
from WI29_Server.application.ChatService import ChatService
from WI29_Server.domain.Chats import MAX_CHAT_BYTES, MAX_CHATS_PER_USER, MAX_TITLE_LENGTH

ALICE, BOB = "alice", "bob"


@pytest.fixture
def service():
    times = iter(f"2026-01-01T00:{n // 60:02d}:{n % 60:02d}" for n in range(1000))
    return ChatService(FakeChats(), now=lambda: next(times))


def test_saved_chat_can_be_reopened_with_its_data(service):
    service.save(ALICE, "c1", "Receipt", {"summary": "Total $5", "ocrText": "TOTAL 5.00"})
    chat = service.get(ALICE, "c1")
    assert chat.title == "Receipt"
    assert chat.data == {"summary": "Total $5", "ocrText": "TOTAL 5.00"}


def test_saving_again_updates_the_chat_and_keeps_when_it_was_created(service):
    first = service.save(ALICE, "c1", "Receipt", {"summary": "v1"})
    second = service.save(ALICE, "c1", "Receipt (edited)", {"summary": "v2"})
    assert second.createdAt == first.createdAt
    assert second.updatedAt > first.updatedAt
    assert service.get(ALICE, "c1").data == {"summary": "v2"}
    assert len(service.list(ALICE)) == 1


def test_listing_is_newest_first_without_data_and_private_to_each_user(service):
    service.save(ALICE, "old", "Old", {"summary": "x"})
    service.save(ALICE, "new", "New", {"summary": "y"})
    service.save(BOB, "bobs", "Bob's", {})
    listed = service.list(ALICE)
    assert [chat.id for chat in listed] == ["new", "old"]
    assert all(chat.data == {} for chat in listed)
    with pytest.raises(NotFoundError):
        service.get(BOB, "old")


def test_delete_removes_only_that_chat(service):
    service.save(ALICE, "c1", "One", {})
    service.save(ALICE, "c2", "Two", {})
    service.delete(ALICE, "c1")
    assert [chat.id for chat in service.list(ALICE)] == ["c2"]
    service.delete(ALICE, "c1")  # deleting twice is harmless


def test_only_the_newest_chats_are_kept(service):
    for number in range(MAX_CHATS_PER_USER + 3):
        service.save(ALICE, f"c{number}", f"Chat {number}", {})
    kept = {chat.id for chat in service.list(ALICE)}
    assert len(kept) == MAX_CHATS_PER_USER
    assert "c0" not in kept and f"c{MAX_CHATS_PER_USER + 2}" in kept


def test_invalid_ids_titles_and_sizes(service):
    with pytest.raises(ValidationError):
        service.save(ALICE, "../x", "Bad id", {})
    with pytest.raises(PayloadTooLargeError):
        service.save(ALICE, "big", "Big", {"summary": "x" * (MAX_CHAT_BYTES + 1)})
    assert service.save(ALICE, "blank", "   ", {}).title == "Untitled chat"
    assert len(service.save(ALICE, "long", "t" * 1000, {}).title) == MAX_TITLE_LENGTH
