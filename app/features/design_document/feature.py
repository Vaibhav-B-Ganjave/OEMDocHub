"""Design Document: builds the package upgrade Word document in four steps."""

import itertools
import os

import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from app.config import TEMP_FOLDER
from app.common.clipboard import (
    ClipboardManager,
    confirm_missing_screenshots,
    safe_file_part
)
from app.common.theme import (
    COLOR_SURFACE,
    COLOR_BORDER,
    COLOR_INPUT_BG,
    COLOR_INPUT_BORDER,
    COLOR_TEXT,
    COLOR_MUTED,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT,
    COLOR_SUCCESS,
    COLOR_EMPTY_DOT,
    COLOR_ERROR,
    ICON_DOCUMENT,
    CARD_GAP
)
from app.features.base import Feature
from app.features.design_document.doc_generator import DocGenerator
from app.features.design_document.package_manager import (
    split_lines,
    build_requirement,
    build_file_name
)
from app.features.release_notes.release_helpers import split_user_story


# Keys match the template placeholders; values are what users see
COMMON_FIELD_LABELS = {
    "sharepoint": "SharePoint Folder",
    "unzip": "Unzipped Files",
    "prod": "Mendix Production Tab",
    "dev": "Mendix Development Tab",
    "manage_package": "Manage Package"
}

# In the order of the Updating Packages steps; "details" is shown under
# Create Mendix Package
PACKAGE_FIELD_LABELS = {
    "zip": "Unzip the Package",
    "unzip": "Copied Folder",
    "copy": "Pasted Folder",
    "create_package": "7-Zip Package",
    "details": "Mendix Package Details"
}

# Not counted towards a package being complete
OPTIONAL_PACKAGE_FIELDS = set()

STEPS = [
    ("details", "User Story Details"),
    ("common", "Shared Screenshots"),
    ("packages", "Package Details"),
    ("testing", "Testing")
]

OEM_OPTIONS = [
    "PORSCHE",
    "AUDI",
    "BMW",
    "VW",
    "VOLVO",
    "FORD",
    "TOYOTA"
]

PASTE_HINT = "Press Ctrl+V to paste, or browse for a file"

# Rows on the Testing page when it first opens
INITIAL_TEST_ROWS = 3


class ScreenshotSlot:
    """One step's screenshots: a path box with Browse, and + to add
    another screenshot for the same step."""

    def __init__(self, feature, parent, label, paste_name):

        self.feature = feature
        self.ui = feature.ui
        self.label = label
        self.paste_name = paste_name

        # Extra screenshots are pasted to <name>_2.png, <name>_3.png, ...
        self.ids = itertools.count(2)

        self.frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.lines = []

        self.add(focus=False)

    def add(self, path="", focus=True):

        first = not self.lines

        line = ctk.CTkFrame(self.frame, fg_color="transparent")
        line.pack(fill="x", pady=(0 if first else 6, 0))

        entry = self.ui.make_entry(line, PASTE_HINT)

        # The first line adds screenshots; the others can be removed
        button = ctk.CTkButton(
            line,
            text="+" if first else "✕",
            width=42,
            height=42,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_SURFACE,
            hover_color=COLOR_PRIMARY_SOFT if first else COLOR_INPUT_BG,
            text_color=COLOR_PRIMARY if first else COLOR_MUTED,
            font=self.ui.font_card_title
        )

        button.pack(side="right", padx=(10, 0))

        self.ui.make_browse_button(line, entry).pack(side="right",
                                                     padx=(10, 0))

        entry.pack(side="left", fill="x", expand=True)

        record = {"frame": line, "entry": entry}

        button.configure(
            command=self.add if first
            else lambda r=record: self.remove(r)
        )

        name = self.paste_name if first else \
            f"{self.paste_name}_{next(self.ids)}"

        entry.bind(
            "<Control-v>",
            lambda event, n=name, e=entry:
            self.feature.paste_from_clipboard(n, e, self.label)
        )

        if path:
            entry.insert(0, path)

        self.lines.append(record)

        if focus:
            entry.focus_set()

    def remove(self, record):

        record["frame"].destroy()

        self.lines.remove(record)

    def paths(self):

        return [
            line["entry"].get().strip()
            for line in self.lines
            if line["entry"].get().strip()
        ]

    def filled(self):

        return bool(self.paths())

    def set(self, paths):

        first = self.lines[0]["entry"]

        first.delete(0, "end")

        if paths:
            first.insert(0, paths[0])

        for path in paths[1:]:
            self.add(path, focus=False)


class DesignDocumentFeature(Feature):

    key = "design"
    title = "Design Document"
    icon = ICON_DOCUMENT
    steps = STEPS
    home_hint = "Package upgrade"

    def __init__(self, ui):

        super().__init__(ui)

        self.package_entries = {}
        self.package_inputs = {}
        self.clipboard = ClipboardManager()
        self.common_images = {}

        self.common_dots = {}
        self.package_dots = {}
        self.package_chips = {}

        self.test_rows = []

        # Names each test row's pasted screenshot file, so removing a row
        # never makes two rows share a file
        self.test_ids = itertools.count(1)

    def build(self):

        self.create_details_page()
        self.create_common_page()
        self.create_packages_page()
        self.create_testing_page()

    def on_show(self, page_key):

        # The first test step names the OEM's application
        if page_key == "testing" and self.test_rows:

            first = self.test_rows[0]["text"]
            app_name = self.application_name()

            if app_name and not first.get().strip():

                first.insert(
                    0,
                    f"Start Launcher2. Go to the Dev tab and launch {app_name}."
                )

    def refresh(self):

        # Keeps the progress dots, chips and sidebar ticks up to date
        # Story details

        package_count = len(split_lines(self.package_text.get("1.0", "end")))

        self.package_count_chip.configure(
            text=f"  {package_count} package{'s' if package_count != 1 else ''}  "
        )

        details_done = bool(
            self.filled_stories()
            and self.oem.get().strip()
            and self.package_entries
        )

        # Common screenshots

        common_done = 0

        for field, slot in self.common_images.items():

            filled = slot.filled()
            common_done += filled

            self.common_dots[field].configure(
                fg_color=COLOR_SUCCESS if filled else COLOR_EMPTY_DOT
            )

        self.ui.set_chip(self.common_chip, common_done, len(self.common_images))

        # Package screenshots

        total = 0
        done = 0

        for package, fields in self.package_entries.items():

            package_total = 0
            package_done = 0

            for field, slot in fields.items():

                filled = slot.filled()

                self.package_dots[package][field].configure(
                    fg_color=COLOR_SUCCESS if filled else COLOR_EMPTY_DOT
                )

                if field not in OPTIONAL_PACKAGE_FIELDS:

                    package_total += 1
                    package_done += filled

            self.ui.set_chip(
                self.package_chips[package],
                package_done,
                package_total
            )

            total += package_total
            done += package_done

        # Test steps

        tests_done = sum(
            bool(row["text"].get().strip())
            for row in self.test_rows
        )

        self.test_count_chip.configure(
            text=f"  {tests_done} step{'s' if tests_done != 1 else ''}  "
        )

        self.ui.nav_items["details"]["done"] = details_done
        self.ui.nav_items["common"]["done"] = common_done == len(self.common_images)
        self.ui.nav_items["packages"]["done"] = total > 0 and done == total
        self.ui.nav_items["testing"]["done"] = tests_done > 0

        self.ui.style_nav()

    # ===========================
    # SHARED BUILDERS
    # ===========================

    def labeled_entry(self, parent, label, placeholder, row, column,
                      columnspan=1):

        box = ctk.CTkFrame(parent, fg_color="transparent")

        box.grid(
            row=row,
            column=column,
            columnspan=columnspan,
            sticky="ew",
            padx=(0, 18) if column + columnspan < 2 else 0,
            pady=(0, 14)
        )

        self.ui.field_label(box, label)

        entry = self.ui.make_entry(box, placeholder)
        entry.pack(fill="x")

        return entry

    def make_textbox(self, parent, height):

        return ctk.CTkTextbox(
            parent,
            height=height,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_INPUT_BG,
            text_color=COLOR_TEXT,
            font=self.ui.font_body,
            wrap="none"
        )

    def screenshot_row(self, parent, row_index, label, paste_name, pady=8):
        """Dot, label and the step's screenshots; Ctrl+V pastes, + adds
        another screenshot."""

        dot = self.ui.make_dot(parent)

        # Lined up with the first screenshot when there are several
        dot.grid(
            row=row_index,
            column=0,
            sticky="n",
            padx=(0, 12),
            pady=(pady + 16, pady)
        )

        ctk.CTkLabel(
            parent,
            text=label,
            font=self.ui.font_label,
            text_color=COLOR_TEXT,
            anchor="w",
            width=220,
            height=42
        ).grid(
            row=row_index,
            column=1,
            sticky="nw",
            pady=pady
        )

        slot = ScreenshotSlot(self, parent, label, paste_name)

        slot.frame.grid(
            row=row_index,
            column=2,
            columnspan=2,
            sticky="ew",
            pady=pady
        )

        return dot, slot

    # ===========================
    # STEP 1 - USER STORY DETAILS
    # ===========================

    def create_details_page(self):

        page = self.ui.make_page(
            "details",
            1,
            "User Story Details",
            STEPS
        )

        # General information

        card, body = self.ui.make_card(
            page,
            "Document Information"
        )

        card.pack(fill="x", pady=(0, CARD_GAP))

        body.grid_columnconfigure(0, weight=3, uniform="details")
        body.grid_columnconfigure(1, weight=2, uniform="details")

        # One or more user stories, pasted as copied from Azure DevOps
        stories_box = ctk.CTkFrame(body, fg_color="transparent")
        stories_box.grid(row=0, column=0, sticky="new", padx=(0, 18),
                         pady=(0, 14))

        self.ui.field_label(
            stories_box,
            "User Story (paste from Azure DevOps: ID and title)"
        )

        self.story_list = ctk.CTkFrame(stories_box, fg_color="transparent")
        self.story_list.pack(fill="x")

        self.story_rows = []

        self.add_story_row(focus=False)

        ctk.CTkButton(
            stories_box,
            text="+  Add User Story",
            width=0,
            height=26,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLOR_PRIMARY_SOFT,
            text_color=COLOR_PRIMARY,
            font=self.ui.font_badge,
            command=self.add_story_row
        ).pack(anchor="w", pady=(6, 0))

        oem_box = ctk.CTkFrame(body, fg_color="transparent")
        oem_box.grid(row=0, column=1, sticky="new", pady=(0, 14))

        self.ui.field_label(oem_box, "OEM Name")

        # CTkComboBox paints over its own border behind the arrow button,
        # so the border comes from this wrapper frame instead
        oem_shell = ctk.CTkFrame(
            oem_box,
            height=42,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_INPUT_BG
        )

        oem_shell.pack(fill="x")

        self.oem = ctk.CTkComboBox(
            oem_shell,
            height=38,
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
            values=OEM_OPTIONS,
        )

        self.oem.set("")

        self.ui.use_chevron_arrow(self.oem)

        self.oem.pack(fill="x", padx=2, pady=2)

        self.requirement = self.labeled_entry(
            body,
            "Requirement",
            "e.g. Update the X-PECT PAGMaterialManager, PAGMatMan_10360p, "
            "CatiaLicence_ENVFile",
            row=2,
            column=0,
            columnspan=2
        )

        # Packages

        card, body, self.package_count_chip = self.ui.make_card(
            page,
            "Package List",
            chip="  0 packages  ",
            compact=True
        )

        card.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        self.package_text = self.make_textbox(body, 150)

        self.package_text.pack(fill="both", expand=True)

        self.ui.make_page_footer(
            page,
            next_text="Create Package Forms  →",
            next_command=self.on_generate_forms_clicked
        )

    def add_story_row(self, focus=True):

        line = ctk.CTkFrame(self.story_list, fg_color="transparent")
        line.pack(fill="x", pady=(6 if self.story_rows else 0, 0))

        entry = self.ui.make_entry(
            line,
            "e.g. User Story 386655: Update Porsche Supplier Base Package "
            "11.18 and Material catalog"
        )

        row = {"frame": line, "entry": entry}

        # The first story stays; the others can be removed
        if self.story_rows:

            ctk.CTkButton(
                line,
                text="\u2715",
                width=42,
                height=42,
                corner_radius=8,
                border_width=1,
                border_color=COLOR_INPUT_BORDER,
                fg_color=COLOR_SURFACE,
                hover_color=COLOR_INPUT_BG,
                text_color=COLOR_ERROR,
                font=self.ui.font_button,
                command=lambda r=row: self.remove_story_row(r)
            ).pack(side="right", padx=(10, 0))

        entry.pack(side="left", fill="x", expand=True)

        self.story_rows.append(row)

        if focus:
            entry.focus_set()

    def remove_story_row(self, row):

        row["frame"].destroy()

        self.story_rows.remove(row)

    def filled_stories(self):
        """(id, title) of every story typed in, in order."""

        return [
            split_user_story(row["entry"].get())
            for row in self.story_rows
            if row["entry"].get().strip()
        ]

    def application_name(self):

        # The Mendix application is named after the OEM, e.g. Catia PORSCHE
        oem_name = self.oem.get().strip()

        return f"Catia {oem_name}" if oem_name else ""

    def on_generate_forms_clicked(self):

        self.create_package_forms()

        if self.package_entries:

            self.ui.show_page("common")

    # ===========================
    # STEP 2 - SHARED SCREENSHOTS
    # ===========================

    def create_common_page(self):

        page = self.ui.make_page(
            "common",
            2,
            "Shared Screenshots",
            STEPS
        )

        card, body, self.common_chip = self.ui.make_card(
            page,
            "Environment Screenshots",
            chip=""
        )

        card.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        body.grid_columnconfigure(2, weight=1)

        for row_index, (field, label) in enumerate(COMMON_FIELD_LABELS.items()):

            dot, entry = self.screenshot_row(
                body,
                row_index,
                label,
                field
            )

            self.common_dots[field] = dot
            self.common_images[field] = entry

        self.ui.make_page_footer(
            page,
            back_key="details",
            next_key="packages"
        )

    # ===========================
    # STEP 3 - PACKAGE DETAILS
    # ===========================

    def create_packages_page(self):

        page = self.ui.make_page(
            "packages",
            3,
            "Package Details",
            STEPS
        )

        self.scroll_frame = ctk.CTkFrame(page, fg_color="transparent")
        self.scroll_frame.pack(fill="both", expand=True)

        self.show_empty_state()

        self.ui.make_page_footer(
            page,
            back_key="common",
            next_key="testing"
        )

    def show_empty_state(self):

        card, body = self.ui.make_card(self.scroll_frame)
        card.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        empty = ctk.CTkFrame(body, fg_color="transparent")
        empty.place(relx=0.5, rely=0.45, anchor="center")

        ctk.CTkLabel(
            empty,
            text="No packages yet",
            font=self.ui.font_card_title,
            text_color=COLOR_TEXT
        ).pack(pady=(0, 4))

        ctk.CTkLabel(
            empty,
            text="Add Mendix packages in User Story Details, then click "
                 "\"Create Package Forms\".",
            font=self.ui.font_body,
            text_color=COLOR_MUTED
        ).pack()

        self.ui.make_secondary_button(
            empty,
            "Go to User Story Details",
            lambda: self.ui.show_page("details"),
            width=200
        ).pack(pady=(20, 0))

    def collect_package_values(self):

        # What was typed so far, so rebuilding the forms keeps it
        values = {}

        for package, inputs in self.package_inputs.items():

            values[package] = {
                "display_name": inputs["display_name"].get(),
                "install_path": inputs["install_path"].get(),
                "write_protected": inputs["write_protected"].get(),
                "screenshots": {
                    field: slot.paths()
                    for field, slot in self.package_entries[package].items()
                }
            }

        return values

    def create_package_forms(self):

        previous = self.collect_package_values()

        for widget in self.scroll_frame.winfo_children():

            widget.destroy()

        self.package_entries.clear()
        self.package_inputs.clear()
        self.package_dots.clear()
        self.package_chips.clear()

        packages = list(dict.fromkeys(
            split_lines(self.package_text.get("1.0", "end"))
        ))

        if not packages:

            self.show_empty_state()

        for number, package in enumerate(packages, start=1):

            self.create_package_form(number, package, previous.get(package))

    def create_package_form(self, number, package, saved):

        box = ctk.CTkFrame(
            self.scroll_frame,
            fg_color=COLOR_SURFACE,
            border_color=COLOR_BORDER,
            border_width=1,
            corner_radius=14
        )

        box.pack(
            fill="x",
            pady=(0, CARD_GAP)
        )

        head = ctk.CTkFrame(box, fg_color="transparent")
        head.pack(fill="x", padx=28, pady=(20, 0))

        ctk.CTkLabel(
            head,
            text=str(number),
            width=30,
            height=30,
            corner_radius=8,
            fg_color=COLOR_PRIMARY_SOFT,
            text_color=COLOR_PRIMARY,
            font=self.ui.font_badge
        ).pack(side="left")

        ctk.CTkLabel(
            head,
            text=package,
            font=self.ui.font_card_title,
            text_color=COLOR_TEXT
        ).pack(side="left", padx=(12, 0))

        chip = self.ui.make_chip(head, "")
        chip.pack(side="right")

        self.package_chips[package] = chip

        ctk.CTkFrame(
            box,
            height=1,
            fg_color=COLOR_BORDER
        ).pack(fill="x", padx=28, pady=(16, 0))

        # Package settings, as entered in Mendix

        settings = ctk.CTkFrame(box, fg_color="transparent")
        settings.pack(fill="x", padx=28, pady=(16, 0))

        settings.grid_columnconfigure(0, weight=2, uniform="package")
        settings.grid_columnconfigure(1, weight=3, uniform="package")

        display_name = self.labeled_entry(
            settings,
            "Name in Mendix",
            "e.g. Xpect R34",
            row=0,
            column=0
        )

        install_path = self.labeled_entry(
            settings,
            "Installation Path",
            "e.g. C:\\OEMCAD\\Xpect\\",
            row=0,
            column=1
        )

        protected_box = ctk.CTkFrame(settings, fg_color="transparent")
        protected_box.grid(row=1, column=0, sticky="ew", padx=(0, 18),
                           pady=(0, 14))

        self.ui.field_label(protected_box, "Write-Protected")

        write_protected = tk.StringVar(box, value="NO")

        for value in ("NO", "YES"):

            ctk.CTkRadioButton(
                protected_box,
                text=value.title(),
                value=value,
                variable=write_protected,
                font=self.ui.font_body,
                text_color=COLOR_TEXT,
                fg_color=COLOR_PRIMARY,
                border_color=COLOR_INPUT_BORDER
            ).pack(side="left", padx=(0, 24), pady=(8, 0))

        if saved:

            display_name.insert(0, saved["display_name"])
            install_path.insert(0, saved["install_path"])
            write_protected.set(saved["write_protected"] or "NO")

        else:

            display_name.insert(0, package)

        self.package_inputs[package] = {
            "display_name": display_name,
            "install_path": install_path,
            "write_protected": write_protected
        }

        # Screenshots

        grid = ctk.CTkFrame(box, fg_color="transparent")
        grid.pack(fill="x", padx=28, pady=(0, 20))

        grid.grid_columnconfigure(2, weight=1)

        self.package_entries[package] = {}
        self.package_dots[package] = {}

        for row_index, (field, label) in enumerate(PACKAGE_FIELD_LABELS.items()):

            dot, entry = self.screenshot_row(
                grid,
                row_index,
                label,
                f"{package}_{field}",
                pady=6
            )

            if saved and saved["screenshots"].get(field):
                entry.set(saved["screenshots"][field])

            self.package_dots[package][field] = dot
            self.package_entries[package][field] = entry

    # ===========================
    # STEP 4 - TESTING
    # ===========================

    def create_testing_page(self):

        page = self.ui.make_page(
            "testing",
            4,
            "Testing",
            STEPS
        )

        card, body, self.test_count_chip = self.ui.make_card(
            page,
            "Testing Strategy and Final Outcome",
            chip="  0 steps  ",
            compact=True
        )

        card.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        self.test_grid = ctk.CTkFrame(body, fg_color="transparent")
        self.test_grid.pack(fill="x")

        self.test_grid.grid_columnconfigure(1, weight=3)
        self.test_grid.grid_columnconfigure(2, weight=2)

        ctk.CTkLabel(
            self.test_grid,
            text="Step",
            font=self.ui.font_label,
            text_color=COLOR_TEXT,
            anchor="w"
        ).grid(row=0, column=1, sticky="w", pady=(0, 4))

        ctk.CTkLabel(
            self.test_grid,
            text="Screenshot (optional)",
            font=self.ui.font_label,
            text_color=COLOR_TEXT,
            anchor="w"
        ).grid(row=0, column=2, sticky="w", padx=(10, 0), pady=(0, 4))

        for _ in range(INITIAL_TEST_ROWS):
            self.add_test_row()

        self.ui.make_secondary_button(
            body,
            "+  Add Step",
            self.add_test_row
        ).pack(anchor="w", pady=(12, 0))

        footer = ctk.CTkFrame(page, fg_color="transparent")
        footer.pack(fill="x")

        self.ui.make_secondary_button(
            footer,
            "←  Back",
            lambda: self.ui.show_page("packages")
        ).pack(side="left")

        self.ui.make_primary_button(
            footer,
            "Generate Document",
            self.generate_word,
            width=220
        ).pack(side="right")

    def add_test_row(self):

        badge = ctk.CTkLabel(
            self.test_grid,
            text="",
            width=30,
            height=30,
            corner_radius=8,
            fg_color=COLOR_PRIMARY_SOFT,
            text_color=COLOR_PRIMARY,
            font=self.ui.font_badge
        )

        text = self.ui.make_entry(
            self.test_grid,
            "e.g. Create part in Catia."
        )

        screenshot = self.ui.make_entry(self.test_grid, PASTE_HINT)

        browse = self.ui.make_browse_button(self.test_grid, screenshot)

        remove = ctk.CTkButton(
            self.test_grid,
            text="✕",
            width=42,
            height=42,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_SURFACE,
            hover_color=COLOR_INPUT_BG,
            text_color=COLOR_ERROR,
            font=self.ui.font_button
        )

        row = {
            "id": next(self.test_ids),
            "badge": badge,
            "text": text,
            "screenshot": screenshot,
            "browse": browse,
            "remove": remove
        }

        remove.configure(command=lambda r=row: self.remove_test_row(r))

        screenshot.bind(
            "<Control-v>",
            lambda event, r=row:
            self.paste_from_clipboard(
                f"test_{r['id']}",
                r["screenshot"],
                "Test step"
            )
        )

        self.test_rows.append(row)

        self.layout_test_rows()

    def remove_test_row(self, row):

        if len(self.test_rows) == 1:

            row["text"].delete(0, "end")
            row["screenshot"].delete(0, "end")

            return

        for widget in ("badge", "text", "screenshot", "browse", "remove"):
            row[widget].destroy()

        self.test_rows.remove(row)

        self.layout_test_rows()

    def layout_test_rows(self):

        # Row 0 holds the column headings
        for number, row in enumerate(self.test_rows, start=1):

            row["badge"].configure(text=str(number))

            row["badge"].grid(row=number, column=0, padx=(0, 12), pady=6)
            row["text"].grid(row=number, column=1, sticky="ew", pady=6)
            row["screenshot"].grid(row=number, column=2, sticky="ew",
                                   padx=(10, 0), pady=6)
            row["browse"].grid(row=number, column=3, padx=(10, 0), pady=6)
            row["remove"].grid(row=number, column=4, padx=(10, 0), pady=6)

    # ===========================
    # GENERATE
    # ===========================

    def collect_document_data(self):

        stories = self.filled_stories()
        oem_name = self.oem.get().strip()

        package_values = self.collect_package_values()

        packages = []

        for package, values in package_values.items():

            packages.append(
                {
                    "package_name": package,
                    "display_name": values["display_name"].strip() or package,
                    "install_path": values["install_path"].strip(),
                    "write_protected": values["write_protected"] or "NO",
                    "screenshots": values["screenshots"]
                }
            )

        tests = [

            {
                "text": row["text"].get().strip(),
                "screenshot": row["screenshot"].get().strip()
            }

            for row in self.test_rows
            if row["text"].get().strip()
        ]

        return {

            # Named after the first story, as past documents are
            "file_name":
            build_file_name(*stories[0]) if stories else "",

            "stories":
            stories,

            "requirement":
            self.requirement.get().strip()
            or build_requirement(oem_name, list(package_values)),

            "app_name":
            self.application_name(),

            "oem_name":
            oem_name,

            "common_images": {
                field: slot.paths()
                for field, slot in self.common_images.items()
            },

            "packages":
            packages,

            "tests":
            tests
        }

    def missing_details(self, data):

        missing = []

        if not data["stories"]:
            missing.append("User Story")

        if not data["app_name"]:
            missing.append("OEM Name")

        if not data["packages"]:
            missing.append("Package List (then click \"Create Package Forms\")")

        return missing

    def missing_screenshots(self, data):
        """Typed screenshot paths whose file isn't there, by label."""

        typed = [
            (COMMON_FIELD_LABELS[field], path)
            for field, paths in data["common_images"].items()
            for path in paths
        ]

        for package in data["packages"]:

            typed += [
                (f"{package['package_name']}: {PACKAGE_FIELD_LABELS[field]}",
                 path)
                for field, paths in package["screenshots"].items()
                for path in paths
            ]

        typed += [
            (f"Test step {number}", test["screenshot"])
            for number, test in enumerate(data["tests"], start=1)
        ]

        return [
            f"{label}: {path}"
            for label, path in typed
            if path and not os.path.isfile(path)
        ]

    def generate_word(self):

        try:

            data = self.collect_document_data()

            missing = self.missing_details(data)

            if missing:

                messagebox.showwarning(
                    "Details Missing",
                    "Please fill in:\n\n- " + "\n- ".join(missing)
                )

                return

            if not confirm_missing_screenshots(self.missing_screenshots(data)):
                return

            generator = DocGenerator()

            try:
                output_file = generator.generate(data)

            except PermissionError as error:

                messagebox.showerror(
                    "Couldn't Save Document",
                    f"{error.filename}\n\nis open in another program. "
                    "Close it in Word and try again."
                )

                return

            try:

                os.startfile(
                    output_file
                )

            except:
                pass

            messagebox.showinfo(
                "Document Created",
                f"The document was saved to:\n{output_file}"
            )

        except Exception as e:

            messagebox.showerror(
                "Couldn't Create Document",
                str(e)
            )

    def paste_from_clipboard(
        self,
        name,
        entry,
        label
    ):

        filename = os.path.join(
            TEMP_FOLDER,
            f"{safe_file_part(name)}.png"
        )

        result = (self.clipboard.save_clipboard_image(filename)
        )

        if result:

            entry.delete(0,"end")
            entry.insert(0,result)

            messagebox.showinfo(
                "Screenshot Pasted",
                f"{label} screenshot added."
            )

        else:

            messagebox.showwarning(
                "No Image Found",
                "The clipboard doesn't contain an image. "
                "Copy a screenshot first, then press Ctrl+V."
            )

        # Stops the entry also pasting the clipboard as text
        return "break"
