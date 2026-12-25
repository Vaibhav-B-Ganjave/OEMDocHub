"""Deployment Plan: builds the CCB deployment plan workbook on one page.

Only the release, file name, start date and the deployment team are
asked for. The plan always starts at 8:00 AM USA EST, uses the usual
activities and durations, and the Actual time zone offsets of past
plans; anything else can be changed in the downloaded workbook.
"""

import os
import tkinter as tk

from datetime import datetime, timedelta
from tkinter import filedialog, messagebox

import customtkinter as ctk

from app.config import OUTPUT_FOLDER
from app.common.pickers import DatePicker
from app.common.theme import (
    COLOR_SURFACE,
    COLOR_BORDER,
    COLOR_INPUT_BG,
    COLOR_INPUT_BORDER,
    COLOR_TEXT,
    COLOR_MUTED,
    COLOR_PRIMARY_SOFT,
    COLOR_SUCCESS,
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
    DEFAULT_ACTIVITIES,
    START_HOUR,
    TEAM_ROWS,
    parse_duration,
    format_moment,
    format_start,
    build_schedule,
    build_file_name,
    file_name_suggestions
)


PAGE = "deployment"


class DeploymentPlanFeature(Feature):

    key = PAGE
    title = "Deployment Plan"
    icon = ICON_DEPLOY
    home_hint = "Schedule & time zones"

    def __init__(self, ui):

        super().__init__(ui)

        # What the review last showed, so it's only redrawn on a change
        self.preview_state = None

    def build(self):

        page = self.ui.make_scroll_page(PAGE)

        ctk.CTkLabel(
            page,
            text="Deployment Plan",
            font=self.ui.font_page_title,
            text_color=COLOR_TEXT,
            anchor="w"
        ).pack(fill="x", padx=4, pady=(0, 12))

        self.create_details(page)
        self.create_review(page)

        footer = ctk.CTkFrame(page, fg_color="transparent")
        footer.pack(fill="x")

        self.ui.make_primary_button(
            footer,
            "Download Excel",
            self.download_excel,
            width=220
        ).pack(side="right")

    def refresh(self):

        self.update_file_name()

        start = self.current_start()

        self.update_start_hint(start)

        self.update_preview(start, self.collect_activities())

        self.ui.nav_items[PAGE]["done"] = bool(
            self.release_name.get().strip()
            and start
            and self.responsible.get().strip()
        )

        self.ui.style_nav()

    # ===========================
    # DETAILS
    # ===========================

    def field(self, body, label, row, column):

        box = ctk.CTkFrame(body, fg_color="transparent")

        box.grid(
            row=row,
            column=column,
            sticky="ew",
            padx=(0, 18) if column == 0 else 0,
            pady=(0, 14)
        )

        self.ui.field_label(box, label)

        return box

    def create_details(self, page):

        card, body = self.ui.make_card(
            page,
            "Plan Details",
            compact=True
        )

        card.pack(fill="x", pady=(0, CARD_GAP))

        body.grid_columnconfigure(0, weight=1, uniform="plan")
        body.grid_columnconfigure(1, weight=1, uniform="plan")

        self.release_name = self.ui.make_entry(
            self.field(body, "Release Name", 0, 0),
            "e.g. TcPLM 26.12.03 Client_CAD"
        )

        self.release_name.pack(fill="x")

        # Pick a usual name, or type any; a picked one follows the release
        file_shell, self.file_name = self.make_combobox(
            self.field(body, "File Name (.xlsx)", 0, 1),
            file_name_suggestions("")
        )

        file_shell.pack(fill="x")

        self.file_name.set("")

        # Index of the picked usual name, or None once typed by hand
        self.file_format = 0

        self.file_name.bind("<Key>", self.on_file_name_typed, add="+")

        # Picked, not typed, so the date can't be misread
        self.start_date = DatePicker(
            self.field(body, "Start Date (USA EST)", 1, 0),
            self.ui
        )

        self.start_date.pack(fill="x")

        self.responsible = self.ui.make_entry(
            self.field(body, "Responsible (deployment team)", 1, 1),
            "e.g. Pradnya\\Aniruddha"
        )

        self.responsible.pack(fill="x")

        self.start_hint = ctk.CTkLabel(
            body,
            text="",
            font=self.ui.font_body,
            text_color=COLOR_MUTED,
            anchor="w",
            justify="left"
        )

        self.start_hint.grid(row=2, column=0, columnspan=2, sticky="w")

    def make_combobox(self, parent, values):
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
            state="normal",
            command=self.on_file_name_selected
        )

        self.ui.use_chevron_arrow(combobox)

        combobox.pack(fill="x", padx=2, pady=2)

        return shell, combobox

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

    def current_start(self):

        day = self.start_date.get()

        if not day:
            return None

        return datetime(day.year, day.month, day.day, START_HOUR, 0)

    def update_start_hint(self, start):

        if start:
            text, color = f"✓  {format_start(start)}", COLOR_SUCCESS

        else:
            text, color = "Pick the day the deployment starts", COLOR_MUTED

        if self.start_hint.cget("text") != text:
            self.start_hint.configure(text=text, text_color=color)

    def collect_activities(self):
        """The usual activities; the team typed in Responsible runs the
        first ones."""

        team = self.responsible.get().strip()

        return [
            {
                "name": name,
                "duration": duration,
                "minutes": parse_duration(duration),
                "starts": starts,
                "responsible": team if index in TEAM_ROWS else responsible
            }
            for index, (name, duration, starts, responsible)
            in enumerate(DEFAULT_ACTIVITIES)
        ]

    # ===========================
    # REVIEW
    # ===========================

    def create_review(self, page):

        card, body = self.ui.make_card(
            page,
            "Review",
            "Start and end of each activity in each time zone, as it will "
            "appear in the Excel file",
            compact=True
        )

        card.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        self.preview = ctk.CTkFrame(body, fg_color="transparent")
        self.preview.pack(fill="x")

        # The table scrolls sideways when the window is too narrow for it
        self.table_view = tk.Canvas(
            body,
            height=1,
            bg=COLOR_SURFACE,
            highlightthickness=0,
            borderwidth=0
        )

        self.table_scroll = ctk.CTkScrollbar(
            body,
            orientation="horizontal",
            command=self.table_view.xview
        )

        self.table_view.configure(xscrollcommand=self.table_scroll.set)

        self.table_view.bind("<Configure>", lambda e: self.fit_table())

        self.table = None

    def update_preview(self, start, activities):

        if start:

            rows = []

            for activity, (begin, end) in zip(
                activities,
                build_schedule(start, activities)
            ):

                cells = [activity["name"], activity["duration"]]

                for zone, _ in ZONES:

                    shift = timedelta(hours=EXCEL_OFFSETS[zone])

                    cells += [
                        format_moment(begin + shift),
                        format_moment(end + shift)
                    ]

                rows.append(cells + [activity["responsible"]])

            state = ("table", tuple(map(tuple, rows)))

        else:
            state = ("message", "Pick the start date to see the plan.")

        if state == self.preview_state:
            return

        self.preview_state = state

        for child in self.preview.winfo_children():
            child.destroy()

        if self.table:

            self.table.destroy()
            self.table = None

        if state[0] == "message":

            self.table_view.pack_forget()
            self.table_scroll.pack_forget()

            self.preview.pack(fill="x")

            ctk.CTkLabel(
                self.preview,
                text=state[1],
                font=self.ui.font_body,
                text_color=COLOR_MUTED,
                anchor="w"
            ).pack(fill="x")

            return

        # The message's box would leave an empty gap above the table
        self.preview.pack_forget()

        self.table_view.pack(fill="x")

        self.draw_preview_table(state[1])

    def draw_preview_table(self, rows):

        # A plain frame fills exactly its size, so the border colour
        # behind the cells shows on every edge
        table = tk.Frame(
            self.table_view,
            bg=COLOR_BORDER,
            borderwidth=0,
            highlightthickness=0
        )

        self.table = table

        self.table_window = self.table_view.create_window(
            0, 0, window=table, anchor="nw"
        )

        table.bind("<Configure>", lambda e: self.fit_table())

        def side_scroll(event):

            self.table_view.xview_scroll(-1 if event.delta > 0 else 1,
                                         "units")

        columns = 2 + 2 * len(ZONES) + 1

        # Two heading lines, then one per activity
        last_row = len(rows) + 1

        # Activity and Responsible take what their text needs; the time
        # columns share the rest equally
        for column in range(2, columns - 1):
            table.grid_columnconfigure(column, weight=1, uniform="times")

        def cell(text, row, column, bold=False, fill=COLOR_SURFACE,
                 color=COLOR_TEXT, span=1, anchor="w", height=32):

            label = ctk.CTkLabel(
                table,
                text=text,
                font=self.ui.font_label if bold else self.ui.font_small,
                text_color=color,
                fg_color=fill,
                corner_radius=0,
                anchor=anchor,
                padx=10,
                height=height
            )

            label.grid(
                row=row,
                column=column,
                columnspan=span,
                sticky="nsew",
                # 1px gaps show the border colour behind as lines, and the
                # outer cells leave one on every edge to frame the table
                padx=(1, 1 if column + span == columns else 0),
                pady=(1, 1 if row == last_row else 0)
            )

            # Shift + wheel scrolls sideways
            label.bind("<Shift-MouseWheel>", side_scroll)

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
                    anchor="w" if column in (0, columns - 1) else "center"
                )

    def fit_table(self):
        """Stretches the table to the card when it fits; otherwise keeps
        its own width and shows the scrollbar."""

        if not self.table:
            return

        view = self.table_view
        needed = self.table.winfo_reqwidth()
        width = max(view.winfo_width(), needed)

        view.itemconfigure(self.table_window, width=width,
                           height=self.table.winfo_reqheight())

        if int(view.cget("height")) != self.table.winfo_reqheight():
            view.configure(height=self.table.winfo_reqheight())

        view.configure(scrollregion=(0, 0, width,
                                     self.table.winfo_reqheight()))

        too_wide = needed > view.winfo_width() > 1

        if too_wide and not self.table_scroll.winfo_manager():
            self.table_scroll.pack(fill="x", pady=(6, 0), after=view)

        elif not too_wide and self.table_scroll.winfo_manager():

            self.table_scroll.pack_forget()
            view.xview_moveto(0)

    # ===========================
    # DOWNLOAD
    # ===========================

    def collect_document_data(self):

        return {
            "release_name": self.release_name.get().strip(),
            "file_name": self.current_file_name(),
            "start": self.current_start(),
            "offsets": dict(EXCEL_OFFSETS),
            "activities": self.collect_activities()
        }

    def missing_details(self, data):

        missing = []

        if not data["release_name"]:
            missing.append("Release Name")

        if not data["start"]:
            missing.append("Start Date")

        if not self.responsible.get().strip():
            missing.append("Responsible")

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
