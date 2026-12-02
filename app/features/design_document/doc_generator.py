import os
import re

from docxtpl import DocxTemplate
from docxtpl import InlineImage
from docxtpl import RichText

from docx.shared import Mm

from PIL import Image

from app.config import TEMPLATE_FILE
from app.config import OUTPUT_FOLDER
from app.config import IMAGE_WIDTH_MM
from app.config import IMAGE_HEIGHT_MM
from app.config import ADO_WORKITEM_URL
from app.config import LAUNCHER_NAME
from app.config import LAUNCHER_URL
from app.config import APPLICATIONS_SCREENSHOT

from app.features.design_document.package_manager import package_label


# Word's default for links
LINK_COLOR = "0563C1"

# Screenshots are taken at 96 dpi
MM_PER_PIXEL = 25.4 / 96


class DocGenerator:

    def build_image(
        self,
        doc,
        image_path
    ):

        if not image_path:
            return ""

        if not os.path.exists(image_path):
            return ""

        # Small screenshots keep their size; wide or tall ones shrink to
        # fit, keeping their shape
        try:

            with Image.open(image_path) as image:
                width_mm = image.width * MM_PER_PIXEL
                height_mm = image.height * MM_PER_PIXEL

        except Exception:

            width_mm = IMAGE_WIDTH_MM
            height_mm = 0

        scale = min(
            1,
            IMAGE_WIDTH_MM / width_mm,
            IMAGE_HEIGHT_MM / height_mm if height_mm else 1
        )

        return InlineImage(
            doc,
            image_path,
            width=Mm(width_mm * scale)
        )

    def build_link(
        self,
        doc,
        text,
        url,
        bold=False,
        size=None
    ):

        link = RichText()

        if url:

            link.add(
                text,
                url_id=doc.build_url_id(url),
                color=LINK_COLOR,
                underline=True,
                bold=bold,
                size=size
            )

        else:

            link.add(
                text,
                bold=bold,
                size=size
            )

        return link

    def build_title(
        self,
        doc,
        stories
    ):

        # One line per user story: "User Story 381950" links to the work
        # item, the rest is plain
        title = RichText()

        for number, (story_id, story_title) in enumerate(stories):

            if number:
                title.add("\n", size=30)

            if story_id:

                title.add(
                    f"User Story {story_id}",
                    url_id=doc.build_url_id(
                        ADO_WORKITEM_URL.format(id=story_id)
                    ),
                    color=LINK_COLOR,
                    underline=True,
                    size=30
                )

                if story_title:
                    title.add(": ", size=30)

            title.add(story_title, size=30)

        return title

    def build_images(
        self,
        doc,
        image_paths
    ):

        # Several screenshots for one step, in order; missing files dropped
        return [
            image
            for image in (
                self.build_image(doc, path)
                for path in image_paths
            )
            if image
        ]

    def generate(
        self,
        data
    ):

        try:

            print("Loading Template...")

            doc = DocxTemplate(
                TEMPLATE_FILE
            )

            packages = []

            for package in data["packages"]:

                values = {
                    "package_name":
                    package["package_name"],

                    # "Download the AUDI - Base package", not "package package"
                    "package_label":
                    package_label(package["package_name"]),

                    "display_name":
                    package["display_name"],

                    "install_path":
                    package["install_path"],

                    "write_protected":
                    package["write_protected"]
                }

                # e.g. "zip" fills {{ pkg.zip_screenshots }}
                for field, image_paths in package["screenshots"].items():

                    values[f"{field}_screenshots"] = self.build_images(
                        doc,
                        image_paths
                    )

                packages.append(values)

            tests = [

                {
                    "text":
                    test["text"],

                    "screenshot":
                    self.build_image(
                        doc,
                        test["screenshot"]
                    )
                }

                for test in data["tests"]
            ]

            context = {

                "title_link":
                self.build_title(
                    doc,
                    data["stories"]
                ),

                "requirement":
                data["requirement"],

                "app_name":
                data["app_name"],

                # "We need to update packages for the <OEM> Application"
                "oem_name":
                data["oem_name"],

                "launcher_link":
                self.build_link(
                    doc,
                    LAUNCHER_NAME,
                    LAUNCHER_URL
                ),

                "packages":
                packages,

                "tests":
                tests
            }

            for field, image_paths in data["common_images"].items():

                context[f"{field}_screenshots"] = self.build_images(
                    doc,
                    image_paths
                )

            # Never changes, so it ships with the app instead of being pasted
            context["applications_screenshot"] = self.build_image(
                doc,
                APPLICATIONS_SCREENSHOT
            )

            print("Rendering Template...")

            # Escapes &, < and > in typed text so Word can open the file
            doc.render(context, autoescape=True)

            if not os.path.exists(
                OUTPUT_FOLDER
            ):
                os.makedirs(
                    OUTPUT_FOLDER
                )

            output_file = os.path.join(
                OUTPUT_FOLDER,
                # Story names may contain characters Windows forbids in filenames
                re.sub(r'[\\/:*?"<>|]', "_", data["file_name"]).strip(" .")
                + ".docx"
            )

            print(output_file)

            doc.save(output_file)

            print("Saved Successfully")

            return output_file

        except Exception as e:

            print("DOC GENERATOR ERROR")
            print(str(e))

            raise
