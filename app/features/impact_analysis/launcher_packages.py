"""Keeps the impact analysis' packages in step with the PPA Launcher.

The app syncs with the Launcher when it opens and every few minutes after
(launcher_api.sync logs each package added or replaced). Every OEM picked
for a user story gets its logged changes as package blocks, with no
clicking: when it's picked, and again whenever a sync finds more.
"""

import queue
import re
import threading
from datetime import datetime

from tkinter import filedialog, messagebox

import customtkinter as ctk

from app.config import LAUNCHER_SYNC_MINUTES
from app.common.theme import (
    COLOR_BG,
    COLOR_SURFACE,
    COLOR_BORDER,
    COLOR_TEXT,
    COLOR_MUTED,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_ERROR
)
from app.features.impact_analysis import launcher_api
from app.features.impact_analysis.impact_helpers import format_number


# Picking an OEM syncs first when the last sync is older than this
FRESH_SECONDS = 120


def all_oems():

    # Imported here: the release notes page needs the full UI
    from app.features.release_notes.feature import OEM_OPTIONS

    return OEM_OPTIONS


def sync_now(catalog=None):
    """Reads the Launcher (unless given its response) and logs the changes.

    Used by the app and by `main.py --sync` from Windows Task Scheduler.
    """

    if catalog is None:
        catalog = launcher_api.fetch_catalog()

    return launcher_api.sync(catalog, all_oems())


class LauncherPackages:

    def __init__(self, feature):

        self.feature = feature
        self.ui = feature.ui

        self.syncing = False
        self.last_sync = None

        # Status lines on both pages
        self.labels = []

        # "All", "DEV", "QA" or "PROD": the packages shown
        self.environment = "All"

    # ===========================
    # ENVIRONMENT
    # ===========================

    def add_environment_picker(self, parent):
        """All / DEV / QA / PROD, as the Launcher's environments."""

        line = ctk.CTkFrame(parent, fg_color="transparent")

        ctk.CTkLabel(
            line,
            text="Environment",
            font=self.ui.font_label,
            text_color=COLOR_TEXT,
            anchor="w"
        ).pack(side="left", padx=(0, 12))

        picker = ctk.CTkSegmentedButton(
            line,
            values=["All", *launcher_api.ENVIRONMENTS],
            command=self.environment_picked,
            font=self.ui.font_label,
            selected_color=COLOR_PRIMARY,
            selected_hover_color=COLOR_PRIMARY,
            unselected_color=COLOR_SURFACE,
            text_color=COLOR_TEXT,
            height=34
        )

        picker.set(self.environment)
        picker.pack(side="left")

        self.environment_counts = ctk.CTkLabel(
            line,
            text="",
            font=self.ui.font_small,
            text_color=COLOR_MUTED,
            anchor="w"
        )

        self.environment_counts.pack(side="left", padx=(14, 0))

        self.show_environment_counts()

        return line

    def environment_picked(self, environment):
        """Packages from the Launcher outside it go; its own come in."""

        self.environment = environment

        feature = self.feature

        for row in list(feature.package_rows):

            if row.get("launcher_oem") and not launcher_api.in_environment(
                    row.get("launcher_package") or {}, environment):
                feature.remove_package_row(row)

        self.fill_all()

    def show_environment_counts(self):
        """PROD 9 · QA 0 · DEV 0: the stories' OEMs' changed packages in
        each environment."""

        label = getattr(self, "environment_counts", None)

        if label is None:
            return

        release = self.feature.release.get().strip()

        changes = [
            change
            for oem in self.feature.story_oems()
            for change in launcher_api.pending_changes(oem, release)
        ]

        if not changes:

            label.configure(text="")

            return

        label.configure(
            text="Changed packages:  " + "  ·  ".join(
                f"{environment} "
                f"{sum(launcher_api.in_environment(c['new'], environment) for c in changes)}"
                for environment in launcher_api.ENVIRONMENTS
            )
        )

    # ===========================
    # SYNCING
    # ===========================

    def add_status_label(self, parent):

        label = ctk.CTkLabel(
            parent,
            text="",
            font=self.ui.font_small,
            text_color=COLOR_MUTED,
            anchor="w",
            justify="left"
        )

        self.labels.append(label)

        self.show_last_sync()

        return label

    def status(self, text, color=COLOR_MUTED):

        for label in self.labels:
            label.configure(text=text, text_color=color)

    def show_last_sync(self):

        synced = launcher_api.read_sync().get("synced", "")

        self.status(
            f"PPA Launcher: last synced {nice_time(synced)}"
            if synced
            else "PPA Launcher: not synced yet"
        )

    def start(self):
        """Sync now, then every LAUNCHER_SYNC_MINUTES while the app is open."""

        self.sync(quiet=True)

        self.ui.root.after(
            LAUNCHER_SYNC_MINUTES * 60 * 1000,
            self.start
        )

    def sync(self, quiet=True, catalog=None):
        """In the background; quiet keeps a failure to the status line."""

        if self.syncing:
            return

        self.syncing = True

        self.status("PPA Launcher: syncing...")

        results = queue.Queue()

        def work():

            try:
                results.put(("ok", sync_now(catalog)))

            except launcher_api.LauncherError as e:
                results.put(("error", str(e)))

            except Exception as e:
                results.put(("error", f"Couldn't sync with the PPA "
                                      f"Launcher:\n{e}"))

        threading.Thread(target=work, daemon=True).start()

        def wait():

            try:
                status, value = results.get_nowait()

            except queue.Empty:

                self.ui.root.after(200, wait)

                return

            self.syncing = False

            if status == "ok":

                self.last_sync = datetime.now()

                self.fill_all()

                return

            self.status(
                f"PPA Launcher: not reachable - {value.splitlines()[0]} "
                f"(last synced "
                f"{nice_time(launcher_api.read_sync().get('synced', ''))})",
                COLOR_ERROR
            )

            if not quiet:
                self.offer_saved_response(value)

        wait()

    def sync_if_stale(self):

        if self.last_sync is None or (
                datetime.now() - self.last_sync).total_seconds() \
                > FRESH_SECONDS:
            self.sync()

    def offer_saved_response(self, problem):
        """Off VPN: a saved API response can stand in for the Launcher."""

        if not messagebox.askyesno(
            "PPA Launcher Not Reachable",
            f"{problem}\n\nSync from a saved PPA Launcher response (JSON) "
            "instead?"
        ):
            return

        path = filedialog.askopenfilename(
            title="Saved PPA Launcher Response",
            filetypes=[("Launcher response", "*.json *.txt"),
                       ("All files", "*.*")]
        )

        if not path:
            return

        try:
            catalog = launcher_api.load_catalog_file(path)

        except launcher_api.LauncherError as e:

            messagebox.showerror("Couldn't Open Response", str(e))

            return

        self.sync(quiet=True, catalog=catalog)

    # ===========================
    # FILLING THE PACKAGE BLOCKS
    # ===========================

    def oem_picked(self, oem):
        """A story's OEM was picked: its packages now, then sync for more."""

        if oem and oem != "All":
            self.fill_all()

        self.sync_if_stale()

    def fill_all(self):
        """Every logged change of the stories' OEMs, as package blocks."""

        added = 0
        notes = []

        release = self.feature.release.get().strip()

        for oem in self.feature.story_oems():

            synced_before, oem_release, _ = launcher_api.sync_info(oem)

            if not synced_before:

                notes.append(f"{oem}: first sync still to come")

                continue

            changes = [
                change
                for change in launcher_api.pending_changes(oem, release)
                if launcher_api.in_environment(change["new"],
                                               self.environment)
            ]

            added += self.add_changes(oem, changes)

            if not release and oem_release:

                self.feature.release.insert(0, oem_release)

                release = oem_release

            notes.append(
                f"{oem}: {len(changes)} package"
                f"{'s' if len(changes) != 1 else ''} changed"
                + ("" if self.environment == "All"
                   else f" in {self.environment}")
            )

        synced = launcher_api.read_sync().get("synced", "")

        text = f"PPA Launcher: synced {nice_time(synced)}" if synced \
            else "PPA Launcher: not synced yet"

        if notes:
            text += "  ·  " + ",  ".join(notes)

        if added:
            text += f"  ·  {added} added just now"

        self.status(text, COLOR_SUCCESS if added else COLOR_MUTED)

        self.show_environment_counts()

        for row in self.feature.package_rows:
            self.feature.update_summary(row)

        return added

    def add_changes(self, oem, changes, expanded=False):
        """expanded: show the fields, for a current package to type in."""

        feature = self.feature

        shown = {
            row["new_id"].get().strip() for row in feature.package_rows
        }

        changes = [
            change for change in changes
            if change["new"]["id"] not in shown
        ]

        if not changes:
            return 0

        stories = [
            row for row in feature.filled_stories()
            if row["oem"].get().strip().lower() == oem.lower()
        ]

        empty = [row for row in feature.package_rows if is_empty(row)]

        for change in changes:

            row = empty.pop(0) if empty else feature.add_package_row(
                focus=False
            )

            feature.set_expanded(row, expanded)

            new = change["new"]

            set_text(row["name"], new["name"])

            fill_version(row, "new", new)

            if change["old"]:
                fill_version(row, "old", change["old"])

            else:

                for field in ("old_id", "old_size", "old_location"):
                    set_text(row[field], "")

            row["predeployable"].set(
                "Yes" if is_predeployment(new["app"]) else "No"
            )

            row["launcher_oem"] = oem
            row["launcher_package"] = new

            row["story_row"] = story_for(new["name"], stories, feature)

        # The User Story lists show the stories just set
        feature.shown_labels = None

        return len(changes)

    def stories_changed(self):
        """A story was added, removed or retyped: packages filled from the
        Launcher move to the story that now names them (unless a story was
        picked for them by hand), and a new OEM brings its packages."""

        feature = self.feature

        for row in feature.package_rows:

            oem = row.get("launcher_oem")

            if not oem:
                continue

            stories = [
                story for story in feature.filled_stories()
                if story["oem"].get().strip().lower() == oem.lower()
            ]

            row["story_row"] = story_for(
                row["name"].get().strip(),
                stories,
                feature
            )

        self.fill_all()

    def remember_release(self, release):
        """After the workbook is made: its packages aren't offered again
        for the next release."""

        package_ids = [
            row["new_id"].get().strip() for row in self.feature.package_rows
        ]

        try:

            for oem in self.feature.story_oems():
                launcher_api.mark_reported(oem, release, package_ids)

        except OSError as e:

            messagebox.showwarning(
                "Sync File Not Updated",
                f"The packages in this impact analysis couldn't be marked "
                f"as done:\n{e}"
            )

    # ===========================
    # CHOOSING BY HAND
    # ===========================

    def choose_packages(self):
        """Any package of the stories' OEMs, e.g. before their first sync
        has anything to compare with."""

        oems = self.feature.story_oems()

        if not oems:

            messagebox.showinfo(
                "Pick an OEM",
                "Pick the OEM of a user story in step 1 first."
            )

            return

        state = launcher_api.read_sync()["oems"]

        for oem in oems:

            packages = (state.get(oem.upper()) or {}).get("packages")

            if not packages:

                messagebox.showinfo(
                    "Not Synced Yet",
                    f"{oem}'s packages aren't known yet. Connect to the "
                    "VPN and click Sync Now."
                )

                continue

            shown = {
                row["new_id"].get().strip()
                for row in self.feature.package_rows
            }

            choices = sorted(
                (
                    p for p in packages.values()
                    if p["id"] not in shown
                    and launcher_api.in_environment(p, self.environment)
                ),
                key=lambda p: -int_or_zero(p["id"])
            )

            picked = PackagePicker(
                self.ui,
                oem if self.environment == "All"
                else f"{oem} ({self.environment})",
                choices
            ).result

            # Their current package isn't known: open them to type it
            self.add_changes(
                oem,
                [{"new": package, "old": None} for package in picked],
                expanded=True
            )


class PackagePicker:
    """Modal list of one OEM's packages to tick; result is the ticked ones."""

    def __init__(self, ui, oem, packages):

        self.result = []

        self.window = window = ctk.CTkToplevel(ui.root, fg_color=COLOR_BG)

        window.title(f"{oem} Packages - PPA Launcher")
        window.geometry("1040x640")
        window.minsize(760, 420)
        window.transient(ui.root)

        ctk.CTkLabel(
            window,
            text=f"{oem} packages in the PPA Launcher",
            font=ui.font_label,
            text_color=COLOR_TEXT,
            anchor="w"
        ).pack(fill="x", padx=20, pady=(18, 4))

        ctk.CTkLabel(
            window,
            text="Tick the packages to add, newest first. Type the current "
                 "package of each in its block afterwards.",
            font=ui.font_small,
            text_color=COLOR_MUTED,
            anchor="w"
        ).pack(fill="x", padx=20, pady=(0, 10))

        listing = ctk.CTkScrollableFrame(
            window,
            fg_color=COLOR_SURFACE,
            border_color=COLOR_BORDER,
            border_width=1,
            corner_radius=10
        )

        listing.pack(fill="both", expand=True, padx=20)

        listing.grid_columnconfigure(5, weight=1)

        for column, heading in enumerate(
            ("", "Package ID", "Package", "Size", "Environment", "Location")
        ):
            ctk.CTkLabel(
                listing,
                text=heading,
                font=ui.font_label,
                text_color=COLOR_TEXT,
                anchor="w"
            ).grid(row=0, column=column, sticky="w", padx=6, pady=(4, 6))

        self.ticks = []

        for line, package in enumerate(packages, start=1):

            tick = ctk.CTkCheckBox(listing, text="", width=24)
            tick.grid(row=line, column=0, padx=6, pady=2)

            self.ticks.append((tick, package))

            size, unit = launcher_api.size_parts(package["size"])

            for column, text in enumerate(
                (package["id"], package["name"],
                 f"{format_number(size)} {unit}",
                 launcher_api.environment_text(package.get("envs", [])),
                 package["location"]),
                start=1
            ):
                ctk.CTkLabel(
                    listing,
                    text=text,
                    font=ui.font_body,
                    text_color=COLOR_TEXT,
                    anchor="w"
                ).grid(row=line, column=column, sticky="w", padx=6, pady=2)

        footer = ctk.CTkFrame(window, fg_color="transparent")
        footer.pack(fill="x", padx=20, pady=14)

        ui.make_secondary_button(
            footer,
            "Cancel",
            window.destroy
        ).pack(side="left")

        ui.make_primary_button(
            footer,
            "Add Ticked Packages",
            self.add,
            width=220,
            color=COLOR_PRIMARY
        ).pack(side="right")

        window.after(50, self.focus)

        window.wait_window()

    def focus(self):

        try:

            self.window.lift()
            self.window.grab_set()
            self.window.focus_force()

        except Exception:
            pass

    def add(self):

        self.result = [package for tick, package in self.ticks if tick.get()]

        self.window.destroy()


# ===========================
# SMALL HELPERS
# ===========================

def nice_time(iso_text):
    """2026-12-09T14:32:05 -> today 14:32, or 08 Dec 14:32."""

    try:
        moment = datetime.fromisoformat(iso_text)

    except (TypeError, ValueError):
        return iso_text or "never"

    if moment.date() == datetime.now().date():
        return f"today {moment:%H:%M}"

    return f"{moment:%d %b %H:%M}"


def story_for(package, stories, feature):
    """The story whose title names the package ("Porsche RPS and LTA
    Configuration" takes RPS and LTA), else the OEM's first story."""

    for story in stories:

        title = feature.story_parts(story)[1]

        if re.search(rf"(?<![A-Za-z0-9]){re.escape(package)}"
                     rf"(?![A-Za-z0-9])", title, re.I):
            return story

    return stories[0] if stories else None


def int_or_zero(text):

    try:
        return int(text)

    except (TypeError, ValueError):
        return 0


def set_text(entry, text):

    entry.delete(0, "end")

    if text:
        entry.insert(0, text)


def fill_version(row, prefix, package):

    size, unit = launcher_api.size_parts(package["size"])

    set_text(row[f"{prefix}_id"], package["id"])
    set_text(row[f"{prefix}_size"], format_number(size))
    row[f"{prefix}_unit"].set(unit)
    set_text(row[f"{prefix}_location"], package["location"])


def is_empty(row):

    return not any(
        row[field].get().strip()
        for field in ("name", "old_id", "old_size", "old_location",
                      "new_id", "new_size", "new_location")
    )


def is_predeployment(app_name):
    """CATIA PORSCHE Pre deployment, Pre-Deployment BMW Upgrade ..."""

    squashed = "".join(ch for ch in app_name.lower() if ch.isalnum())

    return "predeploy" in squashed
