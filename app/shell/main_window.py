"""The app window: sidebar on the left, the open page on the right."""

from datetime import datetime

import customtkinter as ctk

from PIL import Image

from app.config import APP_NAME
from app.config import APP_TAGLINE
from app.config import ICON_FILE
from app.config import ICON_IMAGE
from app.config import WINDOW_WIDTH
from app.config import WINDOW_HEIGHT
from app.common.theme import (
    COLOR_BG,
    COLOR_SUCCESS,
    COLOR_SIDEBAR,
    COLOR_SIDEBAR_ACTIVE,
    COLOR_SIDEBAR_HOVER,
    COLOR_SIDEBAR_TEXT,
    COLOR_SIDEBAR_MUTED,
    COLOR_SIDEBAR_ACCENT,
    ICON_HOME,
    ICON_CHEVRON_DOWN,
    ICON_CHEVRON_RIGHT
)
from app.common.widgets import WidgetsMixin
from app.shell.home_page import HomePage
from app.features import FEATURES


class MainWindow(WidgetsMixin):

    def __init__(self, root):

        self.root = root

        self.root.title(APP_NAME)
        self.root.iconbitmap(ICON_FILE)

        self.root.geometry(
            f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}"
        )

        self.root.minsize(1000, 620)
        self.root.configure(fg_color=COLOR_BG)

        self.root.after(
            0,
            lambda: self.root.state("zoomed")
        )

        self.pages = {}
        self.nav_items = {}
        self.nav_groups = {}
        self.current_page = None
        self.hovered_nav = None

        self.features = [feature(self) for feature in FEATURES]

        self.setup_fonts()
        self.create_ui()

        self.refresh_indicators()
        self.tick_home_clock()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def on_close(self):

        for feature in self.features:
            feature.shutdown()

        self.root.destroy()

    def tick_home_clock(self):

        # Keeps the banner's time and greeting current
        if self.current_page == "home":
            self.home.refresh_home()

        self.root.after(
            60000 - datetime.now().second * 1000,
            self.tick_home_clock
        )

    # ===========================
    # LAYOUT
    # ===========================

    def create_ui(self):

        self.root.grid_columnconfigure(1, weight=1)
        self.root.grid_rowconfigure(0, weight=1)

        self.create_sidebar()

        self.content = ctk.CTkFrame(
            self.root,
            fg_color=COLOR_BG,
            corner_radius=0
        )

        self.content.grid(row=0, column=1, sticky="nsew")

        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        self.home = HomePage(self, [
            (feature.page_keys[0], feature.title, feature.home_hint)
            for feature in self.features
            if feature.home_hint
        ])

        for feature in self.features:
            feature.build()

        self.show_page("home")

    # ===========================
    # SIDEBAR
    # ===========================

    def create_sidebar(self):

        sidebar = ctk.CTkFrame(
            self.root,
            width=280,
            fg_color=COLOR_SIDEBAR,
            corner_radius=0
        )

        sidebar.grid(row=0, column=0, sticky="nsw")
        sidebar.pack_propagate(False)

        # Brand

        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=(24, 12), pady=(22, 0))

        ctk.CTkLabel(
            brand,
            text="",
            image=ctk.CTkImage(Image.open(ICON_IMAGE), size=(40, 40))
        ).pack(side="left")

        brand_texts = ctk.CTkFrame(brand, fg_color="transparent")
        brand_texts.pack(side="left", padx=(12, 0))

        ctk.CTkLabel(
            brand_texts,
            text=APP_NAME,
            font=self.font_brand,
            text_color=COLOR_SIDEBAR_TEXT,
            anchor="w",
            height=20
        ).pack(fill="x")

        ctk.CTkLabel(
            brand_texts,
            text=APP_TAGLINE,
            font=self.font_small,
            text_color=COLOR_SIDEBAR_MUTED,
            anchor="w",
            height=16
        ).pack(fill="x")

        divider = ctk.CTkFrame(
            sidebar,
            height=1,
            fg_color=COLOR_SIDEBAR_ACTIVE
        )

        divider.pack(fill="x", padx=24, pady=(20, 10))

        self.create_nav_item(
            sidebar,
            "home",
            None,
            "Home",
            icon=ICON_HOME
        )

        ctk.CTkLabel(
            sidebar,
            text="DOCUMENTS",
            font=self.font_tiny,
            text_color=COLOR_SIDEBAR_MUTED,
            anchor="w"
        ).pack(fill="x", padx=28, pady=(12, 4))

        # One entry per feature: a collapsible group when it has steps
        for feature in self.features:

            if feature.steps:

                self.create_nav_group(
                    sidebar,
                    feature.key,
                    feature.title,
                    feature.icon,
                    feature.steps
                )

            else:

                self.create_nav_item(
                    sidebar,
                    feature.key,
                    None,
                    feature.title,
                    icon=feature.icon
                )

    def create_nav_group(self, sidebar, group_key, title, icon, steps):

        # Collapsible main menu entry; its submenu holds the steps.
        # Groups start collapsed and only one is open at a time
        header = ctk.CTkFrame(
            sidebar,
            fg_color="transparent",
            corner_radius=10,
            cursor="hand2"
        )

        header.pack(fill="x", padx=14, pady=3)

        badge = ctk.CTkFrame(
            header,
            width=30,
            height=30,
            corner_radius=15,
            fg_color=COLOR_SIDEBAR_ACTIVE
        )

        badge.pack(side="left", padx=(12, 12), pady=11)

        badge_text = ctk.CTkLabel(
            badge,
            text=icon,
            width=0,
            height=0,
            fg_color="transparent",
            text_color=COLOR_SIDEBAR_MUTED,
            font=self.font_icon_small
        )

        badge_text.place(relx=0.5, rely=0.5, anchor="center")

        texts = ctk.CTkFrame(header, fg_color="transparent")
        texts.pack(side="left", fill="x", expand=True)

        title_label = ctk.CTkLabel(
            texts,
            text=title,
            font=self.font_label,
            text_color=COLOR_SIDEBAR_TEXT,
            anchor="w",
            height=18
        )

        title_label.pack(fill="x")


        chevron = ctk.CTkLabel(
            header,
            text=ICON_CHEVRON_RIGHT,
            width=20,
            text_color=COLOR_SIDEBAR_MUTED,
            font=self.font_icon_tiny
        )

        chevron.pack(side="right", padx=(0, 14))

        # Submenu: a thin guide line on the left, the steps beside it

        # Not packed until the group is expanded
        submenu = ctk.CTkFrame(sidebar, fg_color="transparent")

        # height=1 so the line only stretches to the items, not the
        # frame's default 200px
        ctk.CTkFrame(
            submenu,
            width=2,
            height=1,
            fg_color=COLOR_SIDEBAR_ACTIVE
        ).pack(side="left", fill="y", padx=(40, 0), pady=4)

        items = ctk.CTkFrame(submenu, fg_color="transparent")
        items.pack(side="left", fill="x", expand=True)

        for number, (key, step_title) in enumerate(steps, start=1):

            self.create_nav_item(
                items,
                key,
                number,
                step_title,
                padx=(8, 14),
                compact=True
            )

        self.nav_groups[group_key] = {
            "header": header,
            "badge": badge,
            "badge_text": badge_text,
            "chevron": chevron,
            "submenu": submenu,
            "pages": [key for key, _ in steps],
            "expanded": False,
            "hovered": False
        }

        for widget in (header, badge, badge_text, texts, title_label, chevron):

            widget.bind(
                "<Button-1>",
                lambda e, g=group_key: self.open_nav_group(g)
            )

            widget.bind(
                "<Enter>",
                lambda e, g=group_key: self.hover_nav_group(g, True)
            )

            widget.bind(
                "<Leave>",
                lambda e, g=group_key: self.hover_nav_group(g, False)
            )

    def open_nav_group(self, group_key):

        group = self.nav_groups[group_key]

        # Coming from another page: go to the group's first step, which
        # also opens its submenu. Already in the group: fold or unfold it
        if self.current_page in group["pages"]:
            self.toggle_nav_group(group_key)
        else:
            self.show_page(group["pages"][0])

    def toggle_nav_group(self, group_key, expanded=None):

        group = self.nav_groups[group_key]

        if expanded is None:
            expanded = not group["expanded"]

        # Accordion: opening one group closes the others
        if expanded:
            for other_key in self.nav_groups:
                if other_key != group_key:
                    self.toggle_nav_group(other_key, expanded=False)

        if expanded == group["expanded"]:
            return

        group["expanded"] = expanded

        if expanded:
            group["submenu"].pack(fill="x", after=group["header"])
        else:
            group["submenu"].pack_forget()

        group["chevron"].configure(
            text=ICON_CHEVRON_DOWN if expanded else ICON_CHEVRON_RIGHT
        )

    def hover_nav_group(self, group_key, hovering):

        self.nav_groups[group_key]["hovered"] = hovering

        self.style_nav_groups()

    def style_nav_groups(self):

        for group in self.nav_groups.values():
            self.style_nav_group(group)

    def style_nav_group(self, group):

        # Highlighted while one of its steps is open
        active = self.current_page in group["pages"]

        group["header"].configure(
            fg_color=COLOR_SIDEBAR_HOVER if group["hovered"] else "transparent"
        )

        badge_color = COLOR_SIDEBAR_ACCENT if active else COLOR_SIDEBAR_ACTIVE

        group["badge"].configure(fg_color=badge_color)

        group["badge_text"].configure(
            fg_color=badge_color,
            text_color="white" if active else COLOR_SIDEBAR_MUTED
        )

    def create_nav_item(self, parent, key, number, title, icon=None,
                        padx=14, compact=False):

        item = ctk.CTkFrame(
            parent,
            fg_color="transparent",
            corner_radius=10,
            cursor="hand2"
        )

        item.pack(fill="x", padx=padx, pady=2 if compact else 3)

        # Fixed-size circle; the text is placed inside so a wider
        # glyph (the ✓) can't stretch the badge
        badge_size = 26 if compact else 30

        badge = ctk.CTkFrame(
            item,
            width=badge_size,
            height=badge_size,
            corner_radius=badge_size // 2,
            fg_color=COLOR_SIDEBAR_ACTIVE
        )

        badge.pack(side="left", padx=(12, 12), pady=7 if compact else 11)

        badge_label = icon or str(number)
        badge_font = self.font_icon_small if icon else self.font_badge

        badge_text = ctk.CTkLabel(
            badge,
            text=badge_label,
            width=0,
            height=0,
            fg_color="transparent",
            text_color=COLOR_SIDEBAR_MUTED,
            font=badge_font
        )

        badge_text.place(relx=0.5, rely=0.5, anchor="center")

        texts = ctk.CTkFrame(item, fg_color="transparent")
        texts.pack(side="left", fill="x", expand=True)

        title_label = ctk.CTkLabel(
            texts,
            text=title,
            font=self.font_label,
            text_color=COLOR_SIDEBAR_TEXT,
            anchor="w",
            height=18
        )

        title_label.pack(fill="x")


        widgets = [item, badge, badge_text, texts, title_label]

        for widget in widgets:

            widget.bind(
                "<Button-1>",
                lambda e, k=key: self.show_page(k)
            )

            widget.bind(
                "<Enter>",
                lambda e, k=key: self.hover_nav(k, True)
            )

            widget.bind(
                "<Leave>",
                lambda e, k=key: self.hover_nav(k, False)
            )

        self.nav_items[key] = {
            "frame": item,
            "badge": badge,
            "badge_text": badge_text,
            "label": badge_label,
            "font": badge_font,
            "title": title_label,
            "done": False
        }

    def hover_nav(self, key, hovering):

        self.hovered_nav = key if hovering else None

        if key == self.current_page:
            return

        self.nav_items[key]["frame"].configure(
            fg_color=COLOR_SIDEBAR_HOVER if hovering else "transparent"
        )

    def style_nav(self):

        for nav_key, nav in self.nav_items.items():

            active = nav_key == self.current_page

            if active:
                frame_color = COLOR_SIDEBAR_ACTIVE
            elif nav_key == self.hovered_nav:
                frame_color = COLOR_SIDEBAR_HOVER
            else:
                frame_color = "transparent"

            nav["frame"].configure(fg_color=frame_color)

            if active:
                badge_color, badge_text = COLOR_SIDEBAR_ACCENT, "white"
            elif nav["done"]:
                badge_color, badge_text = COLOR_SUCCESS, "white"
            else:
                badge_color, badge_text = COLOR_SIDEBAR_ACTIVE, COLOR_SIDEBAR_MUTED

            show_check = nav["done"] and not active

            nav["badge"].configure(fg_color=badge_color)

            nav["badge_text"].configure(
                text="✓" if show_check else nav["label"],
                font=self.font_check if show_check else nav["font"],
                fg_color=badge_color,
                text_color=badge_text
            )

    def show_page(self, key):

        for page_key, page in self.pages.items():

            if page_key == key:
                page.grid(row=0, column=0, sticky="nsew")
            else:
                page.grid_remove()

        self.current_page = key

        if key == "home":
            self.home.refresh_home()

        for feature in self.features:

            if key in feature.page_keys:
                feature.on_show(key)

        # Open the group that holds this page; any other main menu
        # collapses them all
        for group_key, group in self.nav_groups.items():
            self.toggle_nav_group(group_key, expanded=key in group["pages"])

        self.style_nav()
        self.style_nav_groups()

    # ===========================
    # LIVE INDICATORS
    # ===========================

    def refresh_indicators(self):

        for feature in self.features:

            try:
                feature.refresh()

            except Exception:
                pass

        # Content can grow (e.g. new package forms), so keep the open
        # page's height in step with it
        page = self.pages.get(self.current_page)

        if isinstance(page, ctk.CTkScrollableFrame):
            self.fit_scroll_page(page)

        if self.root.winfo_exists():

            self.root.after(400, self.refresh_indicators)
