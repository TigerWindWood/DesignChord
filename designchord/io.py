"""Shared file conventions and process isolation."""

import csv
import hashlib
import json
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path


def check(ok, message):
    if not ok:
        raise ValueError(message)


def fingerprint(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def digest_stream(handle):
    """Count and hash the same bytes from a file or an open archive member."""
    h = hashlib.sha256()
    size = 0
    for block in iter(lambda: handle.read(1024 * 1024), b""):
        h.update(block)
        size += len(block)
    return size, h.hexdigest()


def digest(path):
    with Path(path).open("rb") as handle:
        _, checksum = digest_stream(handle)
    return checksum


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def expand(value):
    text = os.path.expandvars(os.path.expanduser(str(value)))
    missing = re.search(r"\$\{([a-zA-Z_][a-zA-Z0-9_]*)\}", text)
    if missing:
        raise ValueError(f"Undefined configuration variable {missing.group(1)}")
    return text


def resolve(root, name):
    return (Path(root) / expand(name)).resolve()


def slug(text, label="name"):
    check(
        isinstance(text, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", text),
        f"Invalid {label} {text!r}. Use letters, digits, dots, underscores or dashes.",
    )
    return text


def fields(mapping, keys, label):
    check(isinstance(mapping, dict), f"{label} must be a JSON object")
    unknown = set(mapping) - set(keys.split())
    check(not unknown, f"Unknown {label} keys {sorted(unknown)}")


def positive(value, label):
    check(type(value) is int and value > 0, f"{label} must be a positive integer")
    return value


@contextmanager
def writing(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".writing-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            yield f
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def save(path, obj):
    with writing(path) as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def table(path, columns, rows):
    with writing(path) as f:
        w = csv.DictWriter(
            f, columns.split(), delimiter="\t", lineterminator="\n", extrasaction="ignore"
        )
        w.writeheader()
        w.writerows(rows)


@contextmanager
def lock(path):
    """Advisory per-run or per-job lock. A terminated process releases it."""
    import fcntl

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f"Already running: {path.stem}") from exc
        yield


def command(raw, base):
    check(
        isinstance(raw, list) and raw and all(isinstance(x, str) and x for x in raw),
        "Provide command as a nonempty JSON array of arguments",
    )
    cmd = []
    for i, v in enumerate(raw):
        v = expand(v)
        if v.startswith(("./", "../")) or (i == 0 and "/" in v):
            # Resolving a venv's python symlink would silently invoke its base interpreter.
            v = os.path.abspath(os.path.join(base, v))
        cmd.append(v)
    return cmd


def invoke(argv, cwd, log, *, env=None, timeout=None):
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as handle:
        try:
            subprocess.run(
                argv,
                cwd=cwd,
                stdout=handle,
                stderr=subprocess.STDOUT,
                check=True,
                env=env,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"{argv[0]} timed out after {timeout}s. See {log}") from exc
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f"{argv[0]} exited with status {exc.returncode}. See {log}") from exc


def fasta(path):
    name, seq = None, []
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            if line.startswith(">"):
                if name is not None:
                    yield name, "".join(seq)
                name, seq = line[1:].strip(), []
                check(name, f"{path}: empty FASTA header")
            else:
                check(name is not None, f"{path}: missing FASTA header")
                seq.append(line)
    if name is not None:
        yield name, "".join(seq)
