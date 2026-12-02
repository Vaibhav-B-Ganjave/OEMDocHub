"""A small switch between a few choices, e.g. Yes / No."""

import customtkinter as ctk

from app.common.theme import (
    COLOR_INPUT_BG,
    COLOR_INPUT_BORDER,
    COLOR_MUTED,
    COLOR_PRIMARY,
    COLOR_PRIMARY_HOVER,
    COLOR_PRIMARY_SOFT
)


class Toggle(ctk.CTkFrame):
    """Joined buttons; the chosen one is filled, with white text.

    ui: the main window, for its fonts.
    """

    def __init__(self, parent, ui, values, default, command=None,
                 button_width=56):

        super().__init__(
            parent,
            height=42,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_INPUT_BG
        )

        self.command = command
        self.value = default

        self.buttons = {}

        for value in values:

            button = ctk.CTkButton(
                self,
                text=value,
                width=button_width,
                height=34,
                corner_radius=6,
                font=ui.font_badge,
                command=lambda v=value: self.pick(v)
            )

            button.pack(side="left", padx=3, pady=3)

            self.buttons[value] = button

        self.show()

    def get(self):

        return self.value

    def set(self, value):

        self.value = value

        self.show()

    def pick(self, value):

        self.set(value)

        if self.command:
            self.command(value)

    def show(self):

        for value, button in self.buttons.items():

            chosen = value == self.value

            button.configure(
                fg_color=COLOR_PRIMARY if chosen else COLOR_INPUT_BG,
                hover_color=COLOR_PRIMARY_HOVER if chosen
                else COLOR_PRIMARY_SOFT,
                text_color="white" if chosen else COLOR_MUTED
            )
