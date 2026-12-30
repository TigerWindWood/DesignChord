"""Check inline Markdown links in the source checkout without a network connection."""

import re
import sys
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r'\]\(([^)\s]+)(?:\s+"[^"]*")?\)')


def prose(path: Path):
    """Yield numbered lines outside backtick or tilde code fences."""
    fence = ""
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        marker = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if fence:
            if marker and marker[1].startswith(fence) and line.strip() == marker[1]:
                fence = ""
        elif marker:
            fence = marker[1]
        else:
            yield number, line


@lru_cache(maxsize=None)
def anchors(path: Path) -> set[str]:
    """Handle the plain ATX headings used in the project guides."""
    names = set()
    for _, line in prose(path):
        heading = re.match(r"^#{1,6}\s+(.+)$", line)
        if heading:
            base = re.sub(r"[^\w -]", "", heading[1].strip().lower()).replace(" ", "-")
            name = base
            suffix = 0
            while name in names:
                suffix += 1
                name = f"{base}-{suffix}"
            names.add(name)
    return names


def main() -> int:
    pages = [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]
    pages.extend(sorted((ROOT / "designchord").rglob("README.md")))
    pages.extend(sorted((ROOT / "examples").rglob("README.md")))
    checked = errors = 0
    for page in pages:
        for number, line in prose(page):
            for match in LINK.finditer(re.sub(r"`[^`]+`", "", line)):
                link = match[1]
                url = urlsplit(link)
                if url.scheme or url.netloc:
                    continue
                checked += 1
                path = unquote(url.path)
                base = ROOT if path.startswith("/") else page.parent
                target = (base / path.lstrip("/")).resolve() if path else page
                if not target.is_relative_to(ROOT) or not target.exists():
                    reason = "missing or outside the repository"
                elif (
                    url.fragment
                    and target.is_file()
                    and target.suffix == ".md"
                    and unquote(url.fragment) not in anchors(target)
                ):
                    reason = "missing heading"
                else:
                    continue
                print(f"{page.relative_to(ROOT)}:{number}: {reason} in {link}", file=sys.stderr)
                errors += 1
    print(f"Checked {checked} local links in {len(pages)} files. Found {errors} errors.")
    return int(errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
