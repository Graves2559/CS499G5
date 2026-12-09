'''
test_file_encryption.py

FileService's integration with a SymmetricKeyVault (Security's EncryptionManager, wired with the real
Cypher so this exercises actual encryption, not a stand-in): uploading with a passphrase encrypts the
content at rest, downloading needs the same passphrase, and rotating the key re-encrypts existing files
under a fresh dataKey without changing the passphrase.
'''
import pytest

from CommonErrors.Errors import CorruptedDataError, ValidationError
from Fakes import FakeContent, FakeFileIndex, FakeFolders, FakeKeyRecords
from Security.application.EncryptionManager import EncryptionManager
from Security.infrastructure.Cypher import Cypher
from Security.infrastructure.InMemoryResetConfirmations import InMemoryResetConfirmations
from WI29_Server.application.FileService import FileService

ALICE = "alice"
PASSPHRASE = "correct horse battery staple"


@pytest.fixture
def vault():
    return EncryptionManager(FakeKeyRecords(), Cypher(), InMemoryResetConfirmations())


@pytest.fixture
def service(vault):
    folders = FakeFolders()
    files = FakeFileIndex(folders)
    content = FakeContent()
    svc = FileService(folders, files, content, vault=vault)
    svc.ensureDefaultFolders(ALICE)
    return svc


def test_uploading_with_a_passphrase_stores_ciphertext_not_plaintext(service):
    plaintext = b"%PDF-1.7\nmy private diary entry"
    service.putFile(ALICE, "doc1", "input", "diary.pdf", "", plaintext, symmetricKey=PASSPHRASE)
    stored = [e for e in service.listEntries(ALICE) if e.id == "doc1"][0]
    assert stored.keyVersion == 1
    assert service.content.blobs[stored.mediaId] != plaintext


def test_downloading_with_the_right_passphrase_returns_the_original_content(service):
    plaintext = b"%PDF-1.7\nmy private diary entry"
    service.putFile(ALICE, "doc1", "input", "diary.pdf", "", plaintext, symmetricKey=PASSPHRASE)
    data, contentType, name = service.getContent(ALICE, "doc1", symmetricKey=PASSPHRASE)
    assert (data, contentType, name) == (plaintext, "application/pdf", "diary.pdf")


def test_downloading_without_a_passphrase_returns_the_raw_ciphertext_not_the_plaintext(service):
    plaintext = b"%PDF-1.7\nsecret"
    service.putFile(ALICE, "doc1", "input", "diary.pdf", "", plaintext, symmetricKey=PASSPHRASE)
    data, contentType, name = service.getContent(ALICE, "doc1")
    assert data != plaintext  # the actual AES-GCM ciphertext, not auto-decrypted
    assert contentType == "application/octet-stream"
    assert name == "diary.pdf"
    assert service.content.blobs[service.files.find(ALICE, "doc1").mediaId] == data  # exactly what is stored


def test_downloading_with_the_wrong_passphrase_is_rejected(service):
    service.putFile(ALICE, "doc1", "input", "diary.pdf", "", b"%PDF-1.7\nsecret", symmetricKey=PASSPHRASE)
    with pytest.raises(CorruptedDataError):
        service.getContent(ALICE, "doc1", symmetricKey="wrong passphrase")


def test_uploading_without_a_passphrase_stores_content_unencrypted_as_before(service):
    plaintext = b"%PDF-1.7\nnot encrypted"
    service.putFile(ALICE, "doc2", "input", "notes.pdf", "", plaintext)
    stored = [e for e in service.listEntries(ALICE) if e.id == "doc2"][0]
    assert stored.keyVersion is None
    assert service.getContent(ALICE, "doc2")[0] == plaintext


def test_rotating_the_key_keeps_every_encrypted_file_readable_under_the_same_passphrase(service):
    service.putFile(ALICE, "doc1", "input", "a.pdf", "", b"%PDF-1.7\nfile a", symmetricKey=PASSPHRASE)
    service.putFile(ALICE, "doc2", "input", "b.pdf", "", b"%PDF-1.7\nfile b", symmetricKey=PASSPHRASE)
    service.putFile(ALICE, "doc3", "input", "c.pdf", "", b"%PDF-1.7\nnot encrypted")  # untouched by rotation

    service.rotateEncryptionKey(ALICE, PASSPHRASE)

    entries = {e.id: e for e in service.listEntries(ALICE) if e.id.startswith("doc")}
    assert entries["doc1"].keyVersion == 2 and entries["doc2"].keyVersion == 2
    assert entries["doc3"].keyVersion is None
    assert service.getContent(ALICE, "doc1", symmetricKey=PASSPHRASE)[0] == b"%PDF-1.7\nfile a"
    assert service.getContent(ALICE, "doc2", symmetricKey=PASSPHRASE)[0] == b"%PDF-1.7\nfile b"
    assert service.getContent(ALICE, "doc3")[0] == b"%PDF-1.7\nnot encrypted"


def test_encrypting_an_existing_plaintext_file_moves_it_to_ciphertext(service):
    plaintext = b"not yet encrypted"
    service.putFile(ALICE, "doc1", "input", "notes.txt", "", plaintext)

    service.encryptFile(ALICE, "doc1", PASSPHRASE)

    stored = [e for e in service.listEntries(ALICE) if e.id == "doc1"][0]
    assert stored.keyVersion == 1
    assert service.content.blobs[stored.mediaId] != plaintext
    assert service.getContent(ALICE, "doc1", symmetricKey=PASSPHRASE)[0] == plaintext


def test_encrypting_your_first_file_ever_creates_your_symmetric_key(service, vault):
    service.putFile(ALICE, "doc1", "input", "notes.txt", "", b"hello")
    assert vault.keyRecords.getCurrent(ALICE) is None

    service.encryptFile(ALICE, "doc1", PASSPHRASE)

    assert vault.keyRecords.getCurrent(ALICE) is not None


def test_encrypting_an_already_encrypted_file_is_rejected(service):
    service.putFile(ALICE, "doc1", "input", "notes.txt", "", b"secret", symmetricKey=PASSPHRASE)
    with pytest.raises(ValidationError, match="already encrypted"):
        service.encryptFile(ALICE, "doc1", PASSPHRASE)


def test_encrypting_without_a_symmetric_key_is_rejected(service):
    service.putFile(ALICE, "doc1", "input", "notes.txt", "", b"hello")
    with pytest.raises(ValidationError, match="Enter your symmetric key"):
        service.encryptFile(ALICE, "doc1", "")


def test_decrypting_an_encrypted_file_moves_it_back_to_plaintext(service):
    plaintext = b"secret diary entry"
    service.putFile(ALICE, "doc1", "input", "notes.txt", "", plaintext, symmetricKey=PASSPHRASE)

    service.decryptFile(ALICE, "doc1", PASSPHRASE)

    stored = [e for e in service.listEntries(ALICE) if e.id == "doc1"][0]
    assert stored.keyVersion is None
    assert service.getContent(ALICE, "doc1")[0] == plaintext


def test_decrypting_with_the_wrong_symmetric_key_is_rejected(service):
    service.putFile(ALICE, "doc1", "input", "notes.txt", "", b"secret", symmetricKey=PASSPHRASE)
    with pytest.raises(CorruptedDataError):
        service.decryptFile(ALICE, "doc1", "wrong passphrase")


def test_decrypting_a_plaintext_file_is_rejected(service):
    service.putFile(ALICE, "doc1", "input", "notes.txt", "", b"not encrypted")
    with pytest.raises(ValidationError, match="not encrypted"):
        service.decryptFile(ALICE, "doc1", PASSPHRASE)


def test_encryption_unavailable_without_a_vault():
    folders = FakeFolders()
    svc = FileService(folders, FakeFileIndex(folders), FakeContent())  # no vault configured
    svc.ensureDefaultFolders(ALICE)
    with pytest.raises(ValidationError, match="Encryption is not available"):
        svc.putFile(ALICE, "doc1", "input", "a.pdf", "", b"%PDF-1.7\nfile", symmetricKey=PASSPHRASE)


def test_overwriting_an_encrypted_file_without_the_key_keeps_it_encrypted(service):
    service.putFile(ALICE, "doc1", "input", "notes.txt", "", b"secret", symmetricKey=PASSPHRASE)
    service.putFile(ALICE, "doc1", "input", "notes.txt", "", b"new text")  # no key: sealed under the public key
    service.requireReplaceable(ALICE, "doc1")  # the early check agrees no key is needed
    stored = [e for e in service.listEntries(ALICE) if e.id == "doc1"][0]
    assert stored.keyVersion == 1
    assert service.content.blobs[stored.mediaId] != b"new text"
    assert service.getContent(ALICE, "doc1", symmetricKey=PASSPHRASE)[0] == b"new text"
    data, contentType, _ = service.getContent(ALICE, "doc1")
    assert data != b"new text" and contentType == "application/octet-stream"


def test_overwriting_an_encrypted_file_with_the_key_keeps_it_encrypted(service):
    service.putFile(ALICE, "doc1", "input", "notes.txt", "", b"secret", symmetricKey=PASSPHRASE)
    service.putFile(ALICE, "doc1", "input", "notes.txt", "", b"new text", symmetricKey=PASSPHRASE)
    stored = [e for e in service.listEntries(ALICE) if e.id == "doc1"][0]
    assert stored.keyVersion == 1
    assert service.content.blobs[stored.mediaId] != b"new text"
    assert service.getContent(ALICE, "doc1", symmetricKey=PASSPHRASE)[0] == b"new text"


def test_encrypting_a_file_needs_no_key_once_the_account_has_one(service):
    service.putFile(ALICE, "doc1", "input", "a.txt", "", b"first", symmetricKey=PASSPHRASE)  # creates the key
    service.putFile(ALICE, "doc2", "input", "b.txt", "", b"second")
    service.encryptFile(ALICE, "doc2")  # no key passed at all
    stored = [e for e in service.listEntries(ALICE) if e.id == "doc2"][0]
    assert stored.keyVersion == 1
    assert service.getContent(ALICE, "doc2", symmetricKey=PASSPHRASE)[0] == b"second"


def test_encrypting_the_first_file_ever_still_needs_a_key_to_create_the_account_key(service):
    service.putFile(ALICE, "doc1", "input", "a.txt", "", b"hello")
    with pytest.raises(ValidationError, match="Enter your symmetric key"):
        service.encryptFile(ALICE, "doc1")


def test_decrypting_always_needs_the_key_even_after_keyless_encryption(service):
    service.putFile(ALICE, "doc1", "input", "a.txt", "", b"first", symmetricKey=PASSPHRASE)
    service.putFile(ALICE, "doc2", "input", "b.txt", "", b"second")
    service.encryptFile(ALICE, "doc2")
    with pytest.raises(ValidationError, match="Enter your symmetric key"):
        service.decryptFile(ALICE, "doc2", "")
    with pytest.raises(CorruptedDataError):
        service.decryptFile(ALICE, "doc2", "wrong passphrase")
    service.decryptFile(ALICE, "doc2", PASSPHRASE)
    assert service.getContent(ALICE, "doc2")[0] == b"second"


# ---- The 3 reset cases (Security/README.md: "Resetting private symmetric key") -----------------------------------

NEW_KEY = "a brand new symmetric key"


def _confirm(vault):
    return vault.requestResetConfirmation(ALICE)


def test_case1_knowing_the_current_key_rotates_every_file_onto_the_new_key(service, vault):
    service.putFile(ALICE, "doc1", "input", "a.txt", "", b"first", symmetricKey=PASSPHRASE)
    service.putFile(ALICE, "doc2", "input", "b.txt", "", b"second")
    service.encryptFile(ALICE, "doc2")
    service.putFile(ALICE, "doc3", "input", "c.txt", "", b"plain")  # never encrypted; must stay untouched

    recoveryCode = service.resetKeyWithCurrentKey(ALICE, _confirm(vault), PASSPHRASE, NEW_KEY)

    assert recoveryCode
    for entryId, plaintext in (("doc1", b"first"), ("doc2", b"second")):
        assert service.getContent(ALICE, entryId, symmetricKey=NEW_KEY)[0] == plaintext
        with pytest.raises(CorruptedDataError):
            service.getContent(ALICE, entryId, symmetricKey=PASSPHRASE)
    assert service.getContent(ALICE, "doc3")[0] == b"plain"


def test_case1_with_the_wrong_current_key_changes_nothing(service, vault):
    service.putFile(ALICE, "doc1", "input", "a.txt", "", b"first", symmetricKey=PASSPHRASE)
    with pytest.raises(CorruptedDataError):
        service.resetKeyWithCurrentKey(ALICE, _confirm(vault), "wrong key", NEW_KEY)
    assert service.getContent(ALICE, "doc1", symmetricKey=PASSPHRASE)[0] == b"first"


# Regression: a wrong key on the first try must not burn the email confirmation code -- retrying right after
# with the SAME code and the correct key must still work, not fail with "Request a confirmation code first".
def test_case1_retrying_with_the_same_confirmation_code_after_a_wrong_key_still_works(service, vault):
    service.putFile(ALICE, "doc1", "input", "a.txt", "", b"first", symmetricKey=PASSPHRASE)
    code = _confirm(vault)
    with pytest.raises(CorruptedDataError):
        service.resetKeyWithCurrentKey(ALICE, code, "wrong key", NEW_KEY)
    service.resetKeyWithCurrentKey(ALICE, code, PASSPHRASE, NEW_KEY)  # same code, now the correct key
    assert service.getContent(ALICE, "doc1", symmetricKey=NEW_KEY)[0] == b"first"


def test_case2_knowing_the_recovery_code_rotates_every_file_onto_the_new_key(service, vault):
    service.putFile(ALICE, "doc1", "input", "a.txt", "", b"first", symmetricKey=PASSPHRASE)
    masterCode = vault.generateRecoveryCode(ALICE, PASSPHRASE)

    newMasterCode = service.resetKeyWithRecoveryCode(ALICE, _confirm(vault), masterCode, NEW_KEY)

    assert newMasterCode and newMasterCode != masterCode
    assert service.getContent(ALICE, "doc1", symmetricKey=NEW_KEY)[0] == b"first"
    with pytest.raises(CorruptedDataError):
        service.getContent(ALICE, "doc1", symmetricKey=PASSPHRASE)


def test_case3_files_stay_encrypted_under_their_respective_old_key(service, vault):
    service.putFile(ALICE, "doc1", "input", "a.txt", "", b"old secret", symmetricKey=PASSPHRASE)

    vault.provisionNewKey(ALICE, _confirm(vault), NEW_KEY)

    # The old file still decrypts ONLY with its old key; new encryptions land on the new key.
    assert service.getContent(ALICE, "doc1", symmetricKey=PASSPHRASE)[0] == b"old secret"
    with pytest.raises(CorruptedDataError):
        service.getContent(ALICE, "doc1", symmetricKey=NEW_KEY)
    service.putFile(ALICE, "doc2", "input", "b.txt", "", b"new secret", symmetricKey=NEW_KEY)
    assert service.getContent(ALICE, "doc2", symmetricKey=NEW_KEY)[0] == b"new secret"


def test_case1_after_a_case3_reset_skips_files_under_the_orphaned_old_key(service, vault):
    service.putFile(ALICE, "orphan", "input", "a.txt", "", b"locked away", symmetricKey=PASSPHRASE)
    vault.provisionNewKey(ALICE, _confirm(vault), "interim key")  # Case 3: the old key is forgotten
    service.putFile(ALICE, "doc2", "input", "b.txt", "", b"reachable", symmetricKey="interim key")

    service.resetKeyWithCurrentKey(ALICE, _confirm(vault), "interim key", NEW_KEY)  # Case 1 later on

    assert service.getContent(ALICE, "doc2", symmetricKey=NEW_KEY)[0] == b"reachable"
    assert service.getContent(ALICE, "orphan", symmetricKey=PASSPHRASE)[0] == b"locked away"  # untouched
