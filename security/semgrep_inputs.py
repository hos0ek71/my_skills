"""Prepare integrity-pinned rule files and local inline JavaScript for Semgrep CE."""
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path, PurePosixPath
import re
import sys
from urllib.request import urlopen

RULE_LIMIT = 512 * 1024
APP_HTML = ("job-serch/mcp_server/launcher.html", "job-serch/mcp_server/review_dashboard.html",
            "workout-mcp/frontend/widget.html")


def javascript_blocks(html):
    class InlineScripts(HTMLParser):
        block = None

        def handle_starttag(self, tag, attrs):
            attributes = dict(attrs)
            if (tag == "script" and "src" not in attributes
                    and attributes.get("type", "") in {"", "module", "text/javascript", "application/javascript"}):
                self.block = []

        def handle_data(self, data):
            if self.block is not None:
                self.block.append(data)

        def handle_endtag(self, tag):
            if tag == "script" and self.block is not None:
                scripts.append("".join(self.block))
                self.block = None

    scripts = []
    parser = InlineScripts(convert_charrefs=False)
    parser.feed(html)
    parser.close()
    return scripts


def verified_rule(data, digest):
    if len(data) > RULE_LIMIT or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Semgrep rule integrity verification failed")
    return data


def prepare(source, configs, inline, cache=None):
    manifest = json.loads(Path(__file__).with_name("semgrep-rules.lock.json").read_text())
    revision = manifest["revision"]
    if not re.fullmatch("[0-9a-f]{40}", revision) or not manifest["sha256"]:
        raise ValueError("Missing pinned Semgrep rules")
    configs.mkdir()
    inline.mkdir()
    for name, digest in manifest["sha256"].items():
        path = PurePosixPath(name)
        if (path.parts[0] not in {"python", "javascript"} or path.suffix != ".yaml"
                or not re.fullmatch(r"[a-zA-Z0-9_/.-]+", name) or ".." in path.parts):
            raise ValueError("Invalid Semgrep rules manifest path")
        filename = "__".join(path.parts)
        if cache is None:
            with urlopen(f"https://raw.githubusercontent.com/semgrep/semgrep-rules/{revision}/{name}",
                         timeout=20) as response:
                data = response.read(RULE_LIMIT + 1)
        else:
            with (cache / filename).open("rb") as local:
                data = local.read(RULE_LIMIT + 1)
        (configs / filename).write_bytes(verified_rule(data, digest))
    for name in APP_HTML:
        blocks = javascript_blocks((source / name).read_text(encoding="utf-8"))
        if not blocks:
            raise ValueError("Expected inline application JavaScript")
        for index, block in enumerate(blocks):
            script = inline / f"{name.replace('/', '__')}-{index}.js"
            script.write_text(block, encoding="utf-8")


if __name__ == "__main__":
    prepare(*(Path(argument) for argument in sys.argv[1:]))
