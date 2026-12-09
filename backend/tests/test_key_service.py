'''
test_key_service.py

KeyService composes UserLogin's UserManager (security questions) with Security's EncryptionManager (the
passphrase/recovery-code reset cases), gated by RQ4's confirmation code. Real UserManager/EncryptionManager
are used (only their DB-backed repositories are faked), the same pattern as the rest of this suite.
'''
from datetime import datetime, timezone

import pytest

from CommonErrors.Errors import ConflictError, CorruptedDataError, UnauthorizedError, ValidationError
from Fakes import Clock, FakeHasher, FakeKeyRecords, FakeUsers
from Security.application.EncryptionManager import EncryptionManager
from Security.infrastructure.Cypher import Cypher
from Security.infrastructure.InMemoryResetConfirmations import InMemoryResetConfirmations
from UserLogin.application.UserManager import UserManager
from WI29_Server.application.KeyService import KeyService

STRONG = "Str0ng#Pass"
PASSPHRASE = "correct horse battery staple"
NEW_PASSPHRASE = "a different passphrase"


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def accounts(clock):
    return UserManager(FakeUsers(), FakeHasher(), clock=lambda: datetime.fromtimestamp(clock.now, tz=timezone.utc))


@pytest.fixture
def vault():
    return EncryptionManager(FakeKeyRecords(), Cypher(), InMemoryResetConfirmations())


@pytest.fixture
def keyService(accounts, vault):
    return KeyService(accounts, vault)


@pytest.fixture
def alice(accounts):
    return accounts.registerUser("alice", "alice@example.com", STRONG)


def confirm(keyService, username="alice"):
    return keyService.requestResetConfirmation(username)


def test_case1_change_passphrase_without_security_questions_configured(keyService, vault, alice):
    keyVersion, ciphertext = vault.encryptContent("alice", PASSPHRASE, b"diary entry")
    code = confirm(keyService)
    keyService.changePassphrase(alice, code, PASSPHRASE, NEW_PASSPHRASE)
    assert vault.decryptContent("alice", NEW_PASSPHRASE, keyVersion, ciphertext) == b"diary entry"


def test_has_key_is_false_until_a_key_is_created(keyService, alice):
    assert keyService.hasKey("alice") is False
    keyService.createKey(alice, PASSPHRASE)
    assert keyService.hasKey("alice") is True


def test_create_key_lets_that_passphrase_encrypt_content(keyService, vault, alice):
    keyService.createKey(alice, PASSPHRASE)
    keyVersion, ciphertext = vault.encryptContent("alice", PASSPHRASE, b"diary entry")
    assert vault.decryptContent("alice", PASSPHRASE, keyVersion, ciphertext) == b"diary entry"


def test_create_key_twice_is_rejected(keyService, alice):
    keyService.createKey(alice, PASSPHRASE)
    with pytest.raises(ConflictError, match="already exists"):
        keyService.createKey(alice, NEW_PASSPHRASE)


def test_security_question_texts_are_exposed_without_answers(keyService, alice):
    assert keyService.securityQuestionTexts(alice) == []
    keyService.setupSecurityQuestions(alice, {"B question": "b", "A question": "a"})
    assert keyService.securityQuestionTexts(alice) == ["A question", "B question"]


def test_case1_requires_correct_security_answers_when_configured(keyService, accounts, alice):
    keyService.setupSecurityQuestions(alice, {"First pet?": "Rex"})
    code = confirm(keyService)
    with pytest.raises(UnauthorizedError, match="incorrect"):
        keyService.changePassphrase(alice, code, PASSPHRASE, NEW_PASSPHRASE, {"First pet?": "wrong"})


def test_case1_succeeds_with_correct_security_answers(keyService, vault, alice):
    keyService.setupSecurityQuestions(alice, {"First pet?": "Rex"})
    vault.encryptContent("alice", PASSPHRASE, b"diary entry")
    code = confirm(keyService)
    keyService.changePassphrase(alice, code, PASSPHRASE, NEW_PASSPHRASE, {"First pet?": " rex "})


def test_reset_without_rq4_confirmation_is_rejected(keyService, vault, alice):
    vault.encryptContent("alice", PASSPHRASE, b"diary entry")
    with pytest.raises(ValidationError, match="confirmation code"):
        keyService.changePassphrase(alice, "000000", PASSPHRASE, NEW_PASSPHRASE)


def test_case2_recover_with_recovery_code(keyService, vault, alice):
    keyVersion, ciphertext = vault.encryptContent("alice", PASSPHRASE, b"diary entry")
    recoveryCode = keyService.generateRecoveryCode(alice, PASSPHRASE)
    code = confirm(keyService)
    keyService.recoverWithRecoveryCode(alice, code, recoveryCode, NEW_PASSPHRASE)
    assert vault.decryptContent("alice", NEW_PASSPHRASE, keyVersion, ciphertext) == b"diary entry"


def test_generate_recovery_code_does_not_need_rq4_confirmation(keyService, vault, alice):
    vault.encryptContent("alice", PASSPHRASE, b"diary entry")
    vault_code = keyService.generateRecoveryCode(alice, PASSPHRASE)
    assert vault_code


def test_case3_reset_symmetric_key_keeps_old_files_encrypted_under_their_old_key(keyService, vault, alice):
    keyService.setupSecurityQuestions(alice, {"First pet?": "Rex"})
    oldVersion, ciphertext = vault.encryptContent("alice", PASSPHRASE, b"diary entry")
    code = confirm(keyService)
    recoveryCode = keyService.resetSymmetricKey(alice, code, NEW_PASSPHRASE, {"First pet?": "Rex"})
    assert recoveryCode
    # The old file is NOT wiped: it stays encrypted under its old key, so the old passphrase still opens it
    # (and the new one does not).
    assert vault.decryptContent("alice", PASSPHRASE, oldVersion, ciphertext) == b"diary entry"
    with pytest.raises(CorruptedDataError):
        vault.decryptContent("alice", NEW_PASSPHRASE, oldVersion, ciphertext)
    newVersion, newCiphertext = vault.encryptContent("alice", NEW_PASSPHRASE, b"fresh start")
    assert newVersion != oldVersion
    assert vault.decryptContent("alice", NEW_PASSPHRASE, newVersion, newCiphertext) == b"fresh start"


def test_reset_symmetric_key_rejects_wrong_security_answers(keyService, alice):
    keyService.setupSecurityQuestions(alice, {"First pet?": "Rex"})
    code = confirm(keyService)
    with pytest.raises(UnauthorizedError, match="incorrect"):
        keyService.resetSymmetricKey(alice, code, NEW_PASSPHRASE, {"First pet?": "wrong"})


def test_reset_symmetric_key_is_a_dead_end_without_security_questions_or_phone(keyService, alice):
    code = confirm(keyService)
    with pytest.raises(ValidationError, match="cannot be recovered"):
        keyService.resetSymmetricKey(alice, code, NEW_PASSPHRASE)


def test_reset_symmetric_key_falls_back_to_phone_when_security_questions_forgotten(keyService, accounts, alice, clock):
    keyService.setupSecurityQuestions(alice, {"First pet?": "Rex"})
    bindCode = accounts.requestPhoneVerification(alice, "+15551234567")
    accounts.verifyPhoneNumber(alice, bindCode)
    clock.now += 61  # past RQ7's 60s resend cooldown before a second phone code can be issued
    identityCode = keyService.requestPhoneIdentityCode(alice)
    code = confirm(keyService)
    recoveryCode = keyService.resetSymmetricKey(alice, code, NEW_PASSPHRASE, phoneCode=identityCode)
    assert recoveryCode


def test_reset_symmetric_key_rejected_while_on_hold(keyService, alice):
    keyService.setupSecurityQuestions(alice, {"First pet?": "Rex"})
    keyService.placeAccountOnHold(alice)
    code = confirm(keyService)
    with pytest.raises(UnauthorizedError, match="on hold"):
        keyService.resetSymmetricKey(alice, code, NEW_PASSPHRASE, {"First pet?": "Rex"})


def test_lift_account_hold_requires_identity_and_email_confirmation(keyService, alice):
    keyService.setupSecurityQuestions(alice, {"First pet?": "Rex"})
    keyService.placeAccountOnHold(alice)
    assert alice.isOnHold()
    code = confirm(keyService)
    keyService.liftAccountHold(alice, code, {"First pet?": "Rex"})
    assert not alice.isOnHold()


def test_reset_security_questions_with_remembered_answers(keyService, alice):
    keyService.setupSecurityQuestions(alice, {"First pet?": "Rex"})
    code = confirm(keyService)
    keyService.resetSecurityQuestions(alice, code, {"New question?": "answer"}, {"First pet?": "Rex"})
    assert alice.getSecurityQuestions().keys() == {"New question?"}


def test_reset_security_questions_phone_fallback_blocked_while_on_hold(keyService, accounts, alice, clock):
    keyService.setupSecurityQuestions(alice, {"First pet?": "Rex"})
    bindCode = accounts.requestPhoneVerification(alice, "+15551234567")
    accounts.verifyPhoneNumber(alice, bindCode)
    keyService.placeAccountOnHold(alice)
    clock.now += 61
    identityCode = keyService.requestPhoneIdentityCode(alice)
    code = confirm(keyService)
    with pytest.raises(UnauthorizedError, match="on hold"):
        keyService.resetSecurityQuestions(alice, code, {"New question?": "answer"}, phoneCode=identityCode)


def test_security_questions_lock_out_after_too_many_wrong_attempts(accounts, alice):
    accounts.setupSecurityQuestions(alice, {"First pet?": "Rex"})
    for _ in range(10):
        with pytest.raises(UnauthorizedError):
            accounts.verifyIdentity(alice, {"First pet?": "wrong"})
    assert accounts.hasUsableSecurityQuestions(alice) is False

