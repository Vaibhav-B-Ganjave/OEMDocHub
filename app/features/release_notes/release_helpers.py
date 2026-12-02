"""Text the release notes fill in automatically when a field is left empty."""

import re


def ordinal_suffix(day):

    if 11 <= day % 100 <= 13:
        return "th"

    return {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


def release_date_parts(date):
    """(day, suffix, rest) of a picked date, e.g. 13, th, JULY 2026;
    empty when no date is picked."""

    if not date:
        return "", "", ""

    return (
        str(date.day),
        ordinal_suffix(date.day),
        " " + date.strftime("%B %Y").upper()
    )


# "1. ", "2) ", "a. ", "b) ", "- ", "• " typed at the start of a line; the
# space after it keeps names like "11.0.9" or "7zip" whole
LIST_MARKER = re.compile(r"^\s*(?:(?:\d{1,3}|[a-zA-Z])[.)]|[-–•*])\s+")


def list_lines(text):
    """One item per non-empty line, without any numbering typed by hand.

    The document numbers the items itself.
    """

    items = []

    for line in text.splitlines():

        line = LIST_MARKER.sub("", line).strip()

        if line:
            items.append(line)

    return items


# "User Story 373622: Title", "373622 - Title", "#373622 Title", ...
# A bare number needs 5+ digits, so a title like "2026 rollout" stays a title
USER_STORY = re.compile(
    r"^\s*(?:(?:user\s*story\s*#?|#)\s*(\d+)|(\d{5,}))"
    r"\s*[:\-–—.]?\s*(.*)$",
    re.I | re.S
)


def split_user_story(text):
    """(id, title) from a line copied from Azure DevOps.

    Text without a leading work item number is all title.
    """

    text = " ".join(text.split())

    match = USER_STORY.match(text)

    if match:
        return match.group(1) or match.group(2), match.group(3).strip()

    return "", text


def format_download_size(text, unit="MB"):

    # "178" with MB picked reads as 178 MB; "1.2 GB" typed in full stays
    text = text.strip()

    if re.fullmatch(r"\d+([.,]\d+)?", text):
        return f"{text} {unit}"

    return text


def build_changes(package_names):

    # One change per package when the Changes field is left empty
    return [f"Updated {package}" for package in package_names]


def build_file_name(release_name):

    return f"Release notes-{release_name}".strip()
