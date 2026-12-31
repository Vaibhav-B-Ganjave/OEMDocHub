"""Impact Analysis: builds the impact analysis workbook on one page.

Only the user stories (with their OEM, CAD and VDI) are typed. Picking an
OEM brings its changed packages from the PPA Launcher, listed one line each
under the stories; Edit opens a package's fields when one needs changing.
"""

import os
import queue
import shutil
import tempfile
import threading
import webbrowser

from tkinter import filedialog, messagebox

import customtkinter as ctk

from app.config import OUTPUT_FOLDER
from app.common.toggle import Toggle
from app.common.theme import (
    COLOR_SURFACE,
    COLOR_BORDER,
    COLOR_INPUT_BG,
    COLOR_INPUT_BORDER,
    COLOR_TEXT,
    COLOR_MUTED,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT,
    COLOR_ERROR,
    COLOR_ERROR_SOFT,
    ICON_ANALYSIS,
    CARD_GAP
)
from app.features.base import Feature
from app.features.impact_analysis.impact_generator import (
    ImpactGenerator,
    safe_file_name
)
from app.features.impact_analysis.impact_helpers import (
    OEM_EXTRA,
    CAD_OPTIONS,
    SIZE_UNITS,
    DEFAULT_SIZE_UNIT,
    YES_NO,
    parse_size,
    total_size_text,
    impact_description,
    story_label,
    file_name_suggestions
)
from app.features.impact_analysis import launcher_api
from app.features.impact_analysis.launcher_api import environment_text
from app.features.impact_analysis.launcher_packages import LauncherPackages
from app.features.impact_analysis.excel_preview import ExcelPreview
from app.features.release_notes.release_helpers import split_user_story


# Step 1: the release and its user stories; step 2: their packages
DETAILS_PAGE = "impact_details"
PACKAGES_PAGE = "impact_packages"

STEPS = [
    (DETAILS_PAGE, "Release & User Stories"),
    (PACKAGES_PAGE, "Impacted Packages")
]

# Story rows when the page first opens
INITIAL_STORY_ROWS = 2

# A package's name in its top line, and the labels left of its boxes:
# badge (30) + gap (12) + name + gap (12) = 44 + label, so the User Story
# box and the boxes below it start at the same place
TITLE_WIDTH = 200
FIELD_LABEL_WIDTH = 210


class ImpactAnalysisFeature(Feature):

    key = "impact"
    title = "Impact Analysis"
    icon = ICON_ANALYSIS
    home_hint = "Packages per story"
    steps = STEPS

    def __init__(self, ui):

        super().__init__(ui)

        self.story_rows = []
        self.package_rows = []

        # User Story list labels the packages last showed
        self.shown_labels = None

        # The Launcher's OEM and CAD lists the story rows last showed
        self.shown_oem_cads = None

        self.launcher = LauncherPackages(self)

    def build(self):

        page = self.ui.make_page(
            DETAILS_PAGE,
            1,
            "Release & User Stories",
            STEPS
        )

        self.create_details(page)

        self.ui.make_page_footer(page, next_key=PACKAGES_PAGE)

        page = self.ui.make_page(
            PACKAGES_PAGE,
            2,
            "Impacted Packages",
            STEPS
        )

        self.create_packages(page)

        # Once the window is up
        self.ui.root.after(2000, self.launcher.start)

    def refresh(self):

        self.update_file_name()

        self.copy_oem_cad_down()

        self.update_oem_cad_choices()

        self.show_live_state()

        stories = self.filled_stories()

        self.story_chip.configure(
            text=f"  {len(stories)} user "
                 f"stor{'ies' if len(stories) != 1 else 'y'}  "
        )

        self.update_story_choices()

        self.update_previews()

        count = len(self.package_rows)

        self.package_chip.configure(
            text=f"  {count} package{'s' if count != 1 else ''}  "
        )

        sizes = [
            (size, row["new_unit"].get())
            for row in self.package_rows
            for size in [parse_size(row["new_size"].get())]
            if size is not None
        ]

        totals = (
            f"Total number of packages updated:  {count}        "
            f"Total size of packages updated:  "
            f"{total_size_text(sizes) if sizes else '-'}"
        )

        if self.totals_label.cget("text") != totals:
            self.totals_label.configure(text=totals)

        # Only while there are no packages
        if self.package_rows and self.empty_note.winfo_manager():
            self.empty_note.pack_forget()

        elif not self.package_rows and not self.empty_note.winfo_manager():
            self.empty_note.pack(fill="x", before=self.package_list)

        self.ui.nav_items[DETAILS_PAGE]["done"] = bool(
            self.release.get().strip()
            and stories
            and not self.story_problems()
        )

        self.ui.nav_items[PACKAGES_PAGE]["done"] = bool(
            self.package_rows
            and not self.package_problems(self.package_rows)
        )

        self.ui.style_nav()

    # ===========================
    # SHARED BUILDERS
    # ===========================

    def make_combobox(self, parent, values, width=140, command=None,
                      editable=False, height=42):
        """(shell, combobox); the caller places the shell."""

        # CTkComboBox paints over its own border behind the arrow button,
        # so the border comes from this wrapper frame instead
        shell = ctk.CTkFrame(
            parent,
            height=height,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_INPUT_BG
        )

        combobox = ctk.CTkComboBox(
            shell,
            width=width,
            height=height - 4,
            corner_radius=6,
            border_width=0,
            fg_color=COLOR_INPUT_BG,
            button_color=COLOR_INPUT_BG,
            button_hover_color=COLOR_PRIMARY_SOFT,
            dropdown_fg_color=COLOR_SURFACE,
            dropdown_hover_color=COLOR_PRIMARY_SOFT,
            dropdown_text_color=COLOR_TEXT,
            text_color=COLOR_TEXT,
            font=self.ui.font_body,
            dropdown_font=self.ui.font_body,
            values=values,
            state="normal" if editable else "readonly",
            command=command
        )

        self.ui.use_chevron_arrow(combobox)

        combobox.pack(fill="x", padx=2, pady=2)

        return shell, combobox

    def make_switch(self, parent, default):
        """Yes / No, the chosen one filled."""

        return Toggle(parent, self.ui, YES_NO, default)

    def make_badge(self, parent):

        return ctk.CTkLabel(
            parent,
            text="",
            width=30,
            height=30,
            corner_radius=8,
            fg_color=COLOR_PRIMARY_SOFT,
            text_color=COLOR_PRIMARY,
            font=self.ui.font_badge
        )

    def make_remove_button(self, parent, command):

        return ctk.CTkButton(
            parent,
            text="✕",
            width=36,
            height=36,
            corner_radius=8,
            border_width=0,
            fg_color="transparent",
            hover_color=COLOR_INPUT_BG,
            text_color=COLOR_ERROR,
            font=self.ui.font_button,
            command=command
        )

    def make_small_button(self, parent, text, command, width, soft=False):
        """A compact button; soft: light blue, for the main action."""

        return ctk.CTkButton(
            parent,
            text=text,
            width=width,
            height=38,
            corner_radius=8,
            border_width=0 if soft else 1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_PRIMARY_SOFT if soft else COLOR_SURFACE,
            hover_color=COLOR_INPUT_BORDER if soft else COLOR_INPUT_BG,
            text_color=COLOR_PRIMARY if soft else COLOR_TEXT,
            font=self.ui.font_button,
            command=command
        )

    def column_heading(self, parent, text, row, column, padx=0):

        ctk.CTkLabel(
            parent,
            text=text,
            font=self.ui.font_small,
            text_color=COLOR_MUTED,
            anchor="w"
        ).grid(row=row, column=column, sticky="w", padx=padx, pady=(0, 2))

    # ===========================
    # RELEASE & STORIES
    # ===========================

    def create_details(self, page):

        card, body = self.ui.make_card(
            page,
            "Release",
            compact=True
        )

        card.pack(fill="x", pady=(0, CARD_GAP))

        for column in range(2):
            body.grid_columnconfigure(column, weight=1, uniform="release")

        def field(label, column):

            box = ctk.CTkFrame(body, fg_color="transparent")

            box.grid(row=0, column=column, sticky="ew",
                     padx=(0, 18) if column == 0 else 0)

            self.ui.field_label(box, label)

            return box

        self.release = self.ui.make_entry(
            field("Release ID", 0),
            "e.g. TcPLM 26.12.03 Client_CAD"
        )

        self.release.pack(fill="x")

        # Pick a usual name, or type any; a picked one follows the release
        file_shell, self.file_name = self.make_combobox(
            field("File Name (.xlsx)", 1),
            file_name_suggestions(""),
            command=self.on_file_name_selected,
            editable=True
        )

        file_shell.pack(fill="x")

        self.file_name.set("")

        # Index of the picked usual name, or None once typed by hand
        self.file_format = 0

        self.file_name.bind("<Key>", self.on_file_name_typed, add="+")

        # User stories

        card, body, self.story_chip = self.ui.make_card(
            page,
            "User Stories",
            chip="  0 user stories  ",
            compact=True
        )

        card.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        # Shown while the PPA Launcher hasn't been read: the OEM list
        # comes only from it, live
        self.offline_note = ctk.CTkFrame(
            body,
            fg_color=COLOR_ERROR_SOFT,
            corner_radius=8
        )

        self.make_small_button(
            self.offline_note,
            "⟳  Sync Now",
            self.sync_from_details,
            width=130
        ).pack(side="right", padx=8, pady=6)

        self.ui.wrap_label(ctk.CTkLabel(
            self.offline_note,
            text="OEM list comes live from the PPA Launcher, which isn't "
                 "connected. Connect to VPN, then click Sync Now.",
            font=self.ui.font_small,
            text_color=COLOR_ERROR,
            anchor="w",
            justify="left"
        )).pack(side="left", fill="x", expand=True, padx=14, pady=8)

        # Unknown until the first refresh
        self.shown_live = None

        self.story_grid = ctk.CTkFrame(body, fg_color="transparent")
        self.story_grid.pack(fill="x")

        self.story_grid.grid_columnconfigure(1, weight=1)

        self.column_heading(
            self.story_grid,
            "User Story",
            0,
            1,
            padx=(9, 0)
        )

        self.column_heading(self.story_grid, "OEM", 0, 2, padx=(20, 0))
        self.column_heading(self.story_grid, "CAD", 0, 3, padx=(20, 0))
        self.column_heading(self.story_grid, "VDI Update", 0, 4,
                            padx=(14, 0))

        for _ in range(INITIAL_STORY_ROWS):
            self.add_story_row(layout=False)

        self.layout_story_rows()

        self.make_small_button(
            body,
            "+  Add User Story",
            self.add_story_row,
            width=150,
            soft=True
        ).pack(anchor="w", padx=(42, 0), pady=(10, 0))

    def add_story_row(self, layout=True):

        grid = self.story_grid

        row = {
            "badge": self.make_badge(grid),
            "story": self.ui.make_entry(
                grid,
                "e.g. User Story 386665: Porsche RPS Configuration"
            ),
            "vdi": self.make_switch(grid, "Yes")
        }

        # The OEMs and CADs the PPA Launcher's applications name; picking
        # an OEM gets its packages and narrows the CADs to its own
        row["oem_shell"], row["oem"] = self.make_combobox(
            grid,
            self.oem_choices(),
            width=120,
            editable=True,
            command=lambda oem, r=row: self.oem_chosen(r, oem)
        )

        row["cad_shell"], row["cad"] = self.make_combobox(
            grid,
            self.cad_choices(""),
            width=110,
            editable=True
        )

        # Starts with the OEM and CAD of the story above
        previous = self.story_rows[-1] if self.story_rows else None

        row["oem"].set(previous["oem"].get() if previous else "")
        row["cad"].set(
            previous["cad"].get() if previous else self.cad_choices("")[0]
        )

        # The OEM its CAD list was last narrowed for
        row["cads_for"] = None

        if self.shown_live is False:
            self.lock_oem_cad(row, True)

        row["remove"] = self.make_remove_button(
            grid,
            lambda r=row: self.remove_story_row(r)
        )

        self.story_rows.append(row)

        if layout:

            self.layout_story_rows()

            row["story"].focus_set()

        return row

    def remove_story_row(self, row):

        if len(self.story_rows) == 1:

            row["story"].delete(0, "end")
            row["vdi"].set("Yes")

            return

        for widget in ("badge", "story", "oem_shell", "cad_shell", "vdi",
                       "remove"):
            row[widget].destroy()

        self.story_rows.remove(row)

        # Its packages need another story picking
        for package in self.package_rows:

            if package["story_row"] is row:
                package["story_row"] = None

        self.layout_story_rows()

        self.shown_labels = None

    def layout_story_rows(self):

        for number, row in enumerate(self.story_rows, start=1):

            row["badge"].configure(text=str(number))

            row["badge"].grid(row=number, column=0, padx=(0, 12), pady=6)
            row["story"].grid(row=number, column=1, sticky="ew", pady=6)
            row["oem_shell"].grid(row=number, column=2, sticky="w",
                                  padx=(12, 0), pady=6)
            row["cad_shell"].grid(row=number, column=3, sticky="w",
                                  padx=(12, 0), pady=6)
            row["vdi"].grid(row=number, column=4, padx=(12, 0), pady=6)
            row["remove"].grid(row=number, column=5, padx=(10, 0), pady=6)

    def filled_stories(self):
        """Story rows with something typed in."""

        return [row for row in self.story_rows if row["story"].get().strip()]

    def copy_oem_cad_down(self):
        """A story left without OEM or CAD takes them from the story above,
        except while that box is being typed in."""

        focused = self.ui.root.focus_get()

        above = None

        for row in self.filled_stories():

            for field in ("oem", "cad"):

                box = row[field]

                if above and not box.get().strip() \
                        and focused is not box._entry:
                    box.set(above[field].get())

            above = row

    # ===========================
    # OEM AND CAD LISTS
    # ===========================

    def oem_choices(self):
        """All, then the OEMs the Launcher's applications name; read live,
        so none until the Launcher has been reached."""

        oems = [
            oem for oem in launcher_api.known_oem_cads() if oem != "All"
        ]

        return OEM_EXTRA + oems if oems else []

    def show_live_state(self):
        """Off the Launcher the OEM and CAD fields are locked and a note
        says to connect; they open as soon as a live read works."""

        live = launcher_api.oem_cads_live()

        if live == self.shown_live:
            return

        self.shown_live = live

        for row in self.story_rows:
            self.lock_oem_cad(row, not live)

        if live:
            self.offline_note.pack_forget()

        else:
            self.offline_note.pack(fill="x", pady=(0, 10),
                                   before=self.story_grid)

    def lock_oem_cad(self, row, locked):

        for field in ("oem", "cad"):
            row[field].configure(state="disabled" if locked else "normal")

    def sync_from_details(self):

        self.launcher.sync(quiet=False)

    def cad_choices(self, oem):
        """The CADs the Launcher has for this OEM: Porsche -> Catia. An OEM
        it doesn't know, or none yet, gets every CAD."""

        known = {
            name.lower(): cads
            for name, cads in launcher_api.known_oem_cads().items()
        }

        return (
            known.get(oem.strip().lower())
            or known.get("all")
            or CAD_OPTIONS
        )

    def oem_chosen(self, row, oem):

        self.narrow_cads(row)

        self.launcher.oem_picked(oem)

    def narrow_cads(self, row):
        """The row's CAD list for its OEM; a CAD the OEM doesn't have moves
        to its first."""

        oem = row["oem"].get().strip()

        # "porsche" typed: written as the list has it, once typing is done
        spelled = {
            name.lower(): name for name in launcher_api.known_oem_cads()
        }.get(oem.lower())

        if spelled and spelled != oem \
                and self.ui.root.focus_get() is not row["oem"]._entry:

            row["oem"].set(spelled)
            oem = spelled

        row["cads_for"] = oem

        cads = self.cad_choices(oem)

        row["cad"].configure(values=cads)

        known = {name.lower() for name in launcher_api.known_oem_cads()}

        if oem.lower() in known and row["cad"].get().strip() not in cads:
            row["cad"].set(cads[0])

    def update_oem_cad_choices(self):
        """After a sync, and when a row's OEM changes by typing or by
        copying down from the story above."""

        version = launcher_api.oem_cads_version

        if version != self.shown_oem_cads:

            self.shown_oem_cads = version

            choices = self.oem_choices()

            for row in self.story_rows:

                row["oem"].configure(values=choices)
                row["cads_for"] = None

        for row in self.story_rows:

            if row["cads_for"] != row["oem"].get().strip():
                self.narrow_cads(row)

    def story_problems(self):
        """Filled stories missing their OEM or CAD."""

        problems = []

        if not launcher_api.oem_cads_live():
            problems.append("PPA Launcher not connected: connect to VPN, "
                            "then click Sync Now")

        for number, row in enumerate(self.story_rows, start=1):

            if not row["story"].get().strip():
                continue

            for field, label in (("oem", "OEM"), ("cad", "CAD")):

                if not row[field].get().strip():
                    problems.append(f"User story {number}: {label}")

        return problems

    def story_parts(self, row):
        """(id, title) of a story row."""

        return split_user_story(row["story"].get())

    def story_oems(self):
        """Each OEM picked for a story, once, in order ("All" isn't one)."""

        oems = []

        for row in self.story_rows:

            oem = row["oem"].get().strip()

            if oem and oem not in OEM_EXTRA and oem not in oems:
                oems.append(oem)

        return oems

    # ===========================
    # FILE NAME
    # ===========================

    def update_file_name(self):

        release = self.release.get().strip()

        suggestions = file_name_suggestions(release)

        if list(self.file_name.cget("values")) != suggestions:
            self.file_name.configure(values=suggestions)

        if self.file_format is not None:

            name = suggestions[self.file_format] if release else ""

            if self.file_name.get() != name:
                self.file_name.set(name)

    def on_file_name_selected(self, value):

        values = list(self.file_name.cget("values"))

        self.file_format = values.index(value) if value in values else None

    def on_file_name_typed(self, event):

        # Tab and the arrow keys move around without changing anything
        if (event.char and event.char.isprintable()) or event.keysym in (
            "BackSpace", "Delete"
        ):
            self.file_format = None

    def current_file_name(self):

        name = self.file_name.get().strip()

        if name.lower().endswith(".xlsx"):
            name = name[:-5].strip()

        return name or file_name_suggestions(self.release.get().strip())[0]

    # ===========================
    # IMPACTED PACKAGES
    # ===========================

    def create_packages(self, page):

        card, body, self.package_chip = self.ui.make_card(
            page,
            "Impacted Packages",
            chip="  0 packages  ",
            compact=True
        )

        card.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        # Actions first, then how the last sync went
        buttons = ctk.CTkFrame(body, fg_color="transparent")
        buttons.pack(fill="x")

        self.make_small_button(
            buttons,
            "Choose Packages...",
            self.launcher.choose_packages,
            width=170,
            soft=True
        ).pack(side="left")

        self.make_small_button(
            buttons,
            "⟳  Sync Now",
            lambda: self.launcher.sync(quiet=False),
            width=130
        ).pack(side="left", padx=(8, 0))

        self.make_small_button(
            buttons,
            "+  Add by Hand",
            self.add_package_row,
            width=140
        ).pack(side="left", padx=(8, 0))

        self.launcher.add_status_label(body).pack(fill="x", pady=(12, 0))

        # Shown only while there are no packages; its own top gap, as it's
        # packed again without one
        self.empty_note = ctk.CTkFrame(body, fg_color="transparent")

        empty_panel = ctk.CTkFrame(
            self.empty_note,
            fg_color=COLOR_INPUT_BG,
            border_color=COLOR_BORDER,
            border_width=1,
            corner_radius=10
        )

        empty_panel.pack(fill="x", pady=(12, 0))

        ctk.CTkLabel(
            empty_panel,
            text="No packages yet",
            font=self.ui.font_label,
            text_color=COLOR_TEXT
        ).pack(pady=(18, 0))

        ctk.CTkLabel(
            empty_panel,
            text="Pick an OEM for a user story to load its packages.",
            font=self.ui.font_small,
            text_color=COLOR_MUTED
        ).pack(pady=(2, 18))

        self.empty_note.pack(fill="x")

        # height=1: an empty frame would otherwise stand 200 high
        self.package_list = ctk.CTkFrame(
            body,
            fg_color="transparent",
            height=1
        )

        self.package_list.pack(fill="x")

        # Totals and the download buttons, in one bar at the bottom

        bar = ctk.CTkFrame(
            page,
            fg_color=COLOR_SURFACE,
            border_color=COLOR_BORDER,
            border_width=1,
            corner_radius=14
        )

        bar.pack(fill="x")

        self.ui.make_secondary_button(
            bar,
            "←  Back",
            lambda: self.ui.show_page(DETAILS_PAGE),
            width=120
        ).pack(side="left", padx=(20, 0), pady=14)

        self.totals_label = ctk.CTkLabel(
            bar,
            text="",
            font=self.ui.font_label,
            text_color=COLOR_TEXT,
            anchor="w"
        )

        self.totals_label.pack(side="left", fill="x", expand=True,
                               padx=(16, 12), pady=18)

        # The sheet is always seen before it's downloaded: Download is in
        # the preview
        self.ui.make_primary_button(
            bar,
            "Preview Excel",
            self.preview_excel,
            width=190
        ).pack(side="right", padx=(0, 20), pady=14)

    def add_package_row(self, focus=True, expanded=True):
        """One package: a summary line, and its fields below when expanded
        (always for one added by hand; on Edit for one from the Launcher)."""

        block = ctk.CTkFrame(
            self.package_list,
            fg_color=COLOR_SURFACE,
            border_color=COLOR_BORDER,
            border_width=1,
            corner_radius=10
        )

        block.pack(fill="x", pady=(10, 0))

        inner = ctk.CTkFrame(block, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=8)

        row = {"block": block, "expanded": False}

        # Summary line: package, its user story, predeployable, edit, remove

        head = ctk.CTkFrame(inner, fg_color="transparent")
        head.pack(fill="x")

        # A fixed column for the name, so User Story starts at the same
        # place in every package, in line with the boxes below it; a long
        # name wraps instead of pushing it along
        title_room = round(head._apply_widget_scaling(TITLE_WIDTH))

        head.grid_columnconfigure(1, minsize=title_room)
        head.grid_columnconfigure(2, weight=1)

        row["badge"] = self.make_badge(head)
        row["badge"].grid(row=0, column=0, rowspan=2, padx=(0, 12))

        row["summary_name"] = ctk.CTkLabel(
            head,
            text="",
            font=self.ui.font_label,
            text_color=COLOR_TEXT,
            anchor="w"
        )

        row["summary_name"]._label.configure(
            wraplength=title_room, justify="left"
        )

        row["summary_name"].grid(row=0, column=1, sticky="w")

        row["summary_detail"] = ctk.CTkLabel(
            head,
            text="",
            font=self.ui.font_small,
            text_color=COLOR_MUTED,
            anchor="w"
        )

        row["summary_detail"]._label.configure(
            wraplength=title_room, justify="left"
        )

        row["summary_detail"].grid(row=1, column=1, sticky="ew")

        def captioned(column, caption, sticky=""):
            """A small heading over a control in the summary line."""

            box = ctk.CTkFrame(head, fg_color="transparent")
            box.grid(row=0, column=column, rowspan=2, sticky=sticky,
                     padx=(12, 0))

            ctk.CTkLabel(
                box,
                text=caption,
                font=self.ui.font_tiny,
                text_color=COLOR_MUTED,
                anchor="w",
                height=16
            ).pack(fill="x", pady=(0, 2))

            return box

        story_shell, row["story"] = self.make_combobox(
            captioned(2, "User Story", sticky="ew"),
            [],
            width=300,
            command=lambda value, r=row: self.on_story_selected(r, value)
        )

        story_shell.pack(fill="x")

        row["predeployable"] = self.make_switch(
            captioned(3, "Predeployable?"), "No"
        )
        row["predeployable"].pack()

        row["edit"] = self.ui.make_secondary_button(
            head,
            "Edit",
            lambda r=row: self.set_expanded(r, not r["expanded"]),
            width=80
        )

        # As tall as the boxes beside it
        row["edit"].configure(height=42)

        row["edit"].grid(row=0, column=4, rowspan=2, padx=(10, 0),
                         pady=(18, 0))

        self.make_remove_button(
            head,
            lambda r=row: self.remove_package_row(r)
        ).grid(row=0, column=5, rowspan=2, padx=(10, 0), pady=(18, 0))

        # Details: name, the package now and the new one

        details = ctk.CTkFrame(inner, fg_color="transparent")

        row["details"] = details

        # Package Name sits in the top line's grid, under User Story, so the
        # two boxes are always the same width; shown with the details
        name_label = ctk.CTkLabel(
            head,
            text="Package Name",
            font=self.ui.font_body,
            text_color=COLOR_TEXT,
            anchor="w"
        )

        name_label.grid(row=2, column=0, columnspan=2, sticky="w",
                        padx=(44, 0), pady=(10, 0))

        row["name"] = self.ui.make_entry(head, "e.g. PAG_R34")
        row["name"].configure(height=38)
        row["name"].grid(row=2, column=2, sticky="ew", padx=(12, 0),
                         pady=(10, 0))

        # What the name becomes in Impact Description, beside it
        row["preview"] = ctk.CTkLabel(
            head,
            text="",
            font=self.ui.font_small,
            text_color=COLOR_MUTED,
            anchor="w"
        )

        row["preview"]._label.configure(
            wraplength=round(head._apply_widget_scaling(300)),
            justify="left"
        )

        row["preview"].grid(row=2, column=3, columnspan=3, sticky="w",
                            padx=(12, 0), pady=(10, 0))

        row["name_line"] = (name_label, row["name"], row["preview"])

        versions = ctk.CTkFrame(details, fg_color="transparent")
        versions.pack(fill="x", pady=(4, 0))

        versions.grid_columnconfigure(4, weight=1)

        for column, heading in (
            (1, "Package ID"),
            (2, "Size"),
            (4, "Location")
        ):
            self.column_heading(versions, heading, 0, column,
                                padx=(0 if column == 1 else 10, 0))

        for line, (prefix, title) in enumerate(
            (("old", "Impacted Package"), ("new", "New Package")),
            start=1
        ):

            ctk.CTkLabel(
                versions,
                text=title,
                width=FIELD_LABEL_WIDTH,
                font=self.ui.font_body,
                text_color=COLOR_PRIMARY if prefix == "new" else COLOR_TEXT,
                anchor="w"
            ).grid(row=line, column=0, sticky="w", padx=(44, 0), pady=3)

            package_id = self.ui.make_entry(versions, "e.g. 66462")
            package_id.configure(width=130, height=38)
            package_id.grid(row=line, column=1, pady=3)

            size = self.ui.make_entry(versions, "e.g. 25.5")
            size.configure(width=100, height=38)
            size.grid(row=line, column=2, padx=(10, 0), pady=3)

            unit_shell, unit = self.make_combobox(versions, SIZE_UNITS,
                                                  width=72, height=38)
            unit.set(DEFAULT_SIZE_UNIT)
            unit_shell.grid(row=line, column=3, padx=(6, 0), pady=3)

            location = self.ui.make_entry(
                versions,
                "e.g. C:\\tcplm\\Environments\\tc_context\\CAA\\PORSCHE\\R34\\"
                if prefix == "old"
                else "Same as the impacted package"
            )

            location.configure(height=38)
            location.grid(row=line, column=4, sticky="ew", padx=(10, 0),
                          pady=3)

            row[f"{prefix}_id"] = package_id
            row[f"{prefix}_size"] = size
            row[f"{prefix}_unit"] = unit
            row[f"{prefix}_location"] = location

        # A new package belongs to the same story as the one before it
        filled = self.filled_stories()

        row["story_row"] = (
            self.package_rows[-1]["story_row"]
            if self.package_rows
            else filled[0] if filled
            else None
        )

        self.package_rows.append(row)

        self.number_packages()

        self.set_expanded(row, expanded)

        self.shown_labels = None

        if focus:
            row["name"].focus_set()

        return row

    def set_expanded(self, row, expanded):

        row["expanded"] = expanded

        if expanded:

            row["details"].pack(fill="x")

            for widget in row["name_line"]:
                widget.grid()

        else:

            row["details"].pack_forget()

            for widget in row["name_line"]:
                widget.grid_remove()

        row["edit"].configure(text="Done" if expanded else "Edit")

    def remove_package_row(self, row):

        row["block"].destroy()

        self.package_rows.remove(row)

        self.number_packages()

        self.shown_labels = None

    def number_packages(self):

        for number, row in enumerate(self.package_rows, start=1):
            row["badge"].configure(text=str(number))

    def has_old(self, row):
        """Anything typed for the impacted package? If not, it's new."""

        return any(
            row[field].get().strip()
            for field in ("old_id", "old_size", "old_location")
        )

    def update_previews(self):
        """Shows what each package name becomes in Impact Description."""

        for row in self.package_rows:

            name = row["name"].get().strip()

            text = (
                "→  Impact Description: " + impact_description(
                    name,
                    new_package=not self.has_old(row)
                )
                if name
                else ""
            )

            if row["preview"].cget("text") != text:
                row["preview"].configure(text=text)

            self.update_summary(row)

    def update_summary(self, row):
        """The package's line: Updated PAG_R34 / 64993 (24.79 MB) → 66492
        (25.56 MB); what's missing in red."""

        name = row["name"].get().strip()

        def version(prefix):

            package_id = row[f"{prefix}_id"].get().strip()
            size = row[f"{prefix}_size"].get().strip()

            if not package_id:
                return ""

            return package_id + (
                f" ({size} {row[f'{prefix}_unit'].get()})" if size else ""
            )

        old, new = version("old"), version("new")

        title = (
            impact_description(name, new_package=not self.has_old(row))
            if name else "New package"
        )

        problems = self.package_problems([row])

        # Kept short: open, the empty boxes show what's left; closed, a
        # gentle nudge (Download lists exactly what's missing)
        detail = (
            ("" if row["expanded"] else "Click Edit to add its details")
            if problems
            else f"{old or 'NA (new package)'}  →  {new}"
        )

        # Which of DEV, QA and PROD the Launcher offers it in
        launcher_package = row.get("launcher_package")

        if launcher_package and "envs" in launcher_package:
            detail += "   ·   " + environment_text(launcher_package["envs"])

        color = COLOR_MUTED

        if row["summary_name"].cget("text") != title:
            row["summary_name"].configure(text=title)

        if row["summary_detail"].cget("text") != detail \
                or row["summary_detail"].cget("text_color") != color:
            row["summary_detail"].configure(text=detail, text_color=color)

        # With no second line, the name sits level with the badge
        shown = bool(row["summary_detail"].winfo_manager())

        if bool(detail) != shown:

            if detail:
                row["summary_name"].grid(row=0, column=1, rowspan=1,
                                         sticky="w")
                row["summary_detail"].grid(row=1, column=1, sticky="ew")

            else:
                row["summary_detail"].grid_remove()
                row["summary_name"].grid(row=0, column=1, rowspan=2,
                                         sticky="w")

    def update_story_choices(self):
        """Keeps each package's User Story list in step with step 1."""

        filled = self.filled_stories()

        labels = [story_label(*self.story_parts(row)) for row in filled]

        if labels == self.shown_labels:
            return

        self.shown_labels = labels

        self.launcher.stories_changed()

        for package in self.package_rows:

            story_row = package["story_row"]

            # Until one is picked, a package goes with the first story
            if not any(story is story_row for story in filled):
                story_row = filled[0] if filled else None

            package["story_row"] = story_row

            package["story"].configure(values=labels)

            package["story"].set(
                labels[filled.index(story_row)] if story_row else ""
            )

    def on_story_selected(self, row, value):

        filled = self.filled_stories()

        labels = [story_label(*self.story_parts(story)) for story in filled]

        if value in labels:

            row["story_row"] = filled[labels.index(value)]

            # Picked by hand: stays with this story
            row["launcher_oem"] = None

    # ===========================
    # DOWNLOAD
    # ===========================

    def package_problems(self, rows):
        """What's missing or unreadable, one line each."""

        problems = []

        for number, row in enumerate(rows, start=1):

            name = row["name"].get().strip() or f"Package {number}"

            if not row["name"].get().strip():
                problems.append(f"Package {number}: package name")

            if not any(story is row["story_row"]
                       for story in self.filled_stories()):
                problems.append(f"{name}: user story")

            if not row["new_id"].get().strip():
                problems.append(f"{name}: new package ID")

            if parse_size(row["new_size"].get()) is None:
                problems.append(f"{name}: new package size (a number)")

            if row["old_size"].get().strip() \
                    and parse_size(row["old_size"].get()) is None:
                problems.append(
                    f"{name}: impacted package size (a number)"
                )

        return problems

    def collect_document_data(self):

        packages = []

        filled = self.filled_stories()

        def story_order(row):

            for number, story in enumerate(filled):

                if story is row["story_row"]:
                    return number

            return len(filled)

        # Grouped by user story, in the order of the stories
        for row in sorted(self.package_rows, key=story_order):

            story_row = row["story_row"]

            story_id, title = (
                self.story_parts(story_row) if story_row else ("", "")
            )

            old_location = row["old_location"].get().strip()

            # Nothing typed for the impacted package: it's a new one
            has_old = self.has_old(row)

            packages.append(
                {
                    "oem": story_row["oem"].get().strip() if story_row
                    else "",
                    "cad": story_row["cad"].get().strip() if story_row
                    else "",
                    "story_id": story_id,
                    "story_title": title,
                    "vdi": story_row["vdi"].get() if story_row else "",
                    "description": impact_description(
                        row["name"].get(),
                        new_package=not has_old
                    ),
                    "has_old": has_old,
                    "old": (
                        row["old_id"].get().strip(),
                        parse_size(row["old_size"].get()),
                        row["old_unit"].get(),
                        old_location
                    ),
                    "new": (
                        row["new_id"].get().strip(),
                        parse_size(row["new_size"].get()),
                        row["new_unit"].get(),
                        row["new_location"].get().strip() or old_location
                    ),
                    "predeployable": row["predeployable"].get()
                }
            )

        return {
            "release": self.release.get().strip(),
            "file_name": self.current_file_name(),
            "packages": packages
        }

    def missing_details(self, data):

        missing = []

        if not data["release"]:
            missing.append("Release ID")

        if not self.filled_stories():
            missing.append("At least one user story")

        missing += self.story_problems()

        return missing + self.package_problems(self.package_rows)

    def preview_excel(self):

        data = self.collect_document_data()

        ExcelPreview(
            self.ui,
            data,
            self.missing_details(data),
            self.download_excel,
            self.publish_excel
        )

    def publish_excel(self, preview):
        """Saves the workbook to the SharePoint Impact Analysis folder
        instead of this computer; the preview waits meanwhile."""

        data = self.collect_document_data()

        missing = self.missing_details(data)

        if missing:

            messagebox.showwarning(
                "Details Missing",
                "Please fill in:\n\n- " + "\n- ".join(missing),
                parent=preview.window
            )

            return

        # Only needed here, and it brings the Document Finder's sign-in
        from app.features.impact_analysis import sharepoint_publish as sp

        name = safe_file_name(data["file_name"]) + ".xlsx"

        folder = tempfile.mkdtemp(prefix="impact-publish-")

        try:
            path = ImpactGenerator().generate(
                data, os.path.join(folder, name)
            )

        except Exception as e:

            messagebox.showerror("Couldn't Create Impact Analysis", str(e),
                                 parent=preview.window)

            return

        publisher = sp.Publisher()

        preview.set_busy(True)

        def finished(error=None):

            shutil.rmtree(folder, ignore_errors=True)

            preview.set_busy(False)

            if isinstance(error, sp.SignInClosed):
                return

            if error is not None:

                messagebox.showerror(
                    "Couldn't Publish to SharePoint",
                    f"{error}\n\nCheck that the Impact Analysis folder opens "
                    "in your browser, then try again.",
                    parent=preview.window
                )

        def uploaded(result):

            address, mail_problem = result

            shutil.rmtree(folder, ignore_errors=True)

            preview.close()

            # The next release's packages are compared with these
            self.launcher.remember_release(data["release"])

            mail = (
                f"A notification mail was sent to {sp.NOTIFY_EMAIL}."
                if mail_problem is None
                else f"The file is published, but the notification mail to "
                     f"{sp.NOTIFY_EMAIL} couldn't be sent:\n{mail_problem}"
            )

            if messagebox.askyesno(
                "Published to SharePoint",
                f"{name} was saved to SharePoint:\n\nClientCAD Process "
                f"Documentation > Impact Analysis\n\n{mail}\n\n"
                "Open the folder now?"
            ):
                webbrowser.open(sp.IMPACT_FOLDER_PAGE)

        def upload_and_notify():
            """(file address, None or why the mail failed): a mail that
            fails doesn't undo the publish."""

            address = publisher.upload(path, name)

            try:
                publisher.notify(name, address)

            except Exception as e:
                return address, str(e)

            return address, None

        def upload():

            preview.set_busy(True)

            self.run_in_background(
                upload_and_notify,
                uploaded,
                finished
            )

        def prepared(exists):

            if exists:

                preview.set_busy(False)

                if not messagebox.askyesno(
                    "Replace File on SharePoint?",
                    f"{name} is already in the Impact Analysis folder on "
                    "SharePoint.\n\nReplace it with this one?",
                    parent=preview.window
                ):

                    shutil.rmtree(folder, ignore_errors=True)

                    return

            upload()

        self.run_in_background(
            lambda: publisher.prepare(name),
            prepared,
            finished
        )

    def run_in_background(self, work, done, failed):
        """work() in a thread; then done(result) or failed(error) here."""

        results = queue.Queue()

        def run():

            try:
                results.put((True, work()))

            except Exception as e:
                results.put((False, e))

        threading.Thread(target=run, daemon=True).start()

        def wait():

            try:
                ok, value = results.get_nowait()

            except queue.Empty:

                self.ui.root.after(200, wait)

                return

            (done if ok else failed)(value)

        wait()

    def download_excel(self):

        data = self.collect_document_data()

        missing = self.missing_details(data)

        if missing:

            messagebox.showwarning(
                "Details Missing",
                "Please fill in:\n\n- " + "\n- ".join(missing)
            )

            return

        os.makedirs(OUTPUT_FOLDER, exist_ok=True)

        output_file = filedialog.asksaveasfilename(
            title="Save Impact Analysis",
            initialdir=OUTPUT_FOLDER,
            initialfile=safe_file_name(data["file_name"]) + ".xlsx",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")]
        )

        if not output_file:
            return

        try:

            output_file = ImpactGenerator().generate(data, output_file)

        except PermissionError:

            messagebox.showerror(
                "Couldn't Save Impact Analysis",
                f"{output_file}\n\nis open in another program. Close it in "
                "Excel and try again."
            )

            return

        except Exception as e:

            messagebox.showerror(
                "Couldn't Create Impact Analysis",
                str(e)
            )

            return

        # The next release's packages are compared with these
        self.launcher.remember_release(data["release"])

        if messagebox.askyesno(
            "Impact Analysis Created",
            f"The impact analysis was saved to:\n{output_file}\n\n"
            "Open it now?"
        ):

            try:
                os.startfile(output_file)

            except OSError:
                pass
