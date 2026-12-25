"""Charts for the Deployment Dashboard, drawn on a canvas in the app's
colours. Each redraws to its width and shows a tooltip on hover."""

import math
import tkinter as tk

from app.common.theme import (
    COLOR_BORDER,
    COLOR_ERROR,
    COLOR_MUTED,
    COLOR_SUCCESS,
    COLOR_SUCCESS_SOFT,
    COLOR_SURFACE,
    COLOR_TEXT,
    FONT_FAMILY
)
from app.features.deployment_dashboard.dashboard_data import (
    long_day,
    percent,
    short_day
)


COLOR_NO_OUTPUT = "#9AA6B8"
COLOR_PENDING = "#CBD3DF"
COLOR_HOVER = "#F1F4F9"


def nice_axis(value):
    """A round top for the axis and its ticks: steps of 1, 2, 2.5 or 5
    times a power of ten, at most 5 of them."""

    value = max(value, 1)

    magnitude = 10 ** math.floor(math.log10(value / 5)) if value >= 5 else 1

    step = next(
        k * magnitude for k in (1, 2, 2.5, 5, 10) if k * magnitude * 5 >= value
    )

    top = math.ceil(value / step) * step

    ticks = []
    tick = 0

    while tick <= top + 1e-9:
        ticks.append(round(tick, 2))
        tick += step

    return top, ticks


def tick_text(value):

    return f"{value:g}"


class Chart(tk.Canvas):
    """A canvas of the given height (unscaled) that redraws on resize."""

    def __init__(self, parent, ui, height):

        self.ui = ui
        self.scale = parent._get_widget_scaling() \
            if hasattr(parent, "_get_widget_scaling") else 1

        super().__init__(
            parent,
            height=self.px(height),
            bg=COLOR_SURFACE,
            highlightthickness=0,
            borderwidth=0
        )

        self.rows = []
        self.hover = None

        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Motion>", self.on_motion)
        self.bind("<Leave>", lambda e: self.set_hover(None))

    def px(self, value):

        return round(value * self.scale)

    def font(self, size, bold=False):

        return (FONT_FAMILY, -self.px(size), "bold" if bold else "normal")

    def show(self, rows, **extra):

        self.rows = rows
        self.extra = extra
        self.hover = None

        self.redraw()

    def redraw(self):

        self.delete("all")

        width = self.winfo_width()

        if width <= 1:
            return

        if not self.rows:

            self.create_text(
                width / 2,
                self.winfo_height() / 2,
                text=self.empty_text,
                fill=COLOR_MUTED,
                font=self.font(13)
            )

            return

        self.draw(width, self.winfo_height())

        if self.hover is not None:
            self.draw_tip(self.hover)

    # Plot area shared by the date charts

    def frame(self, width, height, top_value):

        left, right = self.px(44), self.px(10)
        top, bottom = self.px(22), self.px(58)

        self.left, self.right = left, width - right
        self.top, self.bottom = top, height - bottom

        self.band = (self.right - self.left) / len(self.rows)

        top_value, ticks = nice_axis(top_value)

        self.top_value = top_value

        for tick in ticks:

            y = self.y(tick)

            self.create_line(self.left, y, self.right, y, fill=COLOR_BORDER)

            self.create_text(
                self.left - self.px(8), y,
                text=tick_text(tick),
                anchor="e",
                fill=COLOR_MUTED,
                font=self.font(11)
            )

        # Day labels, slanted; every few days when they're crowded
        every = max(1, math.ceil(self.px(44) / self.band))

        for index, row in enumerate(self.rows):

            if index % every:
                continue

            self.create_text(
                self.x_mid(index),
                self.bottom + self.px(8),
                text=short_day(row["date"]),
                anchor="e",
                angle=40,
                fill=COLOR_MUTED,
                font=self.font(11)
            )

    def y(self, value):

        return self.bottom - value / self.top_value * (self.bottom - self.top)

    def x_mid(self, index):

        return self.left + self.band * index + self.band / 2

    def on_motion(self, event):

        if not self.rows or not hasattr(self, "band"):
            return

        index = int((event.x - self.left) // self.band)

        inside = 0 <= index < len(self.rows) \
            and self.top <= event.y <= self.bottom

        self.set_hover(index if inside else None)

    def set_hover(self, index):

        if index != self.hover:

            self.hover = index
            self.redraw()

    def draw_tip(self, index):
        """A small card with the day's numbers beside its bar."""

        lines = self.tip_lines(self.rows[index])

        x0 = self.left + self.band * index

        self.create_rectangle(
            x0, self.top, x0 + self.band, self.bottom,
            fill=COLOR_HOVER, outline="", tags="band"
        )

        self.tag_lower("band")

        pad = self.px(10)
        line_height = self.px(18)

        width = self.px(190)
        height = pad * 2 + line_height * len(lines)

        x = x0 + self.band + self.px(10)

        if x + width > self.winfo_width():
            x = x0 - width - self.px(10)

        x = max(0, x)
        y = self.top

        self.create_rectangle(
            x, y, x + width, y + height,
            fill=COLOR_SURFACE, outline=COLOR_BORDER
        )

        for number, (label, value, color) in enumerate(lines):

            line_y = y + pad + line_height * number + line_height / 2

            label_x = x + pad

            if color:

                self.create_rectangle(
                    label_x, line_y - self.px(4),
                    label_x + self.px(8), line_y + self.px(4),
                    fill=color, outline=""
                )

                label_x += self.px(14)

            self.create_text(
                label_x, line_y,
                text=label,
                anchor="w",
                fill=COLOR_TEXT,
                font=self.font(12, bold=number == 0)
            )

            if value != "":

                self.create_text(
                    x + width - pad, line_y,
                    text=value,
                    anchor="e",
                    fill=COLOR_TEXT,
                    font=self.font(12)
                )


class ResponsesChart(Chart):
    """Success, failure and no-output responses per day, stacked."""

    empty_text = "No responses yet."

    def draw(self, width, height):

        self.frame(width, height, max(row["total"] for row in self.rows))

        bar = max(2, min(self.band * 0.62, self.px(40)))

        for index, row in enumerate(self.rows):

            x = self.left + self.band * index + (self.band - bar) / 2
            base = 0

            for value, color in (
                (row["success"], COLOR_SUCCESS),
                (row["failed"], COLOR_ERROR),
                (row["no_output"], COLOR_NO_OUTPUT)
            ):

                if not value:
                    continue

                self.create_rectangle(
                    x, self.y(base + value), x + bar, self.y(base),
                    fill=color, outline=COLOR_SURFACE
                )

                base += value

        self.create_line(self.left, self.bottom, self.right, self.bottom,
                         fill=COLOR_MUTED)

    def tip_lines(self, row):

        return [
            (long_day(row["date"]), "", None),
            ("Success", row["success"], COLOR_SUCCESS),
            ("Failure", row["failed"], COLOR_ERROR),
            ("No output", row["no_output"], COLOR_NO_OUTPUT),
            ("Total responses", row["total"], None),
            ("Day success %", percent(row["success"], row["total"]), None)
        ]


class ProgressChart(Chart):
    """Machines deployed so far against the total machines."""

    empty_text = "No deployments yet."

    def draw(self, width, height):

        total = self.extra["total"]
        last = self.rows[-1]["deployed_to_date"]

        self.frame(width, height, max(total, last))

        points = [
            (self.x_mid(index), self.y(row["deployed_to_date"]))
            for index, row in enumerate(self.rows)
        ]

        # Soft area under the line
        area = [(points[0][0], self.y(0))] + points + \
            [(points[-1][0], self.y(0))]

        self.create_polygon(
            [value for point in area for value in point],
            fill=COLOR_SUCCESS_SOFT, outline=""
        )

        # Total machines, dashed
        self.create_line(
            self.left, self.y(total), self.right, self.y(total),
            fill=COLOR_MUTED, dash=(5, 4), width=max(1, self.px(1.5))
        )

        if len(points) > 1:

            self.create_line(
                [value for point in points for value in point],
                fill=COLOR_SUCCESS, width=max(2, self.px(2))
            )

        end_x, end_y = points[-1]
        radius = self.px(4)

        self.create_oval(
            end_x - radius, end_y - radius, end_x + radius, end_y + radius,
            fill=COLOR_SUCCESS, outline=COLOR_SURFACE, width=self.px(2)
        )

        self.create_text(
            end_x - self.px(8), end_y - self.px(12),
            text=f"{percent(last, total)}  ·  {last}/{total}",
            anchor="e",
            fill=COLOR_TEXT,
            font=self.font(12, bold=True)
        )

        self.create_line(self.left, self.bottom, self.right, self.bottom,
                         fill=COLOR_MUTED)

    def tip_lines(self, row):

        total = self.extra["total"]

        return [
            (long_day(row["date"]), "", None),
            ("Newly deployed", row["newly_deployed"], None),
            ("Deployed to date", row["deployed_to_date"], None),
            ("% of total machines",
             percent(row["deployed_to_date"], total), None)
        ]


class CityBars(tk.Canvas):
    """Success, failed and pending machines per city, one bar each.
    Clicking a city calls on_click with its name."""

    ROW = 44

    def __init__(self, parent, ui, on_click):

        self.ui = ui
        self.on_click = on_click
        self.scale = parent._get_widget_scaling()

        super().__init__(
            parent,
            height=self.px(self.ROW),
            bg=COLOR_SURFACE,
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2"
        )

        self.cities = []

        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Button-1>", self.clicked)

    def px(self, value):

        return round(value * self.scale)

    def font(self, size, bold=False):

        return (FONT_FAMILY, -self.px(size), "bold" if bold else "normal")

    def show(self, cities):

        self.cities = cities

        self.configure(height=self.px(self.ROW) * max(1, len(cities)))

        self.redraw()

    def redraw(self):

        self.delete("all")

        width = self.winfo_width()

        if width <= 1:
            return

        if not self.cities:

            self.create_text(
                width / 2, self.px(self.ROW) / 2,
                text="Choose the user list to see cities.",
                fill=COLOR_MUTED,
                font=self.font(13)
            )

            return

        most = max(city["total"] for city in self.cities)

        for index, city in enumerate(self.cities):

            top = self.px(self.ROW) * index

            self.create_text(
                0, top + self.px(12),
                text=city["city"],
                anchor="w",
                fill=COLOR_TEXT,
                font=self.font(13)
            )

            self.create_text(
                width, top + self.px(12),
                text=f"{city['success']}/{city['total']}  ·  "
                     f"{city['success_rate']}%",
                anchor="e",
                fill=COLOR_MUTED,
                font=self.font(12)
            )

            # Bar length by machines, split by status
            length = max(city["total"] / most * width, self.px(4))

            x = 0
            bar_top, bar_bottom = top + self.px(24), top + self.px(32)

            for value, color in (
                (city["success"], COLOR_SUCCESS),
                (city["failed"], COLOR_ERROR),
                (city["pending"], COLOR_PENDING)
            ):

                if not value:
                    continue

                part = length * value / city["total"]

                self.create_rectangle(
                    x, bar_top, x + part, bar_bottom,
                    fill=color, outline=COLOR_SURFACE
                )

                x += part

    def clicked(self, event):

        index = int(event.y // self.px(self.ROW))

        if 0 <= index < len(self.cities):
            self.on_click(self.cities[index]["city"])
