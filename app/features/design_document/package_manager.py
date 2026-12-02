def split_lines(text):

    # One item per non-empty line, e.g. the package list or change steps
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]


def package_label(package_name):

    # "PAG_R34" reads as "PAG_R34 package"; "Base package" stays as it is
    if package_name.lower().endswith("package"):
        return package_name

    return f"{package_name} package"


def build_requirement(oem_name, package_names):

    # Used when the Requirement field is left empty
    # "A, B and C" rather than "A, B, C"
    names = (
        ", ".join(package_names[:-1]) + " and " + package_names[-1]
        if len(package_names) > 1
        else "".join(package_names)
    )

    return f"Update the {oem_name} packages: {names}.".replace("  ", " ")


def build_file_name(story_id, story_title):

    if story_id:
        return f"User Story {story_id} {story_title}".strip()

    return story_title
