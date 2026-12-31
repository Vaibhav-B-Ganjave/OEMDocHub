"""The impact analysis as the workbook will show it, before downloading."""

import tkinter as tk

import customtkinter as ctk

from app.common.theme import (
    COLOR_BG,
    COLOR_BORDER,
    COLOR_MUTED,
    COLOR_SURFACE,
    COLOR_TEXT
)
from app.features.impact_analysis.impact_generator import (
    HEADINGS,
    row_values,
    total_rows
)


# The workbook's colours
HEADER_COLOR = "#4472C4"
TOTAL_COLOR = "#FFFF00"
PREDEPLOYABLE_COLORS = {"Yes": "#00B0F0", "No": "#F4B183"}
GRID_COLOR = "#BFBFBF"

# Excel column width (characters) -> pixels in the preview
PIXELS_PER_CHAR = 6.2

# Cells with the package text wrap; the rest stay on one line
WRAPPED = {"Details", "Impacted Packages", "New Package"}


class ExcelPreview:
    """data: as collect_document_data returns it. missing: what still has
    to be filled in (not shown here: Download lists it). on_download:
    called by the window's Download button; on_publish(preview): by its
    Publish button, the preview staying open while it publishes."""

    def __init__(self, ui, data, missing, on_download, on_publish=None):

        self.ui = ui
        self.on_download = on_download
        self.on_publish = on_publish

        self.window = window = ctk.CTkToplevel(ui.root, fg_color=COLOR_BG)

        window.title(f"Preview - {data['file_name']}.xlsx")
        window.minsize(900, 420)
        window.transient(ui.root)

        ui.place_popup(window, 1500, 760)

        ctk.CTkLabel(
            window,
            text=f"{data['file_name']}.xlsx",
            font=ui.font_card_title,
            text_color=COLOR_TEXT,
            anchor="w"
        ).pack(fill="x", padx=24, pady=(20, 2))

        packages = data["packages"]

        ctk.CTkLabel(
            window,
            text=f"Sheet1 as it will be downloaded  ·  {len(packages)} "
                 f"package{'s' if len(packages) != 1 else ''}",
            font=ui.font_small,
            text_color=COLOR_MUTED,
            anchor="w"
        ).pack(fill="x", padx=24, pady=(0, 12))

        # The sheet scrolls either way, each scrollbar only when needed
        outer = ctk.CTkFrame(
            window,
            fg_color=COLOR_SURFACE,
            border_color=COLOR_BORDER,
            border_width=1,
            corner_radius=10
        )

        # Packed after the footer below, so the buttons always show
        outer_pack = dict(fill="both", expand=True, padx=24)

        outer.grid_rowconfigure(0, weight=1)
        outer.grid_columnconfigure(0, weight=1)

        self.view = tk.Canvas(
            outer,
            width=1,
            height=1,
            bg=COLOR_SURFACE,
            highlightthickness=0,
            borderwidth=0
        )

        # The same space on every side of the sheet
        self.view.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)

        self.down_bar = ctk.CTkScrollbar(
            outer,
            orientation="vertical",
            command=self.view.yview
        )

        self.side_bar = ctk.CTkScrollbar(
            outer,
            orientation="horizontal",
            command=self.view.xview
        )

        self.view.configure(
            yscrollcommand=self.down_bar.set,
            xscrollcommand=self.side_bar.set
        )

        sheet = tk.Frame(self.view, bg=COLOR_SURFACE)

        self.sheet = sheet

        self.view.create_window(0, 0, window=sheet, anchor="nw")

        self.fill_sheet(sheet, data, packages)

        sheet.bind("<Configure>", lambda e: self.fit())
        self.view.bind("<Configure>", lambda e: self.fit())

        # Wheel scrolls down; Shift + wheel scrolls sideways
        window.bind("<MouseWheel>", lambda e: self.scroll(e, "y"))
        window.bind("<Shift-MouseWheel>", lambda e: self.scroll(e, "x"))

        footer = ctk.CTkFrame(window, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=24, pady=16)

        outer.pack(**outer_pack)

        ui.make_secondary_button(
            footer,
            "Back",
            window.destroy
        ).pack(side="left")

        download = ui.make_primary_button(
            footer,
            "Download Excel",
            self.download,
            width=220
        )

        download.pack(side="right")

        self.download_button = download
        self.publish_button = None

        # Saves it to SharePoint instead of this computer
        if on_publish:

            self.publish_button = ui.make_secondary_button(
                footer,
                "Publish to SharePoint",
                lambda: self.on_publish(self),
                width=220
            )

            self.publish_button.pack(side="right", padx=(0, 10))

        window.after(50, self.focus)

    def fit(self):
        """Shows each scrollbar only when the sheet doesn't fit that way."""

        view, sheet = self.view, self.sheet

        wide = sheet.winfo_reqwidth()
        tall = sheet.winfo_reqheight()

        view.configure(scrollregion=(0, 0, wide, tall))

        for bar, needed, place in (
            (self.down_bar, tall > view.winfo_height(),
             dict(row=0, column=1, sticky="ns", padx=(0, 6), pady=8)),
            (self.side_bar, wide > view.winfo_width(),
             dict(row=1, column=0, sticky="ew", padx=8, pady=(0, 6)))
        ):

            if needed and not bar.winfo_manager():
                bar.grid(**place)

            elif not needed and bar.winfo_manager():
                bar.grid_remove()

        # Nothing to scroll: back to the start
        if tall <= view.winfo_height():
            view.yview_moveto(0)

        if wide <= view.winfo_width():
            view.xview_moveto(0)

    def scroll(self, event, way):

        bar = self.down_bar if way == "y" else self.side_bar

        if not bar.winfo_manager():
            return

        step = -1 if event.delta > 0 else 1

        if way == "y":
            self.view.yview_scroll(step, "units")

        else:
            self.view.xview_scroll(step, "units")

    @staticmethod
    def width(chars):

        return int(chars * PIXELS_PER_CHAR)

    def cell(self, sheet, row, column, text, fill=COLOR_SURFACE,
             color=COLOR_TEXT, bold=False, wrap=False, center=False):

        # 1px grid lines: the frame shows through the gaps between cells
        box = ctk.CTkFrame(
            sheet,
            fg_color=fill,
            corner_radius=0,
            width=self.width(HEADINGS[column][1]),
            border_width=1,
            border_color=GRID_COLOR
        )

        box.grid(row=row, column=column, sticky="nsew")

        ctk.CTkLabel(
            box,
            text="" if text is None else str(text),
            font=self.ui.font_label if bold else self.ui.font_small,
            text_color=color,
            anchor="center" if center else "w",
            justify="center" if center else "left",
            wraplength=self.width(HEADINGS[column][1]) - 16 if wrap else 0,
            width=self.width(HEADINGS[column][1]) - 12
        ).pack(fill="both", expand=True, padx=6, pady=6)

    def fill_sheet(self, sheet, data, packages):

        for column, (heading, _) in enumerate(HEADINGS):
            self.cell(sheet, 0, column, heading, fill=HEADER_COLOR,
                      color="white", bold=True, center=True)

        for line, package in enumerate(packages, start=1):

            for column, value in enumerate(row_values(data, package)):

                heading = HEADINGS[column][0]

                if heading == "Predeployable?":

                    self.cell(
                        sheet, line, column, value,
                        fill=PREDEPLOYABLE_COLORS.get(value, COLOR_SURFACE),
                        center=True
                    )

                else:

                    self.cell(
                        sheet, line, column, value,
                        wrap=heading in WRAPPED,
                        center=heading in ("OEM", "CAD", "US ID")
                    )

        if not packages:

            ctk.CTkLabel(
                sheet,
                text="No packages yet: the table will only have its "
                     "headings.",
                font=self.ui.font_body,
                text_color=COLOR_MUTED,
                anchor="w"
            ).grid(row=1, column=0, columnspan=len(HEADINGS), sticky="w",
                   padx=10, pady=12)

        first = len(packages) + 1

        # The yellow totals, under Impacted Packages / New Package
        label_column = [h for h, _ in HEADINGS].index("Impacted Packages")

        for offset, (label, value) in enumerate(total_rows(packages)):

            line = first + offset

            for column in range(len(HEADINGS)):

                if column == label_column:
                    self.cell(sheet, line, column, label,
                              fill=TOTAL_COLOR)

                elif column == label_column + 1:
                    self.cell(sheet, line, column, value,
                              fill=TOTAL_COLOR)

                else:
                    self.cell(sheet, line, column, "")

    def focus(self):

        try:

            self.window.lift()
            self.window.grab_set()
            self.window.focus_force()

        except Exception:
            pass

    def set_busy(self, busy):
        """While publishing: the buttons wait, Publish says so."""

        for button in (self.download_button, self.publish_button):

            if button is not None:
                button.configure(state="disabled" if busy else "normal")

        if self.publish_button is not None:
            self.publish_button.configure(
                text="Publishing..." if busy else "Publish to SharePoint"
            )

    def close(self):

        try:
            self.window.destroy()

        except Exception:
            pass

    def download(self):

        self.window.destroy()

        self.on_download()
