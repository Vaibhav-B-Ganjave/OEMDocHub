"""Writes the impact analysis workbook, laid out like past ones: a filterable
table with one row per package, then the package count and total size."""

import math
import os
import re

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo

from app.config import OUTPUT_FOLDER, ADO_WORKITEM_URL
from app.features.impact_analysis.impact_helpers import (
    package_text,
    total_size_text
)


FONT = "Cambria"
SIZE = 12

HEADINGS = [
    ("OEM", 19.2),
    ("CAD", 13.8),
    ("US ID", 11.7),
    ("Release ID", 26.5),
    ("Details", 74.3),
    ("Impact Area", 21.4),
    ("Impact Description", 30.4),
    ("Impacted Packages", 82.7),
    ("New Package", 82.7),
    ("Predeployable?", 18.8)
]

COLUMNS = "ABCDEFGHIJ"

HEADER_FILL = PatternFill("solid", fgColor="4472C4")
TOTAL_FILL = PatternFill("solid", fgColor="FFFF00")

# Predeployable? cell colours, as past impact analyses shade them
NO_FILL = PatternFill("solid", bgColor="F4B183", fgColor="F4B183")
YES_FILL = PatternFill("solid", bgColor="00B0F0", fgColor="00B0F0")

LINK_COLOR = "0563C1"

THIN = Side(style="thin")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

# Columns centred across; the rest read from the left
CENTRED = "ABCJ"

# Package cells: characters that fit on a line, and points per line
LINE_CHARS = 80
LINE_HEIGHT = 16
MIN_ROW_HEIGHT = 70.5


class ImpactGenerator:

    def generate(self, data, output_file=None):
        """data: release, file_name, and packages - each with oem, cad,
        story_id, story_title, vdi, description, old, new (id, size, unit,
        location) and predeployable. Returns the saved path."""

        workbook = Workbook()

        sheet = workbook.active
        sheet.title = "Sheet1"

        for column, (heading, width) in zip(COLUMNS, HEADINGS):

            sheet.column_dimensions[column].width = width

            cell = sheet[f"{column}1"]

            cell.value = heading
            cell.font = Font(name=FONT, size=SIZE, bold=True, color="FFFFFF")
            cell.fill = HEADER_FILL
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = BOX

        packages = data["packages"]

        for row, package in enumerate(packages, start=2):
            self.write_package(sheet, row, data, package)

        last = len(packages) + 1

        # Filter arrows on the headings, as in past files
        table = Table(displayName="Table1", ref=f"A1:J{last}")

        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleLight9",
            showRowStripes=True
        )

        sheet.add_table(table)

        self.add_predeployable_choices(sheet, last)

        self.write_totals(sheet, last + 1, packages)

        if not output_file:

            os.makedirs(OUTPUT_FOLDER, exist_ok=True)

            output_file = os.path.join(
                OUTPUT_FOLDER,
                safe_file_name(data["file_name"]) + ".xlsx"
            )

        workbook.save(output_file)

        return output_file

    def write_package(self, sheet, row, data, package):

        values = row_values(data, package)

        story_id = package["story_id"]

        for column, value in zip(COLUMNS, values):

            cell = sheet[f"{column}{row}"]

            cell.value = value
            cell.font = Font(name=FONT, size=SIZE)
            cell.border = BOX

            cell.alignment = Alignment(
                horizontal="center" if column in CENTRED else None,
                vertical="center",
                wrap_text=column in "HIJ"
            )

        # Details links to the user story in Azure DevOps
        if story_id.isdigit():

            cell = sheet[f"E{row}"]

            cell.hyperlink = ADO_WORKITEM_URL.format(id=story_id)
            cell.font = Font(name=FONT, size=SIZE, underline="single",
                             color=LINK_COLOR)

        # Tall enough for the longest package cell once it wraps
        lines = max(
            sum(
                max(1, math.ceil(len(line) / LINE_CHARS))
                for line in str(sheet[f"{column}{row}"].value).split("\n")
            )
            for column in "HI"
        )

        sheet.row_dimensions[row].height = max(
            MIN_ROW_HEIGHT,
            lines * LINE_HEIGHT + 22
        )

    def add_predeployable_choices(self, sheet, last):

        cells = f"J2:J{last}"

        choices = DataValidation(type="list", formula1='"Yes,No"',
                                 allow_blank=True)

        choices.add(cells)

        sheet.add_data_validation(choices)

        sheet.conditional_formatting.add(
            cells,
            FormulaRule(formula=['NOT(ISERROR(SEARCH("No",J2)))'],
                        fill=NO_FILL)
        )

        sheet.conditional_formatting.add(
            cells,
            FormulaRule(formula=['NOT(ISERROR(SEARCH("Yes",J2)))'],
                        fill=YES_FILL)
        )

    def write_totals(self, sheet, first, packages):

        totals = total_rows(packages)

        for row, (label, value) in enumerate(totals, start=first):

            sheet.row_dimensions[row].height = 22

            sheet[f"H{row}"] = label
            sheet[f"I{row}"] = value

            for column in COLUMNS:

                cell = sheet[f"{column}{row}"]

                cell.font = Font(name=FONT, size=SIZE)
                cell.border = BOX
                cell.alignment = Alignment(horizontal="left",
                                           vertical="center")

                if column in "HI":
                    cell.fill = TOTAL_FILL


def row_values(data, package):
    """One package's cells, in HEADINGS order: as written to the workbook
    and shown in the preview."""

    story_id = package["story_id"]

    details = (
        f"User Story {story_id}: {package['story_title']}"
        if story_id
        else package["story_title"]
    )

    return [
        package["oem"],
        package["cad"],
        int(story_id) if story_id.isdigit() else story_id,
        data["release"],
        details,
        f"VDI Update Required: {package['vdi']}",
        package["description"],
        # NA when it's a new package, with nothing before it
        package_text(*package["old"]) if package["has_old"] else "NA",
        package_text(*package["new"]),
        package["predeployable"]
    ]


def total_rows(packages):
    """The yellow rows under the table: (label, value)."""

    return [
        ("Total Number of Packages Updated", len(packages)),
        (
            "Total Size of Packages Updated",
            total_size_text(
                (package["new"][1], package["new"][2])
                for package in packages
                if package["new"][1] is not None
            )
        )
    ]


def safe_file_name(name):

    # Release names may contain characters Windows forbids
    return re.sub(r'[\\/:*?"<>|]', "_", name).strip(" .")
