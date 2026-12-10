"""Impacted packages from the PPA Launcher API.

The API lists every client application with the packages it has *now*.
It has no history, so each sync compares it with the packages seen at the
last sync and logs every package added or replaced, with the one it
replaced (LAUNCHER_HISTORY_FILE). An impact analysis lists the changes
logged since the previous one.
"""

import json
import os
import re
import threading
from datetime import datetime

import requests

from app.config import LAUNCHER_API_URL, LAUNCHER_HISTORY_FILE


# Words an OEM's applications are named with, when not the OEM itself
OEM_ALIASES = {
    "VW": ["VW", "VOLKSWAGEN"],
    "HKMC": ["HKMC", "HYUNDAI", "KIA"],
    "Mercedes": ["MB_CARS", "DAIMLER", "MERCEDES"]
}

# The Launcher's environments, in the order they're shown
ENVIRONMENTS = ("DEV", "QA", "PROD")

# PAGMatMan_10360p.7z -> PAGMatMan; R34.7z -> R34
ARCHIVE_EXTENSIONS = (".7z", ".zip")
VERSION_SUFFIX = re.compile(r"_\d+[A-Za-z]?$")

# Release notes-TcPLM 26.12.03 Client_CAD (1).pdf -> TcPLM 26.12.03 Client_CAD
RELEASE_IN_NOTES = re.compile(r"(TcPLM\s+[\d.]+(?:\s+[A-Za-z_]+)?)", re.I)


class LauncherError(Exception):
    """Shown to the user as is."""


# ===========================
# READING THE API
# ===========================

def fetch_catalog(url=LAUNCHER_API_URL, timeout=60):
    """The API's JSON, or LauncherError saying what went wrong."""

    try:

        response = requests.get(
            url,
            timeout=timeout,
            allow_redirects=False,
            headers={"Accept": "application/json"}
        )

    except requests.exceptions.ConnectionError:

        raise LauncherError(
            "Couldn't reach the PPA Launcher. Check that you are connected "
            "to the Adient VPN."
        )

    except requests.exceptions.Timeout:

        raise LauncherError("The PPA Launcher didn't answer in time.")

    # Off VPN, Adient's F5 gateway sends every request to its login page
    if response.is_redirect or "my.policy" in response.headers.get(
            "Location", ""):

        raise LauncherError(
            "The PPA Launcher asked for a login instead of returning data. "
            "Check that you are connected to the Adient VPN."
        )

    if response.status_code != 200:

        raise LauncherError(
            f"The PPA Launcher answered with error {response.status_code}."
        )

    try:
        return check_catalog(response.json())

    except ValueError:
        raise LauncherError("The PPA Launcher didn't return JSON data.")


def load_catalog_file(path):
    """A saved API response, for working without VPN."""

    try:

        with open(path, encoding="utf-8-sig") as file:
            return check_catalog(json.load(file))

    except (OSError, ValueError) as e:

        raise LauncherError(f"Couldn't read {os.path.basename(path)}:\n{e}")


def check_catalog(catalog):

    if not isinstance(catalog, dict) or not isinstance(
            catalog.get("clientApplications"), list):

        raise LauncherError(
            "This isn't a PPA Launcher response: it has no "
            "clientApplications list."
        )

    return catalog


# ===========================
# ONE OEM'S PACKAGES
# ===========================

def oem_words(oem):

    return OEM_ALIASES.get(oem, [oem.upper()])


def is_oem_application(app, oem):
    """Catia PORSCHE, GeomCaliper-3.0.0 PORSCHE, CATIA VW and AUDI ..."""

    name = (app.get("name") or "").upper()

    return any(
        re.search(rf"(?<![A-Z]){re.escape(word)}(?![A-Z])", name)
        for word in oem_words(oem)
    )


def package_name(file_name):
    """PAGMatMan_10360p.7z -> PAGMatMan, as in Impact Description."""

    name = file_name or ""

    for extension in ARCHIVE_EXTENSIONS:

        if name.lower().endswith(extension):
            name = name[:-len(extension)]

    return VERSION_SUFFIX.sub("", name) or name


def app_ref(app):
    """The ID environments and prerequisites name an application by."""

    return str(app.get("clientAppRefID") or app.get("applicationID")
               or "").strip()


def app_environments(catalog):
    """{clientAppRefID: ["DEV", "QA", "PROD"] it's offered in}.

    The API's environments list each one's app groups, with their
    applications (appRefID) and sub-groups of more. An application that
    another one needs first (prerequisiteAppRefID, e.g. GeomCaliper for
    Catia PORSCHE) is installed wherever that one is.
    """

    found = {}

    def add(ref, environment):

        names = found.setdefault(ref, [])

        if environment in names:
            return False

        names.append(environment)

        return True

    def walk(group, environment):

        for app in group.get("applications") or []:

            ref = str(app.get("appRefID") or "").strip()

            if ref:
                add(ref, environment)

        for sub_group in group.get("subGroups") or []:
            walk(sub_group, environment)

    for environment in catalog.get("environments") or []:

        name = (environment.get("envName") or "").strip().upper()

        if not name:
            continue

        for group in environment.get("appGroup") or []:
            walk(group, name)

    prerequisites = {
        app_ref(app): [str(ref).strip()
                       for ref in app.get("prerequisiteAppRefID") or []]
        for app in catalog["clientApplications"]
    }

    # Down the prerequisite chains until nothing new is added
    waiting = [(ref, env) for ref, envs in found.items() for env in envs]

    while waiting:

        ref, environment = waiting.pop()

        for needed in prerequisites.get(ref, []):

            if needed and add(needed, environment):
                waiting.append((needed, environment))

    order = {name: i for i, name in enumerate(ENVIRONMENTS)}

    for names in found.values():
        names.sort(key=lambda name: order.get(name, len(order)))

    return found


def oem_packages(catalog, oem, environments=None):
    """Every package of the OEM's applications, keyed by package ID.

    Only what an impact analysis shows is kept; download links aren't.
    """

    if environments is None:
        environments = app_environments(catalog)

    packages = {}

    for app in catalog["clientApplications"]:

        if not is_oem_application(app, oem):
            continue

        for package in app.get("package") or []:

            package_id = str(package.get("fileID") or "").strip()

            if not package_id:
                continue

            try:
                size = int(float(package.get("fileSize") or 0))

            except (TypeError, ValueError):
                size = 0

            packages[package_id] = {
                "id": package_id,
                "file": package.get("fileName") or "",
                "name": package_name(package.get("fileName")),
                "size": size,
                "location": package.get("fileInstallPath") or "",
                "app_id": str(app.get("applicationID") or ""),
                "app": app.get("name") or "",
                "envs": environments.get(app_ref(app), [])
            }

    return packages


def in_environment(package, environment):
    """environment: "All" or one of ENVIRONMENTS. A package synced before
    environments were read (no "envs") is shown everywhere."""

    if environment == "All" or "envs" not in package:
        return True

    return environment in package["envs"]


def environment_text(envs):
    """["QA", "PROD"] -> "QA, PROD"; no environment -> "no environment"."""

    return ", ".join(envs) if envs else "no environment"


def release_id(catalog, oem):
    """The release named in the OEM's current release notes, if any."""

    notes = [
        note
        for app in catalog["clientApplications"]
        if is_oem_application(app, oem)
        for note in app.get("releaseNotes") or []
    ]

    # Latest first
    notes.sort(key=lambda note: note.get("startDate") or "", reverse=True)

    for note in notes:

        match = RELEASE_IN_NOTES.search(note.get("fileName") or "")

        if match:
            return " ".join(match.group(1).split())

    return ""


def size_parts(size_bytes):
    """(number, unit) as typed in the app: 26803437 -> (25.56, "MB")."""

    if size_bytes >= 1024 ** 3:
        return round(size_bytes / 1024 ** 3, 2), "GB"

    if size_bytes >= 1024 ** 2:
        return round(size_bytes / 1024 ** 2, 2), "MB"

    return round(size_bytes / 1024, 2), "KB"


# ===========================
# WHAT CHANGED
# ===========================

def same_place(location):

    return location.lower().rstrip("\\/")


def find_changes(current, previous):
    """{new package ID: old package or None} for packages not in previous.

    A package replaces the one of the same application and name, preferring
    the same install location; with none it's a brand-new package.
    """

    if previous is None:
        return {}

    gone = [
        package
        for package_id, package in previous.items()
        if package_id not in current
    ]

    changes = {}

    for package_id, package in current.items():

        if package_id in previous:
            continue

        candidates = [
            old for old in gone
            if old["app_id"] == package["app_id"]
            and old["name"].lower() == package["name"].lower()
        ]

        same_location = [
            old for old in candidates
            if same_place(old["location"]) == same_place(package["location"])
        ]

        match = (same_location or candidates or [None])[0]

        if match:
            gone.remove(match)

        changes[package_id] = match

    return changes


# ===========================
# SYNC
# ===========================
#
# The sync file holds, per OEM:
#   packages  - its packages at the last sync
#   release   - the release its current release notes name
#   changes   - every package added or replaced since syncing began:
#               {"new": package, "old": package or None,
#                "detected": time, "reported_in": release or ""}
# A change is reported_in the impact analysis that listed it, so the next
# release only gets the changes after it.

_sync_lock = threading.Lock()


def now_text():

    return datetime.now().isoformat(timespec="seconds")


def read_sync():

    try:

        with open(LAUNCHER_HISTORY_FILE, encoding="utf-8") as file:
            state = json.load(file)

        if isinstance(state, dict) and isinstance(state.get("oems"), dict):
            return state

    except (OSError, ValueError):
        pass

    return {"synced": "", "oems": {}}


def write_sync(state):

    folder = os.path.dirname(LAUNCHER_HISTORY_FILE)

    if folder:
        os.makedirs(folder, exist_ok=True)

    temporary = LAUNCHER_HISTORY_FILE + ".tmp"

    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(state, file, indent=1)

    os.replace(temporary, LAUNCHER_HISTORY_FILE)


def sync(catalog, oems):
    """Records what changed for each OEM since the last sync.

    {oem: number of new changes}. An OEM's first sync only records its
    packages: there's nothing yet to compare them with.
    """

    found = {}

    with _sync_lock:

        state = read_sync()

        environments = app_environments(catalog)

        for oem in oems:

            current = oem_packages(catalog, oem, environments)

            if not current:
                continue

            entry = state["oems"].setdefault(
                oem.upper(),
                {"packages": None, "release": "", "changes": []}
            )

            changes = find_changes(current, entry["packages"])

            for new_id, old in changes.items():

                # Replaced again before any impact analysis listed it:
                # one change from the first package to the latest
                earlier = next(
                    (
                        change for change in entry["changes"]
                        if not change["reported_in"] and old
                        and change["new"]["id"] == old["id"]
                    ),
                    None
                )

                if earlier:

                    earlier["new"] = current[new_id]
                    earlier["detected"] = now_text()

                else:

                    entry["changes"].append(
                        {
                            "new": current[new_id],
                            "old": old,
                            "detected": now_text(),
                            "reported_in": ""
                        }
                    )

            found[oem] = len(changes)

            # An application can move between DEV, QA and PROD without a
            # new package
            for change in entry["changes"]:

                if change["new"]["id"] in current:
                    change["new"]["envs"] = current[change["new"]["id"]]["envs"]

            entry["packages"] = current
            entry["release"] = release_id(catalog, oem) or entry["release"]

        state["synced"] = now_text()

        write_sync(state)

    return found


def pending_changes(oem, release=""):
    """The OEM's changes not yet in an earlier impact analysis, oldest first.

    Ones already listed in this same release's workbook stay pending, so
    making it again gives the same packages.
    """

    entry = read_sync()["oems"].get(oem.upper())

    if not entry:
        return []

    release = release.strip().lower()

    return [
        change for change in entry["changes"]
        if not change["reported_in"]
        or change["reported_in"].strip().lower() == release
    ]


def sync_info(oem):
    """(synced before?, release named for it, last sync time)."""

    state = read_sync()

    entry = state["oems"].get(oem.upper())

    return (
        bool(entry and entry.get("packages") is not None),
        entry.get("release", "") if entry else "",
        state.get("synced", "")
    )


def mark_reported(oem, release, package_ids):
    """The impact analysis for this release listed these new packages."""

    package_ids = set(package_ids)

    with _sync_lock:

        state = read_sync()

        entry = state["oems"].get(oem.upper())

        if not entry:
            return

        for change in entry["changes"]:

            if change["new"]["id"] in package_ids:
                change["reported_in"] = release.strip()

        write_sync(state)
