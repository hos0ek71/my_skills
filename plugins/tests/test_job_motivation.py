import json
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image


PLUGINS = Path(__file__).resolve().parents[1]
PLUGIN = PLUGINS / "chatgpt-job-motivation"
SKILL = PLUGIN / "skills" / "job-motivation"
MEDIA = SKILL / "scripts" / "posting_media.py"


def run(script, *args):
    return subprocess.run(
        [sys.executable, str(script), *map(str, args)], capture_output=True, text=True
    )


class PostingMediaTests(unittest.TestCase):
    def test_saved_detail_finds_original_media_without_fetching(self):
        html = """
        <base href="/recruit/assets/">
        <iframe src="about:blank" data-src="../detail?id=7&amp;lang=ko"></iframe>
        <a href="job.pdf?rev=1">공고문</a>
        <picture><source srcset="//cdn.example.org/full.png 2x, small.webp 1x">
        <img src="data:image/png;base64,AAAA" data-original="poster.png"
             data-srcset="poster.png 1000w, poster-large.png 2000w"></picture>
        <a href="poster-large.png"><img src="poster.png"></a>
        <div style="background-image: url('details/conditions.jpg')"></div>
        <object data="job.pdf?rev=1" type="application/pdf"></object>
        <video><source src="not-a-poster.mp4"></video>
        <iframe src="javascript:void(0)"></iframe>
        """
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "posting.html")
            source.write_text(html, encoding="utf-8")
            result = run(MEDIA, "sources", source, "--base-url", "https://jobs.example.org/jobs/7")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        prefix = "https://jobs.example.org/recruit/assets/"
        self.assertEqual(data["frames"], ["https://jobs.example.org/recruit/detail?id=7&lang=ko"])
        self.assertEqual(data["documents"], [prefix + "job.pdf?rev=1"])
        self.assertCountEqual(data["images"], [
            "https://cdn.example.org/full.png", prefix + "small.webp", prefix + "poster.png",
            prefix + "poster-large.png", prefix + "details/conditions.jpg",
        ])

    def test_poster_tiles_preserve_every_row_at_original_resolution(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "공고.png")
            original = Image.new("RGB", (180, 3200))
            for y in range(original.height):
                original.paste((y % 256, y // 256, 129), (0, y, original.width, y + 1))
            original.save(source)
            result = run(MEDIA, "poster", source, "--out", folder)
            self.assertEqual(result.returncode, 0, result.stderr)
            tiles = json.loads(result.stdout)["tiles"]
            self.assertGreater(len(tiles), 1)
            self.assertEqual(tiles[0]["top"], 0)
            covered = 0
            for i, tile in enumerate(tiles):
                top, bottom = tile["top"], tile["bottom"]
                if i:
                    self.assertLess(top, covered)
                    self.assertGreater(bottom, covered)
                with Image.open(tile["path"]) as crop:
                    expected = original.crop((0, top, original.width, bottom))
                    self.assertEqual(crop.size, expected.size)
                    self.assertEqual(crop.tobytes(), expected.tobytes())
                covered = bottom
            self.assertEqual(covered, original.height)

    def test_short_posters_with_the_same_name_stay_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "공고.png")
            paths = []
            for color in ["red", "blue"]:
                Image.new("RGB", (60, 90), color).save(source)
                result = run(MEDIA, "poster", source, "--out", folder)
                self.assertEqual(result.returncode, 0, result.stderr)
                tiles = json.loads(result.stdout)["tiles"]
                self.assertEqual(len(tiles), 1)
                paths.append(tiles[0]["path"])
            self.assertNotEqual(*paths)
            with Image.open(paths[0]) as first:
                self.assertEqual(first.getpixel((0, 0)), (255, 0, 0))


class DistributionTests(unittest.TestCase):
    def test_installable_zip_matches_a_fresh_build(self):
        shipped = PLUGINS / "chatgpt-job-motivation.zip"
        with tempfile.TemporaryDirectory() as folder:
            rebuilt = Path(folder, "fresh.zip")
            result = run(PLUGINS / "package_job_motivation.py", rebuilt)
            self.assertEqual(result.returncode, 0, result.stderr)
            with zipfile.ZipFile(shipped) as installed, zipfile.ZipFile(rebuilt) as expected:
                self.assertEqual(installed.namelist(), expected.namelist())
                for name in expected.namelist():
                    self.assertEqual(installed.read(name), expected.read(name))

    def test_web_archive_resolves_marketplace_skill_references_and_icons(self):
        catalog = json.loads((PLUGINS / ".agents/plugins/marketplace.json").read_text())
        entry = next(x for x in catalog["plugins"] if x["name"] == PLUGIN.name)
        self.assertEqual((PLUGINS / entry["source"]["path"]).resolve(), PLUGIN)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder, "plugin.zip")
            # Rebuilding an upload must discard even files in a prior archive.
            with zipfile.ZipFile(output, "w") as previous:
                previous.writestr("resume.docx", b"synthetic stale entry")
            result = run(PLUGINS / "package_job_motivation.py", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            with zipfile.ZipFile(output) as archive:
                self.assertIsNone(archive.testzip())
                manifest = json.loads(archive.read(".codex-plugin/plugin.json"))
                self.assertEqual(manifest["name"], entry["name"])
                skill = Path(manifest["skills"]) / SKILL.name / "SKILL.md"
                content = archive.read(str(skill)).decode()
                self.assertIn("name: " + SKILL.name + "\n", content)
                targets = {".codex-plugin/plugin.json", str(skill)}
                for field in ["logo", "composerIcon"]:
                    targets.add(str(Path(manifest["interface"][field])))
                for link in re.findall(r"\]\(([^)]+)\)", content):
                    if "://" not in link and not link.startswith("#"):
                        targets.add(str(skill.parent / link))
                self.assertIn(str(MEDIA.relative_to(PLUGIN)), targets)
                self.assertEqual(set(archive.namelist()), targets)
                for path in targets:
                    self.assertEqual(archive.read(path), (PLUGIN / path).read_bytes())


if __name__ == "__main__":
    unittest.main()
