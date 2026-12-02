"""Text and totals behind the impact analysis workbook."""

import re


# OEM "All" is for changes that reach every OEM application
OEM_EXTRA = ["All"]

CAD_OPTIONS = ["Catia", "NX", "Creo", "TCIC", "AWC"]

SIZE_UNITS = ["KB", "MB", "GB"]
DEFAULT_SIZE_UNIT = "MB"

# MB in one of each unit
UNIT_MB = {"KB": 1 / 1024, "MB": 1, "GB": 1024}

YES_NO = ["Yes", "No"]


def parse_size(text):
    """A plain number, as typed beside its unit: 23.52 -> 23.52."""

    text = text.strip().replace(",", ".")

    try:
        size = float(text)

    except ValueError:
        return None

    return size if size >= 0 else None


def format_number(number):
    """23.52, 3, 85.2 - no trailing zeros."""

    return f"{number:.2f}".rstrip("0").rstrip(".")


def package_text(package_id, size, unit, location):
    """The three lines of a package cell, as in past impact analyses:

    PackageID: 64993
    Package Size: 23.52mb
    Package Location: C:\\tcplm\\Environments\\...
    """

    size_text = (
        f"{format_number(size)}{unit.lower()}"
        if size is not None
        else ""
    )

    return (
        f"PackageID: {package_id}\n"
        f"Package Size: {size_text}\n"
        f"Package Location: {location}"
    )


def total_size_text(sizes):
    """Sum of (size, unit) pairs: 48 MB, 3.5 MB, 850 KB."""

    total = sum(size * UNIT_MB[unit] for size, unit in sizes)

    if total >= 1024:
        return f"{format_number(round(total / 1024, 1))} GB"

    if total >= 1:
        return f"{format_number(round(total, 1))} MB"

    return f"{format_number(round(total * 1024))} KB"


def impact_description(package_name, new_package=False):
    """Updated PAG_R34, or Created new package for QCClientFiles when
    there was no package before - unless it already says what was done."""

    name = " ".join(package_name.split())

    if re.match(
        r"(updated|added|removed|deleted|created|deployed|replaced|new)\b",
        name,
        re.I
    ):
        return name

    if new_package:
        return f"Created new package for {name}"

    return f"Updated {name}"


def story_label(story_id, title):
    """Shown in the package's User Story list: 386655 - Update Porsche..."""

    short = title if len(title) <= 50 else title[:47].rstrip() + "..."

    return f"{story_id} - {short}" if story_id else short


# File names used for past impact analyses; {release} is the release ID
FILE_NAME_FORMATS = [
    "Impact_Analysis for {release}",
    "Impact Analysis_{release}"
]


def file_name_suggestions(release):

    return [
        name.format(release=release).strip(" _")
        for name in FILE_NAME_FORMATS
    ]
