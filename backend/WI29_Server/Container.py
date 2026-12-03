'''
Container.py

Composition root: the only place that knows every concrete class. It builds the infrastructure, hands it to the
use cases through their ports, and returns the assembled services. Nothing else constructs infrastructure.
'''
import time
from dataclasses import dataclass
from typing import Optional

from Database.KeyRecordDatabaseAdapter import KeyRecordDatabaseAdapter
from Database.PostgresFileIndex import PostgresFileIndex
from Database.StorageFolderDatabaseAdapter import StorageFolderDatabaseAdapter
from Database.UserDatabaseAdapter import UserDatabaseAdapter
from AI.application.ModelCatalogService import ModelCatalogService
from AI.application.AIWorkflowService import AIWorkflowService
from AI.application.LLMService import LLMService
from AI.application.OCRService import OCRService
from AI.infrastructure.OllamaEngine import OllamaEngine
from AI.infrastructure.OCRModelRouter import OCRModelRouter
from AI.infrastructure.RapidOCREngine import RapidOCREngine
from AI.infrastructure.CRNNEngine import CRNNEngine
from AI.infrastructure.StaticModelCatalog import StaticModelCatalog
from AI.infrastructure.TrOCREngine import TrOCREngine
from Security.application.EncryptionManager import EncryptionManager
from Security.infrastructure.Cypher import Cypher
from Security.infrastructure.InMemoryResetConfirmations import InMemoryResetConfirmations
from UserLogin.application.UserManager import UserManager
from UserLogin.infrastructure.ConsoleEmailSender import ConsoleEmailSender
from UserLogin.infrastructure.ConsoleSmsSender import ConsoleSmsSender
from UserLogin.infrastructure.ScryptPasswordHasher import ScryptPasswordHasher
from UserLogin.infrastructure.SmtpEmailSender import SmtpEmailSender
from WI29_Server.application.AuthService import AuthService
from WI29_Server.application.FileService import FileService
from WI29_Server.application.KeyService import KeyService
from WI29_Server.infrastructure.MemoryStores import InMemorySessionStore, SlidingWindowLimiter
from WI29_Server.infrastructure.MongoContentStore import MongoContentStore
from WI29_Server.infrastructure.Settings import Settings


@dataclass
class Container:
    settings: Settings
    auth: AuthService
    files: FileService
    keys: KeyService
    # Shared with KeyRoutes (RQ4's confirmation email) -- UserManager uses the same instance for RQ1/RQ3.
    emailSender: object
    models: ModelCatalogService
    aiWorkflow: AIWorkflowService

    # The databases may still be starting when the server starts, so this retries. The web server stays up meanwhile.
    def seedAdmin(self, attempts: int = 30, delaySeconds: float = 2):
        s = self.settings
        for _ in range(attempts):
            try:
                self.auth.seedAccount(s.adminUsername, s.adminEmail, s.adminPassword)
                self.files.ensureDefaultFolders(s.adminUsername)
                print("Admin account ready.")
                return
            except Exception as error:
                print(f"Waiting for the databases ({error})...")
                time.sleep(delaySeconds)
        print("Could not seed the admin account; logins will fail until the databases are reachable.")


def buildContainer(settings: Optional[Settings] = None) -> Container:
    s = settings or Settings.fromEnv()

    # Falls back to logging codes to the server console when SMTP isn't configured (e.g. local dev).
    emailSender = (
        SmtpEmailSender(s.smtpHost, s.smtpPort, s.smtpUsername, s.smtpPassword, s.smtpFromAddress, s.smtpUseTls)
        if s.smtpHost else ConsoleEmailSender()
    )
    # AuthService is the one that emails verification codes (registration, resend and profile email changes),
    # so UserManager gets no emailSender -- otherwise every code would be sent twice.
    userManager = UserManager(UserDatabaseAdapter(s.conninfo("user_db")), ScryptPasswordHasher(),
                              smsSender=ConsoleSmsSender())
    # EncryptionManager (Security's facade) is the SymmetricKeyVault port's real implementation -- it is
    # passed in directly (structural typing) rather than through a WI29_Server-specific adapter class.
    vault = EncryptionManager(
        KeyRecordDatabaseAdapter(s.conninfo("keyrecord_db")), Cypher(), InMemoryResetConfirmations(),
    )
    files = FileService(
        StorageFolderDatabaseAdapter(s.conninfo("indexDB")),
        PostgresFileIndex(s.conninfo("indexDB")),
        MongoContentStore(s.mongoUri, s.mongoDatabase),
        vault=vault,
    )
    auth = AuthService(
        userManager,
        InMemorySessionStore(s.sessionSeconds),
        SlidingWindowLimiter(s.loginMaxFailures, s.limitWindowSeconds),
        SlidingWindowLimiter(s.registerMaxPerWindow, s.limitWindowSeconds),
        emailSender=emailSender,
        resendLimiter=SlidingWindowLimiter(s.resendMaxPerWindow, s.resendWindowSeconds),
        onSignedIn=files.ensureDefaultFolders,  # everyone who signs in has their default folders
    )
    keys = KeyService(userManager, vault)
    models = ModelCatalogService(StaticModelCatalog())
    aiWorkflow = AIWorkflowService(
        OCRService(OCRModelRouter({
            "rapidocr-standard": RapidOCREngine(),
            "trocr-handwritten": TrOCREngine(),
            "CRNN": CRNNEngine(),
        })),
        LLMService(OllamaEngine()),
    )
    return Container(s, auth, files, keys, emailSender, models, aiWorkflow)
