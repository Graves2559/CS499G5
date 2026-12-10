'''
Container.py

Composition root: the only place that knows every concrete class. It builds the infrastructure, hands it to the
use cases through their ports, and returns the assembled services. Nothing else constructs infrastructure.
'''
import time
from dataclasses import dataclass
from typing import Optional

from AI.application.ModelCatalogService import ModelCatalogService
from AI.application.AIWorkflowService import AIWorkflowService
from AI.application.LLMService import LLMService
from AI.application.OCRService import OCRService
from AI.infrastructure.OllamaEngine import OllamaEngine
from AI.infrastructure.OCRModelRouter import OCRModelRouter
from AI.infrastructure.RapidOCREngine import RapidOCREngine
from AI.infrastructure.CRNNEngine import CRNNEngine
from AI.infrastructure.LineCropper import LineCropper
from AI.infrastructure.LineSegmentingOCREngine import LineSegmentingOCREngine
from AI.infrastructure.StaticModelCatalog import StaticModelCatalog
from AI.infrastructure.TrOCREngine import TrOCREngine
from Security.application.EncryptionManager import EncryptionManager
from Security.infrastructure.Cypher import Cypher
from Security.infrastructure.InMemoryResetConfirmations import InMemoryResetConfirmations
from Security.infrastructure.KeyRecordDatabaseAdapter import KeyRecordDatabaseAdapter
from UserLogin.application.UserManager import UserManager
from UserLogin.infrastructure.ScryptPasswordHasher import ScryptPasswordHasher
from UserLogin.infrastructure.UserDatabaseAdapter import UserDatabaseAdapter
from WI29_Server.application.AuthService import AuthService
from WI29_Server.application.ChatService import ChatService
from WI29_Server.application.FileService import FileService
from WI29_Server.application.KeyService import KeyService
from WI29_Server.application.Ports import SmsSender
from WI29_Server.infrastructure.ConsoleEmailSender import ConsoleEmailSender
from WI29_Server.infrastructure.ConsoleSmsSender import ConsoleSmsSender
from WI29_Server.infrastructure.FileLoginLog import FileLoginLog
from WI29_Server.infrastructure.MemoryStores import InMemorySessionStore, SlidingWindowLimiter
from WI29_Server.infrastructure.MongoContentStore import MongoContentStore
from WI29_Server.infrastructure.PostgresChatRepository import PostgresChatRepository
from WI29_Server.infrastructure.PostgresFileRepositories import PostgresFileIndex, PostgresFolderRepository
from WI29_Server.infrastructure.Settings import Settings
from WI29_Server.infrastructure.SmtpEmailSender import SmtpEmailSender


@dataclass
class Container:
    settings: Settings
    auth: AuthService
    files: FileService
    chats: ChatService
    keys: KeyService
    models: ModelCatalogService
    aiWorkflow: AIWorkflowService
    smsSender: SmsSender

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

    userManager = UserManager(UserDatabaseAdapter(s.conninfo("user_db")), ScryptPasswordHasher())
    # EncryptionManager (Security's facade) is the SymmetricKeyVault port's real implementation -- it is
    # passed in directly (structural typing) rather than through a WI29_Server-specific adapter class.
    vault = EncryptionManager(
        KeyRecordDatabaseAdapter(s.conninfo("keyrecord_db")), Cypher(), InMemoryResetConfirmations(),
    )
    files = FileService(
        PostgresFolderRepository(s.conninfo("indexDB")),
        PostgresFileIndex(s.conninfo("indexDB")),
        MongoContentStore(s.mongoUri, s.mongoDatabase),
        vault=vault,
    )
    chats = ChatService(PostgresChatRepository(s.conninfo("indexDB")))
    auth = AuthService(
        userManager,
        InMemorySessionStore(s.sessionSeconds),
        SlidingWindowLimiter(s.loginMaxFailures, s.limitWindowSeconds),
        SlidingWindowLimiter(s.registerMaxPerWindow, s.limitWindowSeconds),
        emailSender=(SmtpEmailSender(s.smtpHost, s.smtpPort, s.smtpUsername, s.smtpPassword,
                                     s.smtpFromAddress, s.smtpUseTls)
                    if s.smtpHost else ConsoleEmailSender()),
        onSignedIn=files.ensureDefaultFolders,  # everyone who signs in has their default folders
        loginLog=FileLoginLog(s.loginLogPath),
    )
    keys = KeyService(userManager, vault)
    # RQ6: no real SMS provider is configured yet -- prints to the server logs instead, mirroring
    # ConsoleEmailSender until a real provider (e.g. Twilio) is wired in the same way SmtpEmailSender was.
    smsSender = ConsoleSmsSender()
    models = ModelCatalogService(StaticModelCatalog())
    line_cropper = LineCropper()
    ocr = OCRService(OCRModelRouter({
        "rapidocr-standard": RapidOCREngine(),
        "trocr-handwritten": LineSegmentingOCREngine(line_cropper, TrOCREngine()),
        "CRNN": LineSegmentingOCREngine(line_cropper, CRNNEngine()),
    }))
    aiWorkflow = AIWorkflowService(ocr, LLMService(OllamaEngine()))
    return Container(s, auth, files, chats, keys, models, aiWorkflow, smsSender)
