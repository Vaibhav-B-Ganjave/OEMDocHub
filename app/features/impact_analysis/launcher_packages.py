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
    COLOR_SUCCESS_SOFT,
    COLOR_ERROR,
    COLOR_ERROR_SOFT,
    COLOR_INPUT_BG,
    COLOR_INPUT_BORDER
)
from app.features.impact_analysis import launcher_api
from app.features.impact_analysis.impact_helpers import format_number


# Picking an OEM syncs first when the last sync is older than this
FRESH_SECONDS = 120


def all_oems(catalog=None):
    """The OEMs the Launcher's applications name, or the usual ones when
    it names none."""

    if catalog is not None:
        oems = [oem for oem in launcher_api.oem_cads(catalog) if oem != "All"]

    else:
        oems = [oem for oem in launcher_api.known_oem_cads() if oem != "All"]

    if oems:
        return oems

    # Imported here: the release notes page needs the full UI
    from app.features.release_notes.feature import OEM_OPTIONS

    return OEM_OPTIONS


def sync_now(catalog=None):
    """Reads the Launcher (unless given its response) and logs the changes.

    Used by the app and by `main.py --sync` from Windows Task Scheduler.
    """

    if catalog is None:
        catalog = launcher_api.fetch_catalog()

    return launcher_api.sync(catalog, all_oems(catalog))


class LauncherPackages:

    def __init__(self, feature):

        self.feature = feature
        self.ui = feature.ui

        self.syncing = False
        self.last_sync = None

        # Not-reachable warning shown since the last good sync
        self.warned = False

        # Status lines on both pages
        self.labels = []

        # "All", "DEV", "QA" or "PROD": the packages shown
        self.environment = "All"

    # ===========================
    # ENVIRONMENT
    # ===========================

    # ===========================
    # SYNCING
    # ===========================

    def add_status_label(self, parent):
        """The status line, in a soft box tinted by how things went; the
        caller places the box it returns."""

        box = ctk.CTkFrame(parent, fg_color=COLOR_INPUT_BG, corner_radius=8)

        label = self.ui.wrap_label(ctk.CTkLabel(
            box,
            text="",
            font=self.ui.font_small,
            text_color=COLOR_MUTED,
            anchor="w"
        ))

        label.pack(fill="x", padx=14, pady=8)

        self.labels.append((box, label))

        self.show_last_sync()

        return box

    def status(self, text, color=COLOR_MUTED):

        tint = {
            COLOR_ERROR: COLOR_ERROR_SOFT,
            COLOR_SUCCESS: COLOR_SUCCESS_SOFT
        }.get(color, COLOR_INPUT_BG)

        for box, label in self.labels:

            box.configure(fg_color=tint)
            label.configure(text=text, text_color=color)

    def show_status_box(self, shown):
        """Hides the status line while the Launcher can't be reached (a
        popup says so instead), and puts it back where it was."""

        for box, _ in self.labels:

            if shown == bool(box.winfo_manager()):
                continue

            if not shown:

                slaves = box.master.pack_slaves()
                index = slaves.index(box)

                info = box.pack_info()
                info.pop("in", None)

                box.repack = (info, slaves[index - 1] if index else None)
                box.pack_forget()

            elif getattr(box, "repack", None):

                info, previous = box.repack

                if previous is not None:
                    info["after"] = previous

                box.pack(**info)

    def show_last_sync(self):

        synced = launcher_api.read_sync().get("synced", "")

        self.status(
            f"PPA Launcher: last synced {nice_time(synced)} "
            f"(from {launcher_api.source_name()})"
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

                self.warned = False
                self.show_status_box(True)

                self.fill_all()

                return

            # A popup, not a red line on the page
            self.show_last_sync()
            self.show_status_box(False)

            if not quiet:
                self.offer_saved_response(value)

            elif not self.warned:

                messagebox.showwarning(
                    "PPA Launcher Not Reachable",
                    "PPA Launcher not reachable. Connect to VPN, then click "
                    "Sync Now."
                )

            self.warned = True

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
            "PPA Launcher not reachable. Load a saved response (JSON) "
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

        text = (
            f"PPA Launcher: synced {nice_time(synced)} "
            f"(from {launcher_api.source_name()})"
            if synced
            else "PPA Launcher: not synced yet"
        )

        if notes:
            text += "  ·  " + ",  ".join(notes)

        if added:
            text += f"  ·  {added} added just now"

        self.status(text, COLOR_SUCCESS if added else COLOR_MUTED)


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
        """Pick each OEM's new packages (DEV) and the impacted ones they
        replace (PROD), side by side."""

        # Live only, like the OEM list: not from an older sync's copy
        if not launcher_api.oem_cads_live():

            messagebox.showwarning(
                "PPA Launcher Not Connected",
                "Packages come live from the PPA Launcher. Connect to VPN, "
                "then click Sync Now."
            )

            return

        oems = self.feature.story_oems()

        if not oems:

            messagebox.showinfo(
                "Pick an OEM",
                "Pick the OEM of a user story first."
            )

            return

        state = launcher_api.read_sync()["oems"]

        for oem in oems:

            packages = (state.get(oem.upper()) or {}).get("packages")

            if not packages:

                messagebox.showinfo(
                    "Not Synced Yet",
                    f"{oem}'s packages aren't known yet. Click Sync Now."
                )

                continue

            shown = {
                row["new_id"].get().strip()
                for row in self.feature.package_rows
            }

            # PROD is what users have now; DEV holds the next version.
            # A package in both is unchanged, so it's in neither list:
            # impacted = only in PROD, new = only in DEV. The picker lists
            # both largest ID first
            def envs(p):
                return p.get("envs", [])

            current = [
                p for p in packages.values()
                if "PROD" in envs(p) and "DEV" not in envs(p)
            ]

            new = [
                p for p in packages.values()
                if p["id"] not in shown
                and "DEV" in envs(p) and "PROD" not in envs(p)
            ]

            pairs = PackagePicker(self.ui, oem, current, new).result

            # Brand-new packages (no current one) open for a look
            self.add_changes(
                oem,
                [{"new": n, "old": o} for n, o in pairs if o],
                expanded=False
            )

            self.add_changes(
                oem,
                [{"new": n, "old": None} for n, o in pairs if not o],
                expanded=True
            )


class PackagePicker:
    """Two lists of one OEM's packages: current (PROD) on the left, new
    (DEV) on the right. result: [(new, current or None), ...]."""

    def __init__(self, ui, oem, current, new):

        self.ui = ui
        self.result = []

        # Largest ID (newest) first in both lists
        current, new = (
            sorted(found, key=lambda p: -int_or_zero(p["id"]))
            for found in (current, new)
        )

        # Each list's rows: [(package, tick, widgets)], for the search
        self.rows = {}

        self.window = window = ctk.CTkToplevel(ui.root, fg_color=COLOR_BG)

        window.title(f"{oem} Packages - PPA Launcher")
        window.minsize(980, 460)
        window.transient(ui.root)

        width = ui.place_popup(window, 1360, 700)

        # Room for a location in each list: half the window, less the
        # tick, ID, size (and Replaces) columns and the padding
        scale = window._get_window_scaling()
        self.scale = scale
        self.location_room = {
            show_env: max(
                round(80 * scale),
                round(width / 2 - (210 + (140 if show_env else 0)) * scale)
            )
            for show_env in (False, True)
        }

        ctk.CTkLabel(
            window,
            text=f"{oem} packages in the PPA Launcher",
            font=ui.font_card_title,
            text_color=COLOR_TEXT,
            anchor="w"
        ).pack(fill="x", padx=24, pady=(20, 12))

        self.search = ui.make_entry(
            window,
            "Search both lists by ID, name, application or location"
        )

        self.search.pack(fill="x", padx=24, pady=(0, 12))

        self.search.bind("<KeyRelease>", lambda e: self.filter_rows())

        sides = ctk.CTkFrame(window, fg_color="transparent")

        sides.grid_columnconfigure(0, weight=1, uniform="sides")
        sides.grid_columnconfigure(1, weight=1, uniform="sides")
        sides.grid_rowconfigure(0, weight=1)

        # New package ID -> the current package it replaces
        self.links = {}

        # The last new package ticked that has no current one yet
        self.waiting = None

        self.replaces_labels = {}

        self.current_ticks = self.make_side(
            sides, 0,
            "Impacted packages  (PROD)",
            "What users have today: the package each change replaces",
            current,
            show_env=False,
            empty=f"No {oem} packages in PROD."
        )

        self.new_ticks = self.make_side(
            sides, 1,
            "New packages  (DEV)",
            "The next version being prepared: the packages to deploy",
            new,
            show_env=True,
            empty=f"No new {oem} packages in DEV right now."
        )

        for tick, package in self.current_ticks:
            tick.configure(
                command=lambda t=tick, p=package: self.current_ticked(t, p)
            )

        # Ticking a new package ticks the current one of the same name
        for tick, package in self.new_ticks:
            tick.configure(
                command=lambda t=tick, p=package: self.new_ticked(t, p)
            )

        footer = ctk.CTkFrame(window, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=24, pady=16)

        # After the footer, so the buttons always show
        sides.pack(fill="both", expand=True, padx=24)

        ui.make_secondary_button(
            footer,
            "Cancel",
            window.destroy
        ).pack(side="left")

        self.summary = ctk.CTkLabel(
            footer,
            text="",
            font=ui.font_small,
            text_color=COLOR_MUTED
        )

        self.summary.pack(side="left", padx=16)

        ui.make_primary_button(
            footer,
            "Add Packages",
            self.add,
            width=220,
            color=COLOR_PRIMARY
        ).pack(side="right")

        self.show_summary()

        window.after(50, self.focus)

        window.wait_window()

    def make_side(self, parent, column, title, subtitle, packages,
                  show_env, empty):
        """One list with its heading; [(tick, package), ...]."""

        ui = self.ui

        side = ctk.CTkFrame(
            parent,
            fg_color=COLOR_SURFACE,
            border_color=COLOR_BORDER,
            border_width=1,
            corner_radius=10
        )

        side.grid(row=0, column=column, sticky="nsew",
                  padx=(0, 6) if column == 0 else (6, 0))

        ctk.CTkLabel(
            side,
            text=title,
            font=ui.font_label,
            text_color=COLOR_PRIMARY if column else COLOR_TEXT,
            anchor="w"
        ).pack(fill="x", padx=16, pady=(12, 0))

        ctk.CTkLabel(
            side,
            text=f"{subtitle}  ·  {len(packages)} packages",
            font=ui.font_small,
            text_color=COLOR_MUTED,
            anchor="w"
        ).pack(fill="x", padx=16, pady=(0, 6))

        listing = ctk.CTkScrollableFrame(
            side,
            fg_color="transparent",
            corner_radius=0
        )

        listing.pack(fill="both", expand=True, padx=6, pady=(0, 8))

        listing.grid_columnconfigure(2, weight=1)

        if column == 0:
            self.current_listing = listing

        else:
            self.new_listing = listing

        rows = self.rows[column] = []

        if not packages:

            ctk.CTkLabel(
                listing,
                text=empty,
                font=ui.font_body,
                text_color=COLOR_MUTED,
                anchor="w"
            ).grid(row=0, column=0, columnspan=4, sticky="w", padx=10,
                   pady=10)

            return []

        # Shown when the search matches nothing in this list
        no_match = ctk.CTkLabel(
            listing,
            text="No packages match the search.",
            font=ui.font_body,
            text_color=COLOR_MUTED,
            anchor="w"
        )

        no_match.grid(row=len(packages) + 1, column=0, columnspan=5,
                      sticky="w", padx=10, pady=10)

        no_match.grid_remove()

        self.rows[f"{column} empty"] = no_match

        headings = ["", "ID", "Package / Location", "Size"]

        if show_env:
            headings.append("Replaces")

        for col, heading in enumerate(headings):
            ctk.CTkLabel(
                listing,
                text=heading,
                font=ui.font_tiny,
                text_color=COLOR_MUTED,
                anchor="w"
            ).grid(row=0, column=col, sticky="w", padx=6, pady=(0, 4))

        ticks = []

        for line, package in enumerate(packages, start=1):

            tick = ctk.CTkCheckBox(
                listing, text="", width=22,
                checkbox_width=20,
                checkbox_height=20,
                corner_radius=5,
                border_width=2,
                border_color=COLOR_INPUT_BORDER,
                fg_color=COLOR_PRIMARY,
                hover_color=COLOR_PRIMARY,
                command=self.show_summary
            )
            tick.grid(row=line, column=0, padx=(10, 6), pady=6)

            widgets = [tick]

            id_label = ctk.CTkLabel(
                listing,
                text=package["id"],
                font=ui.font_body,
                text_color=COLOR_TEXT,
                anchor="w"
            )

            id_label.grid(row=line, column=1, sticky="w", padx=6, pady=6)

            widgets.append(id_label)

            # Name, with its install location small and grey underneath;
            # a long location wraps instead of being cut off
            names = ctk.CTkFrame(listing, fg_color="transparent")
            names.grid(row=line, column=2, sticky="ew", padx=6, pady=6)

            widgets.append(names)

            # The package name, then the application it belongs to
            title = ctk.CTkFrame(names, fg_color="transparent")
            title.pack(fill="x")

            ctk.CTkLabel(
                title,
                text=package["name"],
                font=ui.font_body,
                text_color=COLOR_TEXT,
                anchor="w",
                height=20
            ).pack(side="left")

            if package.get("app"):
                ctk.CTkLabel(
                    title,
                    text=f"  ·  {package['app']}",
                    font=ui.font_small,
                    text_color=COLOR_PRIMARY,
                    anchor="w",
                    height=20
                ).pack(side="left")

            # One line; a long one keeps its end: ...\PORSCHE\PAG_R34\
            ctk.CTkLabel(
                names,
                text=self.fit_location(
                    package["location"], self.location_room[show_env]
                ),
                font=ui.font_small,
                text_color=COLOR_MUTED,
                anchor="w",
                height=16
            ).pack(fill="x")

            size, unit = launcher_api.size_parts(package["size"])

            size_label = ctk.CTkLabel(
                listing,
                text=f"{format_number(size)} {unit}",
                font=ui.font_body,
                text_color=COLOR_TEXT,
                anchor="w"
            )

            size_label.grid(row=line, column=3, sticky="w", padx=6, pady=6)

            widgets.append(size_label)

            if show_env:

                # Filled in as the impacted package is picked
                replaces = ctk.CTkLabel(
                    listing,
                    text="",
                    font=ui.font_small,
                    text_color=COLOR_PRIMARY,
                    anchor="w",
                    width=130
                )

                replaces.grid(row=line, column=4, sticky="w", padx=6,
                              pady=6)

                self.replaces_labels[package["id"]] = replaces

                widgets.append(replaces)

            ticks.append((tick, package))

            rows.append((package, tick, widgets))

        return ticks

    def fit_location(self, location, room):
        """The location as it fits in room screen pixels, its start
        dropped for "..." when it's too long."""

        font = self.ui.font_small

        def width(text):
            return font.measure(text) * self.scale

        if width(location) <= room:
            return location

        low, high = 0, len(location)

        # The fewest leading characters to drop
        while low < high:

            middle = (low + high) // 2

            if width("..." + location[middle:]) <= room:
                high = middle

            else:
                low = middle + 1

        return "..." + location[low:]

    def same_name(self, package):
        """The current packages of the same application with this
        package's name, newest first; the same install location first."""

        found = [
            (tick, current) for tick, current in self.current_ticks
            if same_app(current, package)
            and current["name"].lower() == package["name"].lower()
            and current["id"] != package["id"]
        ]

        place = launcher_api.same_place(package["location"])

        # Stable: newest first within each group
        found.sort(
            key=lambda pair:
            launcher_api.same_place(pair[1]["location"]) != place
        )

        return found

    def new_ticked(self, tick, package):

        if tick.get():

            taken = {id(current) for current in self.links.values()}

            matches = [
                (t, current) for t, current in self.same_name(package)
                if id(current) not in taken
            ]

            if matches:

                # The newest current package of that name
                match_tick, current = matches[0]

                match_tick.select()

                self.links[package["id"]] = current

                self.show_current(current)

            else:

                # Its current package can be ticked by hand next
                self.waiting = package

        else:

            current = self.links.pop(package["id"], None)

            if current:
                self.tick_of(current).deselect()

            if self.waiting is package:
                self.waiting = None

        self.show_summary()

    def current_ticked(self, tick, current):

        if tick.get():

            waiting = self.waiting

            if waiting and waiting["id"] not in self.links \
                    and self.tick_of(waiting, new=True).get():

                # Only an older version of the same application can be
                # what a new package replaces
                if not same_app(current, waiting):

                    tick.deselect()

                    messagebox.showwarning(
                        "Different Application",
                        f"{current['id']}  {current['name']} is from "
                        f"{current.get('app') or 'another application'}, "
                        f"but the new package {waiting['id']}  "
                        f"{waiting['name']} is from "
                        f"{waiting.get('app') or 'another application'}."
                        "\n\nPick the impacted package from the same "
                        "application's PROD version.",
                        parent=self.window
                    )

                    return

                self.links[waiting["id"]] = current
                self.waiting = None

        else:

            for new_id, linked in list(self.links.items()):

                if linked is current:

                    del self.links[new_id]

                    # Its new package can take another current one
                    self.waiting = next(
                        p for _, p in self.new_ticks if p["id"] == new_id
                    )

        self.show_summary()

    def tick_of(self, package, new=False):

        ticks = self.new_ticks if new else self.current_ticks

        return next(t for t, p in ticks if p is package)

    def filter_rows(self):
        """Shows the rows whose ID, name or location has the search
        text; ticked ones always stay."""

        words = self.search.get().lower().split()

        for column in (0, 1):

            shown = 0

            for package, tick, widgets in self.rows.get(column, []):

                text = " ".join(
                    (package["id"], package["name"], package["location"],
                     package.get("app", ""))
                ).lower()

                keep = tick.get() or all(word in text for word in words)

                for widget in widgets:

                    if keep:
                        widget.grid()

                    else:
                        widget.grid_remove()

                shown += bool(keep)

            no_match = self.rows.get(f"{column} empty")

            if no_match is not None:

                if shown or not self.rows.get(column):
                    no_match.grid_remove()

                else:
                    no_match.grid()

        # Back to the top of what's left
        for listing in (self.current_listing, self.new_listing):
            listing._parent_canvas.yview_moveto(0)

    def show_current(self, package):
        """Scrolls the current list to the package just ticked for you."""

        visible = [
            current for current, tick, widgets in self.rows.get(0, [])
            if widgets[0].winfo_manager()
        ]

        if package not in visible:
            return

        index = visible.index(package)

        canvas = self.current_listing._parent_canvas

        canvas.yview_moveto(max(0, index - 2) / len(visible))

    def pairs(self):
        """[(new, current or None)] for the ticked new packages, and the
        ticked current packages that go with none."""

        pairs = [
            (package, self.links.get(package["id"]))
            for tick, package in self.new_ticks
            if tick.get()
        ]

        linked = {id(current) for _, current in pairs if current}

        unused = [
            current for tick, current in self.current_ticks
            if tick.get() and id(current) not in linked
        ]

        return pairs, unused

    def show_summary(self):

        pairs, unused = self.pairs()

        replaced = sum(1 for _, current in pairs if current)

        paired = {package["id"]: current for package, current in pairs}

        for new_id, label in self.replaces_labels.items():

            if new_id not in paired:
                label.configure(text="")

            elif paired[new_id]:
                label.configure(
                    text=f"{paired[new_id]['id']}  {paired[new_id]['name']}"
                )

            else:
                label.configure(text="new (NA)")

        text = (
            f"{len(pairs)} new package{'s' if len(pairs) != 1 else ''}: "
            f"{replaced} replacing an impacted one, "
            f"{len(pairs) - replaced} brand-new"
        )

        if unused:
            text += (f"  ·  {len(unused)} impacted package"
                     f"{'s' if len(unused) != 1 else ''} with no new one")

        self.summary.configure(text=text)

    def focus(self):

        try:

            self.window.lift()
            self.window.grab_set()
            self.window.focus_force()

        except Exception:
            pass

    def add(self):

        pairs, unused = self.pairs()

        if unused and not messagebox.askyesno(
            "Impacted Packages Without a New One",
            "These impacted packages aren't paired with a new package of "
            "the same application, so they won't be added:\n\n- "
            + "\n- ".join(
                f"{p['name']} ({p['id']}, {p.get('app') or 'no application'})"
                for p in unused
            )
            + "\n\nAdd the others anyway?",
            parent=self.window
        ):
            return

        self.result = pairs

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


def same_app(one, other):
    """Two versions of one application share its applicationID, like
    Catia BMW in PROD and in DEV."""

    if one.get("app_id") and other.get("app_id"):
        return one["app_id"] == other["app_id"]

    return (one.get("app") or "").lower() == (other.get("app") or "").lower()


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
