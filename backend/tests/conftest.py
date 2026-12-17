"""Shared pytest configuration.

Tests must never write into the real local application database under
``artifacts/app_data``. Redirect the default database path to a throwaway
directory before test modules are imported so even a test that forgets to set
``app_env="test"`` or an explicit ``application_database_path`` stays isolated.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path


_TEST_DATABASE_DIR = Path(tempfile.mkdtemp(prefix="chatbot-tests-"))
os.environ["APPLICATION_DATABASE_PATH"] = str(
    _TEST_DATABASE_DIR / "chatbot.sqlite3"
)


def pytest_sessionfinish(session, exitstatus) -> None:
    shutil.rmtree(_TEST_DATABASE_DIR, ignore_errors=True)
