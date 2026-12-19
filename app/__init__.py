"""IT Support Diagnostic & Case Management System application factory."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from flask import Flask

from app.database.db import Database
from app.knowledge.knowledge_base import KnowledgeBase
from app.routes import bp
from app.services.incident_service import IncidentService
from app.services.seed_service import seed_demo_incidents


def create_app(
    db_path: str | Path | None = None,
    data_dir: str | Path | None = None,
    testing: bool = False,
    csrf_enabled: bool | None = None,
    seed_demo: bool | None = None,
) -> Flask:
    """Create and configure the Flask web application."""
    app = Flask(__name__)

    env_secret = os.environ.get("SECRET_KEY")
    if env_secret:
        app.secret_key = env_secret
    elif testing:
        app.secret_key = "test-secret-key"
    else:
        app.secret_key = secrets.token_hex(32)

    app.config["TESTING"] = testing
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["CSRF_ENABLED"] = (not testing) if csrf_enabled is None else csrf_enabled

    db = Database(db_path=db_path)
    db.init_db()

    kb = KnowledgeBase(data_dir=data_dir)
    kb.load_all()

    incident_service = IncidentService(db, kb)
    should_seed = (
        seed_demo
        if seed_demo is not None
        else (
            not testing
            and os.environ.get("DEMO_SEED", "").strip().lower() in {"1", "true", "yes"}
        )
    )
    if should_seed:
        seed_demo_incidents(incident_service)

    app.config["DATABASE"] = db
    app.config["KNOWLEDGE_BASE"] = kb
    app.config["INCIDENT_SERVICE"] = incident_service

    app.register_blueprint(bp)
    return app
