"""Seed and read the systemwide UC organization chart."""

import json
from pathlib import Path

from .models.organization import OrganizationModel

CHART_ROOT_PATH = "chart:uc"


def initialize_organization_chart(db):
    """Upgrade existing databases and seed the chart once in one transaction."""
    with db.transaction() as transaction:
        with transaction.get_cursor() as cursor:
            cursor.execute("""
                ALTER TABLE organizations ADD COLUMN IF NOT EXISTS chart_type TEXT
                CHECK (chart_type IN ('office', 'department', 'team', 'committee', 'position'))
            """)

        organizations = OrganizationModel(transaction)
        if organizations.find_by_directory_path(CHART_ROOT_PATH):
            return

        root_id = organizations.create({
            "slug": "uc-org-root",
            "name": "UC Organisations",
            "description": "University of California organizations and reporting lines",
            "chart_type": "office",
            "directory_path": CHART_ROOT_PATH,
        })
        seed = Path(__file__).with_name("uc_investments_chart.json")
        _seed_children(organizations, json.loads(seed.read_text(encoding="utf-8")), root_id, 1)


def _seed_children(organizations, nodes, parent_id, level):
    for node in nodes:
        node_id = organizations.create({
            "slug": node["id"],
            "name": node["name"],
            "description": node.get("description"),
            "chart_type": node.get("type"),
            "hierarchy_level": level,
            "parent_id": parent_id,
        })
        _seed_children(organizations, node.get("children", []), node_id, level + 1)


def read_organization_chart(db):
    """Read one consistent snapshot of the active hierarchy."""
    with db.get_cursor() as cursor:
        cursor.execute("""
            WITH RECURSIVE chart AS (
                SELECT id, parent_id, name, description, chart_type
                FROM organizations WHERE directory_path = %s
                UNION
                SELECT org.id, org.parent_id, org.name, org.description, org.chart_type
                FROM organizations org
                JOIN chart ON org.parent_id = chart.id
                WHERE org.is_active IS TRUE
            )
            SELECT * FROM chart ORDER BY id
        """, (CHART_ROOT_PATH,))
        rows = cursor.fetchall()

    nodes = {
        row["id"]: {
            "id": str(row["id"]),
            "name": row["name"],
            "description": row["description"],
            "type": row["chart_type"],
            "children": [],
        }
        for row in rows
    }
    root = None
    for row in rows:
        node = nodes[row["id"]]
        if row["parent_id"] is None:
            root = node
        elif row["parent_id"] in nodes:
            nodes[row["parent_id"]]["children"].append(node)
    return root
