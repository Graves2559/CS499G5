'''
Schemas.py

Request bodies of the HTTP API (the shape and size limits of what clients send).
'''
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class LoginBody(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=500)


class RegisterBody(BaseModel):
    username: str = Field(max_length=64)
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class VerifyRegistrationBody(BaseModel):
    username: str = Field(max_length=64)
    code: str = Field(max_length=10)


class ResendCodeBody(BaseModel):
    username: str = Field(max_length=64)


class PasswordResetRequestBody(BaseModel):
    identifier: str = Field(max_length=200)  # username or email


class PasswordResetConfirmBody(BaseModel):
    identifier: str = Field(max_length=200)
    code: str = Field(max_length=10)
    newPassword: str = Field(max_length=200)


class FolderBody(BaseModel):
    id: str
    parentId: Optional[str] = None
    name: str = Field(max_length=120)
    description: str = Field(default="", max_length=300)


class EntryPatch(BaseModel):
    name: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=300)
    favorite: Optional[bool] = None


class ChatBody(BaseModel):
    title: str = Field(max_length=500)
    data: Dict[str, Any]  # opaque to the server; ChatService limits its size


class EncryptChoiceBody(BaseModel):
    encryptChoice: bool


class SecurityQuestionsBody(BaseModel):
    questions: Dict[str, str] = Field(max_length=10)  # question -> answer


class ChangePassphraseBody(BaseModel):
    confirmationCode: str = Field(max_length=10)
    oldPassphrase: str = Field(max_length=500)
    newPassphrase: str = Field(max_length=500)
    securityAnswers: Optional[Dict[str, str]] = None


class GenerateRecoveryCodeBody(BaseModel):
    passphrase: str = Field(max_length=500)


class CreateKeyBody(BaseModel):
    passphrase: str = Field(max_length=500)


class RecoverWithCodeBody(BaseModel):
    confirmationCode: str = Field(max_length=10)
    recoveryCode: str = Field(max_length=200)
    newPassphrase: str = Field(max_length=500)


class WipeAndReprovisionBody(BaseModel):
    confirmationCode: str = Field(max_length=10)
    newPassphrase: str = Field(max_length=500)


class RotateKeyBody(BaseModel):
    symmetricKey: str = Field(max_length=500)


class EncryptFileBody(BaseModel):
    # Only needed the very first time (creating the account key) or on a legacy key -- see FileService.
    symmetricKey: Optional[str] = Field(default=None, max_length=500)


class PhoneNumberBody(BaseModel):
    phoneNumber: str = Field(max_length=20)


class PhoneCodeBody(BaseModel):
    code: str = Field(max_length=10)


class LiftHoldBody(BaseModel):
    confirmationCode: str = Field(max_length=10)
    securityAnswers: Optional[Dict[str, str]] = None
    phoneCode: Optional[str] = Field(default=None, max_length=10)


class ResetSecurityQuestionsBody(BaseModel):
    confirmationCode: str = Field(max_length=10)
    newQuestions: Dict[str, str] = Field(max_length=10)
    securityAnswers: Optional[Dict[str, str]] = None
    phoneCode: Optional[str] = Field(default=None, max_length=10)


class ResetSymmetricKeyBody(BaseModel):
    confirmationCode: str = Field(max_length=10)
    newPassphrase: str = Field(max_length=500)
    securityAnswers: Optional[Dict[str, str]] = None
    phoneCode: Optional[str] = Field(default=None, max_length=10)


class ResetKeyWithCurrentBody(BaseModel):
    confirmationCode: str = Field(max_length=10)
    currentKey: str = Field(max_length=500)
    newKey: str = Field(max_length=500)


class ResetKeyWithRecoveryBody(BaseModel):
    confirmationCode: str = Field(max_length=10)
    recoveryCode: str = Field(max_length=200)
    newKey: str = Field(max_length=500)
