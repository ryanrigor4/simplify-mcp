"""Create a standalone personal sourcing skill from a Markdown profile on stdin."""

import argparse
import os
import re
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", nargs="?", default="source-swe-jobs")
    name = parser.parse_args().name
    if len(name) > 64 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
        parser.error("Use up to 64 lowercase letters, digits and separating hyphens.")

    profile = sys.stdin.read().strip()
    if not profile:
        parser.error("Provide the search profile on standard input.")
    template = Path(__file__).resolve().parents[1] / "assets" / "sourcing.md"
    skill = template.read_text(encoding="utf-8").replace("{{name}}", name)
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    destination = home / "skills" / name
    try:
        destination.mkdir(mode=0o700, parents=True)
    except FileExistsError:
        parser.error(f"{destination} already exists. Choose another skill name.")

    path = destination / "SKILL.md"
    path.write_text(skill.replace("{{profile}}", profile), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
