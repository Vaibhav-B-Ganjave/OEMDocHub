# OEM DocHub

Desktop app for OEM documentation:

- **Document Finder** - browse and search an OEM document
  library (local folder or SharePoint), including the text inside Word, Excel,
  PDF and PowerPoint files.
- **Design Document** - builds the package upgrade Word document from the
  user story details and screenshots. One document can cover several user
  stories (each a linked line at the top; the file is named after the
  first), and each step can hold several screenshots (the + beside Browse).
- **Release Notes** - builds the release notes Word document from the
  release details, impacted packages and user stories.
- **Deployment Plan** - builds the CCB deployment plan Excel workbook from
  the start time (USA EST) and the activities, with each activity's start
  and end shown in EST, CET, IST and CST.
- **Impact Analysis** - builds the impact analysis Excel workbook: one row
  per impacted package with its user story, current and new package, and
  the package count and total size underneath.

## Run

```
pip install -r requirements.txt
python main.py
```

The Document Finder still runs on its own as well:

```
python app/features/document_finder/oem_search_app.py
```

## Build the .exe

Run `build_exe.bat`. It produces `dist\OEMDocHub.exe`, which needs no
Python installed.

## Layout

```
main.py                         entry point
app/
  config.py                     app name, paths and settings
  shell/                        the window itself
    main_window.py              sidebar, navigation, page switching
    home_page.py, home_art.py   home page and its banner artwork
  common/                       shared by every feature
    theme.py                    colours, fonts, icons
    widgets.py                  cards, buttons, entries, page scaffolding
    clipboard.py                pastes screenshots from the clipboard
  features/                     one folder per main menu entry
    base.py                     what a feature provides
    document_finder/            OEM Keyword Search, embedded
    design_document/            pages, Word generation, package helpers
    release_notes/              pages, Word generation, auto-filled text
    impact_analysis/            pages, package text and totals, Excel output
    deployment_plan/            pages, schedule / time zones, Excel output
resources/                      bundled into the .exe
  templates/                    Word templates
  images/                       fixed screenshots, e.g. the Applications menu
  icons/                        app icon
output/                         generated documents
temp/                           pasted screenshots
```

### Release notes template

`resources/templates/Release_Notes_Template.docx` was made from the
TcPLM 26.07.03 Client_CAD FT1 release notes and can be edited in Word. Keep
the `{{ ... }}` placeholders and `{%p ... %}` lines; they are filled in from
the Release Notes pages:

| Placeholder | Filled from |
|---|---|
| `release_name` | Release Name |
| `summary` | Summary, or "Upgrade the <packages>" when empty |
| `changes` (loop) | Changes, or "Updated the <package>." per package when empty |
| `environment` | Environment (default PPAL2) |
| `oem_upper`, `app_name` | OEM Name, e.g. PORSCHE and Catia Porsche |
| `date_day`, `date_suffix`, `date_rest` | Go Live Date, e.g. 13 / th / JULY 2026 |
| `packages` (loop) | Impacted Packages |
| `download_size` | Download Size; a plain number gets the KB / MB / GB picked beside it |
| `stories` (loop) | User Stories: linked heading and each of its screenshots |

### Deployment plan workbook

Written by `deployment_plan/plan_generator.py` in the layout of past CCB
deployment plans, with live formulas: change the start time in D3 and every
activity and time zone follows. Each activity starts at the plan start, after
an earlier activity ends, or alongside one ("Starts" on the Activities page).

The file name is picked on Plan Details from the usual ones
(`<release> CCB Deployment Plan`, `<release> Validation Deployment Plan`,
`Deployment Plan_<release>` - see `FILE_NAME_FORMATS` in `plan_helpers.py`)
or typed freely.

The time zone offsets (hours ahead of EST) go in the "Actual" column under
the plan. **Default** uses the Actual values of past plans (CET +6,
IST +9.5, CST +12); Winter (+6, +10.5, +13), Summer (+6, +9.5, +12) or your
own values (Custom) can be picked instead, by clicking a column of the
Time Zones table on Plan Details.

### Adding a main menu entry

1. Create a folder under `app/features/` with a `feature.py` holding a
   `Feature` subclass (see `base.py`). Give it `steps` to make it a
   collapsible group in the sidebar.
2. Export it from the folder's `__init__.py`.
3. Add it to `FEATURES` in `app/features/__init__.py`.

Generated documents and pasted screenshots are written next to the .exe when
running the built app, or in the project folder when running from source.
