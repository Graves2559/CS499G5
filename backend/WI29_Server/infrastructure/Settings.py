'''
Settings.py

All configuration comes from environment variables here, in one place. Nothing else reads the environment.
'''
import os
from dataclasses import dataclass

from psycopg.conninfo import make_conninfo


@dataclass(frozen=True)
class Settings:
    adminUsername: str
    adminPassword: str
    adminEmail: str
    postgresHost: str
    postgresPort: str
    postgresUser: str
    postgresPassword: str
    mongoUri: str
    mongoDatabase: str
    staticDir: str
    sessionSeconds: int = 12 * 60 * 60
    loginMaxFailures: int = 5
    registerMaxPerWindow: int = 10
    limitWindowSeconds: int = 60
    # Empty smtpHost means ConsoleEmailSender is used instead (prints the code; see Container.py). Set these
    # to send real email (e.g. smtp.gmail.com:587 with an app password).
    smtpHost: str = ""
    smtpPort: int = 587
    smtpUsername: str = ""
    smtpPassword: str = ""
    smtpFromAddress: str = ""
    smtpUseTls: bool = True
    # Every login attempt (successful or not) is appended here, in the same layout as `last`/`lastb` output.
    loginLogPath: str = "logins.txt"

    @staticmethod
    def fromEnv() -> "Settings":
        env = os.environ.get
        return Settings(
            adminUsername=env("ADMIN_USERNAME", "adminUsername"),
            adminPassword=env("ADMIN_PASSWORD", "password"),
            adminEmail=env("ADMIN_EMAIL", "admin@example.com"),
            postgresHost=env("POSTGRES_HOST", "localhost"),
            postgresPort=env("POSTGRES_PORT", "5432"),
            postgresUser=env("POSTGRES_USER", "postgres"),
            postgresPassword=env("POSTGRES_PASSWORD", "changeme"),
            mongoUri=env("MONGO_URI", "mongodb://localhost:27018"),
            mongoDatabase=env("MONGO_DATABASE", "UserFiles"),
            staticDir=env("STATIC_DIR", "dist"),
            smtpHost=env("SMTP_HOST", ""),
            smtpPort=int(env("SMTP_PORT", "587")),
            smtpUsername=env("SMTP_USERNAME", ""),
            smtpPassword=env("SMTP_PASSWORD", ""),
            smtpFromAddress=env("SMTP_FROM_ADDRESS", ""),
            smtpUseTls=env("SMTP_USE_TLS", "true").lower() not in ("false", "0", "no"),
            loginLogPath=env("LOGIN_LOG_PATH", "logins.txt"),
        )

    def conninfo(self, database: str) -> str:
        return make_conninfo(host=self.postgresHost, port=self.postgresPort, user=self.postgresUser,
                             password=self.postgresPassword, dbname=database)
