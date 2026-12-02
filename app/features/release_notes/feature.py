"""Release Notes: builds the release notes Word document in two steps."""

import itertools
import os

from tkinter import messagebox

import customtkinter as ctk

from app.config import TEMP_FOLDER, RELEASE_ENVIRONMENT
from app.common.clipboard import ClipboardManager, confirm_missing_screenshots
from app.common.pickers import DatePicker
from app.common.theme import (
    COLOR_SURFACE,
    COLOR_INPUT_BG,
    COLOR_INPUT_BORDER,
    COLOR_TEXT,
    COLOR_MUTED,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT,
    COLOR_ERROR,
    ICON_NOTES,
    CARD_GAP
)
from app.features.base import Feature
from app.features.release_notes.notes_generator import NotesGenerator
from app.features.release_notes.release_helpers import (
    release_date_parts,
    split_user_story,
    list_lines,
    format_download_size,
    build_changes,
    build_file_name
)


STEPS = [
    ("release_details", "Release Details"),
    ("release_stories", "User Stories")
]

# Written as they read in "launching the Catia Porsche environment"
OEM_OPTIONS = [
    "Porsche",
    "Audi",
    "BMW",
    "VW",
    "Volvo",
    "Ford",
    "Toyota",
    "HKMC"
]

PASTE_HINT = "Ctrl+V to paste, or browse (optional)"

SIZE_UNITS = ["KB", "MB", "GB"]
DEFAULT_SIZE_UNIT = "MB"

# Rows on the User Stories page when it first opens
INITIAL_STORY_ROWS = 3


class ReleaseNotesFeature(Feature):

    key = "release"
    title = "Release Notes"
    icon = ICON_NOTES
    steps = STEPS
    home_hint = "Changes & stories"

    def __init__(self, ui):

        super().__init__(ui)

        self.clipboard = ClipboardManager()

        self.story_rows = []

        # Names each row's pasted screenshot file, so removing a row never
        # makes two rows share a file
        self.story_ids = itertools.count(1)

    def build(self):

        self.create_details_page()
        self.create_stories_page()

    def refresh(self):

        # Keeps the chips and sidebar ticks up to date
        changes = len(list_lines(self.changes_text.get("1.0", "end")))
        packages = len(list_lines(self.package_text.get("1.0", "end")))

        self.changes_chip.configure(
            text=f"  {changes} change{'s' if changes != 1 else ''}  "
        )

        self.package_chip.configure(
            text=f"  {packages} package{'s' if packages != 1 else ''}  "
        )

        stories = sum(
            bool(row["story"].get().strip())
            for row in self.story_rows
        )

        self.story_chip.configure(
            text=f"  {stories} user stor{'ies' if stories != 1 else 'y'}  "
        )

        self.ui.nav_items["release_details"]["done"] = bool(
            self.release_name.get().strip()
            and self.oem.get().strip()
            and self.release_date.get()
            and packages
        )

        self.ui.nav_items["release_stories"]["done"] = stories > 0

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

    def make_combobox(self, parent, values, width=140, readonly=False):
        """(shell, combobox); the caller packs the shell."""

        # CTkComboBox paints over its own border behind the arrow button,
        # so the border comes from this wrapper frame instead
        shell = ctk.CTkFrame(
            parent,
            height=42,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_INPUT_BG
        )

        combobox = ctk.CTkComboBox(
            shell,
            width=width,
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
            values=values,
            state="readonly" if readonly else "normal"
        )

        self.ui.use_chevron_arrow(combobox)

        combobox.pack(fill="x", padx=2, pady=2)

        return shell, combobox

    # ===========================
    # STEP 1 - RELEASE DETAILS
    # ===========================

    def create_details_page(self):

        page = self.ui.make_page(
            "release_details",
            1,
            "Release Details",
            STEPS
        )

        card, body = self.ui.make_card(
            page,
            "Release Information"
        )

        card.pack(fill="x", pady=(0, CARD_GAP))

        body.grid_columnconfigure(0, weight=3, uniform="release")
        body.grid_columnconfigure(1, weight=2, uniform="release")

        self.release_name = self.labeled_entry(
            body,
            "Release Name",
            "e.g. TcPLM 26.07.03 Client_CAD FT1",
            row=0,
            column=0
        )

        oem_box = ctk.CTkFrame(body, fg_color="transparent")
        oem_box.grid(row=0, column=1, sticky="ew", pady=(0, 14))

        self.ui.field_label(oem_box, "OEM Name")

        oem_shell, self.oem = self.make_combobox(oem_box, OEM_OPTIONS)
        oem_shell.pack(fill="x")

        self.oem.set("")

        # Picked from a calendar, so day and month can't be mixed up
        date_box = ctk.CTkFrame(body, fg_color="transparent")
        date_box.grid(row=1, column=0, sticky="ew", padx=(0, 18),
                      pady=(0, 14))

        self.ui.field_label(date_box, "Go Live Date")

        self.release_date = DatePicker(date_box, self.ui)
        self.release_date.pack(fill="x")

        self.environment = self.labeled_entry(
            body,
            "Environment",
            f"e.g. {RELEASE_ENVIRONMENT}",
            row=1,
            column=1
        )

        self.environment.insert(0, RELEASE_ENVIRONMENT)

        self.summary = self.labeled_entry(
            body,
            "Summary (optional)",
            "e.g. Upgrade the Catia Porsche Qchecker Profile, CAA "
            "PAGDMUImportExport upgrade",
            row=2,
            column=0
        )

        # Number box with a KB / MB / GB unit beside it
        size_box = ctk.CTkFrame(body, fg_color="transparent")
        size_box.grid(row=2, column=1, sticky="ew", pady=(0, 14))

        self.ui.field_label(size_box, "Download Size (optional)")

        size_line = ctk.CTkFrame(size_box, fg_color="transparent")
        size_line.pack(fill="x")

        unit_shell, self.size_unit = self.make_combobox(
            size_line,
            SIZE_UNITS,
            width=90,
            readonly=True
        )

        unit_shell.pack(side="right", padx=(10, 0))

        self.size_unit.set(DEFAULT_SIZE_UNIT)

        self.download_size = self.ui.make_entry(size_line, "e.g. 178")
        self.download_size.pack(side="left", fill="x", expand=True)

        # Changes and packages side by side

        lists = ctk.CTkFrame(page, fg_color="transparent")
        lists.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        lists.grid_columnconfigure(0, weight=1, uniform="lists")
        lists.grid_columnconfigure(1, weight=1, uniform="lists")
        lists.grid_rowconfigure(0, weight=1)

        card, body, self.changes_chip = self.ui.make_card(
            lists,
            "Changes",
            chip="  0 changes  ",
            compact=True
        )

        card.grid(row=0, column=0, sticky="nsew", padx=(0, CARD_GAP // 2))

        self.changes_text = self.make_textbox(body, 170)
        self.changes_text.pack(fill="both", expand=True)

        card, body, self.package_chip = self.ui.make_card(
            lists,
            "Impacted Packages",
            chip="  0 packages  ",
            compact=True
        )

        card.grid(row=0, column=1, sticky="nsew", padx=(CARD_GAP // 2, 0))

        self.package_text = self.make_textbox(body, 170)
        self.package_text.pack(fill="both", expand=True)

        self.ui.make_page_footer(
            page,
            next_key="release_stories"
        )

    # ===========================
    # STEP 2 - USER STORIES
    # ===========================

    def create_stories_page(self):

        page = self.ui.make_page(
            "release_stories",
            2,
            "User Stories",
            STEPS
        )

        card, body, self.story_chip = self.ui.make_card(
            page,
            "List Of User Stories",
            chip="  0 user stories  ",
            compact=True
        )

        card.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        self.story_grid = ctk.CTkFrame(body, fg_color="transparent")
        self.story_grid.pack(fill="x")

        self.story_grid.grid_columnconfigure(1, weight=3)
        self.story_grid.grid_columnconfigure(2, weight=2)

        for column, heading in (
            (1, "User Story (ID and title)"),
            (2, "Screenshots (optional)")
        ):

            ctk.CTkLabel(
                self.story_grid,
                text=heading,
                font=self.ui.font_label,
                text_color=COLOR_TEXT,
                anchor="w"
            ).grid(
                row=0,
                column=column,
                sticky="w",
                padx=(10, 0) if column > 1 else 0,
                pady=(0, 4)
            )

        for _ in range(INITIAL_STORY_ROWS):
            self.add_story_row()

        self.ui.make_secondary_button(
            body,
            "+  Add User Story",
            self.add_story_row,
            width=170
        ).pack(anchor="w", pady=(12, 0))

        footer = ctk.CTkFrame(page, fg_color="transparent")
        footer.pack(fill="x")

        self.ui.make_secondary_button(
            footer,
            "←  Back",
            lambda: self.ui.show_page("release_details")
        ).pack(side="left")

        self.ui.make_primary_button(
            footer,
            "Generate Release Notes",
            self.generate_word,
            width=220
        ).pack(side="right")

    def add_story_row(self):

        badge = ctk.CTkLabel(
            self.story_grid,
            text="",
            width=30,
            height=30,
            corner_radius=8,
            fg_color=COLOR_PRIMARY_SOFT,
            text_color=COLOR_PRIMARY,
            font=self.ui.font_badge
        )

        # Pasted as copied from Azure DevOps; split into ID and title later
        story = self.ui.make_entry(
            self.story_grid,
            "e.g. User Story 372510: Update: Porsche Q-Checker profile "
            "version to 8.3"
        )

        row = {
            "number": next(self.story_ids),
            "badge": badge,
            "story": story,
            "shots": [],
            # Names each pasted screenshot file within the story
            "shot_ids": itertools.count(1)
        }

        row["remove"] = self.make_remove_button(
            lambda r=row: self.remove_story_row(r),
            COLOR_ERROR
        )

        row["add_shot"] = ctk.CTkButton(
            self.story_grid,
            text="+  Add screenshot",
            width=0,
            height=26,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLOR_PRIMARY_SOFT,
            text_color=COLOR_PRIMARY,
            font=self.ui.font_badge,
            command=lambda r=row: self.add_screenshot(r)
        )

        self.add_screenshot(row, layout=False)

        self.story_rows.append(row)

        self.layout_story_rows()

    def make_remove_button(self, command, color):

        return ctk.CTkButton(
            self.story_grid,
            text="✕",
            width=42,
            height=42,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_SURFACE,
            hover_color=COLOR_INPUT_BG,
            text_color=color,
            font=self.ui.font_button,
            command=command
        )

    def add_screenshot(self, row, layout=True):

        entry = self.ui.make_entry(self.story_grid, PASTE_HINT)

        shot = {
            "entry": entry,
            "browse": self.ui.make_browse_button(self.story_grid, entry),
            "remove": None
        }

        # The first screenshot shares its line with the story's own ✕;
        # the others get a quieter ✕ of their own
        if row["shots"]:

            shot["remove"] = self.make_remove_button(
                lambda r=row, s=shot: self.remove_screenshot(r, s),
                COLOR_MUTED
            )

        name = f"release_story_{row['number']}_{next(row['shot_ids'])}"

        entry.bind(
            "<Control-v>",
            lambda event, n=name, e=entry: self.paste_from_clipboard(n, e)
        )

        row["shots"].append(shot)

        if layout:

            self.layout_story_rows()

            entry.focus_set()

    def remove_screenshot(self, row, shot):

        for widget in ("entry", "browse", "remove"):
            shot[widget].destroy()

        row["shots"].remove(shot)

        self.layout_story_rows()

    def remove_story_row(self, row):

        if len(self.story_rows) == 1:

            # Keep one empty story, with a single empty screenshot
            row["story"].delete(0, "end")
            row["shots"][0]["entry"].delete(0, "end")

            for shot in row["shots"][1:]:
                self.remove_screenshot(row, shot)

            return

        for shot in row["shots"]:
            for widget in ("entry", "browse", "remove"):
                if shot[widget]:
                    shot[widget].destroy()

        for widget in ("badge", "story", "remove", "add_shot"):
            row[widget].destroy()

        self.story_rows.remove(row)

        self.layout_story_rows()

    def layout_story_rows(self):

        # Row 0 holds the column headings; each story then takes a line per
        # screenshot plus one for its "Add screenshot" link
        line = 1

        for number, row in enumerate(self.story_rows, start=1):

            row["badge"].configure(text=str(number))

            row["badge"].grid(row=line, column=0, padx=(0, 12), pady=6)
            row["story"].grid(row=line, column=1, sticky="ew", pady=6)
            row["remove"].grid(row=line, column=4, padx=(10, 0), pady=6)

            for index, shot in enumerate(row["shots"]):

                shot["entry"].grid(row=line, column=2, sticky="ew",
                                   padx=(10, 0), pady=6)
                shot["browse"].grid(row=line, column=3, padx=(10, 0), pady=6)

                if shot["remove"]:
                    shot["remove"].grid(row=line, column=4, padx=(10, 0),
                                        pady=6)

                line += 1

            row["add_shot"].grid(row=line, column=2, sticky="w",
                                 padx=(6, 0), pady=(0, 10))

            line += 1

    # ===========================
    # GENERATE
    # ===========================

    def collect_document_data(self):

        release_name = self.release_name.get().strip()
        oem_name = self.oem.get().strip()

        packages = list(dict.fromkeys(
            list_lines(self.package_text.get("1.0", "end"))
        ))

        stories = []

        for row in self.story_rows:

            text = row["story"].get().strip()

            if not text:
                continue

            story_id, title = split_user_story(text)

            stories.append(
                {
                    "id": story_id,
                    "title": title,
                    "screenshots": [
                        shot["entry"].get().strip()
                        for shot in row["shots"]
                        if shot["entry"].get().strip()
                    ]
                }
            )

        return {

            "file_name":
            build_file_name(release_name),

            "release_name":
            release_name,

            "summary":
            self.summary.get().strip(),

            "changes":
            list_lines(self.changes_text.get("1.0", "end"))
            or build_changes(packages),

            "environment":
            self.environment.get().strip() or RELEASE_ENVIRONMENT,

            "oem":
            oem_name,

            "app_name":
            f"Catia {oem_name.upper()}" if oem_name else "",

            "release_date":
            release_date_parts(self.release_date.get()),

            "packages":
            packages,

            "download_size":
            format_download_size(
                self.download_size.get(),
                self.size_unit.get()
            ),

            "stories":
            stories
        }

    def missing_details(self, data):

        missing = []

        if not data["release_name"]:
            missing.append("Release Name")

        if not data["oem"]:
            missing.append("OEM Name")

        if not data["release_date"][0]:
            missing.append("Go Live Date")

        if not data["packages"]:
            missing.append("Impacted Packages")

        return missing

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

            not_found = [
                f"User story {number}: {path}"
                for number, story in enumerate(data["stories"], start=1)
                for path in story["screenshots"]
                if not os.path.isfile(path)
            ]

            if not confirm_missing_screenshots(not_found):
                return

            try:
                output_file = NotesGenerator().generate(data)

            except PermissionError as error:

                messagebox.showerror(
                    "Couldn't Save Release Notes",
                    f"{error.filename}\n\nis open in another program. "
                    "Close it in Word and try again."
                )

                return

            try:

                os.startfile(
                    output_file
                )

            except OSError:
                pass

            messagebox.showinfo(
                "Release Notes Created",
                f"The release notes were saved to:\n{output_file}"
            )

        except Exception as e:

            messagebox.showerror(
                "Couldn't Create Release Notes",
                str(e)
            )

    def paste_from_clipboard(self, name, entry):

        filename = os.path.join(
            TEMP_FOLDER,
            f"{name}.png"
        )

        result = self.clipboard.save_clipboard_image(filename)

        if result:

            entry.delete(0, "end")
            entry.insert(0, result)

        else:

            messagebox.showwarning(
                "No Image Found",
                "The clipboard doesn't contain an image. "
                "Copy a screenshot first, then press Ctrl+V."
            )

        # Stops the entry also pasting the clipboard as text
        return "break"
