# OEM DocHub

A Windows desktop app that creates the documents needed for a TcPLM release:
design documents and release notes in Word, impact analyses and deployment
plans in Excel. It also includes a search tool for OEM document libraries.

Fill in a few pages, paste screenshots with Ctrl+V, and the app writes a
finished document in the same layout as past ones.

## Features

| Feature | Output | What it does |
|---|---|---|
| **Document Finder** | – | Browses and searches an OEM document library, in a local folder or on SharePoint, including the text inside Word, Excel, PDF and PowerPoint files. |
| **Design Document** | Word | Builds the package upgrade document from the user stories, the package list and screenshots. |
| **Release Notes** | Word | Builds the release notes from the release details, the impacted packages and the user stories. |
| **Impact Analysis** | Excel | One row per impacted package, with its user story, current and new package, and the package count and total size underneath. |
| **Deployment Plan** | Excel | The CCB deployment plan: each activity's start and end time in USA EST, Europe CET, India IST and China CST. |

## Download the app

To just use the app, download **OEMDocHub.exe** from the
[latest release](https://github.com/Vaibhav-B-Ganjave/OEMDocHub/releases/latest)
and run it. No Python or installation is needed. It can take 15-20 seconds
to open.

Windows may show "Windows protected your PC" because the app isn't signed.
Click **More info**, then **Run anyway**.

## Getting started

Requires Windows, [Git](https://git-scm.com/download/win) and
[Python 3.10 or later](https://www.python.org/downloads/) (tick "Add Python
to PATH" during setup).

```
git clone https://github.com/Vaibhav-B-Ganjave/OEMDocHub.git
cd OEMDocHub
pip install -r requirements.txt
python main.py
```

Without Git, use **Code → Download ZIP** on this page and unzip it instead
of `git clone`.

To get later updates, run `git pull` inside the `OEMDocHub` folder.

The Document Finder also runs on its own:

```
python app/features/document_finder/oem_search_app.py
```

### Build the .exe

Run `build_exe.bat`. It creates `dist\OEMDocHub.exe`, a single file that
runs without Python installed.

Generated documents are saved in an `output` folder, next to the .exe when
running the built app, or in the project folder when running from source.

## Using the app

Each document is built in a few steps shown in the sidebar. A tick appears
beside a step once its required fields are filled in. If something is
missing when you generate, the app lists exactly what to fill in.

### Design Document

1. **User Story Details:** paste each user story as copied from Azure DevOps
   (e.g. `User Story 386655: Update Porsche Supplier Base Package`). Use
   **+ Add User Story** for more than one. Pick the OEM and list the
   packages, one per line, then click **Create Package Forms**.
2. **Shared Screenshots:** the SharePoint folder, Mendix tabs and so on.
3. **Package Details:** name, installation path and screenshots for each
   package.
4. **Testing:** the test steps, each with an optional screenshot.

Paste a screenshot with Ctrl+V into any screenshot box, or click Browse.
Click **+** beside Browse to add more screenshots to the same step.

Each user story becomes a linked line at the top of the document, and the
file is named after the first one.

### Release Notes

Enter the release name, OEM, go-live date, impacted packages and the user
stories with their screenshots. Changes can be typed, or are filled in as
"Updated &lt;package&gt;" for each package. Numbers or bullets typed at the
start of a line are removed, because the document numbers the items itself.

### Impact Analysis

1. **Release & Stories:** the release ID and the user stories, each with its
   OEM (or *All*), CAD application and whether a VDI update is needed. A new
   story starts with the OEM and CAD of the one above it.
2. **Impacted Packages:** for each package, its name, user story, the current
   package and the new one (ID, size and location). Leave the current package
   empty for a brand-new package: it is shown as *NA* and described as
   "Created new package for …".

The total size is the sum of the new package sizes.

### Deployment Plan

1. **Plan Details:** release name, file name, start date and time (USA EST),
   and the time zone offsets: **Default** (the values used in past plans),
   **Winter**, **Summer** or **Custom**.
2. **Activities:** each activity's duration and when it starts (at the plan
   start, after another activity, or together with one). A live preview shows
   the schedule in every time zone.

The workbook keeps live formulas, so changing the start time in cell D3
moves every activity and time zone with it.

## Project layout

```
main.py                         entry point
app/
  config.py                     app name, paths and settings
  shell/                        the window: sidebar, navigation, home page
  common/                       shared by every feature
    theme.py                    colours, fonts, icons, spacing
    widgets.py                  cards, buttons, entries, page scaffolding
    pickers.py                  date and time pickers
    toggle.py                   Yes / No switch
    clipboard.py                pastes screenshots from the clipboard
  features/                     one folder per main menu entry
    base.py                     what a feature provides
    document_finder/            OEM Keyword Search, embedded
    design_document/            pages, Word generation, package helpers
    release_notes/              pages, Word generation, auto-filled text
    impact_analysis/            pages, package text and totals, Excel output
    deployment_plan/            pages, schedule and time zones, Excel output
resources/                      bundled into the .exe
  templates/                    Word templates
  images/                       fixed screenshots, e.g. the Applications menu
  icons/                        app icon
```

## Word templates

The Word documents are filled from templates in `resources/templates/`,
which can be edited in Word. Keep the `{{ ... }}` placeholders and the
`{%p ... %}` lines; the app fills them in.

- `US_Template3.docx`: Design Document. Each screenshot step is a loop
  (`{%p for shot in prod_screenshots %}`), so a step can hold several
  screenshots.
- `Release_Notes_Template.docx`: Release Notes, built from the TcPLM
  26.12.03 Client_CAD release notes.

| Release notes placeholder | Filled from |
|---|---|
| `release_name` | Release Name |
| `summary` | Summary, shown only when typed |
| `changes` (loop) | Changes, or "Updated &lt;package&gt;" for each package when empty |
| `environment` | Environment (default PPAL2) |
| `oem_upper`, `app_name` | OEM, e.g. PORSCHE and Catia PORSCHE |
| `date_day`, `date_suffix`, `date_rest` | Go Live Date, e.g. 7 / th / DECEMBER 2026 |
| `packages` (loop) | Impacted Packages |
| `download_size` | Download Size; a plain number gets the KB / MB / GB picked beside it |
| `stories` (loop) | User Stories: linked line and each of its screenshots |

## Adding a main menu entry

1. Create a folder under `app/features/` with a `feature.py` holding a
   `Feature` subclass (see `base.py`). Give it `steps` to make it a
   collapsible group in the sidebar.
2. Export it from the folder's `__init__.py`.
3. Add it to `FEATURES` in `app/features/__init__.py`.
