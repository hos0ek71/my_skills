"""Find media in saved posting HTML or prepare local poster images for visual reading."""

import argparse
import json
import os
import re
import shutil
import tempfile
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlsplit


MAX_HTML_BYTES = 4 * 1024**2
MAX_POSTER_BYTES = 20 * 1024**2
MAX_PIXELS = 24_000_000
MAX_TILES = 24
TILE_HEIGHT = 1400
TILE_STEP = TILE_HEIGHT - 160


def read_bounded(path, limit):
    if not path.is_file():
        raise ValueError(f"expected a regular input file: {path.name}")
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size <= limit:
            data = stream.read(limit + 1)
            if len(data) <= limit:
                return data
    raise ValueError(f"{path.name} exceeds the {limit} byte limit")


def srcset_urls(value):
    # A URL token can contain commas (CDN transforms and data URLs).
    remaining = value.lstrip(" ,\t\r\n")
    while remaining:
        fields = remaining.split(maxsplit=1)
        token = fields[0]
        yield token.rstrip(",")
        remaining = fields[1] if len(fields) == 2 else ""
        if not token.endswith(","):
            remaining = remaining.partition(",")[2]
        remaining = remaining.lstrip(" ,\t\r\n")


def web_url(base, raw):
    if not raw or raw.strip().startswith("#"):
        return None
    try:
        url = urljoin(base, raw.strip())
        parsed = urlsplit(url)
        if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password:
            return url
    except ValueError:
        pass
    return None


class MediaParser(HTMLParser):
    def __init__(self, base):
        super().__init__()
        self.base = base
        self.document_base = None
        self.in_picture = False
        self.raw_links = []

    def handle_starttag(self, tag, attrs):
        attrs = {name: value or "" for name, value in attrs}
        if tag == "base" and self.document_base is None:
            self.document_base = web_url(self.base, attrs.get("href"))
        if tag == "picture":
            self.in_picture = True
        if tag == "img" or (tag == "source" and self.in_picture):
            for key in ("data-original", "data-src", "data-lazy-src", "src"):
                self.raw_links.append(("images", attrs.get(key)))
            for key in ("data-srcset", "srcset"):
                self.raw_links.extend(("images", url) for url in srcset_urls(attrs.get(key, "")))
        if tag == "iframe":
            for key in ("data-src", "src"):
                self.raw_links.append(("frames", attrs.get(key)))
        if tag in {"a", "object", "embed"}:
            key = {"a": "href", "object": "data", "embed": "src"}[tag]
            kind = "documents" if attrs.get("type", "").lower() == "application/pdf" else "attachment"
            self.raw_links.append((kind, attrs.get(key)))
        for match in re.finditer(r"""url\(\s*(['"]?)(.*?)\1\s*\)""", attrs.get("style", ""), re.I):
            self.raw_links.append(("images", match[2]))

    def handle_endtag(self, tag):
        if tag == "picture":
            self.in_picture = False

    def result(self):
        groups = {"frames": {}, "images": {}, "documents": {}}
        for kind, raw in self.raw_links:
            url = web_url(self.document_base or self.base, raw)
            if url is None:
                continue
            if kind == "attachment":
                suffix = Path(urlsplit(url).path).suffix.lower()
                if suffix == ".pdf":
                    kind = "documents"
                elif suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}:
                    kind = "images"
                else:
                    continue
            groups[kind][url] = None
        return {kind: list(links) for kind, links in groups.items()}


def poster_tiles(source, out):
    from PIL import Image, ImageOps

    data = read_bounded(source, MAX_POSTER_BYTES)
    try:
        image = Image.open(BytesIO(data))
    except Image.DecompressionBombError as exc:
        raise ValueError("poster exceeds the pixel limit") from exc
    with image:
        if image.width * image.height > MAX_PIXELS:
            raise ValueError(f"poster exceeds the {MAX_PIXELS} pixel limit")
        poster = ImageOps.exif_transpose(image)
        count = 1 + (max(0, poster.height - TILE_HEIGHT) + TILE_STEP - 1) // TILE_STEP
        if count > MAX_TILES:
            raise ValueError(f"poster needs {count} tiles; tile limit is {MAX_TILES}")
        if poster.mode not in {"1", "L", "P", "RGB", "RGBA"}:
            poster = poster.convert("RGB")

    out.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="poster-", dir=out)).resolve()
    tiles = []
    try:
        with poster:
            for index in range(count):
                top = index * TILE_STEP
                bottom = min(top + TILE_HEIGHT, poster.height)
                path = directory / f"tile-{len(tiles) + 1:03}.png"
                poster.crop((0, top, poster.width, bottom)).save(path)
                tiles.append({"path": str(path), "top": top, "bottom": bottom})
    except Exception:
        shutil.rmtree(directory)
        raise
    return {"tiles": tiles}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sources = commands.add_parser("sources", help="list candidate URLs in saved HTML")
    sources.add_argument("file", type=Path)
    sources.add_argument("--base-url", required=True, help="final page URL of the saved HTML")
    sources.add_argument("--encoding", default="utf-8-sig")
    poster = commands.add_parser("poster", help="crop a local poster into overlapping PNGs")
    poster.add_argument("file", type=Path)
    poster.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "sources":
            if not web_url("", args.base_url):
                parser.error("--base-url requires an absolute HTTP(S) URL")
            media = MediaParser(args.base_url)
            media.feed(read_bounded(args.file, MAX_HTML_BYTES).decode(args.encoding))
            media.close()
            result = media.result()
        else:
            result = poster_tiles(args.file, args.out)
    except (OSError, ValueError, LookupError) as exc:
        parser.exit(2, f"{args.command}: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
