import os
import re

from docxtpl import DocxTemplate
from docxtpl import InlineImage
from docxtpl import RichText

import docx
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shared import Mm

from PIL import Image

from app.config import RELEASE_NOTES_TEMPLATE
from app.config import OUTPUT_FOLDER
from app.config import RELEASE_IMAGE_WIDTH_MM
from app.config import RELEASE_IMAGE_HEIGHT_MM
from app.config import ADO_WORKITEM_URL


# Screenshots are taken at 96 dpi
MM_PER_PIXEL = 25.4 / 96

# Thin black frame round each screenshot, as in past release notes
PICTURE_BORDER = (
    '<a:ln xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
    '<a:solidFill><a:schemeClr val="tx1"/></a:solidFill></a:ln>'
)


class NotesGenerator:

    def build_image(
        self,
        doc,
        image_path
    ):

        if not image_path or not os.path.exists(image_path):
            return ""

        # Screenshots fill the page width, or keep their size when smaller
        try:

            with Image.open(image_path) as image:
                width_mm = image.width * MM_PER_PIXEL
                height_mm = image.height * MM_PER_PIXEL

        except Exception:

            width_mm = RELEASE_IMAGE_WIDTH_MM
            height_mm = 0

        scale = min(
            1,
            RELEASE_IMAGE_WIDTH_MM / width_mm,
            RELEASE_IMAGE_HEIGHT_MM / height_mm if height_mm else 1
        )

        return InlineImage(
            doc,
            image_path,
            width=Mm(width_mm * scale)
        )

    def build_story_heading(
        self,
        doc,
        story_id,
        story_title
    ):

        # "User Story 373622" links to the work item; ": title" is plain
        # black text, as in past release notes
        heading = RichText()

        text = dict(font="Cambria", size=24)

        if story_id:

            heading.add(
                f"User Story {story_id}",
                url_id=doc.build_url_id(
                    ADO_WORKITEM_URL.format(id=story_id)
                ),
                style="Hyperlink",
                **text
            )

            if story_title:
                heading.add(f": {story_title}", color="000000", **text)

        else:
            heading.add(story_title, color="000000", **text)

        return heading

    def add_picture_borders(
        self,
        output_file
    ):

        document = docx.Document(output_file)

        for shape in document.element.body.iter(qn("pic:spPr")):

            if shape.find(qn("a:ln")) is None:
                shape.append(parse_xml(PICTURE_BORDER))

        document.save(output_file)

    def generate(
        self,
        data
    ):

        try:

            print("Loading Release Notes Template...")

            doc = DocxTemplate(
                RELEASE_NOTES_TEMPLATE
            )

            stories = [

                {
                    "heading":
                    self.build_story_heading(
                        doc,
                        story["id"],
                        story["title"]
                    ),

                    # Missing files are dropped rather than leaving a gap
                    "screenshots": [
                        image
                        for image in (
                            self.build_image(doc, path)
                            for path in story["screenshots"]
                        )
                        if image
                    ]
                }

                for story in data["stories"]
            ]

            context = {

                "release_name":
                data["release_name"],

                "summary":
                data["summary"],

                "changes":
                data["changes"],

                "environment":
                data["environment"],

                "oem_upper":
                data["oem"].upper(),

                "app_name":
                data["app_name"],

                "date_day":
                data["release_date"][0],

                "date_suffix":
                data["release_date"][1],

                "date_rest":
                data["release_date"][2],

                "packages":
                data["packages"],

                "download_size":
                data["download_size"],

                "stories":
                stories
            }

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
                # Release names may contain characters Windows forbids
                re.sub(r'[\\/:*?"<>|]', "_", data["file_name"]).strip(" .")
                + ".docx"
            )

            print(output_file)

            doc.save(output_file)

            self.add_picture_borders(output_file)

            print("Saved Successfully")

            return output_file

        except Exception as e:

            print("RELEASE NOTES GENERATOR ERROR")
            print(str(e))

            raise
