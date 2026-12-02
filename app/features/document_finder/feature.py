"""Document Finder: the OEM Keyword Search app, shown as a page."""

import os
import shutil
import tempfile
import tkinter as tk

import customtkinter as ctk

from app.common.theme import (
    CARD_GAP,
    COLOR_BG,
    COLOR_BORDER,
    COLOR_ERROR,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT,
    COLOR_SURFACE,
    COLOR_TEXT,
    CONTENT_SIDE_PADDING,
    ICON_SEARCH
)
from app.features.base import Feature


class DocumentFinderFeature(Feature):

    key = "finder"
    title = "Document Finder"
    icon = ICON_SEARCH

    def __init__(self, ui):

        super().__init__(ui)

        # The embedded app; built on first visit, False if it failed to load
        self.app = None

    def build(self):

        # A plain frame: the finder has its own scrolling list, so it
        # must not sit inside a scrollable page
        page = ctk.CTkFrame(
            self.ui.content,
            fg_color=COLOR_BG,
            corner_radius=0
        )

        self.ui.pages["finder"] = page

    def on_show(self, page_key):

        # Built on first visit so the app starts quickly
        if self.app is not None:
            return

        page = self.ui.pages["finder"]

        try:

            from app.features.document_finder import oem_search_app as finder_app

        except Exception as error:

            self.app = False

            ctk.CTkLabel(
                page,
                text=f"Document Finder could not be loaded:\n{error}",
                font=self.ui.font_body,
                text_color=COLOR_ERROR
            ).place(relx=0.5, rely=0.5, anchor="center")

            return

        # Files downloaded from SharePoint last time are no longer needed
        shutil.rmtree(
            os.path.join(tempfile.gettempdir(), finder_app.APP_TITLE),
            ignore_errors=True
        )

        self.build_header(page)

        host = tk.Frame(page, bg=finder_app.BG)
        host.pack(fill="both", expand=True)

        self.app = finder_app.OEMSearchApp(host, embedded=True)

    def build_header(self, page):
        """The same title card as the other pages."""

        header = ctk.CTkFrame(
            page,
            fg_color=COLOR_SURFACE,
            border_color=COLOR_BORDER,
            border_width=1,
            corner_radius=14
        )

        header.pack(
            fill="x",
            padx=CONTENT_SIDE_PADDING,
            pady=(CONTENT_SIDE_PADDING, CARD_GAP)
        )

        row = ctk.CTkFrame(header, fg_color="transparent")
        row.pack(fill="x", padx=28, pady=22)

        tile = ctk.CTkFrame(
            row,
            width=52,
            height=52,
            corner_radius=12,
            fg_color=COLOR_PRIMARY_SOFT
        )

        tile.pack(side="left")

        ctk.CTkLabel(
            tile,
            text=ICON_SEARCH,
            width=0,
            height=0,
            fg_color="transparent",
            text_color=COLOR_PRIMARY,
            font=self.ui.font_icon_large
        ).place(relx=0.5, rely=0.5, anchor="center")

        texts = ctk.CTkFrame(row, fg_color="transparent")
        texts.pack(side="left", fill="x", expand=True, padx=(18, 0))

        ctk.CTkLabel(
            texts,
            text="OEM KEYWORD SEARCH",
            font=self.ui.font_tiny,
            text_color=COLOR_PRIMARY,
            anchor="w",
            height=16
        ).pack(fill="x")

        ctk.CTkLabel(
            texts,
            text=self.title,
            font=self.ui.font_page_title,
            text_color=COLOR_TEXT,
            anchor="w",
            height=32
        ).pack(fill="x")

        self.ui.make_secondary_button(
            row,
            "?  How to use",
            lambda: self.app and self.app.show_help(),
            width=130
        ).pack(side="right")

    def shutdown(self):

        # Stop any search still running in the background
        if self.app:
            self.app.shutdown()
