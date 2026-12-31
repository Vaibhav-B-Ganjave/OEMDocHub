"""Publishes the impact analysis workbook to SharePoint.

The file goes to My Projects > Documents > ClientCAD Process Documentation >
Impact Analysis. It signs in the same way as the Document Finder: a
Microsoft sign-in window, then the site's REST API with the browser
cookies of the person using the app (no app registration or secret). The
sign-in is kept in memory only, until the app closes.
"""

import html
import json
import os
from datetime import datetime
import subprocess
import sys
import time
from urllib.parse import quote, urlparse

from app.features.document_finder.oem_search_app import (
    SharePointError,
    SharePointSignInNeeded,
    SharePointSource,
    download_dir,
    new_sharepoint_session
)


SITE_ORIGIN = "https://apps.adient.com"

# Server relative: where Publish saves the workbook
IMPACT_FOLDER = (
    "/sites/MyProjects/Shared Documents/"
    "ClientCAD Process Documentation/Impact Analysis"
)

# The folder in the browser, for "Open folder" after publishing
IMPACT_FOLDER_PAGE = (
    SITE_ORIGIN + "/sites/MyProjects/Shared%20Documents/Forms/AllItems.aspx"
    "?id=" + quote(IMPACT_FOLDER, safe="")
)

# Told by mail (SharePoint, or else Outlook) after each successful Publish
NOTIFY_EMAIL = "pradnya.chavan-ext@adient.com"

# Host -> signed-in session, for this run of the app
_sessions = {}


def sign_in(url):
    """The Microsoft sign-in window, in its own process; cookies or None
    when it was closed."""

    outfile = os.path.join(
        download_dir(), f"publish-signin-{os.getpid()}.json"
    )

    if os.path.exists(outfile):
        os.remove(outfile)

    if getattr(sys, "frozen", False):
        command = [sys.executable, "--sp-login", url, outfile]

    else:

        main = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(
                os.path.dirname(os.path.abspath(__file__))
            ))),
            "main.py"
        )

        command = [sys.executable, main, "--sp-login", url, outfile]

    subprocess.run(
        command,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )

    if not os.path.isfile(outfile):
        return None

    try:
        with open(outfile, encoding="utf-8") as handle:
            return json.load(handle)

    finally:
        # Only ever kept in memory after this
        os.remove(outfile)


def error_detail(response):
    """SharePoint's own explanation of a failed request."""

    try:
        data = response.json()

        # "error" in verbose replies, "odata.error" in the others
        error = data.get("error") or data["odata.error"]

        return error["message"]["value"]

    except Exception:
        return response.reason


def send_with_outlook(to, subject, body, wait=30):
    """Sends from the Outlook account on this computer (classic Outlook).
    Raises when it can't, or when the mail is still in the Outbox."""

    import pythoncom
    import win32com.client

    # Runs in a background thread, which needs its own COM set-up
    pythoncom.CoInitialize()

    try:
        outlook = win32com.client.Dispatch("Outlook.Application")

        mapi = outlook.GetNamespace("MAPI")
        mapi.Logon("", "", False, False)

        outbox = mapi.GetDefaultFolder(4)
        waiting = outbox.Items.Count

        mail = outlook.CreateItem(0)
        mail.To = to
        mail.Subject = subject
        mail.HTMLBody = body
        mail.Send()

        # An Outlook started only for this could close with the mail unsent
        mapi.SendAndReceive(False)

        deadline = time.monotonic() + wait

        while outbox.Items.Count > waiting:

            if time.monotonic() > deadline:
                raise RuntimeError(
                    "the mail is waiting in the Outlook Outbox; open "
                    "Outlook to send it"
                )

            time.sleep(0.5)

    finally:
        outlook = mapi = outbox = mail = None
        pythoncom.CoUninitialize()


class SignInClosed(SharePointError):
    """The sign-in window was closed before signing in."""


class Publisher:
    """Two steps, both run in the background:

    prepare(name) signs in if needed and says whether the file is already
    there; upload(path, name) saves it, replacing one of the same name.
    """

    def __init__(self):

        self.source = None

    def connect(self):

        host = urlparse(SITE_ORIGIN).hostname

        for attempt in (1, 2):

            session = _sessions.get(host)

            if session is None:

                cookies = sign_in(IMPACT_FOLDER_PAGE)

                if cookies is None:
                    raise SignInClosed("The SharePoint sign-in was closed.")

                session = _sessions[host] = new_sharepoint_session(
                    host, cookies
                )

            try:

                source = SharePointSource(session, SITE_ORIGIN)
                source.connect(IMPACT_FOLDER)

                # The folder must be there and readable
                source.get(source.api(
                    "GetFolderByServerRelativeUrl", IMPACT_FOLDER
                ))

            except SharePointSignInNeeded:

                # An older sign-in may have expired: once more
                _sessions.pop(host, None)

                if attempt == 1:
                    continue

                raise

            self.source = source

            return

    def file_path(self, name):

        return IMPACT_FOLDER + "/" + name

    def prepare(self, name):
        """True when a file of this name is already in the folder."""

        self.connect()

        try:
            self.source.get(self.source.api(
                "GetFileByServerRelativeUrl", self.file_path(name)
            ))

        except SharePointSignInNeeded:
            raise

        except SharePointError as e:

            if "not found" in str(e):
                return False

            raise

        return True

    def post(self, url, **options):

        try:
            response = self.source.session.post(url, timeout=120, **options)

        except Exception as e:
            raise SharePointError(f"Cannot reach SharePoint - {e}")

        if response.status_code in (401, 403):
            raise SharePointSignInNeeded(
                "SharePoint didn't accept the sign-in, or you can't add "
                "files to the Impact Analysis folder."
            )

        if not response.ok:

            detail = error_detail(response)

            raise SharePointError(
                f"SharePoint error {response.status_code} - {detail}"
            )

        return response

    def upload(self, path, name):
        """Saves the file in the folder; its address in the browser."""

        source = self.source
        site = source.origin + quote(source.web)

        digest = self.digest = self.post(
            site + "/_api/contextinfo",
            headers={"Accept": "application/json;odata=nometadata"}
        ).json()["FormDigestValue"]

        def argument(text):
            return quote("'" + text.replace("'", "''") + "'", safe="")

        with open(path, "rb") as handle:
            content = handle.read()

        self.post(
            site + "/_api/web/GetFolderByServerRelativeUrl(@a)/Files/"
            "add(url=@f,overwrite=true)"
            f"?@a={argument(IMPACT_FOLDER)}&@f={argument(name)}",
            data=content,
            headers={
                "Accept": "application/json;odata=nometadata",
                "X-RequestDigest": digest,
                "Content-Type": "application/octet-stream"
            }
        )

        return source.web_url(self.file_path(name))

    def publisher_name(self):
        """The signed-in person's name, or "" if SharePoint won't say."""

        try:
            data = self.source.get(
                self.source.origin + quote(self.source.web)
                + "/_api/web/currentuser?$select=Title"
            ).json()

            return data.get("Title") or ""

        except Exception:
            return ""

    def notify(self, name, address):
        """Mails NOTIFY_EMAIL that name was published. Call after upload
        (it reuses that sign-in).

        SharePoint is asked first. Microsoft has announced the end of its
        mail service in SharePoint Online, so when it refuses, the mail goes
        from this computer's Outlook instead."""

        who = self.publisher_name()

        def cell(label, value):
            return (f"<tr><td style='padding:4px 16px 4px 0;color:#555'>"
                    f"{label}</td><td style='padding:4px 0'>{value}</td></tr>")

        rows = [
            cell("Document", f"<a href='{html.escape(address)}'>"
                             f"{html.escape(name)}</a>"),
            cell("Published by", html.escape(who or "-")),
            cell("Published on",
                 datetime.now().strftime("%d %b %Y, %I:%M %p"))
        ]

        body = (
            "<div style='font-family:Segoe UI,Arial,sans-serif;"
            "font-size:14px'>"
            "<p>Hello,</p>"
            "<p>A new document has been published to ClientCAD Process "
            "Documentation &gt; Impact Analysis.</p>"
            f"<table>{''.join(rows)}</table></div>"
        )

        subject = f"New document published: {name}"

        try:
            self.send_with_sharepoint(NOTIFY_EMAIL, subject, body)

        except SharePointError as sharepoint_problem:

            try:
                send_with_outlook(NOTIFY_EMAIL, subject, body)

            except Exception as outlook_problem:
                raise SharePointError(
                    f"{sharepoint_problem}\nOutlook: {outlook_problem}"
                )

    def send_with_sharepoint(self, to, subject, body):

        site = self.source.origin + quote(self.source.web)

        self.post(
            site + "/_api/SP.Utilities.Utility.SendEmail",
            data=json.dumps({
                "properties": {
                    "__metadata": {"type": "SP.Utilities.EmailProperties"},
                    "To": {"results": [to]},
                    "Subject": subject,
                    "Body": body
                }
            }),
            headers={
                "Accept": "application/json;odata=verbose",
                "Content-Type": "application/json;odata=verbose",
                "X-RequestDigest": self.digest
            }
        )
