"""Organization data endpoints."""

from flask import Blueprint, jsonify, request
from psycopg import Error

from common.utils import load_organization_data, normalize_name
from database import get_db_connection, OrganizationModel, CategoryModel
from database.organization_chart import CHART_ROOT_PATH, read_organization_chart
from ..editor import database_error, require_editor

organizations_api = Blueprint("organizations_api", __name__, url_prefix="/api")
organizations_api.before_request(require_editor)
organizations_api.register_error_handler(Error, database_error)

ORGANIZATION_FIELDS = {
    "name",
    "slug",
    "description",
    "main_url",
    "hierarchy_level",
    "full_path",
    "parent_id",
    "category_id",
    "directory_path",
    "start_date",
    "end_date",
    "is_active",
    "chart_type",
}


@organizations_api.get("/organization/<path:org_dir>")
def get_organization(org_dir: str):
    """Return stored organization data for a given directory."""
    org_data = load_organization_data(org_dir)
    if not org_data:
        return jsonify({"error": "Organization not found"}), 404
    return jsonify(org_data)


@organizations_api.get("/organizations/chart")
def get_organization_chart():
    chart = read_organization_chart(get_db_connection())
    if chart is None:
        return jsonify(error="The UC organization chart has not been initialized."), 503
    return jsonify(chart), 200, {"Cache-Control": "no-store"}


def _resolve_category(category_model, payload):
    """Resolve category using provided identifiers."""
    if payload.get("category_id") is not None:
        return payload["category_id"]

    category_slug = payload.get("category_slug")
    if not category_slug:
        return None

    category = category_model.find_by_slug(category_slug)
    if not category:
        raise ValueError(f"Category not found for slug '{category_slug}'")
    return category["id"]


def _resolve_parent(org_model, payload):
    """Resolve parent organization id using supplied identifiers."""
    if payload.get("parent_id") is not None:
        return payload["parent_id"]

    directory_path = payload.get("parent_directory_path")
    if directory_path:
        parent = org_model.find_by_directory_path(directory_path)
        if parent:
            return parent["id"]

    parent_slug = payload.get("parent_slug")
    if parent_slug:
        parent = org_model.find_by_slug(parent_slug)
        if parent:
            return parent["id"]

    if directory_path or parent_slug:
        raise ValueError("The specified parent organization could not be found.")
    return None


@organizations_api.post("/organizations")
def create_organization_entry():
    """Create or upsert an organization record."""
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify(error="An organization object is required."), 400
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        return jsonify({"error": "Organization name is required"}), 400
    if payload.get("directory_path") == CHART_ROOT_PATH:
        return jsonify(error="The chart root path is reserved."), 400

    slug = payload.get("slug") or normalize_name(name)

    db = get_db_connection()
    org_model = OrganizationModel(db)
    category_model = CategoryModel(db)

    try:
        category_id = _resolve_category(category_model, payload)
        parent_id = _resolve_parent(org_model, payload)

        extra_fields = {
            key: payload.get(key)
            for key in ORGANIZATION_FIELDS
            if key not in {"name", "slug", "parent_id", "category_id", "directory_path"}
            and payload.get(key) is not None
        }

        org_id = org_model.upsert_organization(
            slug=slug,
            name=name,
            parent_id=parent_id,
            category_id=category_id,
            directory_path=payload.get("directory_path"),
            **extra_fields,
        )

        record = org_model.find_by_id(org_id)
        return jsonify(record), 201

    except ValueError as err:
        return jsonify({"error": str(err)}), 400


def _resolve_organization(org_model, payload):
    """
    Locate an organization using id, directory_path, slug, or name.

    Raises:
        ValueError when multiple matches occur.
    """
    identifier = payload.get("id") or payload.get("organization_id")
    if identifier is not None:
        try:
            identifier = int(identifier)
        except (TypeError, ValueError):
            identifier = None

    if identifier:
        record = org_model.find_by_id(identifier)
        if record:
            return record

    directory_path = payload.get("directory_path")
    if directory_path:
        record = org_model.find_by_directory_path(directory_path)
        if record:
            return record

    slug = payload.get("slug")
    if slug:
        parent_id = payload.get("parent_id")
        record = org_model.find_by_slug(slug, parent_id)
        if record:
            return record
        # Fallback to root-level slug when parent unspecified
        record = org_model.find_by_slug(slug)
        if record:
            return record

    name = payload.get("name")
    if not name and payload.get("lookup"):
        name = payload["lookup"].get("name")
        if payload["lookup"].get("slug") and not slug:
            slug = payload["lookup"]["slug"]

    if not name and slug:
        matches = org_model.search_by_name(slug, limit=2)
    elif name:
        matches = org_model.search_by_name(name, limit=2)
    else:
        matches = []

    if not matches:
        return None

    exact_matches = [
        match for match in matches if match.get("name", "").lower() == (name or slug or "").lower()
    ]

    if len(matches) > 1 and len(exact_matches) != 1:
        raise ValueError("Multiple organizations matched the supplied identifier; provide an ID.")

    return exact_matches[0] if exact_matches else matches[0]


@organizations_api.put("/organizations")
def update_organization_entry():
    """Update organization details."""
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict) or not payload:
        return jsonify({"error": "Request body is required"}), 400

    with get_db_connection().transaction() as db:
        with db.get_cursor() as cursor:
            cursor.execute("LOCK TABLE organizations IN SHARE ROW EXCLUSIVE MODE")
        return _update_organization(db, payload)


def _update_organization(db, payload):
    org_model = OrganizationModel(db)
    category_model = CategoryModel(db)

    try:
        record = _resolve_organization(org_model, payload)
    except ValueError as err:
        return jsonify({"error": str(err)}), 409

    if not record:
        return jsonify({"error": "Organization not found"}), 404

    updates_source = payload.get("updates", payload)
    if not isinstance(updates_source, dict):
        return jsonify(error="An updates object is required."), 400
    if updates_source.get("directory_path") == CHART_ROOT_PATH:
        return jsonify(error="The chart root path is reserved."), 400

    try:
        category_id = _resolve_category(category_model, updates_source)
        parent_id = _resolve_parent(org_model, updates_source)
        if parent_id is not None:
            parent_id = int(parent_id)
    except (ValueError, TypeError) as err:
        return jsonify({"error": str(err)}), 400

    if category_id is not None:
        updates_source["category_id"] = category_id

    if parent_id is not None:
        if parent_id == record["id"] or any(
            node["id"] == parent_id for node in org_model.get_all_descendants(record["id"])
        ):
            return jsonify(error="An organization cannot be moved under itself or one of its descendants."), 400
        updates_source["parent_id"] = parent_id

    update_data = {
        key: updates_source.get(key)
        for key in ORGANIZATION_FIELDS
        if updates_source.get(key) is not None
    }

    if not update_data:
        return jsonify({"error": "No updatable fields supplied"}), 400
    if record["directory_path"] == CHART_ROOT_PATH and (
        {"parent_id", "directory_path", "is_active"} & update_data.keys()
    ):
        return jsonify(error="The chart root must remain active and in place."), 400

    org_model.update(record["id"], update_data)
    refreshed = org_model.find_by_id(record["id"])
    return jsonify(refreshed), 200
