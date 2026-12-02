"""Deployment Plan: builds the CCB deployment plan workbook in two steps.

Every activity's times follow from the plan start and the activities
before it, and are shown in each time zone as you type.
"""

import os

from datetime import datetime, timedelta
from tkinter import filedialog, messagebox

import customtkinter as ctk

from app.config import OUTPUT_FOLDER
from app.common.pickers import DatePicker, TimePicker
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
    COLOR_ERROR,
    ICON_DEPLOY,
    CARD_GAP
)
from app.features.base import Feature
from app.features.deployment_plan.plan_generator import (
    PlanGenerator,
    safe_file_name
)
from app.features.deployment_plan.plan_helpers import (
    ZONES,
    EXCEL_OFFSETS,
    WINTER_OFFSETS,
    SUMMER_OFFSETS,
    DEFAULT_ACTIVITIES,
    parse_duration,
    parse_offset,
    format_hours,
    format_moment,
    format_start,
    season_note,
    build_schedule,
    build_file_name,
    file_name_suggestions
)


STEPS = [
    ("deployment_details", "Plan Details"),
    ("deployment_activities", "Activities")
]

# The Actual offsets of past plans
SEASON_DEFAULT = "Default"
SEASON_WINTER = "Winter"
SEASON_SUMMER = "Summer"
SEASON_CUSTOM = "Custom"

# Time Zones table: option, its offsets (None: typed) and when it applies
OFFSET_COLUMNS = [
    (SEASON_DEFAULT, EXCEL_OFFSETS, "Actual column of past plans"),
    (SEASON_WINTER, WINTER_OFFSETS, "Standard time"),
    (SEASON_SUMMER, SUMMER_OFFSETS, "Daylight saving time"),
    (SEASON_CUSTOM, None, "Type your own hours")
]

PLAN_START = "Plan start"




class DeploymentPlanFeature(Feature):

    key = "deployment"
    title = "Deployment Plan"
    icon = ICON_DEPLOY
    steps = STEPS
    home_hint = "Schedule & time zones"

    def __init__(self, ui):

        super().__init__(ui)

        self.activity_rows = []

        # Option in use in the Time Zones table
        self.season = SEASON_DEFAULT

        # Custom column entries, by zone
        self.custom_entries = {}

        # What the preview last showed, so it's only redrawn on a change
        self.preview_state = None

    def build(self):

        self.create_details_page()
        self.create_activities_page()

    def refresh(self):

        start = self.current_start()

        self.update_start_hint(start)

        self.style_time_zones()

        activities = self.collect_activities()

        valid = [a for a in activities if a["minutes"] is not None]

        self.activity_chip.configure(
            text=f"  {len(valid)} activit{'ies' if len(valid) != 1 else 'y'}  "
        )

        self.update_preview(start, self.current_offsets(), activities)

        self.ui.nav_items["deployment_details"]["done"] = bool(
            self.release_name.get().strip()
            and start
            and self.current_offsets()
        )

        self.ui.nav_items["deployment_activities"]["done"] = bool(
            valid and len(valid) == len(activities)
        )

        self.ui.style_nav()

    # ===========================
    # SHARED BUILDERS
    # ===========================

    def labeled_entry(self, parent, label, placeholder, row, column):

        box = ctk.CTkFrame(parent, fg_color="transparent")

        box.grid(
            row=row,
            column=column,
            sticky="ew",
            padx=(0, 18) if column == 0 else 0,
            pady=(0, 14)
        )

        self.ui.field_label(box, label)

        entry = self.ui.make_entry(box, placeholder)
        entry.pack(fill="x")

        return entry

    def make_combobox(self, parent, values, width=140, command=None,
                      editable=False):
        """(shell, combobox); the caller places the shell."""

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
            state="normal" if editable else "readonly",
            command=command
        )

        self.ui.use_chevron_arrow(combobox)

        combobox.pack(fill="x", padx=2, pady=2)

        return shell, combobox

    # ===========================
    # STEP 1 - PLAN DETAILS
    # ===========================

    def create_details_page(self):

        page = self.ui.make_page(
            "deployment_details",
            1,
            "Plan Details",
            STEPS
        )

        card, body = self.ui.make_card(
            page,
            "Deployment Window",
            "Times are entered in USA EST; the other time zones follow"
        )

        card.pack(fill="x", pady=(0, CARD_GAP))

        body.grid_columnconfigure(0, weight=1, uniform="plan")
        body.grid_columnconfigure(1, weight=1, uniform="plan")

        self.release_name = self.labeled_entry(
            body,
            "Release Name",
            "e.g. TcPLM 26.12.03 Client_CAD",
            row=0,
            column=0
        )

        # File name: pick a usual one from the list, or type any name.
        # A picked one follows the release name as it's typed.
        file_box = ctk.CTkFrame(body, fg_color="transparent")
        file_box.grid(row=0, column=1, sticky="ew", pady=(0, 14))

        self.ui.field_label(file_box, "File Name (.xlsx)")

        file_shell, self.file_name = self.make_combobox(
            file_box,
            file_name_suggestions(""),
            command=self.on_file_name_selected,
            editable=True
        )

        file_shell.pack(fill="x")

        self.file_name.set("")

        # Index of the picked usual name, or None once typed by hand
        self.file_format = 0

        self.file_name.bind("<Key>", self.on_file_name_typed, add="+")

        # Picked, not typed, so the date and time can't be misread

        date_box = ctk.CTkFrame(body, fg_color="transparent")
        date_box.grid(row=1, column=0, sticky="ew", padx=(0, 18),
                      pady=(0, 14))

        self.ui.field_label(date_box, "Start Date (USA EST)")

        self.start_date = DatePicker(date_box, self.ui)
        self.start_date.pack(fill="x")

        time_box = ctk.CTkFrame(body, fg_color="transparent")
        time_box.grid(row=1, column=1, sticky="ew", pady=(0, 14))

        self.ui.field_label(time_box, "Start Time (USA EST)")

        self.start_time = TimePicker(time_box, self.ui, hour=8, minute=0)
        self.start_time.pack(fill="x")

        self.start_hint = ctk.CTkLabel(
            body,
            text="",
            font=self.ui.font_body,
            text_color=COLOR_MUTED,
            anchor="w",
            justify="left"
        )

        self.start_hint.grid(row=2, column=0, columnspan=2, sticky="w")

        self.create_time_zones_card(page)

        self.ui.make_page_footer(
            page,
            next_key="deployment_activities"
        )

    # ===========================
    # TIME ZONES
    # ===========================

    def create_time_zones_card(self, page):
        """One table of the offset options; clicking a column uses it.
        Custom's column takes typed values."""

        card, body = self.ui.make_card(
            page,
            "Time Zones",
            "Hours ahead of USA EST. Click a column to use it; Default is "
            "the Actual column of past plans"
        )

        card.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        table = ctk.CTkFrame(body, fg_color=COLOR_BORDER, corner_radius=8)
        table.pack(fill="x")

        table.grid_columnconfigure(0, weight=2, uniform="zones")

        for column in range(1, len(OFFSET_COLUMNS) + 1):
            table.grid_columnconfigure(column, weight=3, uniform="zones")

        # season -> [(cell, text colour, is heading)], restyled when picked
        self.zone_cells = {}

        def place(widget, row, column):

            widget.grid(
                row=row,
                column=column,
                sticky="nsew",
                padx=(0 if column == 0 else 1, 0),
                pady=(0 if row == 0 else 1, 0)
            )

        def cell(text, row, column, font, color=COLOR_TEXT, season=None,
                 anchor="center", height=40):

            label = ctk.CTkLabel(
                table,
                text=text,
                font=font,
                text_color=color,
                fg_color=COLOR_SURFACE,
                corner_radius=0,
                anchor=anchor,
                height=height
            )

            place(label, row, column)

            if season:

                label.configure(cursor="hand2")

                label.bind(
                    "<Button-1>",
                    lambda e, s=season: self.use_season(s)
                )

                self.zone_cells.setdefault(season, []).append(
                    (label, color, row == 0)
                )

            return label

        cell("  Time zone", 0, 0, self.ui.font_label, anchor="w",
             height=54).configure(fg_color=COLOR_INPUT_BG)

        for row, (zone, title) in enumerate(ZONES, start=1):

            cell("  " + " ".join(title.split()), row, 0, self.ui.font_label,
                 anchor="w")

        for column, (season, offsets, when) in enumerate(
            OFFSET_COLUMNS,
            start=1
        ):

            cell(f"{season}\n{when}", 0, column, self.ui.font_label,
                 season=season, height=54)

            for row, (zone, _) in enumerate(ZONES, start=1):

                if zone == "EST":

                    # The plan's own clock: always 0
                    cell("0:00  (base)", row, column, self.ui.font_body,
                         color=COLOR_MUTED, season=season)

                elif offsets is None:

                    self.custom_entries[zone] = self.custom_cell(
                        table, place, row, column, zone
                    )

                else:

                    cell(f"+{format_hours(offsets[zone])}", row, column,
                         self.ui.font_body, season=season)

        ctk.CTkLabel(
            body,
            text="Late March and late October to early November: the US and "
                 "Europe change clocks on different dates, so Europe is then "
                 "5 hours ahead. Use Custom for those dates.",
            font=self.ui.font_small,
            text_color=COLOR_MUTED,
            anchor="w",
            justify="left",
            wraplength=900
        ).pack(fill="x", pady=(10, 0))

        self.styled_season = None

        self.style_time_zones()

    def custom_cell(self, table, place, row, column, zone):
        """A table cell with an entry for a Custom offset."""

        frame = ctk.CTkFrame(
            table,
            height=40,
            fg_color=COLOR_SURFACE,
            corner_radius=0
        )

        place(frame, row, column)

        entry = ctk.CTkEntry(
            frame,
            width=90,
            height=30,
            corner_radius=6,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_SURFACE,
            text_color=COLOR_TEXT,
            justify="center",
            font=self.ui.font_body
        )

        entry.place(relx=0.5, rely=0.5, anchor="center")

        # Starts from Default, so only what differs needs typing. Shown
        # as h:mm like the other columns; 9:30 and 9.5 are both read
        entry.insert(0, format_hours(EXCEL_OFFSETS[zone]))

        # Clicking into it uses Custom
        entry.bind(
            "<FocusIn>",
            lambda e: self.use_season(SEASON_CUSTOM),
            add="+"
        )

        frame.configure(cursor="hand2")
        frame.bind("<Button-1>", lambda e: entry.focus_set())

        self.zone_cells.setdefault(SEASON_CUSTOM, []).append(
            (frame, COLOR_TEXT, False)
        )

        return entry

    def use_season(self, season):

        self.season = season

        self.style_time_zones()

        # Leaves a Custom entry when another column is picked
        custom = [entry._entry for entry in self.custom_entries.values()]

        if season != SEASON_CUSTOM and self.ui.root.focus_get() in custom:
            self.ui.root.focus_set()

    def style_time_zones(self):
        """Highlights the column of the option in use."""

        if self.season == self.styled_season:
            return

        self.styled_season = self.season

        for season, cells in self.zone_cells.items():

            picked = season == self.season

            for widget, color, heading in cells:

                widget.configure(
                    fg_color=(
                        COLOR_PRIMARY if picked and heading
                        else COLOR_PRIMARY_SOFT if picked
                        else COLOR_INPUT_BG if heading
                        else COLOR_SURFACE
                    )
                )

                if isinstance(widget, ctk.CTkLabel):

                    widget.configure(
                        text_color="white" if picked and heading else color
                    )

    def current_start(self):

        day = self.start_date.get()

        if not day:
            return None

        hour, minute = self.start_time.get()

        return datetime(day.year, day.month, day.day, hour, minute)

    def current_offsets(self):
        """{zone: hours}, or None while a Custom one can't be read."""

        for season, offsets, _ in OFFSET_COLUMNS:

            if season == self.season and offsets:
                return dict(offsets)

        offsets = {"EST": 0}

        for zone, entry in self.custom_entries.items():

            hours = parse_offset(entry.get())

            if hours is None:
                return None

            offsets[zone] = hours

        return offsets

    def update_file_name(self):

        suggestions = file_name_suggestions(self.release_name.get().strip())

        if list(self.file_name.cget("values")) != suggestions:
            self.file_name.configure(values=suggestions)

        if self.file_format is not None:

            name = (
                suggestions[self.file_format]
                if self.release_name.get().strip()
                else ""
            )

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

        return name or build_file_name(self.release_name.get().strip())

    def update_start_hint(self, start):

        self.update_file_name()

        if start:

            text = f"✓  {format_start(start)}\n{season_note(start)}"
            color = COLOR_SUCCESS

        else:

            text = "Pick the day the deployment starts, in USA EST"
            color = COLOR_MUTED

        if self.start_hint.cget("text") != text:
            self.start_hint.configure(text=text, text_color=color)

    # ===========================
    # STEP 2 - ACTIVITIES
    # ===========================

    def create_activities_page(self):

        page = self.ui.make_page(
            "deployment_activities",
            2,
            "Activities",
            STEPS
        )

        card, body, self.activity_chip = self.ui.make_card(
            page,
            "Activities",
            chip="  0 activities  ",
            compact=True
        )

        card.pack(fill="x", pady=(0, CARD_GAP))

        self.activity_grid = ctk.CTkFrame(body, fg_color="transparent")
        self.activity_grid.pack(fill="x")

        self.activity_grid.grid_columnconfigure(1, weight=3)
        self.activity_grid.grid_columnconfigure(4, weight=2)

        for column, heading in (
            (1, "Activity"),
            (2, "Duration (h:mm)"),
            (3, "Starts"),
            (4, "Responsible")
        ):

            ctk.CTkLabel(
                self.activity_grid,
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

        for name, duration, starts, responsible in DEFAULT_ACTIVITIES:

            row = self.add_activity_row(layout=False)

            row["name"].insert(0, name)
            row["duration"].insert(0, duration)

            if responsible:
                row["responsible"].insert(0, responsible)

            row["starts_on"] = (
                starts
                if starts == "start"
                else (starts[0], self.activity_rows[starts[1]])
            )

        self.layout_activity_rows()

        self.ui.make_secondary_button(
            body,
            "+  Add Activity",
            self.add_activity_row,
            width=170
        ).pack(anchor="w", pady=(12, 0))

        # Live preview of the plan in every time zone

        card, body = self.ui.make_card(
            page,
            "Schedule Preview",
            "Start and end of each activity in each time zone, as it will "
            "appear in the Excel file"
        )

        card.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        self.preview = ctk.CTkFrame(body, fg_color="transparent")
        self.preview.pack(fill="x")

        footer = ctk.CTkFrame(page, fg_color="transparent")
        footer.pack(fill="x")

        self.ui.make_secondary_button(
            footer,
            "←  Back",
            lambda: self.ui.show_page("deployment_details")
        ).pack(side="left")

        self.ui.make_primary_button(
            footer,
            "Download Excel",
            self.download_excel,
            width=220
        ).pack(side="right")

    def add_activity_row(self, layout=True):

        grid = self.activity_grid

        badge = ctk.CTkLabel(
            grid,
            text="",
            width=30,
            height=30,
            corner_radius=8,
            fg_color=COLOR_PRIMARY_SOFT,
            text_color=COLOR_PRIMARY,
            font=self.ui.font_badge
        )

        duration = self.ui.make_entry(grid, "e.g. 1:00")
        duration.configure(width=120)

        row = {
            "badge": badge,
            "name": self.ui.make_entry(grid, "e.g. QA validation"),
            "duration": duration,
            "responsible": self.ui.make_entry(grid, "e.g. QA team"),
            # A new activity runs after the last one
            "starts_on": (
                ("after", self.activity_rows[-1])
                if self.activity_rows
                else "start"
            )
        }

        row["starts_shell"], row["starts"] = self.make_combobox(
            grid,
            [PLAN_START],
            width=150,
            command=lambda value, r=row: self.on_starts_selected(r, value)
        )

        row["remove"] = ctk.CTkButton(
            grid,
            text="✕",
            width=42,
            height=42,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_SURFACE,
            hover_color=COLOR_INPUT_BG,
            text_color=COLOR_ERROR,
            font=self.ui.font_button,
            command=lambda r=row: self.remove_activity_row(r)
        )

        self.activity_rows.append(row)

        if layout:

            self.layout_activity_rows()

            row["name"].focus_set()

        return row

    def remove_activity_row(self, row):

        if len(self.activity_rows) == 1:

            for field in ("name", "duration", "responsible"):
                row[field].delete(0, "end")

            return

        index = self.activity_rows.index(row)

        # Activities that followed this one now follow what it followed
        for other in self.activity_rows:

            if other["starts_on"] != "start" \
                    and other["starts_on"][1] is row:

                other["starts_on"] = (
                    "start"
                    if row["starts_on"] == "start"
                    else (other["starts_on"][0], row["starts_on"][1])
                )

        for widget in ("badge", "name", "duration", "starts_shell",
                       "responsible", "remove"):
            row[widget].destroy()

        self.activity_rows.remove(row)

        # The first activity always starts with the plan
        if index == 0:
            self.activity_rows[0]["starts_on"] = "start"

        self.layout_activity_rows()

    def starts_label(self, starts_on):

        if starts_on == "start":
            return PLAN_START

        kind, other = starts_on

        number = self.activity_rows.index(other) + 1

        return f"{'After' if kind == 'after' else 'With'} row {number}"

    def on_starts_selected(self, row, value):

        if value == PLAN_START:

            row["starts_on"] = "start"

            return

        kind, _, number = value.split()

        row["starts_on"] = (
            "after" if kind == "After" else "with",
            self.activity_rows[int(number) - 1]
        )

    def layout_activity_rows(self):

        for number, row in enumerate(self.activity_rows, start=1):

            line = number

            row["badge"].configure(text=str(number))

            # Any earlier activity: after it ends, or alongside it
            options = [PLAN_START]

            for earlier in range(number - 1, 0, -1):
                options += [f"After row {earlier}", f"With row {earlier}"]

            row["starts"].configure(values=options)
            row["starts"].set(self.starts_label(row["starts_on"]))

            row["badge"].grid(row=line, column=0, padx=(0, 12), pady=6)
            row["name"].grid(row=line, column=1, sticky="ew", pady=6)
            row["duration"].grid(row=line, column=2, padx=(10, 0), pady=6)
            row["starts_shell"].grid(row=line, column=3, padx=(10, 0), pady=6)
            row["responsible"].grid(row=line, column=4, sticky="ew",
                                    padx=(10, 0), pady=6)
            row["remove"].grid(row=line, column=5, padx=(10, 0), pady=6)

    def collect_activities(self):
        """Every filled-in row; minutes is None when unreadable."""

        activities = []

        # Row object -> index among the kept activities
        kept = {}

        for row in self.activity_rows:

            name = row["name"].get().strip()
            duration = row["duration"].get().strip()
            responsible = row["responsible"].get().strip()

            if not (name or duration or responsible):
                continue

            starts_on = row["starts_on"]

            if starts_on != "start":

                kind, other = starts_on

                # An empty row it followed is skipped; follow the last kept
                # activity instead
                starts_on = (
                    (kind, kept[id(other)])
                    if id(other) in kept
                    else ("after", len(activities) - 1)
                    if activities
                    else "start"
                )

            kept[id(row)] = len(activities)

            activities.append(
                {
                    "name": name,
                    "duration": duration,
                    "minutes": parse_duration(duration),
                    "starts": starts_on,
                    "responsible": responsible
                }
            )

        return activities

    # ===========================
    # PREVIEW
    # ===========================

    def update_preview(self, start, offsets, activities):

        if start and offsets and activities and all(
            a["minutes"] is not None for a in activities
        ):

            times = build_schedule(start, activities)

            rows = []

            for activity, (begin, end) in zip(activities, times):

                cells = [activity["name"], activity["duration"]]

                for zone, _ in ZONES:

                    shift = timedelta(hours=offsets[zone])

                    cells += [
                        format_moment(begin + shift),
                        format_moment(end + shift)
                    ]

                rows.append(cells + [activity["responsible"]])

            state = ("table", tuple(map(tuple, rows)))

        elif not start:
            state = ("message", "Pick the start date on Plan Details "
                                "to see the schedule.")

        elif not offsets:
            state = ("message", "Check the time zone offsets on "
                                "Plan Details; one of them can't be read.")

        elif not activities:
            state = ("message", "Add an activity to see the schedule.")

        else:

            bad = next(a for a in activities if a["minutes"] is None)

            state = ("message",
                     f"\"{bad['duration']}\" isn't a duration"
                     f"{' for ' + bad['name'] if bad['name'] else ''}. "
                     "Use h:mm, e.g. 0:30 or 4:00.")

        if state == self.preview_state:
            return

        self.preview_state = state

        for child in self.preview.winfo_children():
            child.destroy()

        if state[0] == "message":

            ctk.CTkLabel(
                self.preview,
                text=state[1],
                font=self.ui.font_body,
                text_color=COLOR_MUTED,
                anchor="w"
            ).pack(fill="x")

            return

        self.draw_preview_table(state[1])

    def draw_preview_table(self, rows):

        table = ctk.CTkFrame(
            self.preview,
            fg_color=COLOR_BORDER,
            corner_radius=8
        )

        table.pack(fill="x")

        columns = 2 + 2 * len(ZONES) + 1

        table.grid_columnconfigure(0, weight=3)
        table.grid_columnconfigure(columns - 1, weight=2)

        def cell(text, row, column, bold=False, fill=COLOR_SURFACE,
                 color=COLOR_TEXT, span=1, anchor="w"):

            ctk.CTkLabel(
                table,
                text=text,
                font=self.ui.font_label if bold else self.ui.font_small,
                text_color=color,
                fg_color=fill,
                corner_radius=0,
                anchor=anchor,
                height=28
            ).grid(
                row=row,
                column=column,
                columnspan=span,
                sticky="nsew",
                padx=(0 if column == 0 else 1, 0),
                pady=(0 if row == 0 else 1, 0),
                ipadx=8
            )

        # Two heading lines: the zones, then start / end under each

        cell("Activity", 0, 0, bold=True, fill=COLOR_PRIMARY_SOFT)
        cell("Time", 0, 1, bold=True, fill=COLOR_PRIMARY_SOFT,
             anchor="center")

        for index, (_, title) in enumerate(ZONES):

            cell(" ".join(title.split()), 0, 2 + index * 2, bold=True,
                 fill=COLOR_PRIMARY_SOFT, span=2, anchor="center")

        cell("Responsible", 0, columns - 1, bold=True,
             fill=COLOR_PRIMARY_SOFT)

        for column in range(columns):

            if 2 <= column < columns - 1:

                cell("Start" if column % 2 == 0 else "End", 1, column,
                     color=COLOR_MUTED, fill=COLOR_INPUT_BG, anchor="center")

            else:
                cell("", 1, column, fill=COLOR_INPUT_BG)

        for number, values in enumerate(rows, start=2):

            for column, text in enumerate(values):

                cell(
                    text,
                    number,
                    column,
                    anchor="center" if column == 1 else "w"
                )

    # ===========================
    # DOWNLOAD
    # ===========================

    def collect_document_data(self):

        release_name = self.release_name.get().strip()

        return {
            "release_name": release_name,
            "file_name": self.current_file_name(),
            "start": self.current_start(),
            "offsets": self.current_offsets(),
            "activities": self.collect_activities()
        }

    def missing_details(self, data):

        missing = []

        if not data["release_name"]:
            missing.append("Release Name")

        if not data["start"]:
            missing.append("Start Date")

        if not data["offsets"]:
            missing.append("Time zone offsets (hours ahead of EST)")

        if not data["activities"]:
            missing.append("At least one activity")

        for number, activity in enumerate(data["activities"], start=1):

            if not activity["name"]:
                missing.append(f"Name of activity {number}")

            if activity["minutes"] is None:
                missing.append(
                    f"Duration of activity {number} as h:mm, e.g. 0:30"
                )

        return missing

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
            title="Save Deployment Plan",
            initialdir=OUTPUT_FOLDER,
            initialfile=safe_file_name(data["file_name"]) + ".xlsx",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")]
        )

        if not output_file:
            return

        try:

            output_file = PlanGenerator().generate(data, output_file)

        except PermissionError:

            messagebox.showerror(
                "Couldn't Save Deployment Plan",
                f"{output_file}\n\nis open in another program. Close it in "
                "Excel and try again."
            )

            return

        except Exception as e:

            messagebox.showerror(
                "Couldn't Create Deployment Plan",
                str(e)
            )

            return

        if messagebox.askyesno(
            "Deployment Plan Created",
            f"The deployment plan was saved to:\n{output_file}\n\n"
            "Open it now?"
        ):

            try:
                os.startfile(output_file)

            except OSError:
                pass
