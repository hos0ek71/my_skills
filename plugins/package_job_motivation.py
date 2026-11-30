"""Build the web upload from the plugin's distribution files."""

import argparse
import tempfile
import zipfile
from pathlib import Path


PLUGINS = Path(__file__).resolve().parent
PLUGIN = PLUGINS / "chatgpt-job-motivation"
FILES = (
    ".codex-plugin/plugin.json",
    "assets/icon.png",
    "skills/job-motivation/SKILL.md",
    "skills/job-motivation/references/research.md",
    "skills/job-motivation/scripts/posting_media.py",
)


def build(destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
        temporary = Path(folder, "plugin.zip")
        with zipfile.ZipFile(temporary, "w") as archive:
            for name in FILES:
                entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, (PLUGIN / name).read_bytes(), zipfile.ZIP_DEFLATED)
        temporary.replace(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=PLUGINS / "chatgpt-job-motivation.zip")
    build(parser.parse_args().output)
