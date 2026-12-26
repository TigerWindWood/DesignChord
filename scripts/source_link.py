"""Print a permalink to a published DesignChord revision using GitHub's public API."""

import argparse
import json
import re
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

REPO = "TigerWindWood/DesignChord"


def source_link(ref: str, *, offline: bool = False) -> str:
    """Link to a revision, resolving it on GitHub unless given a full ID in offline mode."""
    if offline:
        if not re.fullmatch(r"[0-9a-fA-F]{40}", ref):
            raise ValueError("Offline mode requires a full 40-character hexadecimal commit ID.")
        return f"https://github.com/{REPO}/tree/{ref.lower()}"

    if not ref.strip() or ref in {".", ".."}:
        raise ValueError("Specify a commit, tag or branch.")
    request = Request(
        f"https://api.github.com/repos/{REPO}/commits/{quote(ref, safe='')}",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "DesignChord-source-link",
            "X-GitHub-Api-Version": "2026-03-10",
        },
    )
    try:
        with urlopen(request, timeout=15) as response:
            data = json.load(response)
    except HTTPError as exc:
        if exc.code in {404, 422}:
            raise ValueError(f"Could not resolve {ref!r} in {REPO}.") from exc
        if exc.code in {403, 429}:
            raise ValueError("GitHub denied or rate-limited the request. Try again later.") from exc
        raise ValueError(f"GitHub returned HTTP {exc.code}.") from exc
    except HTTPException as exc:
        raise ValueError("Invalid or incomplete HTTP response from GitHub. Try again.") from exc
    except (URLError, OSError) as exc:
        raise ValueError(f"Could not reach GitHub. {exc}") from exc
    except ValueError as exc:
        raise ValueError("GitHub returned an invalid response.") from exc

    sha = data.get("sha") if isinstance(data, dict) else None
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("GitHub did not return a full commit ID.")
    return f"https://github.com/{REPO}/tree/{sha}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", help="Commit ID, tag or branch in the public repository")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Format a full 40-character commit ID without checking that it exists on GitHub",
    )
    args = parser.parse_args()
    try:
        print(source_link(args.revision, offline=args.offline))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
