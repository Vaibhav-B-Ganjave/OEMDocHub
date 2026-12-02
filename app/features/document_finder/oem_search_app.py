#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OEM Keyword Search
==================

A single file desktop app for searching an OEM document library (a local
folder or a pasted SharePoint link) folder by folder.

How it is meant to be used
--------------------------
It behaves like a file explorer with a search box, because that is what
people already know how to use.

1.  Press Browse and pick a folder.  Everything in it is listed.
2.  Double-click a folder to go into it.  The trail across the top shows
    where you are; Back goes up one level.
3.  Type a word and press Search.  "In this folder" looks at what you can
    see; "Everywhere below" sweeps every folder underneath as well.
4.  "Also look inside the documents" opens each Word, Excel, PDF and text
    file and searches the words inside it.
5.  Select a file, then Open file, Preview or Download.

The drill down is still the engine underneath - each level searches inside
the folder you opened - it is simply presented as browsing rather than as a
stack of numbered steps.

Phases of the file
------------------
    Phase 1   Constants and configuration
    Phase 2   SharePoint links and sources
    Phase 3   Document text extraction
    Phase 4   Search engine (pure logic, no UI)
    Phase 5   Theme and reusable widgets
    Phase 6   Dialogs (Preview)
    Phase 7   Friendly names for the screen
    Phase 8   Main window
    Phase 9   Entry point

Local folders are only ever read.  For a SharePoint link, the files you
open, preview or search inside are downloaded to a temp folder.  The
sign-in window always asks for a username and password; it never reuses
the Windows account or a sign-in saved from an earlier run.

Everything that touches a Tkinter widget runs on the main thread.  Background
scans talk to the UI through a queue, never by calling widget methods directly.
"""

import os
import sys
import queue
import shutil
import threading
import json
import hashlib
import posixpath
import tempfile
import subprocess
import webbrowser
import tkinter as tk
from urllib.parse import urlparse, parse_qs, unquote, quote
from tkinter import ttk, filedialog, messagebox, simpledialog

import customtkinter as ctk

# Run on its own (python app/features/document_finder/oem_search_app.py),
# the project folder isn't on the import path yet; the colours come from
# the app's theme
if __package__ in (None, ""):
    sys.path.insert(0, os.path.abspath(os.path.join(
        os.path.dirname(__file__), "..", "..", "..")))

from app.common import theme  # noqa: E402


# ====================================================================
# PHASE 1 - Constants and configuration
# ====================================================================

APP_TITLE = "OEM Keyword Search"

# Office and PDF documents - what the SharePoint CAD library is made of.
DOCUMENT_EXTENSIONS = (
    ".docx",
    ".pdf",
    ".xlsx",
    ".xlsm",
    ".xls",
    ".txt",
    ".csv",
    ".pptx",
)

# Plain text and source files.  They all read as text, so searching inside
# them costs almost nothing, but without them a code folder looks empty.
TEXT_EXTENSIONS = (
    ".md",
    ".rst",
    ".log",
    ".ini",
    ".cfg",
    ".conf",
    ".properties",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".py",
    ".java",
    ".cs",
    ".c",
    ".h",
    ".cpp",
    ".go",
    ".rb",
    ".php",
    ".pl",
    ".sh",
    ".ps1",
    ".bat",
    ".cmd",
    ".sql",
    ".json",
    ".xml",
    ".yml",
    ".yaml",
    ".toml",
    ".html",
    ".htm",
    ".css",
    ".scss",
    ".less",
    ".vue",
    ".svg",
    ".env",
    ".gitignore",
    ".eslintrc",
    ".editorconfig",
)

# Reading the text out of a very large file freezes the scan for no good
# reason, so skip anything past this.
MAX_CONTENT_BYTES = 20 * 1024 * 1024


# Folder name prefixes that are never worth walking into.
SKIP_PREFIXES = (".", "$", "~")

# Build and dependency folders.  A single node_modules can hold 40,000 files
# that nobody ever wants in a search, and walking one makes "inside folder
# content" look like the app has frozen.
IGNORE_FOLDERS = {
    "node_modules",
    "__pycache__",
    "venv",
    "env",
    ".venv",
    "dist",
    "build",
    "out",
    ".next",
    ".git",
    ".svn",
    "bin",
    "obj",
    "target",
    "coverage",
    "vendor",
    "bower_components",
    "packages",
}


def skip_folder(name):
    """True when a folder should never be walked into."""

    return name.startswith(SKIP_PREFIXES) or name.lower() in IGNORE_FOLDERS

# Preview windows stop after this many characters so they stay responsive.
PREVIEW_LIMIT = 300000


# --------------------------------------------------------------------
# Optional third party readers.
#
# The app still starts if one of these is missing; the matching file type
# is simply reported as unreadable instead of crashing on import.
# --------------------------------------------------------------------

MISSING_LIBRARIES = []

try:
    import pandas as pd
except Exception:
    pd = None
    MISSING_LIBRARIES.append("pandas  (.xlsx / .xls / .csv)")

try:
    from docx import Document
except Exception:
    Document = None
    MISSING_LIBRARIES.append("python-docx  (.docx)")

try:
    from PyPDF2 import PdfReader
except Exception:
    try:
        from pypdf import PdfReader
    except Exception:
        PdfReader = None
        MISSING_LIBRARIES.append("PyPDF2 or pypdf  (.pdf)")

try:
    from pptx import Presentation
except Exception:
    Presentation = None
    MISSING_LIBRARIES.append("python-pptx  (.pptx)")


# ====================================================================
# PHASE 2 - SharePoint links and sources
# ====================================================================

def list_subfolders(path):
    """Names of the immediate sub folders of path, sorted."""

    names = []

    try:
        with os.scandir(path) as entries:

            for entry in entries:

                try:
                    if entry.is_dir():
                        names.append(entry.name)

                except OSError:
                    continue

    except OSError:
        return []

    return sorted(names, key=str.lower)


def is_web_link(text):

    return text.strip().lower().startswith(("http://", "https://"))


def downloads_folder():
    """The user's Downloads folder, even when Windows has moved it."""

    if sys.platform == "win32":

        try:
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", wintypes.DWORD),
                    ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8),
                ]

            # FOLDERID_Downloads {374DE290-123F-4565-9164-39C4925E467B}
            folder_id = GUID(
                0x374DE290, 0x123F, 0x4565,
                (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4,
                                     0x92, 0x5E, 0x46, 0x7B)
            )
            result = ctypes.c_wchar_p()

            if ctypes.windll.shell32.SHGetKnownFolderPath(
                ctypes.byref(folder_id), 0, None, ctypes.byref(result)
            ) == 0:
                path = result.value
                ctypes.windll.ole32.CoTaskMemFree(result)
                return path

        except Exception:
            pass

    return os.path.join(os.path.expanduser("~"), "Downloads")


def unique_path(path):
    """path, or "name (2).ext" and so on if that file already exists."""

    if not os.path.exists(path):
        return path

    stem, extension = os.path.splitext(path)
    number = 2

    while os.path.exists("{0} ({1}){2}".format(stem, number, extension)):
        number += 1

    return "{0} ({1}){2}".format(stem, number, extension)


def download_dir():
    """Temp folder for SharePoint files that were opened or read."""

    path = os.path.join(tempfile.gettempdir(), APP_TITLE)
    os.makedirs(path, exist_ok=True)

    return path


def sharepoint_link_path(url):
    """The server relative folder path inside a SharePoint link.

    Handles the address bar form (/sites/x/Shared Documents/A) and the
    library view form (.../Forms/AllItems.aspx?id=/sites/x/...).
    """

    parsed = urlparse(url.strip())
    query = parse_qs(parsed.query)

    path = unquote(
        query.get("id", [""])[0]
        or query.get("RootFolder", [""])[0]
        or parsed.path
    )

    parts = [p for p in path.split("/") if p]

    # The page part of a library view is not a folder.
    if "Forms" in parts:
        parts = parts[:parts.index("Forms")]

    parts = [p for p in parts if not p.lower().endswith(".aspx")]

    return "/" + "/".join(parts)


class LocalSource:
    """Folders on this computer."""

    remote = False
    sep = os.sep

    join = staticmethod(os.path.join)
    basename = staticmethod(os.path.basename)
    dirname = staticmethod(os.path.dirname)
    normpath = staticmethod(os.path.normpath)
    relpath = staticmethod(os.path.relpath)
    isdir = staticmethod(os.path.isdir)
    walk = staticmethod(os.walk)

    def scandir(self, path):

        with os.scandir(path) as entries:
            return list(entries)

    def subfolders(self, path):

        return list_subfolders(path)

    def local_file(self, path):

        return path

    def read_text(self, path):

        return get_file_content(path)

    def web_url(self, path):

        return path


LOCAL = LocalSource()


class SharePointError(OSError):
    """SharePoint could not be read."""


class SharePointSignInNeeded(SharePointError):
    """The sign-in is missing or has expired."""


class SharePointEntry:
    """Looks like an os.DirEntry, so the search engine needs no changes."""

    __slots__ = ("name", "path", "_folder")

    def __init__(self, name, path, folder):

        self.name = name
        self.path = path
        self._folder = folder

    def is_dir(self):

        return self._folder


class SharePointSource:
    """A SharePoint Online site, read through its REST API.

    Paths are server relative ("/sites/x/Shared Documents/A").  It signs in
    with the browser cookies of the person using the app, so it sees exactly
    what they can see - no app registration or client secret involved.
    """

    remote = True
    sep = "/"

    join = staticmethod(posixpath.join)
    basename = staticmethod(posixpath.basename)
    dirname = staticmethod(posixpath.dirname)
    normpath = staticmethod(posixpath.normpath)
    relpath = staticmethod(posixpath.relpath)

    def __init__(self, session, origin):

        self.session = session
        self.origin = origin.rstrip("/")
        self.web = ""
        self.cache = {}
        self.files = {}
        self.lock = threading.Lock()

    # ---------------- talking to SharePoint ----------------
    def get(self, url, stream=False):

        try:
            response = self.session.get(
                url,
                headers={"Accept": "application/json;odata=nometadata"},
                timeout=60,
                stream=stream
            )

        except Exception as error:
            raise SharePointError("Cannot reach SharePoint - {0}".format(error))

        if response.status_code in (401, 403):
            raise SharePointSignInNeeded(
                "SharePoint did not accept the sign-in, or you have no "
                "access to this location."
            )

        if response.status_code == 404:
            raise SharePointError("This location was not found on SharePoint.")

        if not response.ok:

            try:
                detail = response.json()["odata.error"]["message"]["value"]

            except Exception:
                detail = response.reason

            raise SharePointError(
                "SharePoint error {0} - {1}".format(response.status_code, detail)
            )

        return response

    def api(self, method, path):
        """A REST call on a folder or file, with the path passed safely."""

        argument = "'" + path.replace("'", "''") + "'"

        return "{0}{1}/_api/web/{2}(@a)?@a={3}".format(
            self.origin, quote(self.web), method, quote(argument, safe="")
        )

    def connect(self, path):
        """Find the SharePoint site (web) that holds path."""

        parts = [p for p in path.split("/") if p]

        for size in range(len(parts), -1, -1):

            prefix = "/" + "/".join(parts[:size])

            try:
                data = self.get(
                    "{0}{1}/_api/web?$select=ServerRelativeUrl".format(
                        self.origin, quote(prefix.rstrip("/"))
                    )
                ).json()

            except SharePointSignInNeeded:
                raise

            except (SharePointError, ValueError):
                continue

            web = (data.get("ServerRelativeUrl") or "").rstrip("/")

            if data.get("ServerRelativeUrl"):
                self.web = web
                return

        raise SharePointError("Could not find the SharePoint site for this link.")

    # ---------------- the same shape as LocalSource ----------------
    def scandir(self, path):

        with self.lock:
            cached = self.cache.get(path)

        if cached is not None:
            return list(cached)

        url = self.api("GetFolderByServerRelativeUrl", path)

        data = self.get(url + "&$expand=Folders,Files").json()

        library_root = self.dirname(path.rstrip("/")) == (self.web or "/")

        entries = []

        for folder in data.get("Folders", []):

            name = folder.get("Name", "")

            # Every library root has a hidden "Forms" folder.
            if library_root and name == "Forms":
                continue

            entries.append(SharePointEntry(
                name, folder.get("ServerRelativeUrl") or self.join(path, name),
                True
            ))

        for item in data.get("Files", []):

            name = item.get("Name", "")

            entries.append(SharePointEntry(
                name, item.get("ServerRelativeUrl") or self.join(path, name),
                False
            ))

        with self.lock:
            self.cache[path] = entries

        return list(entries)

    def walk(self, top):
        """Like os.walk, top down, honouring changes to dirs."""

        try:
            entries = self.scandir(top)

        except SharePointSignInNeeded:
            raise

        except SharePointError:
            return

        dirs = [e.name for e in entries if e.is_dir()]
        files = [e.name for e in entries if not e.is_dir()]

        yield top, dirs, files

        for name in dirs:
            yield from self.walk(self.join(top, name))

    def isdir(self, path):

        try:
            self.scandir(path)
            return True

        except SharePointError:
            return False

    def subfolders(self, path):

        return sorted(
            (e.name for e in self.scandir(path) if e.is_dir()), key=str.lower
        )

    def local_file(self, path):
        """Download the file once and return where it landed."""

        with self.lock:
            cached = self.files.get(path)

        if cached and os.path.isfile(cached):
            return cached

        folder = os.path.join(
            download_dir(),
            hashlib.md5(path.encode("utf-8")).hexdigest()[:12]
        )
        os.makedirs(folder, exist_ok=True)

        target = os.path.join(folder, self.basename(path))

        response = self.get(
            self.api("GetFileByServerRelativeUrl", path).replace(
                "(@a)?", "(@a)/$value?"
            ),
            stream=True
        )

        try:
            with open(target, "wb") as handle:

                for chunk in response.iter_content(1024 * 256):
                    handle.write(chunk)

        except OSError as error:
            raise SharePointError("Could not save the download - {0}".format(error))

        with self.lock:
            self.files[path] = target

        return target

    def read_text(self, path):

        try:
            local = self.local_file(path)

        except SharePointError as error:
            return ExtractResult("", str(error))

        return get_file_content(local)

    def web_url(self, path):

        return self.origin + quote(path)


def new_sharepoint_session(host, cookies):
    """A requests session that carries the browser sign-in cookies."""

    import requests

    session = requests.Session()

    session.headers["User-Agent"] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/130.0 Safari/537.36 Edg/130.0"
    )

    for name, value in cookies.items():
        session.cookies.set(name, value, domain=host)

    return session


def sharepoint_sign_in_window(url, outfile):
    """Run in its own process: a Microsoft sign-in window for the site.

    It closes by itself once SharePoint has issued its sign-in cookie, and
    hands the cookies back through outfile.  Nothing is remembered between
    sign-ins, and the Windows account is never used silently, so even on a
    domain-joined Adient laptop it always asks for a username and password.
    """

    import time
    import webview

    # Chromium signs in to intranet sites with the Windows account on its
    # own (Kerberos / NTLM).  An allowlist that matches no server turns that
    # off, so SharePoint / ADFS falls back to asking for credentials.
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
        "--disable-features=ElasticOverscroll --auth-server-allowlist=_"
    )

    host = urlparse(url).hostname

    window = webview.create_window(
        "Sign in to SharePoint - {0}".format(APP_TITLE),
        url,
        width=560,
        height=720
    )

    def watch(win):

        while True:

            time.sleep(1)

            try:
                current = win.get_current_url() or ""

            except Exception:
                return

            if urlparse(current).hostname != host:
                continue

            try:
                jar = win.get_cookies() or []

            except Exception:
                continue

            cookies = {}

            for cookie in jar:
                for name, morsel in cookie.items():
                    cookies[name] = morsel.value

            if "FedAuth" in cookies or "rtFa" in cookies:

                with open(outfile, "w", encoding="utf-8") as handle:
                    json.dump(cookies, handle)

                win.destroy()
                return

    # ADFS picks Windows Integrated Auth for Windows Edge / Chrome user
    # agents, which with the allowlist above surfaces as the bare "Windows
    # Security" credential box.  A non-Windows user agent makes ADFS serve
    # its normal web sign-in page inside this window instead.
    user_agent = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
    )

    # Private mode starts every sign-in with no saved cookies or profile.
    webview.start(watch, window, private_mode=True, user_agent=user_agent)


# ====================================================================
# PHASE 3 - Document text extraction
#
# Every reader returns a plain string.  On failure it returns "" and the
# reason is recorded so the UI can explain why a file produced nothing.
# ====================================================================

class ExtractResult:
    """Text pulled out of one document, plus why it might be empty."""

    def __init__(self, text="", reason=""):

        self.text = text
        self.reason = reason

    def __bool__(self):
        return bool(self.text.strip())


def _missing(library):
    return ExtractResult("", "{0} is not installed.".format(library))


def read_docx(path):

    if Document is None:
        return _missing("python-docx")

    try:
        doc = Document(path)

        parts = [p.text for p in doc.paragraphs]

        # Table cells hold a lot of the useful text in design documents.
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    parts.append(cell.text)

        return ExtractResult("\n".join(parts))

    except Exception as error:
        return ExtractResult("", str(error))


def read_pdf(path):

    if PdfReader is None:
        return _missing("PyPDF2 / pypdf")

    try:
        reader = PdfReader(path)

        parts = []

        for page in reader.pages:

            try:
                page_text = page.extract_text()

            except Exception:
                continue

            if page_text:
                parts.append(page_text)

        if not parts:
            return ExtractResult(
                "",
                "No text layer found - this is probably a scanned drawing."
            )

        return ExtractResult("\n".join(parts))

    except Exception as error:
        return ExtractResult("", str(error))


def read_txt(path):

    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            return ExtractResult(handle.read())

    except Exception as error:
        return ExtractResult("", str(error))


def read_csv(path):

    if pd is None:
        return _missing("pandas")

    try:
        frame = pd.read_csv(path, dtype=str, on_bad_lines="skip")

        return ExtractResult(frame.to_string())

    except Exception:

        # A malformed CSV is still useful as raw text.
        return read_txt(path)


def read_excel(path):

    if pd is None:
        return _missing("pandas")

    try:
        book = pd.ExcelFile(path)

        parts = []

        for sheet in book.sheet_names:

            try:
                frame = book.parse(sheet, dtype=str)

            except Exception:
                continue

            parts.append("--- {0} ---".format(sheet))
            parts.append(frame.to_string())

        return ExtractResult("\n".join(parts))

    except Exception as error:
        return ExtractResult("", str(error))


def read_pptx(path):

    if Presentation is None:
        return _missing("python-pptx")

    try:
        deck = Presentation(path)

        parts = []

        for index, slide in enumerate(deck.slides, start=1):

            parts.append("--- Slide {0} ---".format(index))

            for shape in slide.shapes:

                if getattr(shape, "has_text_frame", False):
                    parts.append(shape.text_frame.text)

                elif hasattr(shape, "text"):
                    parts.append(shape.text)

        return ExtractResult("\n".join(parts))

    except Exception as error:
        return ExtractResult("", str(error))


READERS = {
    ".docx": read_docx,
    ".pdf": read_pdf,
    ".txt": read_txt,
    ".csv": read_csv,
    ".xlsx": read_excel,
    ".xlsm": read_excel,
    ".xls": read_excel,
    ".pptx": read_pptx,
}


def get_file_content(path):
    """Extract the readable text of one document."""

    try:
        if os.path.getsize(path) > MAX_CONTENT_BYTES:

            return ExtractResult(
                "",
                "File is larger than {0} MB, so it was not read.".format(
                    MAX_CONTENT_BYTES // (1024 * 1024)
                )
            )

    except OSError:
        pass

    ext = os.path.splitext(path)[1].lower()

    reader = READERS.get(ext)

    if reader is not None:
        return reader(path)

    # Source and config files have no special reader - they are just text.
    if ext in TEXT_EXTENSIONS:
        return read_txt(path)

    return ExtractResult(
        "",
        "{0} files cannot be read.".format(ext or "Extension-less")
    )


def is_supported(name, extensions=None):
    """True when the app is willing to list and read this file."""

    return name.lower().endswith(extensions or DOCUMENT_EXTENSIONS)


# ====================================================================
# PHASE 4 - Search engine (pure logic, no UI)
# ====================================================================

class MatchOptions:
    """Which kinds of match the user has switched on."""

    def __init__(
        self,
        folder_names=True,
        file_names=True,
        file_content=False,
        folder_content=False,
        extensions=None
    ):

        self.folder_names = folder_names
        self.file_names = file_names
        self.file_content = file_content
        self.folder_content = folder_content

        # Which file types count as searchable.
        self.extensions = extensions or DOCUMENT_EXTENSIONS

def split_keywords(raw):
    """One keyword per line, blank lines dropped, duplicates removed."""

    seen = []

    for line in raw.replace(",", "\n").splitlines():

        word = line.strip()

        if word and word.lower() not in [s.lower() for s in seen]:
            seen.append(word)

    return seen


def first_match(text, keywords):
    """Return the first keyword found in text, or None."""

    if not text:
        return None

    lowered = text.lower()

    for word in keywords:

        if word.lower() in lowered:
            return word

    return None


def all_matches(text, keywords):
    """Every keyword found in text, in the order the user typed them."""

    if not text:
        return []

    lowered = text.lower()

    return [w for w in keywords if w.lower() in lowered]


def under_oem(path, root, oem_names, is_folder=None, source=None):
    """True when a folder between root and path matches an OEM name.

    The root itself counts too, so once you have opened an OEM's folder
    everything inside it belongs to that OEM.
    """

    if not oem_names:
        return True

    src = source or LOCAL

    if is_folder is None:
        is_folder = src.isdir(path)

    folder = path if is_folder else src.dirname(path)

    try:
        relative = src.relpath(folder, src.dirname(root))

    except ValueError:
        relative = folder

    for part in relative.replace("\\", "/").split("/"):

        if first_match(part, oem_names):
            return True

    return False


class Hit:
    """One row in the results table."""

    FOLDER = "Folder"
    FILE = "File"

    def __init__(self, keyword, name, kind, found_in, path):

        self.keyword = keyword
        self.name = name
        self.kind = kind
        self.found_in = found_in
        self.path = path

        if kind == Hit.FOLDER:
            self.ext = "<folder>"
        else:
            self.ext = os.path.splitext(name)[1].lower() or "-"

def folder_contains_keyword(folder, keywords, cancel=None, max_files=400,
                            extensions=None, source=None):
    """The first keyword found in a document inside folder, else None.

    This is the expensive option, so it stops after max_files documents.
    """

    src = source or LOCAL
    checked = 0

    for root, dirs, files in src.walk(folder):

        if cancel is not None and cancel.is_set():
            return None

        dirs[:] = [d for d in dirs if not skip_folder(d)]

        for name in files:

            if not is_supported(name, extensions):
                continue

            keyword = first_match(name, keywords)

            if keyword:
                return keyword

            checked += 1

            if checked > max_files:
                return None

            result = src.read_text(src.join(root, name))

            keyword = first_match(result.text, keywords)

            if keyword:
                return keyword

    return None


def scan_level(folder, keywords, options, cancel=None, progress=None,
               source=None):
    """Search the immediate contents of one folder.

    Returns (folder_hits, file_hits, scanned_count).
    """

    src = source or LOCAL
    folder_hits = []
    file_hits = []
    scanned = 0

    try:
        entries = sorted(
            src.scandir(folder),
            key=lambda e: (not e.is_dir(), e.name.lower())
        )

    except OSError as error:
        raise RuntimeError("Cannot read {0}\n\n{1}".format(folder, error))

    for entry in entries:

        if cancel is not None and cancel.is_set():
            break

        try:
            entry_is_dir = entry.is_dir()

        except OSError:
            continue

        # node_modules and friends are never worth offering as a step.
        if entry_is_dir and skip_folder(entry.name):
            continue

        if entry.name.startswith(SKIP_PREFIXES):
            continue

        # ---------------- folders ----------------
        if entry_is_dir:

            keyword = None
            found_in = ""

            if options.folder_names:

                keyword = first_match(entry.name, keywords)

                if keyword:
                    found_in = "Folder name"

            if keyword is None and options.folder_content:

                if progress is not None:
                    progress("Looking inside {0}".format(entry.name))

                keyword = folder_contains_keyword(
                    entry.path, keywords, cancel,
                    extensions=options.extensions, source=src
                )

                if keyword:
                    found_in = "Inside folder"

            if keyword:

                folder_hits.append(
                    Hit(keyword, entry.name, Hit.FOLDER, found_in, entry.path)
                )

            continue

        # ---------------- files ----------------
        if not is_supported(entry.name, options.extensions):
            continue

        scanned += 1

        matched_name = []

        if options.file_names:
            matched_name = all_matches(entry.name, keywords)

        for keyword in matched_name:

            file_hits.append(
                Hit(keyword, entry.name, Hit.FILE, "Filename", entry.path)
            )

        if matched_name or not options.file_content:
            continue

        if progress is not None:
            progress("Reading {0}".format(entry.name))

        result = src.read_text(entry.path)

        for keyword in all_matches(result.text, keywords):

            file_hits.append(
                Hit(keyword, entry.name, Hit.FILE, "Content", entry.path)
            )

    return folder_hits, file_hits, scanned


def deep_scan(
    folder,
    keywords,
    options,
    include_subfolders=True,
    cancel=None,
    progress=None,
    on_hit=None,
    source=None
):
    """Sweep everything under folder.  Returns (hits, scanned_count)."""

    src = source or LOCAL
    hits = []
    scanned = 0

    for root, dirs, files in src.walk(folder):

        if cancel is not None and cancel.is_set():
            break

        dirs[:] = [d for d in dirs if not skip_folder(d)]

        if not include_subfolders:
            dirs[:] = []

        # Folder names are matched as the walk passes through them.
        if options.folder_names and root != folder:

            keyword = first_match(src.basename(root), keywords)

            if keyword:

                hit = Hit(
                    keyword,
                    src.basename(root),
                    Hit.FOLDER,
                    "Folder name",
                    root
                )

                hits.append(hit)

                if on_hit is not None:
                    on_hit(hit)

        for name in files:

            if cancel is not None and cancel.is_set():
                break

            if not is_supported(name, options.extensions):
                continue

            scanned += 1

            full_path = src.join(root, name)

            if progress is not None and scanned % 5 == 0:
                progress("Scanned {0} files - {1}".format(scanned, name))

            matched_name = []

            if options.file_names:
                matched_name = all_matches(name, keywords)

            for keyword in matched_name:

                hit = Hit(keyword, name, Hit.FILE, "Filename", full_path)

                hits.append(hit)

                if on_hit is not None:
                    on_hit(hit)

            if matched_name or not options.file_content:
                continue

            result = src.read_text(full_path)

            for keyword in all_matches(result.text, keywords):

                hit = Hit(keyword, name, Hit.FILE, "Content", full_path)

                hits.append(hit)

                if on_hit is not None:
                    on_hit(hit)

    return hits, scanned


# ====================================================================
# PHASE 5 - Theme and reusable widgets
# ====================================================================

# --------------------------------------------------------------------
# Light & modern - indigo and violet.
#
# The names are historical: DARK is the colour of the top panel, not the
# mood of the app.  Only the values here change the look, so a different
# theme is a matter of editing this block alone.
# --------------------------------------------------------------------

# The chrome - the strip along the top that holds the title and controls.
#
# It used to be a solid block of saturated indigo, which made a small tool
# look heavy.  White chrome with one hairline underneath reads calmer and
# lets the colour be spent where it means something: the accent.
DARK = theme.COLOR_SURFACE              # chrome background
DARK_FIELD = theme.COLOR_BG             # a sunken field on the chrome
ON_DARK = theme.COLOR_TEXT              # text on the chrome
ON_DARK_MUTED = theme.COLOR_MUTED       # quiet text on the chrome

# Content area - the same colours as the rest of OEM DocHub
BG = theme.COLOR_BG
SURFACE = theme.COLOR_SURFACE
BORDER = theme.COLOR_BORDER
TEXT = theme.COLOR_TEXT
MUTED = theme.COLOR_MUTED
HEADING_BG = theme.COLOR_INPUT_BG

# The title band across the top (only when run on its own)
HEADER_BG = theme.COLOR_SIDEBAR
HEADER_FG = "#ffffff"
HEADER_MUTED = theme.COLOR_SIDEBAR_MUTED
HEADER_MARK = theme.COLOR_SIDEBAR_ACCENT
STRIPE = "#FBFCFE"
HOVER = theme.COLOR_INPUT_BG

# Accent - one colour, used sparingly
ACCENT = theme.COLOR_PRIMARY
ACCENT_HOVER = theme.COLOR_PRIMARY_HOVER
ACCENT_LIGHT = theme.COLOR_PRIMARY
ACCENT_SOFT = theme.COLOR_PRIMARY_SOFT

# Status colours
WARN = "#B45309"
DANGER = theme.COLOR_ERROR
OK = theme.COLOR_SUCCESS

# Buttons
BTN_EDGE = theme.COLOR_INPUT_BORDER     # enabled outline
BTN_FG = theme.COLOR_TEXT               # enabled label
BTN_HOVER = theme.COLOR_INPUT_BG

# A disabled button is flat and faded
BTN_OFF_BG = theme.COLOR_INPUT_BG
BTN_OFF_EDGE = theme.COLOR_BORDER
BTN_OFF_FG = theme.COLOR_PLACEHOLDER

# Form labels and input outlines
LABEL_FG = theme.COLOR_TEXT
FIELD_EDGE = theme.COLOR_INPUT_BORDER
FIELD_BG = theme.COLOR_INPUT_BG

# A selected row - a soft tint, so the text stays readable
SELECT_BG = "#DCE8FA"

# Error text on the chrome
ERROR_ON_DARK = theme.COLOR_ERROR

# Keyword highlight in the preview window
HIGHLIGHT_BG = "#FFF2A8"
HIGHLIGHT_FG = theme.COLOR_TEXT

# Calibri, as on every other page.  Tk sizes are points; the other pages'
# CustomTkinter sizes are pixels, and a point is 4/3 of a pixel
F = theme.FONT_FAMILY

FONT = (F, 10)
FONT_SEMI = (F, 10, "bold")
FONT_SMALL = (F, 9)
FONT_SMALL_BOLD = (F, 9, "bold")
FONT_TINY = (F, 8, "bold")
FONT_LABEL = (F, 9, "bold")
FONT_TITLE = (F, 18, "bold")
FONT_HEADING = (F, 12, "bold")
FONT_MONO = ("Consolas", 10)

# Gap between cards, and from the page edge, as on the other pages
CARD_GAP = theme.CARD_GAP


# (background, text, hover background, border)
BUTTON_KINDS = {
    "primary": (ACCENT, "#ffffff", ACCENT_HOVER, ACCENT),
    "ghost": (SURFACE, BTN_FG, BTN_HOVER, BTN_EDGE),
    "secondary": (SURFACE, BTN_FG, BTN_HOVER, BTN_EDGE),
    "quiet": (SURFACE, BTN_FG, BTN_HOVER, BTN_EDGE),
    "danger": ("#FDECEC", DANGER, "#FBDADA", "#F2B8B8"),
}


class FlatButton(ctk.CTkButton):
    """A rounded button like the ones on the other pages.

    Callers only use config(text=...), set_enabled and pack/grid, which
    behave as before.
    """

    def __init__(self, parent, text, command, kind="secondary", width=12):

        bg, fg, hover, edge = BUTTON_KINDS.get(kind, BUTTON_KINDS["secondary"])

        self._palette = (bg, fg, hover, edge)
        self._enabled = True

        super().__init__(
            parent,
            text=text,
            command=command,
            # width is in characters, as with a Tk button
            width=max(90, width * 10),
            height=42,
            corner_radius=8,
            border_width=0 if kind == "primary" else 1,
            border_color=edge,
            fg_color=bg,
            hover_color=hover,
            text_color=fg,
            text_color_disabled=BTN_OFF_FG,
            font=ctk.CTkFont(F, 13, "bold")
        )

    def set_enabled(self, enabled):
        """Make the button look as dead or as alive as it actually is."""

        bg, fg, hover, edge = self._palette

        self._enabled = bool(enabled)

        if enabled:
            ctk.CTkButton.configure(
                self, state="normal", fg_color=bg, hover_color=hover,
                border_color=edge
            )

        else:
            ctk.CTkButton.configure(
                self, state="disabled", fg_color=BTN_OFF_BG,
                border_color=BTN_OFF_EDGE
            )

    def configure(self, cnf=None, **kw):

        # Tk spellings some callers may still use
        if "fg" in kw:
            kw["text_color"] = kw.pop("fg")

        if "bg" in kw:
            kw["fg_color"] = kw.pop("bg")

        if cnf:
            kw.update(cnf)

        return ctk.CTkButton.configure(self, **kw)

    config = configure


def rounded_field(parent):
    """A rounded input box, like the entries on the other pages; the Tk
    entry or drop down goes inside it."""

    box = ctk.CTkFrame(
        parent,
        height=42,
        corner_radius=8,
        border_width=1,
        border_color=FIELD_EDGE,
        fg_color=FIELD_BG
    )

    return box


def watch_focus(box, widget):

    widget.bind(
        "<FocusIn>", lambda _e: box.configure(border_color=ACCENT), add="+"
    )
    widget.bind(
        "<FocusOut>", lambda _e: box.configure(border_color=FIELD_EDGE),
        add="+"
    )


def plain_entry(parent, variable):
    """A borderless Tk entry that sits inside a rounded_field."""

    return tk.Entry(
        parent,
        textvariable=variable,
        font=FONT,
        bg=FIELD_BG,
        fg=TEXT,
        relief="flat",
        bd=0,
        highlightthickness=0,
        insertbackground=TEXT
    )


class HelpIcon(tk.Canvas):
    """A round "?" icon for the blue title band; fills white on hover."""

    def __init__(self, parent, command, size=34):

        super().__init__(
            parent,
            width=size,
            height=size,
            bg=parent.cget("bg"),
            highlightthickness=0,
            bd=0,
            cursor="hand2"
        )

        self.command = command

        self.bg = parent.cget("bg")

        self.circle = self.create_oval(
            2, 2, size - 2, size - 2, outline=HEADER_MUTED, width=1.5,
            fill=self.bg
        )
        self.mark = self.create_text(
            size / 2, size / 2, text="?", fill=HEADER_FG,
            font=(F, 11, "bold")
        )

        self.bind("<Enter>", lambda _e: self.paint(True))
        self.bind("<Leave>", lambda _e: self.paint(False))
        self.bind("<Button-1>", lambda _e: self.command())

    def paint(self, hover):

        self.itemconfig(
            self.circle,
            fill=HEADER_FG if hover else self.bg,
            outline=HEADER_FG if hover else HEADER_MUTED
        )
        self.itemconfig(self.mark, fill=HEADER_BG if hover else HEADER_FG)


# Small icons drawn in code, so the app stays a single file.
FILE_COLOURS = {
    ".pdf": "#dc2626",
    ".doc": "#2563eb", ".docx": "#2563eb",
    ".xls": "#16a34a", ".xlsx": "#16a34a", ".xlsm": "#16a34a", ".csv": "#16a34a",
    ".ppt": "#ea580c", ".pptx": "#ea580c",
}


def folder_icon(master, size=20):
    """A blue folder."""

    img = tk.PhotoImage(master=master, width=size, height=size)

    img.put(ACCENT, to=(2, 4, 9, 7))              # tab
    img.put(ACCENT, to=(2, 6, size - 2, size - 3))      # back
    img.put("#6F9BE0", to=(2, 9, size - 2, size - 3))   # front

    return img


def file_icon(master, colour, size=20):
    """A page with a folded corner and a coloured band for its type."""

    img = tk.PhotoImage(master=master, width=size, height=size)

    left, right, top, bottom = 4, size - 4, 1, size - 1
    edge = "#94a3b8"

    img.put("#ffffff", to=(left, top, right, bottom))
    img.put(edge, to=(left, top, right - 5, top + 1))         # top
    img.put(edge, to=(left, top, left + 1, bottom))           # left
    img.put(edge, to=(left, bottom - 1, right, bottom))       # bottom
    img.put(edge, to=(right - 1, top + 5, right, bottom))     # right

    # The folded corner.
    for step in range(5):
        img.put(edge, to=(right - 5 + step, top + step,
                          right - 4 + step, top + step + 1))
        img.put("#e2e8f0", to=(right - 5, top + step,
                               right - 5 + step, top + step + 1))

    # Text lines and the type band.
    img.put("#cbd5e1", to=(left + 3, top + 6, right - 3, top + 7))
    img.put("#cbd5e1", to=(left + 3, top + 9, right - 3, top + 10))
    img.put(colour, to=(left + 2, bottom - 7, right - 2, bottom - 3))

    return img


def chevron_icon(master, colour, width=10, height=6):
    """A small down chevron for the drop down."""

    img = tk.PhotoImage(master=master, width=width + 2, height=height + 2)

    for row in range(height):
        for x in (row, width - 1 - row):
            img.put(colour, to=(x + 1, row + 1, x + 3, row + 2))

    return img


def make_button(parent, text, command, kind="secondary", width=12, **_grid):
    """Flat button with a hover effect and a border that renders."""

    return FlatButton(parent, text, command, kind=kind, width=width)


def set_enabled(button, enabled):
    """Enable or disable a button, and make it look that way."""

    try:
        button.set_enabled(enabled)

    except AttributeError:
        button.config(state="normal" if enabled else "disabled")


def make_card(parent, **pack_options):
    """White panel with a hairline border.  Returns the padded inner frame."""

    outline = tk.Frame(parent, bg=BORDER)
    outline.pack(**pack_options)

    surface = tk.Frame(outline, bg=SURFACE)
    surface.pack(fill="both", expand=True, padx=1, pady=1)

    inner = tk.Frame(surface, bg=SURFACE)
    inner.pack(fill="both", expand=True, padx=14, pady=12)

    return inner


class Tooltip:
    """Small hint that appears when the pointer rests on a widget."""

    def __init__(self, widget, text, delay=500):

        self.widget = widget
        self.text = text
        self.delay = delay
        self.job = None
        self.window = None

        widget.bind("<Enter>", self.schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def schedule(self, _event=None):

        self.cancel()
        self.job = self.widget.after(self.delay, self.show)

    def cancel(self):

        if self.job is not None:
            self.widget.after_cancel(self.job)
            self.job = None

    def show(self):

        if self.window is not None:
            return

        try:
            x = self.widget.winfo_rootx() + 14
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6

        except tk.TclError:
            return

        self.window = tk.Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        self.window.wm_geometry("+{0}+{1}".format(x, y))

        tk.Label(
            self.window,
            text=self.text,
            bg=DARK,
            fg=ON_DARK,
            font=FONT_SMALL,
            justify="left",
            padx=9,
            pady=6,
            wraplength=360
        ).pack()

    def hide(self, _event=None):

        self.cancel()

        if self.window is not None:
            self.window.destroy()
            self.window = None


def open_in_default_app(path, parent=None):
    """Hand a file or folder to the operating system."""

    try:
        if sys.platform.startswith("win"):
            os.startfile(path)

        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])

        else:
            subprocess.Popen(["xdg-open", path])

        return True

    except Exception as error:

        messagebox.showerror("Cannot Open", str(error), parent=parent)
        return False


def reveal_in_explorer(path, parent=None):
    """Show a file or folder in the system file browser."""

    try:
        if sys.platform.startswith("win"):

            if os.path.isdir(path):
                os.startfile(path)

            else:
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])

        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])

        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])

        return True

    except Exception as error:

        messagebox.showerror("Cannot Open", str(error), parent=parent)
        return False


# ====================================================================
# PHASE 6 - Dialogs
# ====================================================================

class PreviewWindow(tk.Toplevel):
    """Shows the extracted text of one document with the keyword highlighted."""

    def __init__(self, parent, hit, on_download, source=None):

        super().__init__(parent)

        self.hit = hit
        self.on_download = on_download
        self.source = source = source or LOCAL

        self.title("Preview - {0}".format(hit.name))
        self.configure(bg=BG)

        width = min(1020, self.winfo_screenwidth() - 120)
        height = min(720, self.winfo_screenheight() - 160)

        self.geometry("{0}x{1}".format(width, height))
        # The parent may be a frame when the app is embedded in another one
        self.transient(parent.winfo_toplevel())

        # ---------------- header ----------------
        header = tk.Frame(self, bg=DARK)
        header.pack(fill="x")

        header_box = tk.Frame(header, bg=DARK)
        header_box.pack(fill="x", padx=22, pady=14)

        tk.Label(
            header_box,
            text=hit.name,
            bg=DARK,
            fg=ON_DARK,
            font=FONT_HEADING,
            anchor="w"
        ).pack(anchor="w")

        tk.Label(
            header_box,
            text=source.web_url(hit.path),
            bg=DARK,
            fg=ON_DARK_MUTED,
            font=FONT_SMALL,
            wraplength=940,
            justify="left",
            anchor="w"
        ).pack(anchor="w")

        self.info = tk.Label(
            header_box,
            text="Reading document...",
            bg=DARK,
            fg=ACCENT_LIGHT,
            font=FONT_SMALL_BOLD,
            anchor="w"
        )
        self.info.pack(anchor="w", pady=(6, 0))

        # ---------------- footer ----------------
        # Packed before the body and pinned to the bottom, so the text area
        # can never squeeze the buttons out of a short window.
        footer = tk.Frame(self, bg=BG)
        footer.pack(side="bottom", fill="x", padx=18, pady=(0, 16))

        make_button(
            footer, "Open in Default App", self.open_default, width=18
        ).pack(side="left")

        make_button(
            footer,
            "Show in SharePoint" if source.remote else "Show in Explorer",
            self.reveal,
            width=18
        ).pack(side="left", padx=8)

        make_button(
            footer, "Download", self.download, kind="primary", width=12
        ).pack(side="left")

        make_button(footer, "Close", self.destroy, width=10).pack(side="right")

        self.next_button = make_button(
            footer, "Next Match", self.next_match, width=12
        )
        self.next_button.pack(side="right", padx=8)

        # ---------------- body ----------------
        body = make_card(self, fill="both", expand=True, padx=18, pady=16)

        scrollbar = ttk.Scrollbar(body, orient="vertical")
        scrollbar.pack(side="right", fill="y")

        self.text = tk.Text(
            body,
            wrap="word",
            font=FONT_MONO,
            bg=SURFACE,
            fg=TEXT,
            relief="flat",
            padx=12,
            pady=10,
            yscrollcommand=scrollbar.set
        )
        self.text.pack(fill="both", expand=True)

        scrollbar.config(command=self.text.yview)

        self.text.tag_configure(
            "hit", background=HIGHLIGHT_BG, foreground=HIGHLIGHT_FG
        )
        self.text.tag_configure(
            "current", background=ACCENT, foreground=ON_DARK
        )

        self.marks = []
        self.mark_index = -1

        self.after(60, self.load)

    # ----------------------------------------------------------------
    def load(self):

        self.config(cursor="watch")
        self.update_idletasks()

        try:
            result = self.source.read_text(self.hit.path)

        finally:
            self.config(cursor="")

        if result.text.strip():

            shown = result.text[:PREVIEW_LIMIT]

            self.text.insert("1.0", shown)

            if len(result.text) > PREVIEW_LIMIT:

                self.text.insert(
                    "end",
                    "\n\n--- Preview trimmed at {0:,} characters. "
                    "Open the file to see the rest. ---".format(PREVIEW_LIMIT)
                )

            self.highlight(
                getattr(self.hit, "keywords", None) or [self.hit.keyword]
            )

        else:

            reason = result.reason or "No readable text in this document."

            self.text.insert(
                "1.0",
                "Nothing could be extracted from this file.\n\n"
                "Reason: {0}\n\n"
                "Scanned PDFs, drawings and images have no text layer.\n"
                "Use 'Open in Default App' below to view it.".format(reason)
            )

            self.info.config(text="No text extracted", fg=ERROR_ON_DARK)

        self.text.config(state="disabled")

    # ----------------------------------------------------------------
    def highlight(self, keywords):
        """Mark every occurrence of the matched word or words."""

        keywords = [k for k in keywords if k and not k.startswith("(")]

        self.words = "\u201d, \u201c".join(keywords)

        if not keywords:
            self.info.config(text="Whole document shown")
            set_enabled(self.next_button, False)
            return

        count = tk.IntVar()

        for keyword in keywords:

            start = "1.0"

            while True:

                index = self.text.search(
                    keyword, start, stopindex="end", nocase=True, count=count
                )

                if not index or not count.get():
                    break

                end = "{0}+{1}c".format(index, count.get())

                self.text.tag_add("hit", index, end)
                self.marks.append((index, end))

                start = end

        # In reading order, so Next Match walks down the document.
        self.marks.sort(key=lambda mark: [int(n) for n in
                                          self.text.index(mark[0]).split(".")])

        total = len(self.marks)

        if total:

            self.info.config(
                text="{0} match(es) for \u201c{1}\u201d".format(total, self.words),
                fg=ACCENT_LIGHT
            )

            self.next_match()

        else:

            self.info.config(
                text="\u201c{0}\u201d matched the file name, not the text".format(
                    self.words
                ),
                fg=ON_DARK_MUTED
            )

            set_enabled(self.next_button, False)

    def next_match(self):

        if not self.marks:
            return

        if self.mark_index >= 0:

            old_start, old_end = self.marks[self.mark_index]
            self.text.tag_remove("current", old_start, old_end)

        self.mark_index = (self.mark_index + 1) % len(self.marks)

        start, end = self.marks[self.mark_index]

        self.text.tag_add("current", start, end)
        self.text.see(start)

        self.info.config(
            text="Match {0} of {1} for \u201c{2}\u201d".format(
                self.mark_index + 1, len(self.marks), self.words
            )
        )

    def download(self):

        self.on_download(self.hit, self)

    def open_default(self):

        try:
            path = self.source.local_file(self.hit.path)

        except SharePointError as error:
            messagebox.showerror("Cannot Open", str(error), parent=self)
            return

        open_in_default_app(path, self)

    def reveal(self):

        if self.source.remote:
            webbrowser.open(
                self.source.web_url(self.source.dirname(self.hit.path))
            )

        else:
            reveal_in_explorer(self.hit.path, self)


# ====================================================================
# PHASE 7 - Friendly names
#
# The search engine speaks in extensions and flags.  People do not, so
# everything shown on screen goes through these.
# ====================================================================

FRIENDLY_TYPES = {
    ".docx": "Word",
    ".doc": "Word",
    ".pdf": "PDF",
    ".xlsx": "Excel",
    ".xlsm": "Excel",
    ".xls": "Excel",
    ".pptx": "PowerPoint",
    ".csv": "CSV",
    ".txt": "Text",
    ".md": "Notes",
    ".log": "Log",
    ".json": "Data",
    ".xml": "Data",
    ".yml": "Data",
    ".yaml": "Data",
    ".html": "Web page",
    ".htm": "Web page",
    ".css": "Web style",
    ".sql": "Database",
}


def friendly_type(hit):
    """A word a non technical person recognises, instead of '.xlsm'."""

    if hit.kind == Hit.FOLDER:
        return "Folder"

    extension = os.path.splitext(hit.name)[1].lower()

    return FRIENDLY_TYPES.get(extension, "File")


def friendly_where(hit):
    """Plain English for how the match was made."""

    if hit.found_in == "Listing":
        return ""

    if hit.found_in == "Content":
        return "inside the file"

    if hit.found_in == "Inside folder":
        return "inside this folder"

    return "in the name"


# ====================================================================
# PHASE 8 - Main window
# ====================================================================

class OEMSearchApp:
    """A folder browser with a search box.

    The drill down is still here - opening a folder searches inside it, and
    the trail across the top shows how deep you are.  It is presented the way
    a file explorer is, because that is what people already know.
    """

    SCOPE_HERE = "here"
    SCOPE_BELOW = "below"

    def __init__(self, root, embedded=False):

        # embedded: root is a frame inside another app's window, so the
        # window itself (title, size, closing) belongs to that app.
        self.root = root
        self.embedded = embedded

        self.root.configure(bg=BG)

        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()

        width = min(1180, screen_w - 60)
        height = min(780, screen_h - 120)

        if not embedded:

            self.root.title(APP_TITLE)

            self.root.geometry("{0}x{1}+{2}+{3}".format(
                width,
                height,
                max((screen_w - width) // 2, 0),
                max((screen_h - height) // 3, 0)
            ))

            self.root.minsize(860, 500)

        self.compact = height < 720

        # Space from the page edge: the same as the other pages when shown
        # inside OEM DocHub
        self.side = theme.CONTENT_SIDE_PADDING if embedded else 22

        # The other pages keep room for their scrollbar on the right
        self.pad_x = self.side

        # ---- state -------------------------------------------------
        self.trail = []            # root folder down to the one on screen
        self.rows = {}             # tree row id -> Hit
        self.showing_search = False

        self.cancel_event = threading.Event()
        self.worker = None
        self.messages = queue.Queue()

        self.closing = False
        self.pump_job = None

        # Where the files come from - this PC, or a SharePoint site.
        self.source = LOCAL
        self.sp_sessions = {}      # host -> signed in requests session

        # ---- the only two choices the user has to make --------------
        self.scope_var = tk.StringVar(value=self.SCOPE_BELOW)
        self.look_inside = tk.BooleanVar(value=True)

        # Narrow the results on screen instead of searching again.
        self.within = tk.BooleanVar(value=False)
        self.refine_var = tk.StringVar(value="")

        self.folder_var = tk.StringVar(value="")
        self.oem_var = tk.StringVar(value="")
        self.search_var = tk.StringVar(value="")

        # ---- build -------------------------------------------------
        self.setup_styles()

        # Inside OEM DocHub the page has the app's own header instead
        if not embedded:
            self.build_header()

        self.build_controls()
        self.build_status_bar()      # packed early so it keeps its space
        self.build_actions()
        self.build_trail()
        self.build_list()

        if not embedded:
            self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.pump_job = self.root.after(80, self.pump)

        if MISSING_LIBRARIES:
            self.root.after(300, self.warn_missing_libraries)

        # Draw the "choose a folder" panel rather than opening on an empty
        # grid with nothing to tell the user what to do.
        self.list_contents(announce=False)

        self.say("Choose a folder to get started.", MUTED)
        self.update_buttons()

    # ================================================================
    # Styles
    # ================================================================
    def setup_styles(self):

        style = ttk.Style()

        try:
            style.theme_use("clam")

        except tk.TclError:
            pass

        style.configure(
            "Treeview",
            background=SURFACE,
            fieldbackground=SURFACE,
            foreground=TEXT,
            rowheight=34,
            borderwidth=0,
            relief="flat",
            font=FONT
        )

        # No raised cells - one flat, tinted heading row.
        style.layout("Treeview", [
            ("Treeview.treearea", {"sticky": "nswe"})
        ])

        style.configure(
            "Treeview.Heading",
            background=HEADING_BG,
            foreground=MUTED,
            font=FONT_LABEL,
            relief="flat",
            borderwidth=0,
            lightcolor=HEADING_BG,
            darkcolor=BORDER,
            bordercolor=BORDER,
            padding=(10, 9)
        )

        style.map(
            "Treeview.Heading",
            background=[("active", HOVER)],
            relief=[("pressed", "flat")]
        )

        style.map(
            "Treeview",
            background=[("selected", SELECT_BG)],
            foreground=[("selected", TEXT)]
        )

        # Round options with a filled blue dot when chosen.
        style.configure(
            "Big.TRadiobutton",
            background=DARK,
            foreground=LABEL_FG,
            font=FONT,
            indicatorsize=14,
            indicatormargin=(0, 0, 6, 0),
            indicatorbackground=SURFACE,
            indicatorforeground=ACCENT,
            upperbordercolor=FIELD_EDGE,
            lowerbordercolor=FIELD_EDGE,
            focuscolor=DARK,
            padding=(0, 2)
        )

        style.map(
            "Big.TRadiobutton",
            background=[("active", DARK)],
            foreground=[("active", TEXT)],
            indicatorbackground=[("selected", SURFACE), ("active", HOVER)],
            upperbordercolor=[("selected", ACCENT), ("active", ACCENT)],
            lowerbordercolor=[("selected", ACCENT), ("active", ACCENT)]
        )

        style.configure(
            "Big.TCheckbutton",
            background=DARK,
            foreground=LABEL_FG,
            font=FONT,
            indicatorsize=14,
            indicatormargin=(0, 0, 6, 0),
            indicatorbackground=SURFACE,
            indicatorforeground="#ffffff",
            upperbordercolor=FIELD_EDGE,
            lowerbordercolor=FIELD_EDGE,
            focuscolor=DARK,
            padding=(0, 2)
        )

        style.map(
            "Big.TCheckbutton",
            background=[("active", DARK)],
            foreground=[("disabled", BTN_OFF_FG), ("active", TEXT)],
            indicatorbackground=[("selected", ACCENT), ("active", HOVER)],
            upperbordercolor=[("selected", ACCENT), ("active", ACCENT)],
            lowerbordercolor=[("selected", ACCENT), ("active", ACCENT)]
        )

        # A slim scrollbar - no arrows, just a rounded looking thumb.
        style.layout("Slim.Vertical.TScrollbar", [
            ("Vertical.Scrollbar.trough", {
                "sticky": "ns",
                "children": [
                    ("Vertical.Scrollbar.thumb", {
                        "expand": "1", "sticky": "nswe"
                    })
                ]
            })
        ])

        style.configure(
            "Slim.Vertical.TScrollbar",
            troughcolor=SURFACE,
            background="#CDD5E0",
            bordercolor=SURFACE,
            lightcolor="#CDD5E0",
            darkcolor="#CDD5E0",
            gripcount=0,
            arrowsize=10,
            width=10
        )

        style.map(
            "Slim.Vertical.TScrollbar",
            background=[("active", "#AEB9C9"), ("pressed", "#93A0B3")],
            lightcolor=[("active", "#AEB9C9"), ("pressed", "#93A0B3")],
            darkcolor=[("active", "#AEB9C9"), ("pressed", "#93A0B3")]
        )

        # The OEM Name drop down, made to look like the plain entries.
        style.configure(
            "Field.TCombobox",
            fieldbackground=FIELD_BG,
            background=FIELD_BG,
            foreground=TEXT,
            # No border of its own - the frame around it draws a clean one.
            bordercolor=FIELD_BG,
            lightcolor=FIELD_BG,
            darkcolor=FIELD_BG,
            borderwidth=0,
            arrowcolor=MUTED,
            arrowsize=13,
            insertcolor=TEXT,
            selectbackground=SELECT_BG,
            selectforeground=TEXT,
            padding=(6, 6)
        )

        style.map(
            "Field.TCombobox",
            bordercolor=[("focus", FIELD_BG), ("hover", FIELD_BG)],
            lightcolor=[("focus", FIELD_BG)],
            darkcolor=[("focus", FIELD_BG)],
            background=[("active", FIELD_BG), ("pressed", FIELD_BG)],
            arrowcolor=[("active", ACCENT), ("pressed", ACCENT)],
            fieldbackground=[("readonly", FIELD_BG)]
        )

        # A clean chevron instead of clam's boxed arrow button.
        self.chevron = chevron_icon(self.root, MUTED)
        self.chevron_hot = chevron_icon(self.root, ACCENT)

        try:
            style.element_create(
                "Chevron.downarrow", "image", self.chevron,
                ("active", self.chevron_hot),
                ("pressed", self.chevron_hot),
                sticky="", padding=(10, 0)
            )

            style.layout("Field.TCombobox", [
                ("Combobox.field", {"sticky": "nswe", "children": [
                    ("Chevron.downarrow", {"side": "right", "sticky": "ns"}),
                    ("Combobox.padding", {"expand": "1", "sticky": "nswe",
                                          "children": [
                        ("Combobox.textarea", {"sticky": "nswe"})
                    ]})
                ]})
            ])

        except tk.TclError:
            pass

        # The list that drops down under it.
        self.root.option_add("*TCombobox*Listbox.background", SURFACE)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", SELECT_BG)
        self.root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
        # A flat border in the list's own colour - the space before names.
        self.root.option_add("*TCombobox*Listbox.borderWidth", 8)
        self.root.option_add("*TCombobox*Listbox.relief", "flat")

        self.root.option_add("*TCombobox*Listbox.font", FONT)

        style.configure(
            "Thin.Horizontal.TProgressbar",
            troughcolor=DARK_FIELD,
            background=ACCENT_LIGHT,
            bordercolor=DARK_FIELD,
            lightcolor=ACCENT_LIGHT,
            darkcolor=ACCENT_LIGHT,
            thickness=3
        )

        # Idle: the slider takes the trough colour so no stray block shows.
        style.configure(
            "Idle.Horizontal.TProgressbar",
            troughcolor=DARK_FIELD,
            background=DARK_FIELD,
            bordercolor=DARK_FIELD,
            lightcolor=DARK_FIELD,
            darkcolor=DARK_FIELD,
            thickness=3
        )

    # ================================================================
    # Header
    # ================================================================
    def build_header(self):

        header = tk.Frame(self.root, bg=HEADER_BG)
        header.pack(side="top", fill="x")

        box = tk.Frame(header, bg=HEADER_BG)
        box.pack(fill="x", padx=24, pady=(12, 12) if self.compact else (16, 16))

        # A small light blue mark before the title - a bit of identity.
        tk.Frame(box, bg=HEADER_MARK, width=4, height=30).pack(
            side="left", padx=(0, 14)
        )

        titles = tk.Frame(box, bg=HEADER_BG)
        titles.pack(side="left")

        tk.Label(
            titles,
            text=APP_TITLE,
            bg=HEADER_BG,
            fg=HEADER_FG,
            font=FONT_TITLE
        ).pack(anchor="w")

        help_icon = HelpIcon(box, self.show_help)
        help_icon.pack(side="right")

        Tooltip(help_icon, "How to use this")

    # ================================================================
    # Controls - one folder row, one search row
    # ================================================================
    def build_controls(self):

        panel = tk.Frame(self.root, bg=BG)
        panel.pack(side="top", fill="x")

        # A white rounded card on the grey page, like the other pages
        card = ctk.CTkFrame(
            panel,
            fg_color=SURFACE,
            border_color=BORDER,
            border_width=1,
            corner_radius=14
        )
        card.pack(
            fill="x",
            padx=self.pad_x,
            pady=(0 if self.embedded else 16, 0)
        )

        grid = tk.Frame(card, bg=DARK)
        grid.pack(fill="x", padx=28, pady=(22, 20))

        grid.columnconfigure(1, weight=1)

        # ---------------- folder ----------------
        tk.Label(
            grid,
            text="Folder",
            bg=DARK,
            fg=LABEL_FG,
            font=FONT_SEMI,
            anchor="w"
        ).grid(row=0, column=0, sticky="w", padx=(0, 16), pady=(0, 10))

        folder_box = rounded_field(grid)
        folder_box.grid(
            row=0, column=1, columnspan=3, sticky="ew", pady=(0, 12)
        )

        folder_entry = plain_entry(folder_box, self.folder_var)
        folder_entry.pack(fill="x", padx=12, pady=12)

        watch_focus(folder_box, folder_entry)
        folder_entry.bind("<Return>", lambda _e: self.set_root(self.folder_var.get()))
        folder_entry.bind(
            "<<Paste>>", lambda _e: self.root.after(50, self.on_folder_paste)
        )

        make_button(
            grid, "Browse", self.browse_folder, kind="secondary", width=11
        ).grid(row=0, column=4, sticky="ew", padx=(10, 0), pady=(0, 12))

        make_button(
            grid, "Connect to SharePoint", self.connect_pasted_sharepoint,
            kind="secondary", width=20
        ).grid(row=0, column=5, sticky="ew", padx=(10, 0), pady=(0, 12))

        # ---------------- search - OEM name and document side by side ----
        grid.columnconfigure(3, weight=1)

        def search_box(variable, column):

            box = rounded_field(grid)
            box.grid(row=1, column=column, sticky="ew")

            entry = plain_entry(box, variable)
            entry.pack(fill="x", padx=12, pady=12)

            watch_focus(box, entry)
            entry.bind("<Return>", lambda _e: self.run_search())
            entry.bind("<Escape>", lambda _e: self.clear_search())

            return entry

        tk.Label(
            grid,
            text="OEM Name",
            bg=DARK,
            fg=LABEL_FG,
            font=FONT_SEMI,
            anchor="w"
        ).grid(row=1, column=0, sticky="w", padx=(0, 16))

        # A drop down of the sub folders of the chosen main folder.  It
        # stays editable, so typing part of a name still works.
        self.oem_names = []

        # A 1px frame is the border, exactly like the plain entries, and it
        # turns blue while the box has focus.
        oem_frame = rounded_field(grid)
        oem_frame.grid(row=1, column=1, sticky="ew")

        self.oem_entry = ttk.Combobox(
            oem_frame,
            textvariable=self.oem_var,
            values=self.oem_names,
            font=FONT,
            style="Field.TCombobox",
            height=15
        )
        self.oem_entry.pack(fill="x", padx=(6, 4), pady=5)

        watch_focus(oem_frame, self.oem_entry)
        self.oem_entry.bind("<Return>", lambda _e: self.run_search())
        self.oem_entry.bind("<Escape>", lambda _e: self.clear_search())
        self.oem_entry.bind("<KeyRelease>", self.filter_oem_names)

        # A picked name should read as text, not stay highlighted grey.
        def picked(_event):
            self.oem_entry.selection_clear()
            self.oem_entry.icursor("end")

        self.oem_entry.bind("<<ComboboxSelected>>", picked)

        tk.Label(
            grid,
            text="Document",
            bg=DARK,
            fg=LABEL_FG,
            font=FONT_SEMI,
            anchor="w"
        ).grid(row=1, column=2, sticky="w", padx=(16, 8))

        search_box(self.search_var, 3)

        self.search_button = make_button(
            grid, "Search", self.run_search, kind="primary", width=11
        )
        self.search_button.grid(
            row=1, column=4, columnspan=2, sticky="ew", padx=(10, 0)
        )

        # ---------------- the two choices ----------------
        choices = tk.Frame(grid, bg=DARK)
        choices.grid(row=2, column=1, columnspan=5, sticky="w", pady=(14, 0))

        ttk.Radiobutton(
            choices,
            text="In this folder",
            value=self.SCOPE_HERE,
            variable=self.scope_var,
            style="Big.TRadiobutton",
            cursor="hand2"
        ).pack(side="left", padx=(0, 18))

        ttk.Radiobutton(
            choices,
            text="Everywhere below",
            value=self.SCOPE_BELOW,
            variable=self.scope_var,
            style="Big.TRadiobutton",
            cursor="hand2"
        ).pack(side="left", padx=(0, 22))

        # A thin divider between where to look and how deep to look.
        tk.Frame(choices, bg=BORDER, width=1, height=18).pack(
            side="left", padx=(0, 22)
        )

        inside = ttk.Checkbutton(
            choices,
            text="Also look inside the documents",
            variable=self.look_inside,
            style="Big.TCheckbutton",
            cursor="hand2"
        )
        inside.pack(side="left")

        tk.Label(
            choices,
            text="SLOWER",
            bg=ACCENT_SOFT,
            fg=ACCENT,
            font=FONT_TINY,
            padx=6,
            pady=1
        ).pack(side="left", padx=(8, 0))

        tk.Frame(choices, bg=BORDER, width=1, height=18).pack(
            side="left", padx=22
        )

        self.within_check = ttk.Checkbutton(
            choices,
            text="Search within these results",
            variable=self.within,
            style="Big.TCheckbutton",
            cursor="hand2",
            command=self.toggle_refine_bar
        )
        self.within_check.pack(side="left")
        self.within_check.state(["disabled"])

        Tooltip(
            inside,
            "Off - match the names of folders and files only.\n"
            "On  - open each document and search the text inside it too."
        )

    # ================================================================
    # Trail - where you are, and how to go back
    # ================================================================
    def build_trail(self):

        strip = tk.Frame(self.root, bg=BG)
        strip.pack(side="top", fill="x")

        box = tk.Frame(strip, bg=BG)
        box.pack(fill="x", padx=self.pad_x, pady=(CARD_GAP, 0))

        self.up_button = make_button(
            box, "\u2190  Back", self.go_up, kind="quiet", width=8
        )
        self.up_button.pack(side="left", padx=(0, 14))

        self.trail_label = tk.Label(
            box,
            text="No folder chosen yet",
            bg=BG,
            fg=MUTED,
            font=FONT_SEMI,
            anchor="w"
        )
        self.trail_label.pack(side="left", fill="x", expand=True)

        self.clear_button = make_button(
            box, "\u2715  Clear search", self.clear_search, kind="quiet",
            width=14
        )
        self.clear_button.pack(side="right")

    def update_trail(self):

        if not self.trail:

            self.trail_label.config(text="No folder chosen yet", fg=MUTED)
            return

        names = [
            os.path.basename(p.rstrip("\\/")) or p for p in self.trail
        ]

        # Only the tail matters when the trail gets long.
        if len(names) > 5:
            names = ["..."] + names[-4:]

        self.trail_label.config(text="  \u203a  ".join(names), fg=TEXT)

    # ================================================================
    # The list - folder contents, or search results
    # ================================================================
    def build_list(self):

        wrap = tk.Frame(self.root, bg=BG)
        wrap.pack(side="top", fill="both", expand=True, padx=self.pad_x,
                  pady=(CARD_GAP, 0))

        head = tk.Frame(wrap, bg=BG)
        head.pack(fill="x", pady=(0, 8))

        self.list_title = tk.Label(
            head,
            text="",
            bg=BG,
            fg=LABEL_FG,
            font=FONT_SMALL_BOLD,
            anchor="w"
        )
        self.list_title.pack(side="left")

        tk.Label(
            head,
            text="Double-click a folder to open it  \u00b7  right-click for more",
            bg=BG,
            fg=MUTED,
            font=FONT_SMALL
        ).pack(side="right")

        # A rounded white card holding the list, like the other pages'
        table_card = ctk.CTkFrame(
            wrap,
            fg_color=SURFACE,
            border_color=BORDER,
            border_width=1,
            corner_radius=14
        )
        table_card.pack(fill="both", expand=True)

        table = tk.Frame(table_card, bg=SURFACE)
        table.pack(fill="both", expand=True, padx=10, pady=10)

        self.build_refine_bar(wrap, table_card)

        # The name lives in the tree column, so it can carry an icon.
        columns = ("type", "where", "path")

        self.tree = ttk.Treeview(
            table, columns=columns, show="tree headings", selectmode="browse"
        )

        self.tree.heading("#0", text="NAME", anchor="w")
        self.tree.column("#0", width=380, anchor="w", stretch=True)

        self.icons = {"folder": folder_icon(self.root)}

        for extension, colour in FILE_COLOURS.items():
            self.icons[extension] = file_icon(self.root, colour)

        self.icons["file"] = file_icon(self.root, "#94a3b8")

        layout = {
            "type": ("TYPE", 110, "w", False),
            "where": ("MATCHED", 140, "w", False),
            "path": ("LOCATION", 420, "w", True),
        }

        for key in columns:

            text, width, anchor, stretch = layout[key]

            self.tree.heading(key, text=text, anchor="w")
            self.tree.column(key, width=width, anchor=anchor, stretch=stretch)

        self.y_scroll = y_scroll = ttk.Scrollbar(
            table,
            orient="vertical",
            command=self.tree.yview,
            style="Slim.Vertical.TScrollbar"
        )

        self.tree.configure(yscrollcommand=y_scroll.set)

        y_scroll.pack(side="right", fill="y")

        self.tree.pack(side="left", fill="both", expand=True, padx=1, pady=1)

        self.tree.tag_configure("even", background=SURFACE)
        self.tree.tag_configure("odd", background=STRIPE)
        self.tree.tag_configure("folder", foreground=TEXT)
        self.tree.tag_configure("hit", foreground=TEXT)
        self.tree.tag_configure("hover", background=HOVER)

        # Light up the row under the mouse.
        self.hover_row = None

        def hover(event):

            row = self.tree.identify_row(event.y)

            if row == self.hover_row:
                return

            unhover()

            # The stripe tag would win over "hover", so swap it out while
            # the mouse is on the row and put it back afterwards.
            if row:
                self.hover_tags = self.tree.item(row, "tags")
                self.tree.item(row, tags=tuple(
                    t for t in self.hover_tags if t not in ("odd", "even")
                ) + ("hover",))

            self.hover_row = row

        def unhover(_event=None):

            row = self.hover_row
            self.hover_row = None

            if row and self.tree.exists(row):
                self.tree.item(row, tags=self.hover_tags)

        self.tree.bind("<Motion>", hover)
        self.tree.bind("<Leave>", unhover)

        self.tree.bind("<Double-1>", lambda _e: self.activate())
        self.tree.bind("<Return>", lambda _e: self.activate())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.update_buttons())

        # Shown instead of the table whenever there is nothing in it.  A big
        # blank grid looks broken; a sentence explaining what to do does not.
        self.empty_panel = tk.Frame(table, bg=SURFACE)

        # A soft folder drawing, so the panel does not read as blank.
        icon = tk.Canvas(
            self.empty_panel, width=88, height=88, bg=SURFACE,
            highlightthickness=0, bd=0
        )
        icon.create_oval(0, 0, 88, 88, fill=ACCENT_SOFT, outline="")
        icon.create_polygon(
            24, 30, 40, 30, 45, 36, 64, 36, 64, 60, 24, 60,
            fill="#9DBCEB", outline=""
        )
        icon.create_rectangle(24, 40, 64, 60, fill=ACCENT, outline="")
        icon.pack(pady=(80, 16))

        self.empty_title = tk.Label(
            self.empty_panel,
            bg=SURFACE,
            fg=TEXT,
            font=FONT_HEADING
        )
        self.empty_title.pack(pady=(0, 6))

        self.empty_body = tk.Label(
            self.empty_panel,
            bg=SURFACE,
            fg=MUTED,
            font=FONT,
            wraplength=460,
            justify="center"
        )
        self.empty_body.pack()

        self.build_menu()

    def build_refine_bar(self, parent, table):
        """Its own search box for narrowing the results - shown on demand.

        Kept apart from the Document box, so it is obvious which search
        starts afresh and which only filters what is already listed.
        """

        self.refine_table = table

        # A soft blue band, so it reads as a step on top of the results.
        self.refine_bar = ctk.CTkFrame(
            parent,
            fg_color=ACCENT_SOFT,
            corner_radius=14
        )

        inner = tk.Frame(self.refine_bar, bg=ACCENT_SOFT)
        inner.pack(fill="x", padx=18, pady=12)

        self.refine_label = tk.Label(
            inner,
            text="Search within these results",
            bg=ACCENT_SOFT,
            fg=ACCENT,
            font=FONT_SEMI
        )
        self.refine_label.pack(side="left", padx=(0, 14))

        edge = rounded_field(inner)
        edge.pack(side="left", fill="x", expand=True)

        self.refine_entry = plain_entry(edge, self.refine_var)
        self.refine_entry.pack(fill="x", padx=12, pady=12)

        self.refine_entry.bind("<Return>", lambda _e: self.refine_results())

        watch_focus(edge, self.refine_entry)

        self.refine_button = make_button(
            inner, "Search results", self.refine_results, kind="primary",
            width=14
        )
        self.refine_button.pack(side="left", padx=(10, 0))

    def toggle_refine_bar(self):

        if self.within.get():

            self.refresh_refine_label()

            self.refine_bar.pack(fill="x", pady=(0, 8), before=self.refine_table)
            self.refine_entry.focus_set()

        else:
            self.refine_var.set("")
            self.refine_bar.pack_forget()

    def refresh_refine_label(self):

        count = len(self.rows)

        self.refine_label.config(
            text="Search within these {0} result{1}".format(
                count, "" if count == 1 else "s"
            )
        )

    # ----------------------------------------------------------------
    def show_empty(self, title, body):

        self.empty_title.config(text=title)
        self.empty_body.config(text=body)

        self.tree.pack_forget()
        self.y_scroll.pack_forget()
        self.empty_panel.pack(fill="both", expand=True)

    def hide_empty(self):

        self.empty_panel.pack_forget()
        self.y_scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True, padx=1, pady=1)

    def build_menu(self):

        self.menu = tk.Menu(self.root, tearoff=0)

        self.menu.add_command(label="Open", command=self.activate)
        self.menu.add_command(label="Preview", command=self.preview)
        self.menu.add_command(label="Download", command=self.save_selected)
        self.menu.add_separator()
        self.menu.add_command(
            label="Show in Explorer", command=self.reveal
        )
        self.menu.add_command(label="Copy location", command=self.copy_path)

        def popup(event):

            row = self.tree.identify_row(event.y)

            if row:
                self.tree.selection_set(row)

                self.menu.entryconfig(
                    3,
                    label="Show in SharePoint" if self.source.remote
                    else "Show in Explorer"
                )

                self.menu.tk_popup(event.x_root, event.y_root)

        self.tree.bind("<Button-3>", popup)

    # ================================================================
    # Actions and status
    # ================================================================
    def build_actions(self):

        bar = tk.Frame(self.root, bg=BG)
        bar.pack(side="bottom", fill="x", padx=self.pad_x, pady=CARD_GAP)

        self.open_button = make_button(
            bar, "Open", self.activate, kind="primary", width=12
        )
        self.open_button.pack(side="left")

        self.preview_button = make_button(
            bar, "Preview", self.preview, width=12
        )
        self.preview_button.pack(side="left", padx=8)

        self.save_button = make_button(
            bar, "Download", self.save_selected, width=13
        )
        self.save_button.pack(side="left")

        self.stop_button = make_button(
            bar, "Stop", self.stop_search, kind="danger", width=9
        )
        # Packed only while a search is running.  A permanently greyed out
        # button on an idle screen is just noise.

        self.count_label = tk.Label(
            bar,
            text="",
            bg=BG,
            fg=MUTED,
            font=FONT_SMALL_BOLD,
            anchor="e"
        )
        self.count_label.pack(side="right", padx=(0, 4))

    def build_status_bar(self):

        bar = tk.Frame(self.root, bg=DARK)
        bar.pack(side="bottom", fill="x")

        tk.Frame(bar, bg=BORDER, height=1).pack(fill="x")

        self.progress = ttk.Progressbar(
            bar, style="Idle.Horizontal.TProgressbar", mode="indeterminate"
        )
        self.progress.pack(fill="x")

        self.status = tk.Label(
            bar,
            text="",
            bg=DARK,
            fg=ON_DARK_MUTED,
            font=FONT_SMALL,
            anchor="w"
        )
        self.status.pack(fill="x", padx=self.side + 28, pady=7)

    def show_stop(self, searching):
        """Show Stop only while there is something to stop."""

        self.progress.config(
            style="Thin.Horizontal.TProgressbar" if searching
            else "Idle.Horizontal.TProgressbar"
        )

        try:
            if searching:
                self.stop_button.pack(side="right", padx=(0, 16))

            else:
                self.stop_button.pack_forget()

        except tk.TclError:
            pass

    def say(self, message, colour=ON_DARK_MUTED):

        self.status.config(text=message, fg=colour)

    def update_buttons(self):
        """Grey out whatever cannot be done to the current selection."""

        hit = self.current_hit()

        if hit is None:

            self.open_button.config(text="Open")
            set_enabled(self.open_button, False)
            set_enabled(self.preview_button, False)
            set_enabled(self.save_button, False)

        elif hit.kind == Hit.FOLDER:

            self.open_button.config(text="Open folder")
            set_enabled(self.open_button, True)
            set_enabled(self.preview_button, False)
            set_enabled(self.save_button, False)

        else:

            self.open_button.config(text="Open file")
            set_enabled(self.open_button, True)
            set_enabled(self.preview_button, True)
            set_enabled(self.save_button, True)

        set_enabled(self.up_button, len(self.trail) > 1)
        set_enabled(self.clear_button, self.showing_search)

        # Only results on screen can be narrowed down.
        can_refine = self.showing_search and bool(self.rows) and not self.busy()

        if can_refine:
            self.within_check.state(["!disabled"])

        else:
            self.within.set(False)
            self.within_check.state(["disabled"])

        if not self.within.get() and self.refine_bar.winfo_manager():
            self.toggle_refine_bar()

    # ================================================================
    # Choosing the folder
    # ================================================================
    def picker_start_dir(self):

        current = self.current_folder()

        if current and os.path.isdir(current):
            return current

        return os.path.expanduser("~")

    def browse_folder(self):

        # A SharePoint link in the box is opened online instead.
        typed = self.folder_var.get().strip().strip('"')

        if is_web_link(typed):
            self.connect_sharepoint(typed)
            return

        folder = filedialog.askdirectory(
            initialdir=self.picker_start_dir(),
            title="Choose the folder you want to search",
            parent=self.root
        )

        if folder:
            self.set_root(folder)

    def set_root(self, folder):

        folder = (folder or "").strip().strip('"')

        if not folder:
            return

        if is_web_link(folder):
            self.connect_sharepoint(folder)
            return

        if not os.path.isdir(folder):

            messagebox.showerror(
                "Folder not found",
                "There is no folder here:\n\n{0}".format(folder),
                parent=self.root
            )
            return

        self.stop_search()

        self.source = LOCAL
        self.folder_var.set(folder)
        self.trail = [os.path.normpath(folder)]

        self.load_oem_names(folder)

        self.clear_search(announce=True)

    # ================================================================
    # SharePoint
    # ================================================================
    def connect_pasted_sharepoint(self):
        """Open the SharePoint link in the Folder box, asking for one if empty."""

        url = self.folder_var.get().strip().strip('"')

        if not is_web_link(url):

            url = (simpledialog.askstring(
                "Connect to SharePoint",
                "Paste the SharePoint folder link you want to open:",
                parent=self.root
            ) or "").strip().strip('"')

            if not url:
                return

            if not is_web_link(url):

                messagebox.showerror(
                    "Not a SharePoint link",
                    "Paste a link that starts with https://",
                    parent=self.root
                )
                return

        self.open_sharepoint_link(url)

    def open_sharepoint_link(self, url):
        """Ask for the SharePoint username and password, then open url."""

        if not self.busy():
            # Always ask for credentials, even when this session is
            # already signed in to the same site.
            self.sp_sessions.pop(urlparse(url).hostname, None)
            self.folder_var.set(url)

        self.connect_sharepoint(url)

    def connect_sharepoint(self, url):
        """Sign in if needed, then list the SharePoint folder in the link."""

        if self.busy():

            messagebox.showinfo(
                "Still busy",
                "Wait for the current search to finish, or press Stop.",
                parent=self.root
            )
            return

        self.stop_search()

        self.say("Opening SharePoint - sign in if a window asks you to...",
                 ACCENT_LIGHT)

        self.progress.config(style="Thin.Horizontal.TProgressbar")
        self.progress.start(14)
        self.root.config(cursor="watch")

        self.worker = threading.Thread(
            target=self.sharepoint_worker, args=(url.strip(),), daemon=True
        )
        self.worker.start()

    def sharepoint_worker(self, url):
        """Background: sign in, find the site, read the first folder."""

        parsed = urlparse(url)
        host = parsed.hostname
        origin = "{0}://{1}".format(parsed.scheme, parsed.netloc)

        try:
            for attempt in (1, 2):

                session = self.sp_sessions.get(host)

                if session is None:

                    cookies = self.sign_in(url)

                    if cookies is None:
                        self.messages.put(("sp_cancel", None))
                        return

                    session = new_sharepoint_session(host, cookies)
                    self.sp_sessions[host] = session

                try:
                    link = url

                    # Sharing links (/:f:/s/...) hide the path - follow
                    # them to the real folder address.
                    if parsed.path.startswith("/:"):
                        link = session.get(url, timeout=60).url

                    path = sharepoint_link_path(link)

                    source = SharePointSource(session, origin)
                    source.connect(path)
                    source.scandir(path)

                except SharePointSignInNeeded:

                    # An old sign-in may have expired - try once more.
                    self.sp_sessions.pop(host, None)

                    if attempt == 1:
                        continue

                    raise

                self.messages.put(("sp_ready", (source, path)))
                return

        except Exception as error:
            self.messages.put(("sp_error", str(error)))

    def sign_in(self, url):
        """Open the sign-in window in its own process; cookies or None."""

        outfile = os.path.join(
            download_dir(), "signin-{0}.json".format(os.getpid())
        )

        if os.path.exists(outfile):
            os.remove(outfile)

        if getattr(sys, "frozen", False):
            command = [sys.executable, "--sp-login", url, outfile]

        else:
            command = [
                sys.executable, os.path.abspath(__file__),
                "--sp-login", url, outfile
            ]

        subprocess.run(
            command,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )

        if not os.path.isfile(outfile):
            return None

        try:
            with open(outfile, encoding="utf-8") as handle:
                return json.load(handle)

        finally:
            # The cookies only ever live in memory after this.
            os.remove(outfile)

    def on_sharepoint_ready(self, source, path):

        self.end_sharepoint_wait()

        self.source = source
        self.folder_var.set(source.web_url(path))
        self.trail = [path]

        self.load_oem_names(path)

        self.clear_search(announce=True)

    def on_sharepoint_failed(self, message):

        self.end_sharepoint_wait()

        if message is None:
            self.say("SharePoint sign-in was closed.", WARN)
            return

        self.say("Could not open SharePoint - {0}".format(message), WARN)

        messagebox.showerror(
            "Could not open SharePoint",
            "{0}\n\nCheck that the link opens in your browser, then press "
            "Browse to try again.".format(message),
            parent=self.root
        )

    def end_sharepoint_wait(self):

        self.progress.stop()
        self.progress.config(style="Idle.Horizontal.TProgressbar")
        self.root.config(cursor="")

    def on_folder_paste(self):
        """A pasted path or SharePoint link is opened straight away."""

        text = self.folder_var.get().strip().strip('"')

        if is_web_link(text):
            self.open_sharepoint_link(text)

        elif os.path.isdir(text):
            self.set_root(text)

    def load_oem_names(self, folder):
        """Fill the OEM Name drop down with the main folder's sub folders."""

        try:
            names = self.source.subfolders(folder)

        except OSError:
            names = []

        self.oem_names = [
            name for name in names
            if not skip_folder(name) and not name.startswith(SKIP_PREFIXES)
        ]

        self.oem_entry.config(values=self.oem_names)

    def filter_oem_names(self, event=None):
        """Narrow the drop down to the OEMs that contain what is typed."""

        if event is not None and event.keysym in (
            "Return", "Escape", "Up", "Down", "Tab"
        ):
            return

        typed = self.oem_var.get().strip().lower()

        self.oem_entry.config(values=[
            name for name in self.oem_names if typed in name.lower()
        ])

    def current_folder(self):

        return self.trail[-1] if self.trail else ""

    # ================================================================
    # Moving around
    # ================================================================
    def open_folder(self, path):
        """Go into a folder and list what is in it."""

        if self.busy():

            messagebox.showinfo(
                "Still searching",
                "Wait for the search to finish, or press Stop.",
                parent=self.root
            )
            return

        if not self.source.isdir(path):

            messagebox.showerror(
                "Folder not found",
                "This folder is no longer there:\n\n{0}".format(
                    self.source.web_url(path)
                ),
                parent=self.root
            )
            return

        path = self.source.normpath(path)

        trail = self.trail_to(path)

        if trail is None:

            # Outside the folder we started in, so start again there.
            if self.source.remote:
                self.on_sharepoint_ready(self.source, path)

            else:
                self.set_root(path)

            return

        self.trail = trail

        self.clear_search(announce=False)

    def trail_to(self, folder):
        """Every level from the starting folder down to folder, or None."""

        if not self.trail:
            return None

        src = self.source
        start = src.normpath(self.trail[0])

        try:
            relative = src.relpath(folder, start)

        except ValueError:
            return None

        if relative.startswith(".."):
            return None

        trail = [start]
        current = start

        if relative not in (".", ""):

            for part in relative.split(src.sep):

                if part and part != ".":

                    current = src.join(current, part)
                    trail.append(current)

        return trail

    def go_up(self):

        if len(self.trail) <= 1:
            return

        self.trail.pop()

        self.clear_search(announce=False)

    # ================================================================
    # Listing what is in the current folder
    # ================================================================
    def clear_search(self, announce=True):
        """Drop any search results and show the folder again."""

        self.oem_var.set("")
        self.oem_entry.config(values=self.oem_names)
        self.search_var.set("")
        self.showing_search = False

        self.list_contents(announce=announce)

    def list_contents(self, announce=True):

        folder = self.current_folder()

        self.wipe()
        self.update_trail()

        if not folder:

            self.list_title.config(text="")
            self.count_label.config(text="")

            self.show_empty(
                "Choose a folder to begin",
                "Press Browse at the top and pick the folder you want to "
                "look through."
            )

            self.update_buttons()
            return

        if self.source.remote:
            self.root.config(cursor="watch")
            self.root.update_idletasks()

        try:
            items = sorted(
                self.source.scandir(folder),
                key=lambda e: (not e.is_dir(), e.name.lower())
            )

        except OSError as error:

            if isinstance(error, SharePointSignInNeeded):
                error = "{0}  Press Browse to sign in again.".format(error)

            self.say("Cannot open this folder - {0}".format(error), WARN)
            self.update_buttons()
            return

        finally:
            if self.source.remote:
                self.root.config(cursor="")

        extensions = DOCUMENT_EXTENSIONS + TEXT_EXTENSIONS

        folders = 0
        files = 0

        for entry in items:

            try:
                entry_is_dir = entry.is_dir()

            except OSError:
                continue

            if entry_is_dir:

                if skip_folder(entry.name):
                    continue

                self.add_row(
                    Hit("", entry.name, Hit.FOLDER, "Listing", entry.path)
                )
                folders += 1

            elif is_supported(entry.name, extensions):

                self.add_row(
                    Hit("", entry.name, Hit.FILE, "Listing", entry.path)
                )
                files += 1

        self.list_title.config(
            text="WHAT IS IN {0}".format(
                (os.path.basename(folder.rstrip("\\/")) or folder).upper()
            )
        )

        self.count_label.config(
            text="{0} folders, {1} files".format(folders, files)
        )

        if folders or files:
            self.hide_empty()

        else:
            self.show_empty(
                "Nothing here",
                "This folder has no sub folders and no readable documents.\n\n"
                "Try “Everywhere below” to search further down."
            )

        if announce:

            if folders or files:

                self.say(
                    "{0} folder(s) and {1} file(s) here.  Double-click a "
                    "folder to open it, or type something to search.".format(
                        folders, files
                    ),
                    ACCENT_LIGHT
                )

            else:

                self.say(
                    "This folder is empty.  Try “Everywhere below” to "
                    "search further down.",
                    WARN
                )

        self.update_buttons()

    # ================================================================
    # Searching
    # ================================================================
    def busy(self):

        return self.worker is not None and self.worker.is_alive()

    def run_search(self):

        folder = self.current_folder()

        if not folder:

            messagebox.showinfo(
                "Choose a folder first",
                "Press Browse and pick the folder you want to search.",
                parent=self.root
            )
            return

        if self.busy():
            return

        oem_names = split_keywords(self.oem_var.get())
        keywords = split_keywords(self.search_var.get())

        if not keywords and not oem_names:

            # Empty boxes mean "show me the folder again".
            self.clear_search()
            return

        if keywords:

            options = MatchOptions(
                folder_names=True,
                file_names=True,
                file_content=self.look_inside.get(),
                folder_content=False,
                extensions=DOCUMENT_EXTENSIONS + TEXT_EXTENSIONS
            )

        else:

            # OEM name on its own - find the OEM folders.
            keywords = oem_names
            oem_names = []

            options = MatchOptions(
                folder_names=True,
                file_names=False,
                file_content=False,
                folder_content=False,
                extensions=DOCUMENT_EXTENSIONS + TEXT_EXTENSIONS
            )

        everywhere = self.scope_var.get() == self.SCOPE_BELOW

        self.wipe()

        self.showing_search = True

        title = "RESULTS FOR “{0}”".format(", ".join(keywords).upper())

        if oem_names:
            title += " IN OEM “{0}”".format(", ".join(oem_names).upper())

        self.list_title.config(text=title)

        self.say(
            "Searching {0}...".format(
                "everything below this folder" if everywhere else "this folder"
            ),
            ACCENT_LIGHT
        )

        self.cancel_event = threading.Event()

        self.worker = threading.Thread(
            target=self.search_worker,
            args=(
                folder, keywords, options, everywhere, self.cancel_event,
                oem_names, self.trail[0] if self.trail else folder,
                self.source
            ),
            daemon=True
        )
        self.worker.start()

        self.show_stop(True)
        self.search_button.config(text="Searching")
        set_enabled(self.search_button, False)
        self.progress.start(14)

    def search_worker(self, folder, keywords, options, everywhere, cancel,
                      oem_names=None, root=None, source=None):

        def progress(message):
            self.messages.put(("status", message))

        def on_hit(hit):

            # Both boxes filled - keep only what sits under that OEM.
            if under_oem(hit.path, root or folder, oem_names,
                         hit.kind == Hit.FOLDER, source):
                self.messages.put(("hit", hit))

        try:
            # With an OEM chosen, go straight into that OEM's folder rather
            # than searching every OEM and throwing most of it away.
            targets = [folder]

            if oem_names:

                targets = self.oem_folders(
                    folder, root or folder, oem_names, source
                )

                if targets is None:
                    targets = [folder]

                elif not targets:

                    self.messages.put(("status", "No OEM folder called "
                                       "“{0}” here.".format(
                                           ", ".join(oem_names))))
                    self.messages.put(("done", (0, False)))
                    return

            scanned = 0

            for target in targets:

                if cancel.is_set():
                    break

                if everywhere:

                    _hits, count = deep_scan(
                        target, keywords, options, True, cancel, progress,
                        on_hit, source
                    )

                else:

                    folder_hits, file_hits, count = scan_level(
                        target, keywords, options, cancel, progress, source
                    )

                    for hit in folder_hits + file_hits:
                        on_hit(hit)

                scanned += count

        except Exception as error:

            self.messages.put(("error", str(error)))
            self.messages.put(("done", (0, True)))
            return

        self.messages.put(("done", (scanned, cancel.is_set())))

    def oem_folders(self, folder, root, oem_names, source):
        """The OEM folders to search, [] if none match, None to search folder.

        Already inside an OEM - search where you are.  Otherwise pick the
        OEM folders from the main folder: an exact name wins over a partial
        one, so "Audi and VW" does not also pull in "Audi and VW old".
        """

        src = source or LOCAL

        if under_oem(folder, root, oem_names, True, src):
            return None

        # Only the main folder holds the OEM folders.
        if src.normpath(folder) != src.normpath(root):
            return None

        names = src.subfolders(root)
        wanted = [name.lower() for name in oem_names]

        exact = [n for n in names if n.lower() in wanted]
        chosen = exact or [n for n in names if first_match(n, oem_names)]

        return [src.join(root, name) for name in chosen]

    # ================================================================
    # Searching within the results on screen
    # ================================================================
    def refine_results(self):
        """Look for a new word only in the results already listed."""

        if self.busy() or not self.rows:
            return

        keywords = split_keywords(self.refine_var.get())

        if not keywords:

            self.say("Type a word to look for within these results.", WARN)
            self.refine_entry.focus_set()
            return

        hits = list(self.rows.values())

        self.say(
            "Looking for \u201c{0}\u201d in these {1} results...".format(
                ", ".join(keywords), len(hits)
            ),
            ACCENT_LIGHT
        )

        self.cancel_event = threading.Event()

        self.worker = threading.Thread(
            target=self.refine_worker,
            args=(hits, keywords, self.look_inside.get(), self.source,
                  self.cancel_event),
            daemon=True
        )
        self.worker.start()

        self.show_stop(True)
        set_enabled(self.search_button, False)
        set_enabled(self.refine_button, False)
        self.refine_button.config(text="Searching")
        self.within_check.state(["disabled"])
        self.progress.start(14)

    def refine_worker(self, hits, keywords, look_inside, source, cancel):

        found = []

        try:
            for number, hit in enumerate(hits, 1):

                if cancel.is_set():
                    break

                self.messages.put(("status", "Checking {0} of {1} - {2}".format(
                    number, len(hits), hit.name
                )))

                # Every word has to be there - "CATSetting, R32" keeps only
                # the results that mention both.
                name = hit.name.lower()
                missing = [k for k in keywords if k.lower() not in name]

                where = "Folder name" if hit.kind == Hit.FOLDER else "Filename"

                if missing:

                    if hit.kind == Hit.FOLDER or not look_inside:
                        continue

                    text = source.read_text(hit.path).text.lower()

                    if any(k.lower() not in text for k in missing):
                        continue

                    where = "Content"

                match = Hit(keywords[0], hit.name, hit.kind, where, hit.path)
                match.keywords = list(keywords)

                found.append(match)

        except Exception as error:

            self.messages.put(("error", str(error)))
            self.messages.put(("refined", ([], keywords, len(hits), True)))
            return

        self.messages.put(
            ("refined", (found, keywords, len(hits), cancel.is_set()))
        )

    def on_refined(self, found, keywords, total, cancelled):

        self.progress.stop()
        self.show_stop(False)
        set_enabled(self.search_button, True)
        set_enabled(self.refine_button, True)
        self.refine_button.config(text="Search results")

        words = "\u201d and \u201c".join(keywords)

        if cancelled:
            self.say("Stopped - the list is unchanged.", WARN)

        elif not found:

            # Keep what was there - an empty list would lose their work.
            self.say(
                "None of these {0} results contain \u201c{1}\u201d - the "
                "list is unchanged.".format(total, words),
                WARN
            )

        else:

            title = self.list_title.cget("text")

            self.wipe()

            self.list_title.config(
                text="{0}  \u203a  \u201c{1}\u201d".format(
                    title, "\u201d + \u201c".join(keywords).upper()
                )
            )

            for hit in found:
                self.add_row(hit)

            self.hide_empty()
            self.count_label.config(text="{0} found".format(len(self.rows)))

            self.say(
                "{0} of the {1} results also match \u201c{2}\u201d.  Type "
                "another word to narrow further.".format(
                    len(self.rows), total, words
                ),
                OK
            )

            # Ready for the next word, with the new count in the label.
            self.refine_var.set("")
            self.toggle_refine_bar()

        self.update_buttons()

    def stop_search(self):

        if self.busy():

            self.cancel_event.set()
            self.say("Stopping...", WARN)

    def on_done(self, scanned, cancelled):

        self.progress.stop()
        self.show_stop(False)
        self.search_button.config(text="Search")
        set_enabled(self.search_button, True)

        found = len(self.rows)

        self.count_label.config(text="{0} found".format(found))
        self.refresh_refine_label()

        if cancelled:

            self.say("Stopped.  {0} found so far.".format(found), WARN)
            self.update_buttons()
            return

        if found:

            self.hide_empty()

            self.say(
                "Found {0} match(es).  Double-click a folder to open it, or "
                "select a file and press Preview.".format(found),
                OK
            )

        else:

            # The commonest reason for nothing is that the documents were
            # never opened, so say so rather than just "no results".
            if not self.look_inside.get():

                title = "Nothing matched by name"
                body = (
                    "Tick “Also look inside the documents” and search "
                    "again to read the words inside them."
                )

            elif self.scope_var.get() == self.SCOPE_HERE:

                title = "Nothing in this folder"
                body = (
                    "Choose “Everywhere below” to search the folders "
                    "underneath this one."
                )

            else:

                title = "Nothing found"
                body = (
                    "Nothing below this folder matched.  Try a shorter word."
                )

            self.show_empty(title, body)
            self.say(title, WARN)

        self.update_buttons()

    # ================================================================
    # Rows
    # ================================================================
    def add_row(self, hit):

        # A result arriving means the "nothing found" panel is out of date.
        if self.empty_panel.winfo_manager():
            self.hide_empty()

        tags = ["odd" if len(self.tree.get_children()) % 2 else "even"]

        if hit.kind == Hit.FOLDER:
            tags.append("folder")

        values = (
            friendly_type(hit),
            friendly_where(hit),
            self.short_location(hit.path)
        )

        if hit.kind == Hit.FOLDER:
            icon = self.icons["folder"]

        else:
            icon = self.icons.get(
                os.path.splitext(hit.name)[1].lower(), self.icons["file"]
            )

        row = self.tree.insert(
            "", "end", text="  " + hit.name, image=icon, values=values,
            tags=tuple(tags)
        )

        self.rows[row] = hit

        if self.showing_search:
            self.count_label.config(text="{0} found".format(len(self.rows)))

    def short_location(self, path):
        """Where it is, from the chosen folder down - not the whole C:\\..."""

        src = self.source
        folder = src.dirname(path)

        if not self.trail:
            return folder

        base = src.dirname(self.trail[0].rstrip("\\/"))

        try:
            relative = src.relpath(folder, base)

        except ValueError:
            return folder

        if relative.startswith(".."):
            return folder

        return "  \u203a  ".join(relative.split(src.sep))

    def wipe(self):

        for row in self.tree.get_children():
            self.tree.delete(row)

        self.rows = {}

    def current_hit(self):

        selection = self.tree.selection()

        if not selection:
            return None

        return self.rows.get(selection[0])

    # ================================================================
    # What the buttons do
    # ================================================================
    def activate(self):
        """Open - a folder is entered, a file is opened in its own app."""

        hit = self.current_hit()

        if hit is None:

            self.say("Select something in the list first.", WARN)
            return

        if hit.kind == Hit.FOLDER:

            self.open_folder(hit.path)
            return

        if not self.source.remote and not os.path.isfile(hit.path):

            messagebox.showerror(
                "File not found",
                "This file is no longer there:\n\n{0}".format(hit.path),
                parent=self.root
            )
            return

        path = self.fetch(hit)

        if path:
            open_in_default_app(path, self.root)

    def fetch(self, hit):
        """The file on this PC - downloaded first when it is on SharePoint."""

        if not self.source.remote:
            return hit.path

        self.say("Downloading {0}...".format(hit.name), ACCENT_LIGHT)
        self.root.config(cursor="watch")
        self.root.update_idletasks()

        try:
            path = self.source.local_file(hit.path)

        except SharePointError as error:

            self.say("Download failed - {0}".format(error), WARN)

            messagebox.showerror(
                "Could not download", str(error), parent=self.root
            )
            return ""

        finally:
            self.root.config(cursor="")

        self.say("Opened {0}".format(hit.name), ACCENT_LIGHT)

        return path

    def preview(self):

        hit = self.current_hit()

        if hit is None:

            self.say("Select a file in the list first.", WARN)
            return

        if hit.kind == Hit.FOLDER:

            messagebox.showinfo(
                "That is a folder",
                "“{0}” is a folder.\n\n"
                "Double-click it to see what is inside.".format(hit.name),
                parent=self.root
            )
            return

        if not self.source.remote and not os.path.isfile(hit.path):

            messagebox.showerror(
                "File not found",
                "This file is no longer there:\n\n{0}".format(hit.path),
                parent=self.root
            )
            return

        PreviewWindow(self.root, hit, self.save_copy, self.source)

    def save_selected(self):

        hit = self.current_hit()

        if hit is None:

            self.say("Select a file in the list first.", WARN)
            return

        if hit.kind == Hit.FOLDER:

            messagebox.showwarning(
                "That is a folder",
                "“{0}” is a folder, not a file.\n\n"
                "Only files can be downloaded.  Double-click the folder to see "
                "the files inside it.".format(hit.name),
                parent=self.root
            )
            return

        self.save_copy(hit, self.root)

    def save_copy(self, hit, parent):
        """Download the file straight into the Downloads folder."""

        source_file = self.fetch(hit)

        if not source_file:
            return

        try:
            folder = downloads_folder()
            os.makedirs(folder, exist_ok=True)

            target = unique_path(os.path.join(folder, hit.name))
            shutil.copy2(source_file, target)

        except Exception as error:

            messagebox.showerror(
                "Could not download",
                "The file was not downloaded:\n\n{0}".format(error),
                parent=parent
            )
            return

        self.say("Downloaded to {0}".format(target), ACCENT_LIGHT)

        if messagebox.askyesno(
            "Downloaded",
            "Downloaded to:\n\n{0}\n\nShow it in Explorer?".format(target),
            parent=parent
        ):
            reveal_in_explorer(target, parent)

    def reveal(self):

        hit = self.current_hit()

        if hit is None:
            return

        if self.source.remote:

            folder = hit.path if hit.kind == Hit.FOLDER else \
                self.source.dirname(hit.path)

            webbrowser.open(self.source.web_url(folder))

        else:
            reveal_in_explorer(hit.path, self.root)

    def copy_path(self):

        hit = self.current_hit()

        if hit is None:
            return

        self.root.clipboard_clear()
        self.root.clipboard_append(self.source.web_url(hit.path))

        self.say("Location copied.", ACCENT_LIGHT)

    # ================================================================
    # Background messages
    # ================================================================
    def pump(self):

        try:
            while True:

                kind, payload = self.messages.get_nowait()

                if kind == "hit":
                    self.add_row(payload)

                elif kind == "status":
                    self.say(payload)

                elif kind == "error":

                    self.say(payload, ERROR_ON_DARK)

                    messagebox.showerror(
                        "Something went wrong", payload, parent=self.root
                    )

                elif kind == "done":
                    self.on_done(*payload)

                elif kind == "refined":
                    self.on_refined(*payload)

                elif kind == "sp_ready":
                    self.on_sharepoint_ready(*payload)

                elif kind == "sp_error":
                    self.on_sharepoint_failed(payload)

                elif kind == "sp_cancel":
                    self.on_sharepoint_failed(None)

        except queue.Empty:
            pass

        if not self.closing:
            self.pump_job = self.root.after(80, self.pump)

    # ================================================================
    # Help and closing
    # ================================================================
    def show_help(self):

        messagebox.showinfo(
            "How to use this",
            "1.  Press Browse and pick a folder.\n"
            "    Everything in it appears in the list.\n"
            "    Or paste a SharePoint folder link in the Folder box -\n"
            "    a sign-in window asks for your username and password,\n"
            "    then that folder opens.  Connect to SharePoint does the\n"
            "    same for the link in the box (or asks for one).\n\n"
            "2.  Double-click a folder to go into it.\n"
            "    The trail along the top shows where you are.\n"
            "    Back takes you up one level.\n\n"
            "3.  Type in OEM Name, Document or both, and press Search.\n"
            "    OEM Name     finds that OEM's folders.\n"
            "    Document     finds documents by name (or by content).\n"
            "    Both         finds those documents inside that OEM only.\n"
            "    In this folder     looks only at what you can see.\n"
            "    Everywhere below   looks in every folder underneath too.\n\n"
            "    Search within these results - tick it, and a box opens\n"
            "    above the list.  Type a word there and press Search\n"
            "    results to narrow the list down.  Several words with\n"
            "    commas (CATSetting, R32) keep files that have them all.\n\n"
            "4.  Also look inside the documents\n"
            "    Off - matches names only, and is fast.\n"
            "    On  - opens each Word, Excel, PDF and text file and\n"
            "          searches the words inside it.  Slower, but it finds\n"
            "          things that are not in the file name.\n\n"
            "5.  Select a file, then:\n"
            "    Open file     opens it in Word, Excel and so on.\n"
            "    Preview       shows the text with your word highlighted.\n"
            "    Download      saves it to your Downloads folder.\n\n"
            "Clear search puts the folder listing back.",
            parent=self.root
        )

    def warn_missing_libraries(self):

        messagebox.showwarning(
            "Some file types cannot be read",
            "These add-ons are not installed, so those file types cannot "
            "be searched:\n\n  {0}\n\nInstall them with:\n\n"
            "  pip install pandas python-docx PyPDF2 python-pptx "
            "openpyxl".format("\n  ".join(MISSING_LIBRARIES)),
            parent=self.root
        )

    def on_close(self):

        self.shutdown()

        self.root.destroy()

    def shutdown(self):
        """Stop background work - called by the host app when embedded."""

        self.closing = True
        self.cancel_event.set()

        if self.pump_job is not None:

            try:
                self.root.after_cancel(self.pump_job)

            except tk.TclError:
                pass

        self.pump_job = None


# ====================================================================
# PHASE 9 - Entry point
# ====================================================================

def enable_dpi_awareness():
    """Stop Windows from bitmap stretching the window on a scaled display."""

    if not sys.platform.startswith("win"):
        return

    try:
        from ctypes import windll

        try:
            windll.shcore.SetProcessDpiAwareness(2)

        except Exception:
            windll.user32.SetProcessDPIAware()

    except Exception:
        pass


def main():

    # The SharePoint sign-in window runs as its own process.
    if len(sys.argv) >= 4 and sys.argv[1] == "--sp-login":
        sharepoint_sign_in_window(sys.argv[2], sys.argv[3])
        return

    enable_dpi_awareness()

    # Files downloaded from SharePoint last time are no longer needed.
    shutil.rmtree(
        os.path.join(tempfile.gettempdir(), APP_TITLE), ignore_errors=True
    )

    root = tk.Tk()

    try:
        scaling = root.winfo_fpixels("1i") / 72.0

        root.tk.call("tk", "scaling", max(1.0, min(scaling, 1.35)))

    except tk.TclError:
        pass

    # The app icon - bundled next to the code when built as an .exe.
    icon = os.path.join(
        getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))),
        "oem_search.ico"
    )

    if os.path.isfile(icon):

        try:
            root.iconbitmap(default=icon)

        except tk.TclError:
            pass

    try:
        root.iconify()
        root.deiconify()

    except tk.TclError:
        pass

    OEMSearchApp(root)

    root.mainloop()


if __name__ == "__main__":
    main()
