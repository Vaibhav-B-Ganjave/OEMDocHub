"""What every main menu entry provides to the main window."""


class Feature:
    """One main menu entry in the sidebar and the page(s) behind it.

    A feature with steps shows as a collapsible group whose submenu lists
    the steps; one without is a single page keyed by ``key``.  Shared
    widgets, fonts and navigation are reached through ``self.ui``.
    """

    key = ""
    title = ""
    icon = ""

    # (page key, title) for each step of a grouped feature
    steps = None

    # Shown as a tile on the home page when set
    home_hint = None

    def __init__(self, ui):

        self.ui = ui

    @property
    def page_keys(self):

        if self.steps:
            return [key for key, _ in self.steps]

        return [self.key]

    def build(self):
        """Create the feature's pages in the content area."""

        raise NotImplementedError

    def on_show(self, page_key):
        """Called each time one of the feature's pages is shown."""

    def refresh(self):
        """Called a few times a second to keep live indicators current."""

    def shutdown(self):
        """Called when the app closes."""


class ComingSoonFeature(Feature):
    """Placeholder page for a document type that is not built yet."""

    subtitle = ""
    message = ""

    def build(self):

        self.ui.create_coming_soon_page(
            self.key,
            self.title,
            self.subtitle,
            self.icon,
            self.message
        )
