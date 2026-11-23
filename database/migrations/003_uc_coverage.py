"""Seed source-backed navigation for University of California locations and programs."""

from database.organization_chart import CHART_ROOT_PATH, initialize_organization_chart


LOCATIONS = "https://www.universityofcalifornia.edu/about-uc/campuses-locations"
HEALTH = "https://health.universityofcalifornia.edu/patient-care/academic-health-centers"
LABS = "https://www.ucop.edu/laboratory-management/"

COVERAGE = (
    ("campuses", "UC Campuses", LOCATIONS, "Navigation group for UC’s ten campuses.", (
        ("berkeley", "UC Berkeley", "https://www.berkeley.edu/"),
        ("davis", "UC Davis", "https://www.ucdavis.edu/"),
        ("irvine", "UC Irvine", "https://uci.edu/"),
        ("los-angeles", "UCLA", "https://www.ucla.edu/"),
        ("merced", "UC Merced", "https://www.ucmerced.edu/"),
        ("riverside", "UC Riverside", "https://www.ucr.edu/"),
        ("san-diego", "UC San Diego", "https://ucsd.edu/"),
        ("san-francisco", "UC San Francisco", "https://www.ucsf.edu/"),
        ("santa-barbara", "UC Santa Barbara", "https://www.ucsb.edu/"),
        ("santa-cruz", "UC Santa Cruz", "https://www.ucsc.edu/"),
    )),
    ("academic-health-centers", "UC Academic Health Centers", HEALTH,
     "Navigation group for UC’s academic health centers.", (
         ("uc-davis-health", "UC Davis Health", "https://health.ucdavis.edu/"),
         ("uc-san-diego-health", "UC San Diego Health", "https://health.ucsd.edu/"),
         ("uci-health", "UCI Health", "https://www.ucihealth.org/"),
         ("ucla-health", "UCLA Health", "https://www.uclahealth.org/"),
         ("ucr-health", "UCR Health", "https://www.ucrhealth.org/"),
         ("ucsf-health", "UCSF Health", "https://www.ucsfhealth.org/"),
    )),
    ("national-laboratory-oversight", "National Laboratory Oversight", LABS,
     "Navigation group for U.S. Department of Energy laboratories that UC helps manage.", (
         ("lawrence-berkeley", "Lawrence Berkeley National Laboratory", "https://www.lbl.gov/"),
         ("lawrence-livermore", "Lawrence Livermore National Laboratory", "https://www.llnl.gov/"),
         ("los-alamos", "Los Alamos National Laboratory", "https://www.lanl.gov/"),
    )),
    ("systemwide-programs", "UC Systemwide Programs", LOCATIONS,
     "Navigation group for programs in UC’s systemwide locations inventory.", (
         ("uc-anr", "UC Agriculture and Natural Resources", "https://ucanr.edu/"),
         ("uc-nature", "UC Nature", "https://ucnature.org/"),
         ("cosmos", "COSMOS", "https://cosmos-ucop.ucdavis.edu/"),
         ("mesa", "MESA", "https://mesa.ucop.edu/"),
         ("california-digital-library", "California Digital Library", "https://cdlib.org/"),
         ("uc-libraries", "UC Libraries", "https://libraries.universityofcalifornia.edu/"),
         ("uc-press", "UC Press", "https://www.ucpress.edu/"),
    )),
    ("ucop", "UC Office of the President", "https://www.ucop.edu/organization/index.html",
     "Organization directory for the systemwide Office of the President.", ()),
    ("academic-senate", "UC Academic Senate", "https://senate.universityofcalifornia.edu/",
     "Systemwide Academic Senate and faculty shared governance.", ()),
)


def _ensure_organization(cursor, parent_id, level, slug, name, url, description=None):
    cursor.execute("""
        INSERT INTO organizations
            (parent_id, hierarchy_level, slug, name, main_url, description)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (parent_id, slug) DO NOTHING
        RETURNING id
    """, (parent_id, level, slug, name, url, description))
    created = cursor.fetchone()
    if created:
        return created["id"]
    cursor.execute(
        "SELECT id FROM organizations WHERE parent_id = %s AND slug = %s",
        (parent_id, slug),
    )
    return cursor.fetchone()["id"]


def up(db_connection):
    initialize_organization_chart(db_connection)
    with db_connection.get_cursor() as cursor:
        cursor.execute(
            "SELECT id FROM organizations WHERE directory_path = %s",
            (CHART_ROOT_PATH,),
        )
        root_id = cursor.fetchone()["id"]
        for slug, name, url, description, entries in COVERAGE:
            group_id = _ensure_organization(cursor, root_id, 1, slug, name, url, description)
            for entry_slug, entry_name, entry_url in entries:
                _ensure_organization(cursor, group_id, 2, entry_slug, entry_name, entry_url)


def down(db_connection):
    """Keep canonical organizations that later imports and editors may reference."""
