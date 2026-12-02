"""Writes the deployment plan workbook.

Laid out like past CCB deployment plans, with live formulas: change the
start time in D3 and every row and time zone follows, as before.
"""

import os
import re

from datetime import time

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from app.config import OUTPUT_FOLDER
from app.features.deployment_plan.plan_helpers import (
    ZONES,
    WINTER_OFFSETS,
    SUMMER_OFFSETS
)


DATE_FORMAT = "[$-409]m/d/yy\\ h:mm\\ AM/PM;@"
DURATION_FORMAT = "[hh]:mm"
OFFSET_FORMAT = "m/d/yy\\ h:mm;@"

FONT = "Calibri"

HEADER_FILL = PatternFill("solid", fgColor="7B7B7B")
ACTIVITY_FILL = PatternFill("solid", fgColor="DBDBDB")
CELL_FILL = PatternFill("solid", fgColor="FFF2CC")

THIN = Side(style="thin")
MEDIUM = Side(style="medium")

# Column widths of past plans
WIDTHS = {
    "A": 4.5, "B": 36.8, "C": 6.5, "D": 17.5, "E": 17.5, "F": 17.5,
    "G": 17.5, "H": 17.5, "I": 17.5, "J": 17.5, "K": 17.5, "L": 29.8
}

FIRST_ROW = 3

# Start / end column pair of each zone, in ZONES order
ZONE_COLUMNS = [("D", "E"), ("F", "G"), ("H", "I"), ("J", "K")]


def offset_formula(hours):
    """=(9.5/24), as past plans write them."""

    return f"=({hours:g}/24)"


class PlanGenerator:

    def generate(self, data, output_file=None):
        """data: release_name, file_name, start, offsets and activities
        (name, minutes, starts, responsible). Returns the saved path."""

        workbook = Workbook()

        sheet = workbook.active
        sheet.title = "Sheet1"

        for column, width in WIDTHS.items():
            sheet.column_dimensions[column].width = width

        activities = data["activities"]

        last_row = FIRST_ROW + len(activities) - 1

        # The offsets table sits two blank rows under the plan
        offsets_head = last_row + 3

        offset_rows = {
            zone: offsets_head + 1 + index
            for index, (zone, _) in enumerate(ZONES)
        }

        self.write_header(sheet)

        for index, activity in enumerate(activities):

            self.write_activity(
                sheet,
                FIRST_ROW + index,
                activity,
                data["start"],
                offset_rows
            )

        self.draw_outline(sheet, last_row)

        self.write_offsets(sheet, offsets_head, data["offsets"])

        # openpyxl stores formulas without results; Excel works them out
        workbook.calculation.fullCalcOnLoad = True

        if not output_file:

            os.makedirs(OUTPUT_FOLDER, exist_ok=True)

            output_file = os.path.join(
                OUTPUT_FOLDER,
                safe_file_name(data["file_name"]) + ".xlsx"
            )

        workbook.save(output_file)

        return output_file

    def write_header(self, sheet):

        sheet.row_dimensions[2].height = 15

        headings = [("B2", "Activity"), ("C2", "Time"), ("L2", "Responsible")]

        for (start, end), (_, title) in zip(ZONE_COLUMNS, ZONES):

            sheet.merge_cells(f"{start}2:{end}2")

            headings.append((f"{start}2", title))

        for coordinate, text in headings:
            sheet[coordinate] = text

        for column in "BCDEFGHIJKL":

            cell = sheet[f"{column}2"]

            cell.font = Font(
                name=FONT,
                size=10 if column == "B" else 9,
                bold=True,
                color="FFFFFF"
            )

            cell.fill = HEADER_FILL

            cell.alignment = Alignment(horizontal="center", vertical="center")

            cell.border = Border(left=THIN, right=THIN, top=MEDIUM,
                                 bottom=THIN)

    def write_activity(self, sheet, row, activity, start, offset_rows):

        sheet[f"B{row}"] = activity["name"]

        minutes = activity["minutes"]

        # Up to a day fits a time; longer runs need a day count
        sheet[f"C{row}"] = (
            time(minutes // 60, minutes % 60)
            if minutes < 24 * 60
            else minutes / (24 * 60)
        )

        starts = activity["starts"]

        if starts == "start":
            sheet[f"D{row}"] = start

        else:

            kind, index = starts

            source = "E" if kind == "after" else "D"

            sheet[f"D{row}"] = f"={source}{FIRST_ROW + index}"

        sheet[f"E{row}"] = f"=D{row}+C{row}"

        for zone, (start_column, end_column) in zip(
            [zone for zone, _ in ZONES[1:]],
            ZONE_COLUMNS[1:]
        ):

            offset = f"$D${offset_rows[zone]}"

            sheet[f"{start_column}{row}"] = f"=$D{row}+{offset}"
            sheet[f"{end_column}{row}"] = f"=$E{row}+{offset}"

        sheet[f"L{row}"] = activity["responsible"]

        sheet.row_dimensions[row].height = 13

        for column in "BCDEFGHIJKL":

            cell = sheet[f"{column}{row}"]

            cell.font = Font(name=FONT, size=10 if column == "B" else 9)

            cell.fill = ACTIVITY_FILL if column == "B" else CELL_FILL

            if column == "C":

                cell.number_format = DURATION_FORMAT
                cell.alignment = Alignment(horizontal="center",
                                           vertical="center")

            else:

                cell.alignment = Alignment(horizontal="left",
                                           vertical="center")

                if column not in "BL":
                    cell.number_format = DATE_FORMAT

            # Lines between the activity, time and each zone's pair
            cell.border = Border(
                left=THIN if column in "CDFHJL" else None,
                right=THIN if column in "BCEGIK" else None
            )

    def draw_outline(self, sheet, last_row):
        """Medium frame round the whole plan."""

        for row in range(2, last_row + 1):

            for column in "BCDEFGHIJKL":

                cell = sheet[f"{column}{row}"]
                border = cell.border

                cell.border = Border(
                    left=MEDIUM if column == "B" else border.left,
                    right=MEDIUM if column == "L" else border.right,
                    top=border.top,
                    bottom=MEDIUM if row == last_row else border.bottom
                )

    def write_offsets(self, sheet, head_row, offsets):

        small = Font(name=FONT, size=9)
        centre = Alignment(horizontal="center", vertical="center")

        for column, text in (("D", "Actual"), ("E", "Winter"),
                             ("F", "Summer")):

            cell = sheet[f"{column}{head_row}"]

            cell.value = text
            cell.font = Font(name=FONT, size=9, bold=column == "D")
            cell.alignment = centre

        for index, (zone, _) in enumerate(ZONES, start=1):

            row = head_row + index

            label = sheet[f"C{row}"]
            label.value = zone
            label.font = small
            label.alignment = centre

            for column, hours in (
                ("D", offsets[zone]),
                ("E", WINTER_OFFSETS[zone]),
                ("F", SUMMER_OFFSETS[zone])
            ):

                cell = sheet[f"{column}{row}"]

                cell.value = offset_formula(hours) if hours else time(0, 0)
                cell.font = small
                cell.number_format = OFFSET_FORMAT


def safe_file_name(name):

    # Release names may contain characters Windows forbids
    return re.sub(r'[\\/:*?"<>|]', "_", name).strip(" .")
