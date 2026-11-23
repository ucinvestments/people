"""Shared access checks for the editor API."""

import os
from secrets import compare_digest

from flask import current_app, jsonify, request
from psycopg import DataError, IntegrityError


def require_editor():
    if request.method not in {"POST", "PUT"}:
        return None
    return authenticate_editor()


def authenticate_editor():
    editor_key = os.getenv("UC_ORGANISATIONS_EDITOR_KEY")
    if not editor_key:
        return jsonify(error="Editing is disabled until an editor key is configured."), 503

    authorization = request.authorization
    if (authorization is None or authorization.type != "bearer"
            or not compare_digest((authorization.token or "").encode(), editor_key.encode())):
        return jsonify(error="Enter a valid editor key."), 401


def database_error(error):
    if isinstance(error, (DataError, IntegrityError)):
        return jsonify(error="The submitted values conflict with the database or have an invalid format."), 400
    current_app.logger.error("Editor database operation failed", exc_info=error)
    return jsonify(error="The database operation could not be completed."), 503
