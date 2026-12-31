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

from app.config import (
    LAUNCHER_API_URL,
    LAUNCHER_HISTORY_FILE,
    LAUNCHER_LOG_FILE,
    LAUNCHER_SOURCE_FILE,
    LAUNCHER_URL_FILE
)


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


# CAD applications, in the order the CAD list offers them
CAD_NAMES = ("Catia", "NX", "Creo", "TCIC", "AWC")

# The OEM in a CAD application's name: "Catia PORSCHE",
# "CATIA AUDI Pre deployment", "MB_CARS NX", "GM NX Pre deployment".
# OEMs are written in capitals; "Catia Prerequisite" isn't one
CATIA_OEM = re.compile(r"^catia\s+([A-Z][A-Z_]*[A-Z])(?:\s|$)", re.I)
NX_OEM = re.compile(r"^([A-Z][A-Z_]*[A-Z])\s+NX(?:\s|$|_)")
CAPITALS = re.compile(r"[A-Z][A-Z_]*[A-Z]")

# Capital words in those names that aren't OEMs
NOT_OEMS = {"GLOBAL", "OEM", "PRE"}

# OEMs kept in capitals; the rest read as in past impact analyses: Porsche
OEM_ACRONYMS = {"BMW", "VW", "HKMC", "GM", "FCA", "PSA", "MAN", "MMC",
                "GAMC", "JLR", "ACQ", "AERO", "GC", "INT"}


class LauncherError(Exception):
    """Shown to the user as is."""


class NotFound(LauncherError):
    """The API answered 404: no such address."""


# The address that last answered, so later syncs go straight to it
_working_url = None


# ===========================
# READING THE API
# ===========================

def source_name():
    """Where the Launcher data comes from, for the status line."""

    if LAUNCHER_SOURCE_FILE:
        return os.path.basename(LAUNCHER_SOURCE_FILE)

    return "PPA Launcher API"


def api_url():
    """LAUNCHER_API_URL, or the address in LAUNCHER_URL_FILE if set."""

    try:

        with open(LAUNCHER_URL_FILE, encoding="utf-8-sig") as file:
            line = file.readline().strip()

        if line.lower().startswith(("http://", "https://")):
            return line

    except OSError:
        pass

    return LAUNCHER_API_URL


def other_spelling(url):
    """.../myservice/v1/... <-> .../myservice/v1v1/...: both have been
    used for this API's address."""

    if "/myservice/v1v1/" in url:
        return url.replace("/myservice/v1v1/", "/myservice/v1/")

    if "/myservice/v1/" in url:
        return url.replace("/myservice/v1/", "/myservice/v1v1/")

    return None


def fetch_catalog(url=None, timeout=60, source_file=LAUNCHER_SOURCE_FILE):
    """The API's JSON, or LauncherError saying what went wrong.

    While source_file is set (LAUNCHER_SOURCE_FILE) the data is read from
    that saved API response instead of the API. An address the API doesn't
    know (404) is tried again with the other spelling.
    """

    global _working_url

    if source_file:

        if not os.path.isfile(source_file):

            raise LauncherError(
                f"The saved PPA Launcher data wasn't found:\n{source_file}\n"
                "Save the API response there, or change "
                "LAUNCHER_SOURCE_FILE in app/config.py."
            )

        return load_catalog_file(source_file)

    if url is None:
        url = _working_url or api_url()

    tries = [url]

    other = other_spelling(url)

    if other:
        tries.append(other)

    for attempt in tries:

        try:
            catalog = fetch_url(attempt, timeout)

        except NotFound:

            if attempt is tries[-1]:

                raise LauncherError(
                    "The PPA Launcher answered with error 404 (no such "
                    f"address) for:\n{url}"
                    + (f"\nand for:\n{other}" if other else "")
                    + "\n\nCheck the address in your browser and put the "
                    "one that works in data\\launcher_api_url.txt next to "
                    "the app."
                )

            continue

        _working_url = attempt

        return catalog


def fetch_url(url, timeout):
    """One call to the API at this address."""

    try:

        response = requests.get(
            url,
            timeout=timeout,
            allow_redirects=False,
            headers={"Accept": "application/json"}
        )

    except requests.exceptions.ConnectionError as e:

        log_call(url, f"not reachable: {type(e).__name__}")

        raise LauncherError(
            "Couldn't reach the PPA Launcher. Check that you are connected "
            "to the Adient network or VPN."
        )

    except requests.exceptions.Timeout:

        log_call(url, f"no answer within {timeout} s")

        raise LauncherError("The PPA Launcher didn't answer in time.")

    location = response.headers.get("Location", "")
    content_type = response.headers.get("Content-Type", "")

    details = (
        f"HTTP {response.status_code}, {content_type or 'no content type'}, "
        f"{len(response.content)} bytes"
        + (f", redirected to {location}" if location else "")
    )

    # Adient's F5 gateway answers a request without a signed-in session
    # with its logon page (my.policy), as a redirect or as the page itself
    if response.is_redirect or "my.policy" in location or (
            "html" in content_type.lower()
            and b"my.policy" in response.content[:50000]):

        log_call(url, f"sign-in page instead of data ({details})")

        raise LauncherError(
            "The PPA Launcher's sign-in gateway asked for a login instead of "
            "returning data. Check that you are on the Adient network or "
            "VPN. Details are in data\\launcher_api_log.txt next to the app."
        )

    if response.status_code == 404:

        log_call(url, f"no such address ({details})")

        raise NotFound(f"404 for {url}")

    if response.status_code != 200:

        log_call(url, f"error ({details})")

        raise LauncherError(
            f"The PPA Launcher answered with error {response.status_code}."
        )

    try:
        catalog = check_catalog(response.json())

    except ValueError:

        log_call(url, f"not JSON ({details})")

        raise LauncherError("The PPA Launcher didn't return JSON data.")

    except LauncherError:

        log_call(url, f"JSON without clientApplications ({details})")

        raise

    log_call(
        url,
        f"ok ({details}, "
        f"{len(catalog['clientApplications'])} applications)"
    )

    return catalog


def log_call(url, outcome):
    """One line in LAUNCHER_LOG_FILE; logging never stops a sync."""

    try:

        folder = os.path.dirname(LAUNCHER_LOG_FILE)

        if folder:
            os.makedirs(folder, exist_ok=True)

        # Kept short: the last 200 lines
        lines = []

        if os.path.isfile(LAUNCHER_LOG_FILE):

            with open(LAUNCHER_LOG_FILE, encoding="utf-8") as file:
                lines = file.read().splitlines()[-199:]

        lines.append(f"{now_text()}  {url}  {outcome}")

        with open(LAUNCHER_LOG_FILE, "w", encoding="utf-8") as file:
            file.write("\n".join(lines) + "\n")

    except OSError:
        pass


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
# OEMS AND CAD APPLICATIONS
# ===========================

def oem_display(word):
    """PORSCHE -> Porsche; BMW, MB_CARS stay as they are."""

    if word in OEM_ACRONYMS or "_" in word:
        return word

    return word.title()


def oem_cads(catalog):
    """{OEM: [CAD, ...]} named by the Launcher's applications, e.g.
    Porsche: [Catia], MB_CARS: [NX], All: every CAD found.

    TCIC and AWC applications aren't an OEM's, so they only come under
    "All".
    """

    found = {}
    every = set()

    for app in catalog["clientApplications"]:

        name = " ".join((app.get("name") or "").split())

        for pattern, cad in ((CATIA_OEM, "Catia"), (NX_OEM, "NX")):

            match = pattern.match(name)

            # The OEM word itself must be in capitals: Catia Ford 3DX isn't
            if not match or not CAPITALS.fullmatch(match.group(1)):
                continue

            word = match.group(1).upper()

            if word in NOT_OEMS:
                continue

            found.setdefault(oem_display(word), set()).add(cad)
            every.add(cad)

        upper = name.upper()

        if upper.startswith("TCIC"):
            every.add("TCIC")

        if re.search(r"(?<![A-Z])AWC(?![A-Z])", upper):
            every.add("AWC")

    order = {cad: i for i, cad in enumerate(CAD_NAMES)}

    def ordered(cads):
        return sorted(cads, key=lambda cad: order.get(cad, len(order)))

    result = {"All": ordered(every)} if every else {}

    for oem in sorted(found, key=str.lower):
        result[oem] = ordered(found[oem])

    return result


# The OEMs and CADs of a sync that worked while the app is open, for the
# story rows' lists. Live only: the saved copy of an older sync isn't used
_oem_cads = {}
oem_cads_version = 0


def known_oem_cads():
    """{OEM: [CAD, ...]} read live from the Launcher, or {} until then."""

    return _oem_cads


def oem_cads_live():
    """True once the Launcher has been read while the app is open."""

    return bool(_oem_cads)


def remember_oem_cads(found):

    global _oem_cads, oem_cads_version

    if found and found != _oem_cads:
        _oem_cads = found
        oem_cads_version += 1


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

            envs = environments.get(app_ref(app), [])

            # The same package in several versions of the application
            # (e.g. unchanged in PROD and DEV): it's in all their
            # environments
            if package_id in packages:

                known = packages[package_id]["envs"]
                known.extend(env for env in envs if env not in known)

                continue

            packages[package_id] = {
                "id": package_id,
                "file": package.get("fileName") or "",
                "name": package_name(package.get("fileName")),
                "size": size,
                "location": package.get("fileInstallPath") or "",
                "app_id": str(app.get("applicationID") or ""),
                "app": app.get("name") or "",
                "envs": list(envs)
            }

    order = {name: i for i, name in enumerate(ENVIRONMENTS)}

    for package in packages.values():
        package["envs"].sort(key=lambda name: order.get(name, len(order)))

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

        # The story rows' OEM and CAD lists, ready at the next start
        state["oem_cads"] = oem_cads(catalog)

        state["synced"] = now_text()

        write_sync(state)

    remember_oem_cads(state["oem_cads"])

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
