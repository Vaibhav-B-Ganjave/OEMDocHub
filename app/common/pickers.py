"""Date and time fields that open a picker, so nothing has to be typed."""

import calendar
import tkinter as tk

from datetime import date

import customtkinter as ctk

from app.common.theme import (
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
    ICON_CALENDAR,
    ICON_CLOCK
)


WEEKDAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]

HOURS = list(range(1, 13))
MINUTES = list(range(0, 60, 5))

# Time picker columns: rows shown at once, and each row's height
COLUMN_ROWS = 5
ROW_HEIGHT = 34


def format_day(day):
    """Thu, 26 Nov 2026 - day and month can't be mixed up."""

    return f"{day:%a}, {day.day} {day:%b %Y}"


def format_clock(hour, minute):
    """8:00 AM from a 24-hour hour."""

    return f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"


class PopupField(ctk.CTkFrame):
    """Looks like an entry; clicking it opens a panel underneath.

    Subclasses fill the panel in build_popup and show their value with
    show_text.  ui: the main window, for its fonts.
    """

    icon_text = ""

    def __init__(self, parent, ui, placeholder="", command=None):

        super().__init__(
            parent,
            height=42,
            corner_radius=8,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            fg_color=COLOR_INPUT_BG,
            cursor="hand2"
        )

        self.ui = ui
        self.placeholder = placeholder
        self.command = command

        self.popup = None

        self.pack_propagate(False)

        self.text = ctk.CTkLabel(
            self,
            text=placeholder,
            font=ui.font_body,
            text_color=COLOR_PLACEHOLDER,
            anchor="w",
            cursor="hand2"
        )

        self.text.pack(side="left", fill="x", expand=True, padx=(10, 0))

        self.icon = ctk.CTkLabel(
            self,
            text=self.icon_text,
            width=36,
            font=ui.font_icon_small,
            text_color=COLOR_PRIMARY,
            cursor="hand2"
        )

        self.icon.pack(side="right", padx=(0, 6))

        for widget in (self, self.text, self.icon):

            widget.bind("<Button-1>", lambda e: self.toggle(), add="+")
            widget.bind("<Enter>", lambda e: self.hover(True), add="+")
            widget.bind("<Leave>", lambda e: self.hover(False), add="+")

    def show_text(self, text):

        self.text.configure(
            text=text or self.placeholder,
            text_color=COLOR_TEXT if text else COLOR_PLACEHOLDER
        )

    def hover(self, inside):

        self.configure(
            border_color=COLOR_PRIMARY if inside or self.popup
            else COLOR_INPUT_BORDER
        )

    # ===========================
    # POPUP
    # ===========================

    def toggle(self):

        if self.popup:
            self.close()

        else:
            self.open()

    def open(self):

        # Plain Toplevel: placed in real pixels, under the field
        self.popup = tk.Toplevel(self)
        self.popup.overrideredirect(True)
        self.popup.configure(bg=COLOR_BORDER)
        self.popup.attributes("-topmost", True)

        # Hidden until it's in place and ready, so it doesn't flash in
        # the corner of the screen first
        self.popup.attributes("-alpha", 0.0)

        card = ctk.CTkFrame(
            self.popup,
            fg_color=COLOR_SURFACE,
            corner_radius=0
        )

        # 1px frame round the panel
        card.pack(padx=1, pady=1)

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(padx=12, pady=12)

        self.build_popup(body)

        self.popup.update_idletasks()

        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 4

        # Opens upwards when there's no room below
        if y + self.popup.winfo_reqheight() > self.winfo_screenheight():
            y = self.winfo_rooty() - self.popup.winfo_reqheight() - 4

        self.popup.geometry(f"+{x}+{y}")

        self.popup.update()

        self.before_show()

        # Fully drawn before it becomes visible
        self.popup.update()
        self.popup.attributes("-alpha", 1.0)

        # Clicks anywhere come here while open; one outside closes it
        self.popup.grab_set()
        self.popup.bind("<Button-1>", self.on_click, add="+")
        self.popup.bind("<Escape>", lambda e: self.close())
        self.popup.focus_set()

        self.hover(True)

    def close(self):

        if self.popup:

            self.popup.grab_release()
            self.popup.destroy()

            self.popup = None

        self.hover(False)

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

    def build_popup(self, body):

        raise NotImplementedError

    def before_show(self):
        """Called once the panel is laid out, just before it shows."""

    # ===========================
    # SHARED POPUP BUILDERS
    # ===========================

    def choice_button(self, parent, text, command, width=38):

        return ctk.CTkButton(
            parent,
            text=text,
            width=width,
            height=32,
            corner_radius=6,
            border_width=1,
            font=self.ui.font_small,
            command=command
        )

    def style_choice(self, button, chosen, outlined=False, faded=False):

        button.configure(
            fg_color=COLOR_PRIMARY if chosen else COLOR_SURFACE,
            hover_color=COLOR_PRIMARY_HOVER if chosen else COLOR_PRIMARY_SOFT,
            text_color="white" if chosen
            else COLOR_PLACEHOLDER if faded
            else COLOR_TEXT,
            border_color=COLOR_PRIMARY if chosen or outlined
            else COLOR_SURFACE
        )

    def link_button(self, parent, text, command, color=COLOR_PRIMARY):

        return ctk.CTkButton(
            parent,
            text=text,
            width=70,
            height=28,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLOR_PRIMARY_SOFT,
            text_color=color,
            font=self.ui.font_badge,
            command=command
        )

    def section_label(self, parent, text):

        ctk.CTkLabel(
            parent,
            text=text,
            font=self.ui.font_tiny,
            text_color=COLOR_MUTED,
            anchor="w",
            height=20
        ).pack(fill="x", pady=(6, 2))


class DatePicker(PopupField):
    """A date field with a month calendar."""

    icon_text = ICON_CALENDAR

    def __init__(self, parent, ui, placeholder="Pick a date", command=None):

        super().__init__(parent, ui, placeholder, command)

        self.value = None

    def get(self):
        """The picked date, or None."""

        return self.value

    def set(self, day):

        self.value = day

        self.show_text(format_day(day) if day else "")

        if self.command:
            self.command(day)

    def open(self):

        shown = self.value or date.today()

        self.month = (shown.year, shown.month)

        super().open()

    def build_popup(self, body):

        # Month and year with arrows either side

        head = ctk.CTkFrame(body, fg_color="transparent")
        head.pack(fill="x", pady=(0, 8))

        self.arrow_button(head, "‹", -1).pack(side="left")
        self.arrow_button(head, "›", 1).pack(side="right")

        self.month_label = ctk.CTkLabel(
            head,
            text="",
            font=self.ui.font_label,
            text_color=COLOR_TEXT
        )

        self.month_label.pack(side="left", fill="x", expand=True)

        grid = ctk.CTkFrame(body, fg_color="transparent")
        grid.pack()

        for column, name in enumerate(WEEKDAYS):

            ctk.CTkLabel(
                grid,
                text=name,
                width=38,
                height=24,
                font=self.ui.font_tiny,
                text_color=COLOR_MUTED
            ).grid(row=0, column=column, padx=1)

        # Six weeks always fits a month; unused ones are hidden
        self.day_buttons = []

        for week in range(6):

            for column in range(7):

                button = self.choice_button(grid, "", None)
                button.grid(row=week + 1, column=column, padx=1, pady=1)

                self.day_buttons.append(button)

        foot = ctk.CTkFrame(body, fg_color="transparent")
        foot.pack(fill="x", pady=(8, 0))

        self.link_button(
            foot,
            "Today",
            lambda: self.pick(date.today())
        ).pack(side="left")

        if self.value:

            self.link_button(
                foot,
                "Clear",
                lambda: self.pick(None),
                color=COLOR_MUTED
            ).pack(side="right")

        self.show_month()

    def arrow_button(self, parent, text, step):

        return ctk.CTkButton(
            parent,
            text=text,
            width=32,
            height=28,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLOR_PRIMARY_SOFT,
            text_color=COLOR_TEXT,
            font=self.ui.font_card_title,
            command=lambda: self.move_month(step)
        )

    def move_month(self, step):

        year, month = self.month

        month += step

        self.month = (year + (month - 1) // 12, (month - 1) % 12 + 1)

        self.show_month()

    def show_month(self):

        year, month = self.month

        self.month_label.configure(text=f"{calendar.month_name[month]} {year}")

        weeks = calendar.Calendar(firstweekday=0).monthdatescalendar(
            year,
            month
        )

        days = [day for week in weeks for day in week]

        today = date.today()

        for index, button in enumerate(self.day_buttons):

            if index >= len(days):

                button.grid_remove()

                continue

            button.grid()

            day = days[index]

            button.configure(
                text=str(day.day),
                command=lambda d=day: self.pick(d)
            )

            # Today gets an outline; other months' days are faded
            self.style_choice(
                button,
                chosen=day == self.value,
                outlined=day == today,
                faded=day.month != month
            )

    def pick(self, day):

        self.close()

        self.set(day)


class TimePicker(PopupField):
    """A time field with hour, minute and AM / PM columns."""

    icon_text = ICON_CLOCK

    def __init__(self, parent, ui, hour=8, minute=0, command=None):

        super().__init__(parent, ui, "Pick a time", command)

        self.hour = hour
        self.minute = minute

        self.show_text(format_clock(hour, minute))

    def get(self):
        """(hour 0-23, minute)."""

        return self.hour, self.minute

    def set(self, hour, minute):

        self.hour = hour
        self.minute = minute

        self.show_text(format_clock(hour, minute))

        if self.popup:
            self.show_choices()

        if self.command:
            self.command(hour, minute)

    def build_popup(self, body):

        # Hour, minute and AM / PM side by side, like the Windows clock

        columns = ctk.CTkFrame(body, fg_color="transparent")
        columns.pack()

        self.hour_buttons, self.hour_list = self.choice_column(
            columns, 0, "Hour", HOURS, str, self.pick_hour
        )

        self.minute_buttons, self.minute_list = self.choice_column(
            columns, 1, "Minute", MINUTES, lambda m: f"{m:02d}",
            self.pick_minute
        )

        self.half_buttons, _ = self.choice_column(
            columns, 2, "AM / PM", ["AM", "PM"], str, self.pick_half,
            scroll=False
        )

        foot = ctk.CTkFrame(body, fg_color="transparent")
        foot.pack(fill="x", pady=(10, 0))

        ctk.CTkButton(
            foot,
            text="Done",
            width=80,
            height=30,
            corner_radius=6,
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            text_color="white",
            font=self.ui.font_badge,
            command=self.close
        ).pack(side="right")

        self.show_choices()

    def choice_column(self, parent, column, title, values, label, command,
                      scroll=True):
        """A titled column of buttons; scrolls when it's long."""

        ctk.CTkLabel(
            parent,
            text=title,
            font=self.ui.font_tiny,
            text_color=COLOR_MUTED,
            height=22
        ).grid(row=0, column=column, padx=6)

        if scroll:

            holder = ctk.CTkScrollableFrame(
                parent,
                width=60,
                height=COLUMN_ROWS * ROW_HEIGHT,
                fg_color=COLOR_INPUT_BG,
                corner_radius=8,
                scrollbar_button_color=COLOR_BORDER,
                scrollbar_button_hover_color=COLOR_INPUT_BORDER
            )

        else:

            holder = ctk.CTkFrame(
                parent,
                width=76,
                fg_color=COLOR_INPUT_BG,
                corner_radius=8
            )

        holder.grid(row=1, column=column, sticky="n", padx=6)

        buttons = {}

        for value in values:

            button = ctk.CTkButton(
                holder,
                text=label(value),
                width=56,
                height=ROW_HEIGHT - 4,
                corner_radius=6,
                border_width=0,
                font=self.ui.font_body,
                command=lambda v=value: command(v)
            )

            button.pack(padx=4, pady=2)

            buttons[value] = button

        return buttons, holder if scroll else None

    def before_show(self):

        # Opens with the picked hour and minute already in view
        self.scroll_to_choices()

    def scroll_to_choices(self):

        if not self.popup:
            return

        for holder, values, chosen in (
            (self.hour_list, HOURS, self.hour % 12 or 12),
            (self.minute_list, MINUTES, self.minute)
        ):

            index = values.index(chosen) if chosen in values else 0

            # The picked one sits in the middle of the column
            first = max(0, index - COLUMN_ROWS // 2)

            holder._parent_canvas.yview_moveto(first / len(values))

    def show_choices(self):

        current_half = "AM" if self.hour < 12 else "PM"

        for buttons, chosen in (
            (self.hour_buttons, self.hour % 12 or 12),
            (self.minute_buttons, self.minute),
            (self.half_buttons, current_half)
        ):

            for value, button in buttons.items():

                picked = value == chosen

                button.configure(
                    fg_color=COLOR_PRIMARY if picked else COLOR_INPUT_BG,
                    hover_color=COLOR_PRIMARY_HOVER if picked
                    else COLOR_PRIMARY_SOFT,
                    text_color="white" if picked else COLOR_TEXT
                )

    def pick_hour(self, hour):

        # Keeps AM / PM as it was
        self.set(hour % 12 + (12 if self.hour >= 12 else 0), self.minute)

    def pick_minute(self, minute):

        self.set(self.hour, minute)

    def pick_half(self, half):

        self.set(self.hour % 12 + (12 if half == "PM" else 0), self.minute)
