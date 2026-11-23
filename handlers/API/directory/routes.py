"""Public directory reads and editor-only appointment writes."""

from datetime import date

from flask import Blueprint, g, jsonify, request
from psycopg import Error

from database import get_db_connection
from database.repositories import directory, directory_review
from handlers.API.editor import authenticate_editor, database_error, require_editor

directory_api = Blueprint("directory_api", __name__, url_prefix="/api/directory")
directory_api.register_error_handler(Error, database_error)

MAX_ID = 2**31 - 1


@directory_api.before_request
def authorize_directory_write():
    scoped_routes = {"directory_api.create_appointment", "directory_api.update_appointment"}
    return require_editor(allow_scoped=request.endpoint in scoped_routes)


@directory_api.after_request
def disable_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def _offset(name):
    value = request.args.get(name, "0")
    if not value.isascii() or not value.isdecimal() or len(value) > 10:
        raise ValueError(f"{name} must be a nonnegative integer.")
    return int(value)


def _positive_id(value):
    return type(value) is int and 0 < value <= MAX_ID


def _invalid(message):
    return jsonify(error=message), 400


@directory_api.get("/root")
@directory_api.get("/organizations/<int:organization_id>")
def get_organization(organization_id=None):
    if organization_id is not None and not _positive_id(organization_id):
        return jsonify(error="Organization not found."), 404
    try:
        child_offset = _offset("child_offset")
        roster_offset = _offset("roster_offset")
    except ValueError as error:
        return _invalid(str(error))
    organization = directory.read_organization(
        get_db_connection(), organization_id, child_offset, roster_offset
    )
    if organization is None:
        return jsonify(error="Organization not found."), 404
    return jsonify(organization)


@directory_api.get("/people/<int:person_id>")
def get_person(person_id):
    if not _positive_id(person_id):
        return jsonify(error="Person not found."), 404
    person = directory.read_person(get_db_connection(), person_id)
    if person is None:
        return jsonify(error="Person not found."), 404
    return jsonify(person)


@directory_api.get("/search")
def search():
    query = request.args.get("q", "").strip()
    if "\0" in query or len(query) > 200:
        return _invalid("Enter a valid search term of up to 200 characters.")
    try:
        offset = _offset("offset")
    except ValueError as error:
        return _invalid(str(error))
    if not query:
        return jsonify(results=[], next_offset=None)
    return jsonify(directory.search_directory(get_db_connection(), query, offset))


@directory_api.get("/reviews")
def list_reviews():
    denied = authenticate_editor()
    if denied is not None:
        return denied
    try:
        offset = _offset("offset")
    except ValueError as error:
        return _invalid(str(error))
    return jsonify(directory_review.open_items(get_db_connection(), offset))


@directory_api.put("/reviews/<int:item_id>")
def acknowledge_review(item_id):
    payload = request.get_json(silent=True)
    revision = payload.get("revision") if isinstance(payload, dict) else None
    if not _positive_id(item_id) or not _positive_id(revision):
        return _invalid("Provide a valid review item and revision.")
    item = directory_review.acknowledge(get_db_connection(), item_id, revision)
    if item is None:
        return jsonify(error="This review item has changed. Reload the queue and try again."), 409
    return jsonify(item)


def _optional_date(payload, field):
    value = payload.get(field)
    if value is None:
        return None
    try:
        parsed = date.fromisoformat(value)
        if value == parsed.isoformat():
            return parsed
    except (TypeError, ValueError):
        pass
    raise ValueError(f"{field} must be a date in YYYY-MM-DD format or null.")


@directory_api.post("/appointments")
def create_appointment():
    payload = request.get_json(silent=True)
    fields = {"person_id", "position_id", "start_date", "end_date", "is_public"}
    if not isinstance(payload, dict) or payload.keys() - fields:
        return _invalid("Provide a valid appointment.")
    person_id = payload.get("person_id")
    position_id = payload.get("position_id")
    if not _positive_id(person_id) or not _positive_id(position_id):
        return _invalid("A valid person and position ID are required.")
    is_public = payload.get("is_public", False)
    if type(is_public) is not bool:
        return _invalid("is_public must be true or false.")
    try:
        start_date = _optional_date(payload, "start_date")
        end_date = _optional_date(payload, "end_date")
    except ValueError as error:
        return _invalid(str(error))
    if start_date and end_date and start_date > end_date:
        return _invalid("The end date must be on or after the start date.")

    editor = g.directory_editor
    try:
        appointment_id = directory.create_appointment(
            get_db_connection(), person_id, position_id, start_date, end_date, is_public,
            actor=editor.name, organization_ids=editor.organizations,
        )
    except directory.OutsideOrganizationScope:
        return jsonify(error="Position not found."), 404
    if appointment_id is None:
        return jsonify(error="An appointment already exists for this person, position and start date."), 409
    return jsonify(id=appointment_id), 201


@directory_api.put("/appointments/<int:appointment_id>")
def update_appointment(appointment_id):
    if not _positive_id(appointment_id):
        return jsonify(error="Appointment not found."), 404
    changes = request.get_json(silent=True)
    if not isinstance(changes, dict) or not changes or changes.keys() - {"end_date", "is_public"}:
        return _invalid("Provide an end date or visibility change.")
    if "is_public" in changes and type(changes["is_public"]) is not bool:
        return _invalid("is_public must be true or false.")
    if "end_date" in changes:
        try:
            changes["end_date"] = _optional_date(changes, "end_date")
        except ValueError as error:
            return _invalid(str(error))
    editor = g.directory_editor
    record_id = directory.update_appointment(
        get_db_connection(), appointment_id, changes,
        actor=editor.name, organization_ids=editor.organizations,
    )
    if record_id is None:
        return jsonify(error="Appointment not found."), 404
    return jsonify(id=record_id)
