# =====================================
# CONFIG
# =====================================

import os
import sys

# Project root - this file lives in <root>/app
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Bundled read-only files live in PyInstaller's unpack folder when frozen
RESOURCE_DIR = getattr(sys, "_MEIPASS", PROJECT_DIR)

# Generated files go next to the .exe (or the project root) so users can
# find them
APP_DIR = (
    os.path.dirname(sys.executable)
    if getattr(sys, "frozen", False)
    else PROJECT_DIR
)

RESOURCES = os.path.join(RESOURCE_DIR, "resources")

TEMPLATE_FILE = os.path.join(RESOURCES, "templates", "US_Template3.docx")

# The same for every design document: PPA Launcher's Applications menu
APPLICATIONS_SCREENSHOT = os.path.join(
    RESOURCES, "images", "applications_menu.png"
)

RELEASE_NOTES_TEMPLATE = os.path.join(
    RESOURCES, "templates", "Release_Notes_Template.docx"
)

# Window / taskbar icon, and the same artwork for the sidebar
ICON_FILE = os.path.join(RESOURCES, "icons", "app.ico")
ICON_IMAGE = os.path.join(RESOURCES, "icons", "app.png")

OUTPUT_FOLDER = os.path.join(APP_DIR, "output")

TEMP_FOLDER = os.path.join(APP_DIR, "temp")

# Screenshots keep their own size up to this width and height
IMAGE_WIDTH_MM = 140
IMAGE_HEIGHT_MM = 110

# Release notes screenshots span the page width, as in past release notes
RELEASE_IMAGE_WIDTH_MM = 165
RELEASE_IMAGE_HEIGHT_MM = 200

# Default environment named in the release notes' Release Date line
RELEASE_ENVIRONMENT = "PPAL2"

# The document title links to the user story in Azure DevOps
ADO_WORKITEM_URL = (
    "https://adient.visualstudio.com/PDL-Teamcenter/_workitems/edit/{id}"
)

# "Log in to Mendix platform" links here
LAUNCHER_NAME = "PPA Launcher - Server_Home"
LAUNCHER_URL = "https://launcher.mx.adient.com/index.html"

# Every client application and its packages, as the Launcher has them now
# (on the Adient network / VPN); fills the impact analysis' packages
LAUNCHER_API_URL = (
    "https://launcher.mx.adient.com/rest/myservice/v1v1/R1/abhasma1"
)

# A different API address, without rebuilding: its first line, if the file
# is there
LAUNCHER_URL_FILE = os.path.join(APP_DIR, "data", "launcher_api_url.txt")

# A saved API response to read instead of LAUNCHER_API_URL, for testing
# away from the Adient network; "" calls the API
LAUNCHER_SOURCE_FILE = ""

# One line per API call: when, the answer's status and where it pointed.
# No data or download links; for finding out why a sync failed
LAUNCHER_LOG_FILE = os.path.join(APP_DIR, "data", "launcher_api_log.txt")

# Each OEM's packages at the last sync and every change seen since
LAUNCHER_HISTORY_FILE = os.path.join(APP_DIR, "data", "launcher_sync.json")

# While the app is open it syncs with the Launcher this often (minutes)
LAUNCHER_SYNC_MINUTES = 15

# Shown in the title bar and the sidebar
APP_NAME = "OEM DocHub"
APP_TAGLINE = "OEM Documentation"

WINDOW_WIDTH = 1400
WINDOW_HEIGHT = 900
