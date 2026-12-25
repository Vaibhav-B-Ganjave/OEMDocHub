"""Times, time zones and the schedule behind the deployment plan."""

import re

from datetime import timedelta


# Each zone's column in the plan and its offset from USA EST in hours.
# EST is the plan's own clock, so it is always 0.
ZONES = [
    ("EST", "USA  EST"),
    ("CET", "Europe  CET"),
    ("IST", "India  IST"),
    ("CST", "China  CST")
]

# US and Europe both on standard time (Nov - Mar)
WINTER_OFFSETS = {"EST": 0, "CET": 6, "IST": 10.5, "CST": 13}

# US and Europe both on daylight saving time (Apr - Oct)
SUMMER_OFFSETS = {"EST": 0, "CET": 6, "IST": 9.5, "CST": 12}

# The "Actual" offsets of past CCB deployment plans; used by default
EXCEL_OFFSETS = {"EST": 0, "CET": 6, "IST": 9.5, "CST": 12}


# The plan as it was run for TcPLM 26.12.03 Client_CAD. The deployment
# team changes each release; it is typed once and fills TEAM_ROWS.
# starts: "start" for the plan start, or ("after" | "with", row index)
DEFAULT_ACTIVITIES = [
    ("Take QA system down", "0:30", "start", ""),
    ("Client and Integration package deployment", "4:00", ("after", 0), ""),
    ("IT testing", "0:30", ("after", 1), ""),
    ("QA validation", "1:00", ("after", 2), "QA team"),
    ("Business validation", "1:00", ("with", 3), ""),
    ("Go/NoGo Meeting", "0:30", ("after", 3), "Marcel Kotrha/Poonam"),
    ("Roll back", "8:00", ("after", 5), "Sysadmin team")
]

# The rows the deployment team typed in Responsible runs
TEAM_ROWS = (0, 1, 2)

# The plan always starts at 8:00 AM USA EST
START_HOUR = 8


# ===========================
# PARSING
# ===========================


def parse_duration(text):
    """4:00, 0:30, 4, 1.5 (hours) -> minutes, or None."""

    text = text.strip()

    match = re.fullmatch(r"(\d{1,3}):(\d{2})", text)

    if match:

        minutes = int(match.group(2))

        if minutes > 59:
            return None

        return int(match.group(1)) * 60 + minutes

    try:
        hours = float(text)

    except ValueError:
        return None

    if hours < 0:
        return None

    return round(hours * 60)


# ===========================
# DISPLAY
# ===========================


def format_moment(moment):
    """26 Nov 8:00 AM - day first, so it can't be misread."""

    hour = moment.hour % 12 or 12
    half = "AM" if moment.hour < 12 else "PM"

    return f"{moment.day} {moment:%b} {hour}:{moment.minute:02d} {half}"


def format_start(moment):

    return f"{moment:%a}, {moment.day} {moment:%B %Y}, " + \
        format_moment(moment).split(" ", 2)[2] + " EST"


# ===========================
# SCHEDULE
# ===========================

def build_schedule(start, activities):
    """Start and end of each activity in EST.

    activities: dicts with "minutes" and "starts" ("start", or
    ("after" | "with", index of an earlier activity)).
    Returns a list of (start, end) datetimes, in the same order.
    """

    times = []

    for activity in activities:

        starts = activity["starts"]

        if starts == "start" or not times:
            begin = start

        else:

            kind, index = starts

            index = min(index, len(times) - 1)

            begin = times[index][1] if kind == "after" else times[index][0]

        times.append((begin, begin + timedelta(minutes=activity["minutes"])))

    return times


# File names used for past plans; {release} is the release name
FILE_NAME_FORMATS = [
    "{release} CCB Deployment Plan",
    "{release} Validation Deployment Plan",
    "Deployment Plan_{release}"
]


def file_name_suggestions(release_name):

    return [
        name.format(release=release_name).strip(" _")
        for name in FILE_NAME_FORMATS
    ]


def build_file_name(release_name):

    return file_name_suggestions(release_name)[0]
