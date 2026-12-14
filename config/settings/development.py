import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env", interpolate=False)

from .base import *  # noqa: E402, F403

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
ALLOW_DEMO_DATA = True

if os.getenv("CIVIC_LOCAL_MAIL") == "1":
    EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
    EMAIL_FILE_PATH = Path(__file__).resolve().parents[2] / ".local-mail"
    EMAIL_FILE_PATH.mkdir(mode=0o700, exist_ok=True)
