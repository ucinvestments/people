"""Shared access checks for the editor API."""

import hashlib
import json
import os
import re
from dataclasses import dataclass
from secrets import compare_digest
from typing import Optional, Tuple

from flask import current_app, g, jsonify, request
from psycopg import DataError, IntegrityError


@dataclass(frozen=True)
class Editor:
    name: str
    organizations: Optional[Tuple[int, ...]] = None


def _parse_accounts(config):
    accounts = json.loads(config)
    if not isinstance(accounts, dict) or not accounts:
        raise ValueError("Expected editor accounts")
    hashes = set()
    for name, record in accounts.items():
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", name)
                or name == "shared-pilot"
                or not isinstance(record, dict)
                or set(record) != {"token_sha256", "organization_ids"}):
            raise ValueError("Invalid editor account")
        digest = record["token_sha256"]
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest) or digest in hashes:
            raise ValueError("Invalid or duplicate editor token digest")
        hashes.add(digest)
        scope = record["organization_ids"]
        if scope is not None and (
            not isinstance(scope, list) or not scope
            or any(type(value) is not int or not 0 < value < 2**31 for value in scope)
        ):
            raise ValueError("Invalid editor organization scope")
    return accounts


def require_editor(allow_scoped=False):
    if request.method not in {"POST", "PUT"}:
        return None
    return authenticate_editor(allow_scoped=allow_scoped)


def authenticate_editor(allow_scoped=False):
    config = os.getenv("UC_ORGANISATIONS_EDITOR_ACCOUNTS")
    editor_key = os.getenv("UC_ORGANISATIONS_EDITOR_KEY")
    authorization = request.authorization
    token = (authorization.token or "") if authorization and authorization.type == "bearer" else ""

    if config is not None:
        try:
            accounts = _parse_accounts(config)
        except ValueError:
            current_app.logger.error("Invalid UC_ORGANISATIONS_EDITOR_ACCOUNTS configuration")
            return jsonify(error="Editor accounts are temporarily unavailable."), 503
        digest = hashlib.sha256(token.encode()).hexdigest()
        for name, record in accounts.items():
            if token and compare_digest(digest, record["token_sha256"]):
                scope = record["organization_ids"]
                if scope is not None and not allow_scoped:
                    return jsonify(error="This action requires an editor administrator."), 403
                g.directory_editor = Editor(name, None if scope is None else tuple(scope))
                return None
        return jsonify(error="Enter a valid editor key."), 401

    if not editor_key:
        return jsonify(error="Editing is disabled until an editor key is configured."), 503
    if not token or not compare_digest(token.encode(), editor_key.encode()):
        return jsonify(error="Enter a valid editor key."), 401
    g.directory_editor = Editor("shared-pilot")


def database_error(error):
    if isinstance(error, (DataError, IntegrityError)):
        return jsonify(error="The submitted values conflict with the database or have an invalid format."), 400
    current_app.logger.error("Editor database operation failed", exc_info=error)
    return jsonify(error="The database operation could not be completed."), 503
