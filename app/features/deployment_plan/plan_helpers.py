"""Times, time zones and the schedule behind the deployment plan."""

import re

from datetime import date, datetime, timedelta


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

# UTC offsets of the zones with no daylight saving time
IST_UTC = 5.5
CST_UTC = 8

# The plan as it was run for TcPLM 26.12.03 Client_CAD. The deployment
# team changes each release, so their rows start with no one responsible.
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


# ===========================
# PARSING
# ===========================

DATE_FORMATS = [
    "%d/%m/%Y", "%d/%m/%y",
    "%d-%m-%Y", "%d-%m-%y",
    "%d.%m.%Y", "%d.%m.%y",
    "%Y-%m-%d",
    "%d %b %Y", "%d %B %Y",
    "%d %b %y", "%d %B %y"
]


def parse_date(text):
    """Day first, as in the release notes: 26/11/2026, 26 Nov 2026."""

    text = " ".join(text.replace(",", " ").split())

    for fmt in DATE_FORMATS:

        try:
            return datetime.strptime(text, fmt).date()

        except ValueError:
            continue

    return None


def parse_time(text):
    """8:00 AM, 8 AM, 8am, 08:00, 20:30 -> (hour, minute)."""

    match = re.fullmatch(
        r"\s*(\d{1,2})(?:[:.](\d{2}))?\s*([AaPp])?\.?\s*[Mm]?\.?\s*",
        text
    )

    if not match:
        return None

    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    half = (match.group(3) or "").upper()

    if minute > 59:
        return None

    if half:

        if not 1 <= hour <= 12:
            return None

        hour = hour % 12 + (12 if half == "P" else 0)

    elif hour > 23:
        return None

    return hour, minute


def parse_start(date_text, time_text):

    day = parse_date(date_text)
    clock = parse_time(time_text)

    if not day or not clock:
        return None

    return datetime(day.year, day.month, day.day, *clock)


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


def parse_offset(text):
    """Hours from EST: 6, 9.5, 10:30, +12, -1 -> hours, or None."""

    text = text.strip().replace(" ", "")

    match = re.fullmatch(r"([+-]?)(\d{1,2}):(\d{2})", text)

    if match:

        hours = int(match.group(2)) + int(match.group(3)) / 60

        return -hours if match.group(1) == "-" else hours

    try:
        return float(text)

    except ValueError:
        return None


# ===========================
# DISPLAY
# ===========================

def format_duration(minutes):

    return f"{minutes // 60}:{minutes % 60:02d}"


def format_hours(hours):
    """9.5 -> 9:30, as Excel shows the offsets."""

    minutes = round(abs(hours) * 60)

    sign = "-" if hours < 0 else ""

    return f"{sign}{minutes // 60}:{minutes % 60:02d}"


def format_offset(hours):

    return f"{hours:g}"


def format_moment(moment):
    """26 Nov 8:00 AM - day first, so it can't be misread."""

    hour = moment.hour % 12 or 12
    half = "AM" if moment.hour < 12 else "PM"

    return f"{moment.day} {moment:%b} {hour}:{moment.minute:02d} {half}"


def format_start(moment):

    return f"{moment:%a}, {moment.day} {moment:%B %Y}, " + \
        format_moment(moment).split(" ", 2)[2] + " EST"


# ===========================
# DAYLIGHT SAVING
# ===========================

def nth_sunday(year, month, n):

    first = date(year, month, 1)

    return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))


def last_sunday(year, month):

    following = date(year + month // 12, month % 12 + 1, 1)
    last = following - timedelta(days=1)

    return last - timedelta(days=(last.weekday() + 1) % 7)


def us_eastern_dst(moment):
    """Daylight time from 2 AM on the 2nd Sunday of March to 2 AM on
    the 1st Sunday of November, US Eastern local time."""

    year = moment.year

    begins = datetime.combine(nth_sunday(year, 3, 2), datetime.min.time())
    ends = datetime.combine(nth_sunday(year, 11, 1), datetime.min.time())

    return begins + timedelta(hours=2) <= moment < ends + timedelta(hours=2)


def europe_dst(utc_moment):
    """Summer time from 1 AM UTC on the last Sunday of March to 1 AM UTC
    on the last Sunday of October."""

    year = utc_moment.year

    begins = datetime.combine(last_sunday(year, 3), datetime.min.time())
    ends = datetime.combine(last_sunday(year, 10), datetime.min.time())

    return begins + timedelta(hours=1) <= utc_moment < ends + timedelta(hours=1)


def auto_offsets(start):
    """Each zone's offset from US Eastern time at the plan's start."""

    eastern_utc = -4 if us_eastern_dst(start) else -5

    utc_moment = start - timedelta(hours=eastern_utc)

    cet_utc = 2 if europe_dst(utc_moment) else 1

    return {
        "EST": 0,
        "CET": cet_utc - eastern_utc,
        "IST": IST_UTC - eastern_utc,
        "CST": CST_UTC - eastern_utc
    }


def season_note(start):

    us = "daylight" if us_eastern_dst(start) else "standard"

    utc_moment = start + timedelta(hours=4 if us == "daylight" else 5)

    eu = "summer" if europe_dst(utc_moment) else "standard"

    return f"On {start.day} {start:%b %Y}: US on {us} time, Europe on {eu} time"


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
