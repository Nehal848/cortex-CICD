"""
Shared test fixtures for CortexCICD test suite.
Uses in-memory SQLite so tests never touch cortex.db.
"""
import pytest
from app.app import create_app


import tempfile
import os

_temp_db_fd, _temp_db_path = tempfile.mkstemp(suffix=".db")

_TEST_CONFIG = {
    "TESTING":                    True,
    "SQLALCHEMY_DATABASE_URI":    f"sqlite:///{_temp_db_path}",
    "WTF_CSRF_ENABLED":           False,
    "SECRET_KEY":                 "test-secret",
    "GITHUB_WEBHOOK_SECRET":      "",
    "JENKINS_WEBHOOK_SECRET":     "",
    "ALERTMANAGER_TOKEN":         "",
    "STRICT_WEBHOOK_VERIFICATION": False,
}


@pytest.fixture(scope="function")
def app(monkeypatch):
    """Fresh Flask app per test with cleared DB and isolated webhook env."""
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "")
    monkeypatch.setenv("JENKINS_WEBHOOK_SECRET", "")
    monkeypatch.setenv("ALERTMANAGER_TOKEN", "")
    monkeypatch.setenv("STRICT_WEBHOOK_VERIFICATION", "false")
    application = create_app(test_config=_TEST_CONFIG)
    with application.app_context():
        from app.db import db
        db.drop_all()
        db.create_all()
        yield application


@pytest.fixture(scope="function")
def client(app):
    """Authenticated test client."""
    with app.test_client() as c:
        with c.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "admin"
            sess["role"] = "admin"
        yield c


@pytest.fixture(scope="function")
def anon_client(app):
    """Unauthenticated test client."""
    with app.test_client() as c:
        yield c
