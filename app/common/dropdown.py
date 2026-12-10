"""A scrolling list for CTkComboBox, in place of its menu.

CustomTkinter's own dropdown is a plain menu: a long list (37 OEMs) runs
off the screen with no way to scroll. This one shows at most ROWS items with
a scrollbar, highlights the current value and scrolls to it.
"""

import tkinter as tk

import customtkinter as ctk

from app.common.theme import (
    COLOR_BORDER,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT,
    COLOR_SURFACE,
    COLOR_TEXT
)


# Items shown before the list scrolls
ROWS = 10
ROW_HEIGHT = 30


class ScrollDropdown:
    """Opens in place of the combobox's menu; picking an item works as
    the menu did (sets the value and runs the combobox's command)."""

    def __init__(self, combobox, ui):

        self.combobox = combobox
        self.ui = ui
        self.popup = None
        self.buttons = []
        self.active = -1

        # The combobox opens its menu through this method
        combobox._open_dropdown_menu = self.toggle

    def toggle(self):

        # The combobox would otherwise try to close its own menu next click
        self.combobox._close_on_next_click = False

        if self.popup:
            self.close()

        else:
            self.open()

    def open(self):

        box = self.combobox
        values = list(box.cget("values"))

        if not values:
            return

        current = box.get().strip()

        self.popup = popup = tk.Toplevel(box)
        popup.overrideredirect(True)
        popup.configure(bg=COLOR_BORDER)
        popup.attributes("-topmost", True)

        # Hidden until placed and scrolled, so nothing flashes or jumps
        popup.attributes("-alpha", 0.0)

        scrolls = len(values) > ROWS
        height = min(len(values), ROWS) * ROW_HEIGHT + 8

        # winfo_width is in screen pixels; the frames below scale their
        # width again, so convert back to keep the list as wide as the box
        width = max(box.winfo_width() / box._get_widget_scaling(), 140)

        if scrolls:

            body = ctk.CTkScrollableFrame(
                popup,
                width=width - 30,
                height=height,
                corner_radius=0,
                fg_color=COLOR_SURFACE,
                scrollbar_button_color="#CDD5E0",
                scrollbar_button_hover_color="#AEB9C9"
            )

        else:

            body = ctk.CTkFrame(
                popup,
                width=width - 2,
                corner_radius=0,
                fg_color=COLOR_SURFACE
            )

        # 1px border round the list
        body.pack(padx=1, pady=1, fill="both", expand=True)

        self.buttons = []

        for index, value in enumerate(values):

            chosen = value.lower() == current.lower()

            button = ctk.CTkButton(
                body,
                text=value,
                anchor="w",
                height=ROW_HEIGHT,
                corner_radius=6,
                fg_color=COLOR_PRIMARY_SOFT if chosen else "transparent",
                hover_color=COLOR_PRIMARY_SOFT,
                text_color=COLOR_PRIMARY if chosen else COLOR_TEXT,
                font=self.ui.font_body,
                command=lambda v=value: self.pick(v)
            )

            button.pack(fill="x", padx=4, pady=(4 if index == 0 else 0, 0))

            self.buttons.append(button)

        self.active = next(
            (i for i, v in enumerate(values) if v.lower() == current.lower()),
            -1
        )

        popup.update_idletasks()

        x = box.winfo_rootx() - 2
        y = box.winfo_rooty() + box.winfo_height() + 4

        # Opens upwards when there's no room below
        left, top, right, bottom = self.ui.work_area(box)

        if y + popup.winfo_reqheight() > bottom - 8:
            y = box.winfo_rooty() - popup.winfo_reqheight() - 4

        # Kept on screen at the right
        x = max(left, min(x, right - popup.winfo_reqwidth()))

        popup.geometry(f"+{x}+{y}")
        popup.update()

        if scrolls and self.active > 0:

            # The current value a few rows from the top
            body._parent_canvas.yview_moveto(
                max(0, self.active - 2) / len(values)
            )

        popup.update()
        popup.attributes("-alpha", 1.0)

        # Clicks anywhere come here while open; one outside closes it
        popup.grab_set()
        popup.bind("<Button-1>", self.on_click, add="+")
        popup.bind("<Escape>", lambda e: self.close())
        popup.bind("<Return>", lambda e: self.pick_active())
        popup.bind("<Up>", lambda e: self.move(-1))
        popup.bind("<Down>", lambda e: self.move(1))
        popup.focus_set()

        self.body = body

    def pick(self, value):

        self.close()

        # As the combobox's own menu does: sets it and runs its command
        self.combobox._dropdown_callback(value)

    def pick_active(self):

        if 0 <= self.active < len(self.buttons):
            self.pick(self.buttons[self.active].cget("text"))

    def move(self, step):

        if not self.buttons:
            return

        if 0 <= self.active < len(self.buttons):
            self.buttons[self.active].configure(fg_color="transparent")

        self.active = max(0, min(len(self.buttons) - 1, self.active + step))

        self.buttons[self.active].configure(fg_color=COLOR_PRIMARY_SOFT)

        # Keep it in view
        if isinstance(self.body, ctk.CTkScrollableFrame):

            canvas = self.body._parent_canvas
            top, bottom = canvas.yview()
            where = self.active / len(self.buttons)

            if where < top or where + 1 / len(self.buttons) > bottom:
                canvas.yview_moveto(
                    max(0, self.active - ROWS + 1) / len(self.buttons)
                    if step > 0 else where
                )

    def on_click(self, event):

        popup = self.popup

        inside = (
            popup.winfo_rootx() <= event.x_root
            < popup.winfo_rootx() + popup.winfo_width()
            and popup.winfo_rooty() <= event.y_root
            < popup.winfo_rooty() + popup.winfo_height()
        )

        if not inside:
            self.close()

    def close(self):

        if self.popup:

            self.popup.grab_release()
            self.popup.destroy()

            self.popup = None
            self.buttons = []
