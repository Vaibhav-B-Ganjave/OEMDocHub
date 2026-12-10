"""Fonts, widget builders and page scaffolding shared by every page."""

from tkinter import filedialog

import customtkinter as ctk

from app.common.dropdown import ScrollDropdown

from app.common.theme import (
    COLOR_BG,
    COLOR_SURFACE,
    COLOR_BORDER,
    COLOR_INPUT_BG,
    COLOR_INPUT_BORDER,
    COLOR_TEXT,
    COLOR_MUTED,
    COLOR_PLACEHOLDER,
    COLOR_PRIMARY,
    COLOR_PRIMARY_HOVER,
    COLOR_PRIMARY_SOFT,
    COLOR_SUCCESS,
    COLOR_SUCCESS_SOFT,
    COLOR_EMPTY_DOT,
    FONT_FAMILY,
    ICON_FONT_FAMILY,
    CONTENT_SIDE_PADDING,
    CARD_GAP
)


class WidgetsMixin:
    """Mixed into the main window; features reach it through ``self.ui``."""

    def setup_fonts(self):

        self.font_brand = ctk.CTkFont(FONT_FAMILY, 14, "bold")
        self.font_page_title = ctk.CTkFont(FONT_FAMILY, 24, "bold")
        self.font_card_title = ctk.CTkFont(FONT_FAMILY, 15, "bold")
        self.font_label = ctk.CTkFont(FONT_FAMILY, 13, "bold")
        self.font_body = ctk.CTkFont(FONT_FAMILY, 13)
        self.font_small = ctk.CTkFont(FONT_FAMILY, 12)
        self.font_tiny = ctk.CTkFont(FONT_FAMILY, 11, "bold")
        self.font_button = ctk.CTkFont(FONT_FAMILY, 13, "bold")
        self.font_badge = ctk.CTkFont(FONT_FAMILY, 12, "bold")
        self.font_check = ctk.CTkFont("Segoe UI Symbol", 12, "bold")
        self.font_icon_small = ctk.CTkFont(ICON_FONT_FAMILY, 13)
        self.font_icon_tiny = ctk.CTkFont(ICON_FONT_FAMILY, 10)
        self.font_icon_large = ctk.CTkFont(ICON_FONT_FAMILY, 26)

    def make_card(self, parent, title=None, subtitle=None, chip=None,
                  compact=False):

        # compact: no divider, the body sits just under a title-only header
        card = ctk.CTkFrame(
            parent,
            fg_color=COLOR_SURFACE,
            border_color=COLOR_BORDER,
            border_width=1,
            corner_radius=14
        )

        chip_label = None

        if title:

            head = ctk.CTkFrame(card, fg_color="transparent")
            head.pack(fill="x", padx=28, pady=(22, 0))

            texts = ctk.CTkFrame(head, fg_color="transparent")
            texts.pack(side="left", fill="x", expand=True)

            ctk.CTkLabel(
                texts,
                text=title,
                font=self.font_card_title,
                text_color=COLOR_TEXT,
                anchor="w",
                height=22
            ).pack(fill="x")

            if subtitle:

                ctk.CTkLabel(
                    texts,
                    text=subtitle,
                    font=self.font_small,
                    text_color=COLOR_MUTED,
                    anchor="w",
                    height=18
                ).pack(fill="x")

            if chip is not None:

                chip_label = self.make_chip(head, chip)
                chip_label.pack(side="right")

            if not compact:

                ctk.CTkFrame(
                    card,
                    height=1,
                    fg_color=COLOR_BORDER
                ).pack(fill="x", padx=28, pady=(16, 0))

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=28,
                  pady=(12 if compact else 18, 24))

        if chip is not None:
            return card, body, chip_label

        return card, body

    def make_chip(self, parent, text):

        return ctk.CTkLabel(
            parent,
            text=text,
            height=26,
            corner_radius=13,
            fg_color=COLOR_INPUT_BG,
            text_color=COLOR_MUTED,
            font=self.font_tiny
        )

    def set_chip(self, chip, done, total):

        complete = total > 0 and done == total

        chip.configure(
            text=f"  {'✓ ' if complete else ''}{done} of {total} added  ",
            fg_color=COLOR_SUCCESS_SOFT if complete else COLOR_INPUT_BG,
            text_color=COLOR_SUCCESS if complete else COLOR_MUTED
        )

    def make_entry(self, parent, placeholder=""):

        return ctk.CTkEntry(
            parent,
            height=42,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_INPUT_BG,
            text_color=COLOR_TEXT,
            placeholder_text=placeholder,
            placeholder_text_color=COLOR_PLACEHOLDER,
            font=self.font_body
        )

    def make_dot(self, parent):

        return ctk.CTkFrame(
            parent,
            width=10,
            height=10,
            corner_radius=5,
            fg_color=COLOR_EMPTY_DOT
        )

    def make_browse_button(self, parent, entry):

        return ctk.CTkButton(
            parent,
            text="Browse",
            width=100,
            height=42,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_SURFACE,
            hover_color=COLOR_PRIMARY_SOFT,
            text_color=COLOR_PRIMARY,
            font=self.font_button,
            command=lambda e=entry:
            self.browse_file(e)
        )

    def make_primary_button(self, parent, text, command, width=200,
                            color=COLOR_PRIMARY, hover=COLOR_PRIMARY_HOVER):

        return ctk.CTkButton(
            parent,
            text=text,
            width=width,
            height=44,
            corner_radius=8,
            fg_color=color,
            hover_color=hover,
            text_color="white",
            font=self.font_button,
            command=command
        )

    def make_secondary_button(self, parent, text, command, width=130):

        return ctk.CTkButton(
            parent,
            text=text,
            width=width,
            height=44,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_SURFACE,
            hover_color=COLOR_INPUT_BG,
            text_color=COLOR_TEXT,
            font=self.font_button,
            command=command
        )

    def field_label(self, parent, text):

        ctk.CTkLabel(
            parent,
            text=text,
            font=self.font_label,
            text_color=COLOR_TEXT,
            anchor="w",
            height=20
        ).pack(fill="x", pady=(0, 8))

    def use_chevron_arrow(self, combobox):

        # The default arrow is a glyph from CustomTkinter's shapes font,
        # which renders garbled on scaled displays; draw a thin chevron
        canvas = combobox._canvas

        def draw_chevron(x, y, size):

            created = not canvas.find_withtag("dropdown_arrow")

            if created:

                canvas.create_line(
                    0, 0, 0, 0,
                    tags="dropdown_arrow",
                    width=max(2, round(size / 7)),
                    capstyle="round",
                    joinstyle="round"
                )

                canvas.tag_raise("dropdown_arrow")

            canvas.coords(
                "dropdown_arrow",
                x - size / 3, y - size / 6,
                x, y + size / 6,
                x + size / 3, y - size / 6
            )

            return created

        canvas.delete("dropdown_arrow")
        combobox.draw_engine.draw_dropdown_arrow = draw_chevron
        combobox._draw(no_color_updates=False)

        # A list that scrolls, in place of the menu that runs off the screen
        ScrollDropdown(combobox, self)

    def place_popup(self, window, width, height):
        """Sizes a popup window to fit the screen and centres it over the
        main window, so it never opens off to one side."""

        root = self.root

        root.update_idletasks()

        scale = window._get_window_scaling()

        left, top, right, bottom = self.work_area(window)

        # Inside the screen, less the taskbar and the title bar
        w = min(int(width * scale), int((right - left) * 0.94))
        h = min(int(height * scale), int((bottom - top) * 0.88))

        x = root.winfo_rootx() + (root.winfo_width() - w) // 2
        y = root.winfo_rooty() + (root.winfo_height() - h) // 2

        x = max(left + 8, min(x, right - w - 8))
        y = max(top + 8, min(y, bottom - h - 48))

        # CustomTkinter scales the size again but not the position
        window.geometry(
            f"{round(w / scale)}x{round(h / scale)}+{x}+{y}"
        )

        # The width in screen pixels, for laying out what's inside
        return w

    @staticmethod
    def work_area(window):
        """(left, top, right, bottom) of the screen less the taskbar, in
        the same pixels as window positions. Tk's own screen size is in
        unscaled pixels on a scaled display, so Windows is asked first."""

        try:

            import ctypes
            from ctypes import wintypes

            rect = wintypes.RECT()

            # SPI_GETWORKAREA
            if ctypes.windll.user32.SystemParametersInfoW(
                    0x30, 0, ctypes.byref(rect), 0):
                return rect.left, rect.top, rect.right, rect.bottom

        except (AttributeError, OSError):
            pass

        return 0, 0, window.winfo_screenwidth(), window.winfo_screenheight()

    def wrap_label(self, label):
        """Wraps a label's text to its width instead of cutting it off.
        For a few labels only: each re-wrap lays its parent out again, so a
        long list should set a fixed wraplength instead."""

        def wrap(event):

            width = max(120, event.width - 8)

            if label._label.cget("wraplength") != width:
                label._label.configure(wraplength=width)

        label._label.configure(justify="left")
        label._canvas.bind("<Configure>", wrap, add="+")

        return label

    def browse_file(self, entry):

        filename = filedialog.askopenfilename()

        if filename:

            entry.delete(0, "end")
            entry.insert(0, filename)

    def make_page(self, key, number, title, steps, description=None):

        # steps: the (page key, title) list of the workflow this page is in
        inner = self.make_scroll_page(key)

        self.make_page_header(inner, number, title, steps, description)

        return inner

    def make_scroll_page(self, key):

        page = ctk.CTkScrollableFrame(
            self.content,
            fg_color=COLOR_BG,
            corner_radius=0,
            scrollbar_button_color="#CDD5E0",
            scrollbar_button_hover_color="#AEB9C9"
        )

        self.pages[key] = page

        inner = ctk.CTkFrame(page, fg_color="transparent")
        # The same gap on every side; the scrollbar only shows when the page
        # is taller than the window, so it doesn't widen the right gap
        inner.pack(
            fill="both",
            expand=True,
            padx=CONTENT_SIDE_PADDING,
            pady=CONTENT_SIDE_PADDING
        )

        page._parent_canvas.bind(
            "<Configure>",
            lambda e, p=page: self.fit_scroll_page(p),
            add="+"
        )

        return inner

    def fit_scroll_page(self, page):

        # CTkScrollableFrame only grows as tall as its content; stretch it
        # to at least the visible height so pages fill the window and a
        # card packed with expand=True takes up the spare space
        canvas = page._parent_canvas

        height = max(canvas.winfo_height(), page.winfo_reqheight())

        if int(canvas.itemcget(page._create_window_id, "height") or 0) != height:
            canvas.itemconfigure(page._create_window_id, height=height)

        # Scrollbar only while there is something to scroll
        scrollbar = page._scrollbar
        needed = page.winfo_reqheight() > canvas.winfo_height() + 1
        shown = scrollbar.winfo_manager() == "grid"

        if needed and not shown:
            scrollbar.grid()

        elif not needed and shown:
            scrollbar.grid_remove()
            canvas.yview_moveto(0)

    def make_page_header(self, parent, number, title, steps,
                         description=None):

        header = ctk.CTkFrame(
            parent,
            fg_color=COLOR_SURFACE,
            border_color=COLOR_BORDER,
            border_width=1,
            corner_radius=14
        )

        header.pack(fill="x", pady=(0, CARD_GAP))

        row = ctk.CTkFrame(header, fg_color="transparent")
        row.pack(fill="x", padx=28, pady=22)

        # Step number tile

        tile = ctk.CTkFrame(
            row,
            width=52,
            height=52,
            corner_radius=12,
            fg_color=COLOR_PRIMARY_SOFT
        )

        tile.pack(side="left")

        ctk.CTkLabel(
            tile,
            text=str(number),
            width=0,
            height=0,
            fg_color="transparent",
            text_color=COLOR_PRIMARY,
            font=self.font_page_title
        ).place(relx=0.5, rely=0.5, anchor="center")

        # Title block

        texts = ctk.CTkFrame(row, fg_color="transparent")
        texts.pack(side="left", fill="x", expand=True, padx=(18, 0))

        ctk.CTkLabel(
            texts,
            text=f"STEP {number} OF {len(steps)}",
            font=self.font_tiny,
            text_color=COLOR_PRIMARY,
            anchor="w",
            height=16
        ).pack(fill="x")

        ctk.CTkLabel(
            texts,
            text=title,
            font=self.font_page_title,
            text_color=COLOR_TEXT,
            anchor="w",
            height=32
        ).pack(fill="x")

        if description:

            ctk.CTkLabel(
                texts,
                text=description,
                font=self.font_body,
                text_color=COLOR_MUTED,
                anchor="w",
                height=20
            ).pack(fill="x")

        # Progress through the workflow

        progress = ctk.CTkFrame(row, fg_color="transparent")
        progress.pack(side="right", padx=(24, 0))

        next_text = (
            f"Next: {steps[number][1]}"
            if number < len(steps)
            else "Last step"
        )

        ctk.CTkLabel(
            progress,
            text=next_text,
            font=self.font_small,
            text_color=COLOR_MUTED,
            anchor="e",
            height=18
        ).pack(fill="x", pady=(0, 8))

        segments = ctk.CTkFrame(progress, fg_color="transparent")
        segments.pack(anchor="e")

        for step in range(1, len(steps) + 1):

            ctk.CTkFrame(
                segments,
                width=48,
                height=6,
                corner_radius=3,
                fg_color=COLOR_PRIMARY if step <= number else COLOR_BORDER
            ).pack(side="left", padx=(6 if step > 1 else 0, 0))

    def make_page_footer(self, parent, back_key=None, next_key=None,
                         next_text="Next  →", next_command=None):

        footer = ctk.CTkFrame(parent, fg_color="transparent")
        footer.pack(fill="x")

        if back_key:

            self.make_secondary_button(
                footer,
                "←  Back",
                lambda: self.show_page(back_key)
            ).pack(side="left")

        if next_key or next_command:

            self.make_primary_button(
                footer,
                next_text,
                next_command or (lambda: self.show_page(next_key)),
                width=220
            ).pack(side="right")
