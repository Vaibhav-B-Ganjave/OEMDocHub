"""Deployment Dashboard: how a predeployment is going, from the scheduler
response report and the user list.

Shows the success rate against the total machines, responses and
machines deployed per day, each city's progress and every user's status.
"""

import os
import tkinter as tk

from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

from app.config import OUTPUT_FOLDER
from app.common.theme import (
    COLOR_BORDER,
    COLOR_ERROR,
    COLOR_INPUT_BG,
    COLOR_INPUT_BORDER,
    COLOR_MUTED,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT,
    COLOR_SUCCESS,
    COLOR_SURFACE,
    COLOR_TEXT,
    CARD_GAP,
    FONT_FAMILY,
    ICON_DASHBOARD
)
from app.features.base import Feature
from app.features.deployment_dashboard import dashboard_data as data
from app.features.deployment_dashboard.charts import (
    COLOR_NO_OUTPUT,
    COLOR_PENDING,
    CityBars,
    ProgressChart,
    ResponsesChart
)


PAGE = "deployment_dashboard"

ALL_CITIES = "All cities"
ALL_STATUSES = "All statuses"
STATUSES = [ALL_STATUSES, "Success", "Failed", "Pending"]

COLOR_WARN_BG = "#FFF6E0"
COLOR_WARN_TEXT = "#7A5200"

# Rows shown at once in the long tables before they scroll
TABLE_ROWS = 12


class DeploymentDashboardFeature(Feature):

    key = PAGE
    title = "Deployment Dashboard"
    icon = ICON_DASHBOARD
    home_hint = "Success by date & city"

    def __init__(self, ui):

        super().__init__(ui)

        self.clean = None
        self.result = None

        self.total_timer = None

    def build(self):

        page = self.ui.make_scroll_page(PAGE)

        self.scale = page._get_widget_scaling()

        self.setup_table_style()

        head = ctk.CTkFrame(page, fg_color="transparent")
        head.pack(fill="x", padx=4, pady=(0, 12))

        ctk.CTkLabel(
            head,
            text="Deployment Dashboard",
            font=self.ui.font_page_title,
            text_color=COLOR_TEXT,
            anchor="w"
        ).pack(fill="x")

        self.subtitle = ctk.CTkLabel(
            head,
            text="",
            font=self.ui.font_body,
            text_color=COLOR_MUTED,
            anchor="w"
        )

        self.subtitle.pack(fill="x")

        self.create_inputs(page)
        self.create_tiles(page)
        self.create_charts(page)
        self.create_tables(page)

        # The workbooks chosen last time
        self.total.insert(0, str(data.read_settings().get("total", "")))

        self.ui.root.after(300, self.reload)

    def refresh(self):

        self.ui.nav_items[PAGE]["done"] = bool(
            self.result and not self.result.get("empty")
        )

        self.ui.style_nav()

    # ===========================
    # SHARED BUILDERS
    # ===========================

    def px(self, value):

        return round(value * self.scale)

    def font(self, size, bold=False):

        return (FONT_FAMILY, -self.px(size), "bold" if bold else "normal")

    def setup_table_style(self):
        """Flat tables with a tinted heading row, like Document Finder's."""

        style = ttk.Style()

        try:
            style.theme_use("clam")

        except tk.TclError:
            pass

        style.configure(
            "Dash.Treeview",
            background=COLOR_SURFACE,
            fieldbackground=COLOR_SURFACE,
            foreground=COLOR_TEXT,
            rowheight=self.px(30),
            borderwidth=0,
            relief="flat",
            font=self.font(13)
        )

        style.layout("Dash.Treeview", [
            ("Treeview.treearea", {"sticky": "nswe"})
        ])

        style.configure(
            "Dash.Treeview.Heading",
            background=COLOR_INPUT_BG,
            foreground=COLOR_MUTED,
            font=self.font(12, bold=True),
            relief="flat",
            borderwidth=0,
            lightcolor=COLOR_INPUT_BG,
            darkcolor=COLOR_BORDER,
            bordercolor=COLOR_BORDER,
            padding=(self.px(8), self.px(7))
        )

        style.map(
            "Dash.Treeview.Heading",
            background=[("active", COLOR_PRIMARY_SOFT)],
            relief=[("pressed", "flat")]
        )

        style.map(
            "Dash.Treeview",
            background=[("selected", COLOR_PRIMARY_SOFT)],
            foreground=[("selected", COLOR_TEXT)]
        )

    def make_table(self, parent, columns, rows=TABLE_ROWS):
        """A table in a bordered box, with a scrollbar when it's long.
        columns: (heading, width, anchor, stretch)."""

        box = ctk.CTkFrame(
            parent,
            fg_color=COLOR_SURFACE,
            border_color=COLOR_BORDER,
            border_width=1,
            corner_radius=8
        )

        table = ttk.Treeview(
            box,
            columns=[str(i) for i in range(len(columns))],
            show="headings",
            height=rows,
            style="Dash.Treeview",
            selectmode="browse"
        )

        for index, (heading, width, anchor, stretch) in enumerate(columns):

            table.heading(str(index), text=heading, anchor=anchor)

            table.column(
                str(index),
                width=self.px(width),
                minwidth=self.px(60),
                anchor=anchor,
                stretch=stretch
            )

        table.tag_configure("total", font=self.font(13, bold=True))
        table.tag_configure("Success", foreground=COLOR_SUCCESS)
        table.tag_configure("Failed", foreground=COLOR_ERROR)
        table.tag_configure("Pending", foreground=COLOR_MUTED)

        scroll = ctk.CTkScrollbar(box, command=table.yview)

        table.configure(yscrollcommand=lambda first, last: self.fit_scroll(
            scroll, first, last
        ))

        table.pack(side="left", fill="both", expand=True, padx=1, pady=1)

        table.scroll = scroll

        # The page scrolls with the wheel; the table only when it can
        table.bind("<MouseWheel>", lambda e: self.wheel(table, e))

        return box, table

    @staticmethod
    def fit_scroll(scroll, first, last):
        """Shows the table's scrollbar only when it has more rows."""

        scroll.set(first, last)

        needed = float(first) > 0 or float(last) < 1

        if needed and not scroll.winfo_manager():
            scroll.pack(side="right", fill="y", padx=(0, 2), pady=2)

        elif not needed and scroll.winfo_manager():
            scroll.pack_forget()

    @staticmethod
    def wheel(table, event):

        if not table.scroll.winfo_manager():
            return None

        table.yview_scroll(-1 if event.delta > 0 else 1, "units")

        return "break"

    def fill_table(self, table, rows, height=None):

        table.delete(*table.get_children())

        for values, tags in rows:
            table.insert("", "end", values=values, tags=tags)

        if height is not None:
            table.configure(height=max(1, min(len(rows), height)))

    def legend(self, parent, items):

        row = ctk.CTkFrame(parent, fg_color="transparent")

        for text, color in items:

            ctk.CTkFrame(
                row, width=10, height=10, corner_radius=2, fg_color=color
            ).pack(side="left", padx=(0, 6))

            ctk.CTkLabel(
                row, text=text, font=self.ui.font_small,
                text_color=COLOR_MUTED
            ).pack(side="left", padx=(0, 16))

        return row

    # ===========================
    # INPUT FILES
    # ===========================

    def create_inputs(self, page):

        card, body = self.ui.make_card(
            page,
            "Input Files",
            "Excel workbooks: first sheet, first row holds the headings",
            compact=True
        )

        card.pack(fill="x", pady=(0, CARD_GAP))

        for column, weight in enumerate((3, 3, 2)):
            body.grid_columnconfigure(column, weight=weight, uniform="inputs")

        self.file_labels = {}

        for column, (kind, label) in enumerate((
            ("report", "Scheduler Response Report"),
            ("users", "User List")
        )):

            box = ctk.CTkFrame(body, fg_color="transparent")
            box.grid(row=0, column=column, sticky="ew", padx=(0, 18))

            self.ui.field_label(box, label)

            line = ctk.CTkFrame(box, fg_color="transparent")
            line.pack(fill="x")

            browse = self.ui.make_primary_button(
                line,
                "Browse...",
                lambda k=kind: self.choose_file(k),
                width=120
            )

            # The user list is the second choice: an outlined button
            if kind == "users":
                browse.configure(
                    fg_color=COLOR_SURFACE,
                    hover_color=COLOR_PRIMARY_SOFT,
                    text_color=COLOR_PRIMARY,
                    border_width=1,
                    border_color=COLOR_PRIMARY
                )

            browse.pack(side="left")

            self.file_labels[kind] = ctk.CTkLabel(
                line,
                text="No file chosen",
                font=self.ui.font_small,
                text_color=COLOR_MUTED,
                anchor="w"
            )

            self.file_labels[kind].pack(side="left", fill="x", expand=True,
                                        padx=(12, 0))

        box = ctk.CTkFrame(body, fg_color="transparent")
        box.grid(row=0, column=2, sticky="ew")

        self.ui.field_label(box, "Total Machines")

        self.total = self.ui.make_entry(box, "e.g. 120")
        self.total.pack(fill="x")

        self.total.bind("<KeyRelease>", lambda e: self.total_changed())

        # Warnings and hints, only when there are some
        self.banner = ctk.CTkFrame(body, fg_color=COLOR_WARN_BG,
                                   corner_radius=8)

        self.banner_text = ctk.CTkLabel(
            self.banner,
            text="",
            font=self.ui.font_small,
            text_color=COLOR_WARN_TEXT,
            anchor="w",
            justify="left"
        )

        self.banner_text.pack(fill="x", padx=14, pady=10)

        self.ui.wrap_label(self.banner_text)

        downloads = ctk.CTkFrame(body, fg_color="transparent")
        downloads.grid(row=2, column=0, columnspan=3, sticky="w",
                       pady=(14, 0))

        ctk.CTkLabel(
            downloads,
            text="Without duplicates:",
            font=self.ui.font_small,
            text_color=COLOR_MUTED
        ).pack(side="left", padx=(0, 10))

        for kind, text in (("report", "Download Report"),
                           ("users", "Download User List")):

            self.ui.make_secondary_button(
                downloads,
                text,
                lambda k=kind: self.download_clean(k),
                width=170
            ).pack(side="left", padx=(0, 10))

    def show_banner(self, messages):

        if messages:

            self.banner_text.configure(text="\n".join(messages))

            if not self.banner.winfo_manager():
                self.banner.grid(row=1, column=0, columnspan=3, sticky="ew",
                                 pady=(14, 0))

        elif self.banner.winfo_manager():
            self.banner.grid_remove()

    def choose_file(self, kind):

        path = filedialog.askopenfilename(
            title="Choose the " + (
                "scheduler response report" if kind == "report"
                else "user list"
            ),
            filetypes=[("Excel Workbook", "*.xlsx *.xlsm *.xls")]
        )

        if not path:
            return

        try:
            data.store(kind, path)

        except ValueError as error:

            messagebox.showerror("Couldn't Use This File", str(error))

            return

        except OSError as error:

            messagebox.showerror(
                "Couldn't Use This File",
                f"{path}\n\nis open in another program or can't be "
                f"copied.\n\n{error}"
            )

            return

        # A new user list sets the total machines to its machines
        if kind == "users":
            self.total.delete(0, "end")

        self.reload(new_users=kind == "users")

    def total_changed(self):

        if self.total_timer:
            self.ui.root.after_cancel(self.total_timer)

        self.total_timer = self.ui.root.after(400, self.recalculate)

    def download_clean(self, kind):

        if not self.clean or self.clean[kind] is None:

            messagebox.showinfo(
                "Nothing to Download",
                "Choose the " + (
                    "scheduler response report" if kind == "report"
                    else "user list"
                ) + " first."
            )

            return

        os.makedirs(OUTPUT_FOLDER, exist_ok=True)

        output_file = filedialog.asksaveasfilename(
            title="Save Without Duplicates",
            initialdir=OUTPUT_FOLDER,
            initialfile=f"{data.FILES[kind]}_no_duplicates.xlsx",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")]
        )

        if not output_file:
            return

        try:
            data.export_clean(self.clean, kind, output_file)

        except PermissionError:

            messagebox.showerror(
                "Couldn't Save",
                f"{output_file}\n\nis open in another program. Close it in "
                "Excel and try again."
            )

            return

        if messagebox.askyesno(
            "Saved",
            f"Saved to:\n{output_file}\n\nOpen it now?"
        ):

            try:
                os.startfile(output_file)

            except OSError:
                pass

    # ===========================
    # LOADING
    # ===========================

    def reload(self, new_users=False):
        """Reads the workbooks again, then shows them."""

        try:
            self.clean = data.load_clean()

        except Exception as error:

            self.clean = None
            self.result = None

            self.show_banner([f"The workbooks couldn't be read: {error}"])

            return

        if new_users and self.clean["users"] is not None:

            # Total machines starts as the user list's own machines
            self.total.insert(0, str(len(self.clean["users"])))

        self.recalculate()

    def recalculate(self):

        self.total_timer = None

        if self.clean is None:
            return

        total = self.total.get().strip()

        data.write_settings(total=total)

        self.result = data.build_dashboard(self.clean, total)

        self.show_result()

    def show_result(self):

        result = self.result
        names = data.file_names()

        for kind, label in self.file_labels.items():
            label.configure(
                text=names.get(kind) or "No file chosen",
                text_color=COLOR_TEXT if names.get(kind) else COLOR_MUTED
            )

        messages = []

        if result.get("empty"):
            messages.append(
                "Choose the scheduler response report with Browse, and the "
                "user list next to it."
            )

        elif not self.total.get().strip():
            messages.append(
                f"Type the Total Machines to work out the success %. Until "
                f"then the {result['summary']['total']} machines in the "
                f"{result['summary']['baseline']} are used."
            )

        messages += result.get("warnings", [])

        self.show_banner(messages)

        daily = result.get("daily", [])
        summary = result.get("summary")
        responses = result.get("responses")

        if daily:

            first, last = daily[0]["date"], daily[-1]["date"]

            self.subtitle.configure(
                text=f"{responses.get('application') or 'Predeployment'}  ·  "
                     f"{data.short_day(first)} - {data.short_day(last)} "
                     f"{last:%Y}"
            )

        else:
            self.subtitle.configure(
                text="Choose the scheduler response report to begin."
            )

        self.show_tiles(summary, responses)

        days = data.fill_days(daily)

        self.responses_chart.show(days)

        self.progress_chart.show(
            days if summary else [],
            total=summary["total"] if summary else 0
        )

        self.total_legend.configure(
            text=f"{summary['total']} total machines" if summary
            else "Total machines"
        )

        self.show_daily_table(daily, summary)
        self.show_cities(result.get("cities", []))
        self.show_users()

    # ===========================
    # TILES
    # ===========================

    def create_tiles(self, page):

        row = ctk.CTkFrame(page, fg_color="transparent")
        row.pack(fill="x", pady=(0, CARD_GAP))

        self.tiles = []

        for column in range(5):

            row.grid_columnconfigure(column, weight=1, uniform="tiles")

            tile = ctk.CTkFrame(
                row,
                fg_color=COLOR_PRIMARY_SOFT if column == 0 else COLOR_SURFACE,
                border_color=COLOR_BORDER,
                border_width=1,
                corner_radius=14
            )

            tile.grid(row=0, column=column, sticky="nsew",
                      padx=(0 if column == 0 else CARD_GAP, 0))

            label = ctk.CTkLabel(tile, text="", font=self.ui.font_small,
                                 text_color=COLOR_MUTED, anchor="w")
            label.pack(fill="x", padx=18, pady=(14, 0))

            value = ctk.CTkLabel(
                tile, text="-",
                font=ctk.CTkFont(FONT_FAMILY, 26, "bold"),
                text_color=COLOR_TEXT, anchor="w"
            )
            value.pack(fill="x", padx=18)

            bar = None

            if column == 0:

                bar = ctk.CTkProgressBar(
                    tile, height=6, corner_radius=3,
                    fg_color=COLOR_BORDER, progress_color=COLOR_SUCCESS
                )

                bar.set(0)
                bar.pack(fill="x", padx=18, pady=(4, 2))

            note = ctk.CTkLabel(tile, text="", font=self.ui.font_small,
                                text_color=COLOR_MUTED, anchor="w",
                                justify="left")
            note.pack(fill="x", padx=18, pady=(0, 14))

            self.tiles.append((label, value, note, bar))

    def show_tiles(self, summary, responses):

        if not summary:

            texts = [
                ("Deployment success", "-", "Choose the files above"),
                ("Machines not yet deployed", "-", ""),
                ("Success responses", "-", ""),
                ("Failure responses", "-", ""),
                ("Machines reporting", "-", "")
            ]

            rate = 0

        else:

            total = responses["total"]

            texts = [
                ("Deployment success",
                 f"{summary['success_rate']}%" if summary["total"] else "-",
                 f"{summary['success']} of {summary['total']} machines "
                 f"(from the {summary['baseline']})"),
                ("Machines not yet deployed", str(summary["not_deployed"]),
                 f"{summary['failed_only']} reported only failures"),
                ("Success responses", str(responses["success"]),
                 f"{data.percent(responses['success'], total)} of {total} "
                 "responses"),
                ("Failure responses", str(responses["failed"]),
                 f"{data.percent(responses['failed'], total)} of {total} "
                 "responses"),
                ("Machines reporting", str(responses["machines"]),
                 f"{responses['dates']} dates  ·  {responses['no_output']} "
                 "with no output")
            ]

            rate = summary["success_rate"]

        for (label, value, note, bar), (title, number, text) in zip(
            self.tiles, texts
        ):

            label.configure(text=title)
            value.configure(text=number)
            note.configure(text=text)

            if bar is not None:
                bar.set(min(rate, 100) / 100)

    # ===========================
    # CHARTS
    # ===========================

    def create_charts(self, page):

        card, body = self.ui.make_card(
            page, "Success and Failure by Date", compact=True
        )

        card.pack(fill="x", pady=(0, CARD_GAP))

        self.legend(body, [
            ("Success", COLOR_SUCCESS),
            ("Failure", COLOR_ERROR),
            ("No output", COLOR_NO_OUTPUT)
        ]).pack(anchor="w", pady=(0, 6))

        self.responses_chart = ResponsesChart(body, self.ui, 320)
        self.responses_chart.pack(fill="x")

        card, body = self.ui.make_card(
            page, "Deployment Progress Against Total Machines", compact=True
        )

        card.pack(fill="x", pady=(0, CARD_GAP))

        legend = self.legend(body, [
            ("Machines deployed so far", COLOR_SUCCESS)
        ])

        legend.pack(anchor="w", pady=(0, 6))

        ctk.CTkLabel(
            legend, text="- - -", font=self.ui.font_label,
            text_color=COLOR_MUTED
        ).pack(side="left", padx=(0, 6))

        self.total_legend = ctk.CTkLabel(
            legend, text="Total machines", font=self.ui.font_small,
            text_color=COLOR_MUTED
        )

        self.total_legend.pack(side="left")

        self.progress_chart = ProgressChart(body, self.ui, 290)
        self.progress_chart.pack(fill="x")

    # ===========================
    # TABLES
    # ===========================

    def create_tables(self, page):

        # Date-wise report

        card, body = self.ui.make_card(page, "Date-wise Report",
                                       compact=True)

        card.pack(fill="x", pady=(0, CARD_GAP))

        box, self.daily_table = self.make_table(body, [
            ("Date", 200, "w", True),
            ("Success", 100, "e", True),
            ("Failure", 100, "e", True),
            ("No output", 100, "e", True),
            ("Total", 100, "e", True),
            ("Newly deployed", 130, "e", True),
            ("Deployed to date", 140, "e", True),
            ("% of total machines", 160, "e", True)
        ])

        box.pack(fill="x")

        # Cities: bars beside their summary

        row = ctk.CTkFrame(page, fg_color="transparent")
        row.pack(fill="x", pady=(0, CARD_GAP))

        row.grid_columnconfigure(0, weight=1, uniform="cities")
        row.grid_columnconfigure(1, weight=1, uniform="cities")

        card, body = self.ui.make_card(row, "City-wise Status", compact=True)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, CARD_GAP // 2))

        self.legend(body, [
            ("Success", COLOR_SUCCESS),
            ("Failed", COLOR_ERROR),
            ("Pending", COLOR_PENDING)
        ]).pack(anchor="w", pady=(0, 10))

        self.city_bars = CityBars(body, self.ui, self.pick_city)
        self.city_bars.pack(fill="x")

        card, body = self.ui.make_card(row, "City Summary", compact=True)
        card.grid(row=0, column=1, sticky="nsew", padx=(CARD_GAP // 2, 0))

        ctk.CTkLabel(
            body, text="Click a city to see its users below",
            font=self.ui.font_small, text_color=COLOR_MUTED, anchor="w"
        ).pack(fill="x", pady=(0, 10))

        box, self.city_table = self.make_table(body, [
            ("City", 160, "w", True),
            ("Users", 70, "e", True),
            ("Success", 80, "e", True),
            ("Failed", 70, "e", True),
            ("Pending", 80, "e", True),
            ("Success %", 90, "e", True)
        ])

        box.pack(fill="x")

        self.city_table.bind(
            "<<TreeviewSelect>>", lambda e: self.city_selected()
        )

        # Users

        card, body, self.user_chip = self.ui.make_card(
            page, "Users by City", chip="  0 users  ", compact=True
        )

        card.pack(fill="both", expand=True, pady=(0, CARD_GAP))

        filters = ctk.CTkFrame(body, fg_color="transparent")
        filters.pack(fill="x", pady=(0, 10))

        self.city_filter = self.make_filter(filters, [ALL_CITIES], 200)
        self.status_filter = self.make_filter(filters, STATUSES, 160)

        self.search = self.ui.make_entry(
            filters, "Search user or machine name"
        )

        self.search.pack(side="left", fill="x", expand=True)

        self.search.bind("<KeyRelease>", lambda e: self.show_users())

        box, self.user_table = self.make_table(body, [
            ("City", 170, "w", True),
            ("User", 170, "w", True),
            ("Machine Name", 170, "w", True),
            ("Status", 110, "w", True),
            ("Deployed on", 180, "w", True)
        ], rows=14)

        box.pack(fill="x")

    def make_filter(self, parent, values, width):

        shell = ctk.CTkFrame(
            parent, height=42, corner_radius=8, border_width=1,
            border_color=COLOR_INPUT_BORDER, fg_color=COLOR_INPUT_BG
        )

        shell.pack(side="left", padx=(0, 10))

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
            state="readonly",
            command=lambda value: self.show_users()
        )

        self.ui.use_chevron_arrow(combobox)

        combobox.pack(padx=2, pady=2)

        combobox.set(values[0])

        return combobox

    def show_daily_table(self, daily, summary):

        if not daily:

            self.fill_table(self.daily_table, [
                (("No data yet.",) + ("",) * 7, ())
            ], height=1)

            return

        total = summary["total"]

        rows = [
            ((data.long_day(day["date"]), day["success"], day["failed"],
              day["no_output"], day["total"], day["newly_deployed"],
              day["deployed_to_date"],
              data.percent(day["deployed_to_date"], total)), ())
            for day in daily
        ]

        last = daily[-1]["deployed_to_date"]

        rows.append((
            ("Total",
             sum(d["success"] for d in daily),
             sum(d["failed"] for d in daily),
             sum(d["no_output"] for d in daily),
             sum(d["total"] for d in daily),
             last, last, data.percent(last, total)),
            ("total",)
        ))

        self.fill_table(self.daily_table, rows, height=TABLE_ROWS)

    def show_cities(self, cities):

        self.city_bars.show(cities)

        self.fill_table(self.city_table, [
            ((city["city"], city["total"], city["success"], city["failed"],
              city["pending"], f"{city['success_rate']}%"), ())
            for city in cities
        ], height=TABLE_ROWS)

        current = self.city_filter.get()
        names = [ALL_CITIES] + [city["city"] for city in cities]

        self.city_filter.configure(values=names)

        self.city_filter.set(current if current in names else ALL_CITIES)

    def pick_city(self, city):

        self.city_filter.set(city)

        self.show_users()

    def city_selected(self):

        selected = self.city_table.selection()

        if selected:
            self.pick_city(self.city_table.item(selected[0], "values")[0])

    def show_users(self):

        users = (self.result or {}).get("users", [])

        city = self.city_filter.get()
        status = self.status_filter.get()
        words = self.search.get().strip().lower()

        shown = [
            user for user in users
            if (city == ALL_CITIES or user["city"] == city)
            and (status == ALL_STATUSES or user["status"] == status)
            and (not words or words in user["user"].lower()
                 or words in user["machine"].lower())
        ]

        self.user_chip.configure(
            text=f"  {len(shown)} user{'s' if len(shown) != 1 else ''}  "
        )

        if not shown:

            self.fill_table(self.user_table, [
                (("No users to show.", "", "", "", ""), ())
            ])

            return

        self.fill_table(self.user_table, [
            ((user["city"], user["user"], user["machine"],
              user["status"].upper(), data.long_day(user["date"])),
             (user["status"],))
            for user in shown
        ])
