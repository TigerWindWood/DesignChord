"""Read declared evidence from a directory or ZIP, without extracting or running it."""

import csv
import hashlib
import json
import re
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

from .checks.table import open_text
from .io import check, digest


def parse_json(data):
    """Reject duplicate fields and non-finite constants before interpreting a record."""

    def unique(pairs):
        result = dict(pairs)
        check(len(result) == len(pairs), "Duplicate JSON field")
        return result

    def invalid(value):
        raise ValueError(f"Non-finite JSON value {value}")

    return json.loads(data, object_pairs_hook=unique, parse_constant=invalid)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Evidence:
    def __init__(self):
        self.issues = []
        self.inventory = {}
        self.table_counts = {}
        self.records = {}
        self.comparisons = []
        self.field_checks = 0

    def issue(
        self,
        code,
        file,
        field,
        expected,
        actual,
        *,
        row=None,
        key=None,
        delta=None,
        tolerance=None,
        severity="error",
    ):
        self.issues.append(
            dict(
                severity=severity,
                code=code,
                file=file,
                row=row,
                key=key,
                field=field,
                expected=expected,
                actual=actual,
                delta=delta,
                tolerance=tolerance,
            )
        )

    def equal(self, record, field, expected, key=None, code="mismatch"):
        self.field_checks += 1
        actual = record.get(field)
        if actual == expected:
            return True
        self.issue(code, record["_file"], field, expected, actual, row=record["_row"], key=key)
        return False


class Bundle:
    def __init__(self, path, evidence):
        self.path = Path(path).resolve()
        self.ev = evidence
        self.zip = None
        self.members = set()
        self.archive_sha = None
        self.cache = {}
        self.manifest_entries = None

    def __enter__(self):
        if not self.path.is_dir():
            self.archive_sha = digest(self.path)
            self.zip = ZipFile(self.path)
            for item in self.zip.infolist():
                if item.is_dir():
                    continue
                if item.filename in self.members:
                    self.ev.issue(
                        "duplicate_member", item.filename, "ZIP", "one member", "duplicate"
                    )
                self.members.add(item.filename)
        return self

    def __exit__(self, *_):
        if self.zip:
            self.zip.close()

    def open(self, name):
        p = PurePosixPath(name)
        check(
            p.parts and not p.is_absolute() and ".." not in p.parts and str(p) == name,
            f"Invalid relative input path {name!r}",
        )
        if self.zip:
            return self.zip.open(name)
        local = (self.path / name).resolve()
        check(local.is_relative_to(self.path), f"Input outside data directory: {name}")
        return local.open("rb")

    def remember(self, name, size, checksum):
        record = dict(bytes=size, sha256=checksum)
        if name in self.ev.inventory and record != self.ev.inventory[name]:
            self.ev.issue(
                "input_changed", name, "sha256", self.ev.inventory[name]["sha256"], checksum
            )
        self.ev.inventory[name] = record

    def file_hash(self, name):
        try:
            with self.open(name) as handle:
                h, size = hashlib.sha256(), 0
                for block in iter(lambda: handle.read(1024 * 1024), b""):
                    size += len(block)
                    h.update(block)
        except (KeyError, FileNotFoundError):
            return None
        self.remember(name, size, h.hexdigest())
        return h.hexdigest()

    def read(self, name):
        if name in self.cache:
            return self.cache[name]
        try:
            with self.open(name) as handle:
                data = handle.read()
        except (KeyError, FileNotFoundError):
            data = None
        self.cache[name] = data
        if data is not None:
            self.remember(name, len(data), sha(data))
        return data

    def required(self, name):
        data = self.read(name)
        if data is None:
            self.ev.issue("missing_file", name, "file", "present", None)
            return b""
        return data

    def manifest(self, name):
        if not name:
            return
        declared = set()
        for line, value in enumerate(self.required(name).decode("utf-8").splitlines(), 1):
            m = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", value)
            if not m:
                self.ev.issue(
                    "manifest_format", name, "sha256/path", "SHA256SUMS entry", value, row=line
                )
                continue
            wanted, file = m.groups()
            if file == name or file in declared:
                self.ev.issue(
                    "duplicate_manifest_entry", name, "path", "unique member", file, row=line
                )
            declared.add(file)
            got = self.file_hash(file)
            if got != wanted:
                self.ev.issue("checksum", file, "sha256", wanted, got, row=None)
        if self.zip:
            for file in sorted(self.members - declared - {name}):
                self.ev.issue("unlisted_member", name, "membership", "listed in manifest", file)
        self.manifest_entries = declared | {name}

    def check_consumed(self, manifest):
        if self.manifest_entries is not None and not self.zip:
            for name in sorted(self.ev.inventory.keys() - self.manifest_entries):
                self.ev.issue("unlisted_input", manifest, "membership", "listed input", name)

    def table(self, spec):
        # Resolve archive membership and paths before handling table format errors.
        data = self.required(spec["file"])
        try:
            return self._read_table(spec, data)
        except (csv.Error, ValueError, TypeError) as exc:
            self.ev.issue(
                "table_format", spec["file"], "schema", "declared columns and valid rows", str(exc)
            )
            return [], 0

    @staticmethod
    def _read_table(spec, data):
        name = spec["file"]
        fmt = spec.get("format", "tsv")
        common = spec.get("constants", {})
        aliases = spec.get("columns", {})
        required = set(aliases.values()) | set(spec.get("required", []))
        required.update(set(spec.get("where", {})) - aliases.keys() - common.keys())
        table = []
        with open_text(name, raw=data) as stream:
            if fmt == "json":
                obj = parse_json(stream.read())
                objects = obj if isinstance(obj, list) else [obj]
                rows = enumerate(objects, 1)
            else:
                check(fmt in {"tsv", "csv"}, f"Unsupported format {fmt}")
                reader = csv.DictReader(
                    stream,
                    fieldnames=spec.get("header"),
                    delimiter="\t" if fmt == "tsv" else ",",
                    strict=True,
                )
                header = reader.fieldnames or []
                check(
                    len(header) == len(set(header)) and all(h.strip() for h in header),
                    f"{name}: invalid header",
                )
                check(
                    required <= set(header),
                    f"{name}: missing fields {sorted(required - set(header))}",
                )
                rows = ((reader.line_num, r) for r in reader)
            count = 0
            for line, raw in rows:
                count += 1
                check(
                    isinstance(raw, dict)
                    and None not in raw
                    and (fmt == "json" or None not in raw.values()),
                    f"{name}:{line}: malformed row",
                )
                check(
                    required <= raw.keys(),
                    f"{name}:{line}: missing {sorted(required - raw.keys())}",
                )
                record = {
                    k: ("" if v is None else str(v)) if not isinstance(v, (dict, list)) else v
                    for k, v in raw.items()
                }
                mapped = {col: record[src] for col, src in aliases.items()}
                for col, val in mapped.items():
                    check(
                        col not in record or record[col] == val,
                        f"{name}:{line}: conflicting alias {col}",
                    )
                record.update(mapped)
                for col, val in common.items():
                    check(
                        col not in record or record[col] == val, f"{name}:{line}: conflicting {col}"
                    )
                    record[col] = val
                reserved = {"_row", "_file", "_contract_valid"}
                check(
                    not reserved.intersection(record), f"{name}:{line}: reserved provenance field"
                )
                if all(record.get(k) == v for k, v in spec.get("where", {}).items()):
                    record.update(_file=name, _row=line)
                    table.append(record)
            return table, count


READ_ERRORS = (
    OSError,
    ValueError,
    TypeError,
    KeyError,
    ArithmeticError,
    RuntimeError,
    BadZipFile,
    IndexError,
    AttributeError,
    re.error,
)
