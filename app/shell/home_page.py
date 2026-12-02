"""The landing page: greeting banner and a tile per document type."""

import tkinter as tk

from datetime import datetime

import customtkinter as ctk

from PIL import ImageTk

from app.shell.home_art import render_home_banner

from app.common.theme import (
    COLOR_BG,
    COLOR_SURFACE,
    COLOR_BORDER,
    COLOR_TEXT,
    COLOR_MUTED,
    COLOR_PLACEHOLDER,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT
)


# Home page width (unscaled) below which the step tiles are hidden
HOME_STEPS_MIN_WIDTH = 960

# Home page tiles per row before wrapping
HOME_TILES_PER_ROW = 4

def get_greeting():

    hour = datetime.now().hour

    if hour < 12:
        return "Good Morning"

    if hour < 17:
        return "Good Afternoon"

    return "Good Evening"



class HomePage:

    def __init__(self, ui, tiles):

        # tiles: (page key, title, hint) for each document type
        self.ui = ui
        self.tiles = tiles

        self.create_home_page()

    def create_home_page(self):

        page = ctk.CTkFrame(
            self.ui.content,
            fg_color=COLOR_BG,
            corner_radius=0
        )

        self.ui.pages["home"] = page

        page.grid_columnconfigure(0, weight=1)

        # Plain Tk label: it shows the banner image at its real pixel size
        self.home_banner = tk.Label(
            page,
            bd=0,
            highlightthickness=0,
            bg=COLOR_BG
        )

        self.home_banner.grid(row=0, column=0, sticky="nw")

        self.create_home_steps(page)

        self.home_render_size = None
        self.home_render_job = None

        page.bind("<Configure>", lambda e: self.schedule_home_render())

    def create_home_steps(self, parent):

        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 32))

        self.home_steps = row

        for index, (key, title, hint) in enumerate(self.tiles):

            grid_row, column = divmod(index, HOME_TILES_PER_ROW)

            row.grid_columnconfigure(column, weight=1, uniform="home_steps")

            tile = ctk.CTkFrame(
                row,
                fg_color=COLOR_SURFACE,
                border_color=COLOR_BORDER,
                border_width=1,
                corner_radius=14,
                cursor="hand2"
            )

            tile.grid(
                row=grid_row,
                column=column,
                sticky="nsew",
                padx=(14 if column else 0, 0),
                pady=(14 if grid_row else 0, 0)
            )

            badge = ctk.CTkFrame(
                tile,
                width=40,
                height=40,
                corner_radius=12,
                fg_color=COLOR_PRIMARY_SOFT
            )

            badge.pack(side="left", padx=(20, 14), pady=20)

            number = ctk.CTkLabel(
                badge,
                text=str(index + 1),
                width=0,
                height=0,
                fg_color="transparent",
                text_color=COLOR_PRIMARY,
                font=self.ui.font_card_title
            )

            number.place(relx=0.5, rely=0.5, anchor="center")

            # Packed before the texts so they can't grow over it
            arrow = ctk.CTkLabel(
                tile,
                text="→",
                font=self.ui.font_card_title,
                text_color=COLOR_PLACEHOLDER,
                width=20
            )

            arrow.pack(side="right", padx=(0, 20))

            texts = ctk.CTkFrame(tile, fg_color="transparent")
            texts.pack(side="left", fill="x", expand=True, padx=(0, 12))

            title_label = ctk.CTkLabel(
                texts,
                text=title,
                font=self.ui.font_label,
                text_color=COLOR_TEXT,
                anchor="w",
                height=18
            )

            title_label.pack(fill="x")

            hint_label = ctk.CTkLabel(
                texts,
                text=hint,
                font=self.ui.font_small,
                text_color=COLOR_MUTED,
                anchor="w",
                height=16
            )

            hint_label.pack(fill="x")

            widgets = [tile, badge, number, texts, title_label, hint_label, arrow]

            def hover(on, t=tile, a=arrow):

                t.configure(border_color=COLOR_PRIMARY if on else COLOR_BORDER)
                a.configure(text_color=COLOR_PRIMARY if on else COLOR_PLACEHOLDER)

            for widget in widgets:

                widget.bind("<Button-1>", lambda e, k=key: self.ui.show_page(k))
                widget.bind("<Enter>", lambda e, h=hover: h(True))
                widget.bind("<Leave>", lambda e, h=hover: h(False))

    def schedule_home_render(self):

        # Resizing fires many events; render once things settle
        if self.home_render_job:
            self.ui.root.after_cancel(self.home_render_job)

        self.home_render_job = self.ui.root.after(80, self.render_home)

    def render_home(self, force=False):

        self.home_render_job = None

        page = self.ui.pages["home"]

        width = page.winfo_width()
        height = page.winfo_height()

        if width < 50 or height < 50:
            return

        scaling = ctk.ScalingTracker.get_widget_scaling(page)

        # Narrow windows squeeze the step tiles; the sidebar lists the
        # same steps, so drop them there
        if width / scaling < HOME_STEPS_MIN_WIDTH:

            self.home_steps.grid_remove()
            steps_height = 0

        else:

            self.home_steps.grid()
            steps_height = self.home_steps.winfo_reqheight() + round(32 * scaling)

        banner_height = max(
            round(440 * scaling),
            height - steps_height - (round(24 * scaling) if steps_height else 0)
        )

        size = (width, banner_height)

        if size == self.home_render_size and not force:
            return

        self.home_render_size = size

        now = datetime.now()

        timestamp = f"{now:%A, %d %B %Y}  ·  {now:%I:%M %p}"

        image = render_home_banner(
            width,
            banner_height,
            scaling,
            f"Hello, {get_greeting()}",
            timestamp
        )

        self.home_banner_image = ImageTk.PhotoImage(image)
        self.home_banner.configure(image=self.home_banner_image)

    def refresh_home(self):

        # The greeting depends on the time of day
        if hasattr(self, "home_banner"):
            self.ui.root.after_idle(lambda: self.render_home(force=True))
