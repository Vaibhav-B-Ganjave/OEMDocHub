import sys
import tkinter as tk

import customtkinter as ctk

from app.shell.main_window import MainWindow


def main():

    # The Document Finder's SharePoint sign-in window runs as its own
    # process by starting this program again with --sp-login
    if len(sys.argv) >= 4 and sys.argv[1] == "--sp-login":

        from app.features.document_finder.oem_search_app import (
            sharepoint_sign_in_window
        )

        sharepoint_sign_in_window(sys.argv[2], sys.argv[3])

        return

    # Sync with the PPA Launcher and exit, e.g. from Windows Task Scheduler
    if len(sys.argv) >= 2 and sys.argv[1] == "--sync":

        from app.features.impact_analysis.launcher_api import LauncherError
        from app.features.impact_analysis.launcher_packages import sync_now

        try:
            found = sync_now()

        except LauncherError as e:

            print(e)

            sys.exit(1)

        for oem, count in found.items():
            print(f"{oem}: {count} new change{'s' if count != 1 else ''}")

        return

    root = ctk.CTk()

    # Same cap as the standalone Document Finder, so its classic Tk
    # widgets keep their size; CustomTkinter widgets scale on their own
    try:
        scaling = root.winfo_fpixels("1i") / 72.0

        root.tk.call("tk", "scaling", max(1.0, min(scaling, 1.35)))

    except tk.TclError:
        pass

    MainWindow(root)

    root.mainloop()


if __name__ == "__main__":

    main()
