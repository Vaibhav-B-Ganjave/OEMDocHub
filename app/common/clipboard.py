import os
import re

from PIL import ImageGrab


def safe_file_part(name):
    """A name usable in a file name: package names may hold characters
    Windows treats as folders (/ \\) or hidden streams (:)."""

    return re.sub(r'[\\/:*?"<>|]', "_", name).strip(" .") or "screenshot"


class ClipboardManager:

    def __init__(self):

        pass

    def save_clipboard_image(
        self,
        output_file
    ):

        try:

            image = ImageGrab.grabclipboard()

            if image is None:

                return None

            folder = os.path.dirname(
                output_file
            )

            if not os.path.exists(folder):

                os.makedirs(folder)

            image.save(output_file)

            return output_file

        except Exception:

            return None

def confirm_missing_screenshots(missing):
    """Asks before creating a document without screenshots whose file
    can't be found; True when there are none, or to go ahead anyway."""

    if not missing:
        return True

    from tkinter import messagebox

    shown = missing[:10]

    if len(missing) > len(shown):
        shown.append(f"... and {len(missing) - len(shown)} more")

    return messagebox.askyesno(
        "Screenshots Not Found",
        "These screenshot files can't be found, so they would be left "
        "out:\n\n- " + "\n- ".join(shown) + "\n\nCreate the document "
        "anyway?",
        icon="warning"
    )
