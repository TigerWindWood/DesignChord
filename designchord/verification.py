"""Verify a versioned task and previously recorded observations. Uses only the standard library."""

import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from itertools import product
from pathlib import PurePosixPath
from statistics import median

from .io import check

ENTITY = ("target", "candidate")


def matches(row, scope):
    return all(row.get(k) == v for k, v in scope.items())


def key_of(row, fields):
    return tuple(row.get(f, "") for f in fields)


def location(row):
    return {"row": row["_row"], "key": key_of(row, ENTITY)}


def indexed(ev, rows, fields, file, *, exclude_ambiguous=False):
    index = {}
    ambiguous = set()
    for row in rows:
        key = key_of(row, fields)
        if not key or not all(isinstance(v, str) and v.strip() for v in key):
            ev.issue("missing_key", file, "+".join(fields), "nonempty key", key, row=row["_row"])
        elif key in index:
            ambiguous.add(key)
            ev.issue(
                "duplicate_key", file, "+".join(fields), "unique", key, key=key, row=row["_row"]
            )
        else:
            index[key] = row
    if exclude_ambiguous:
        for key in ambiguous:
            del index[key]
    return index


def axes_of(spec):
    axes = tuple(spec.get("key_axes", sorted(spec["axes"])))
    check(
        len(axes) == len(spec["axes"]) and set(axes) == set(spec["axes"]),
        "key_axes must name each declared axis exactly once",
    )
    return axes


def coverage(ev, actual, wanted, file, fields):
    for key in sorted(set(wanted) - set(actual)):
        ev.issue("missing_key", file, "+".join(fields), key, None, key=key)
    for key in sorted(set(actual) - set(wanted)):
        ev.issue("unexpected_key", file, "+".join(fields), "in declared scope", key, key=key)


def number(ev, row, field, rules=None):
    rules = rules or {}
    try:
        n = Decimal(row.get(field, ""))
        if (
            not n.is_finite()
            or ("min" in rules and n < Decimal(rules["min"]))
            or ("max" in rules and n > Decimal(rules["max"]))
        ):
            raise ValueError
        return n
    except (TypeError, ValueError, InvalidOperation):
        ev.issue(
            "invalid_number",
            row["_file"],
            field,
            {"finite": True, **rules},
            row.get(field),
            **location(row),
        )
        return None


def compare(ev, row, field, expected, tolerance, key, *, metric=None, unit=None):
    actual = number(ev, row, field)
    if actual is None or expected is None:
        return
    delta = actual - expected
    allowed = Decimal(tolerance)
    check(allowed.is_finite() and allowed >= 0, f"Invalid absolute tolerance {tolerance}")
    ev.field_checks += 1
    if metric is not None:
        ev.comparisons.append(
            dict(
                file=row["_file"],
                row=row["_row"],
                key=key,
                field=field,
                metric=metric,
                unit=unit,
                stored=str(actual),
                recomputed=str(expected),
                delta=str(delta),
                tolerance=tolerance,
                passed=abs(delta) <= allowed,
            )
        )
    if abs(delta) > allowed:
        ev.issue(
            "numeric_mismatch",
            row["_file"],
            field,
            str(expected),
            str(actual),
            key=key,
            row=row["_row"],
            delta=str(delta),
            tolerance=tolerance,
        )


def check_fields(ev, row, other, fields, key):
    for here, there in fields.items():
        if there not in other or other[there] == "":
            ev.issue(
                "missing_field",
                other["_file"],
                there,
                "nonempty value",
                other.get(there),
                row=other["_row"],
                key=key,
            )
        else:
            ev.equal(row, here, other[there], key)


def hierarchical_median(values, axes, reduce):
    """Collapse the named inner axis first. Every remaining unit has equal weight."""
    remaining = list(axes)
    current = values
    for axis in reduce:
        i = remaining.index(axis)
        grouped = defaultdict(list)
        for levels, value in current.items():
            grouped[levels[:i] + levels[i + 1 :]].append(value)
        current = {key: median(group) for key, group in grouped.items()}
        remaining.pop(i)
    check(len(current) == 1, f"Ambiguous aggregation: remaining axes {remaining}")
    return next(iter(current.values()))


class Verification:
    def __init__(self, cfg, bundle, ev):
        self.cfg, self.bundle, self.ev = cfg, bundle, ev
        self.tables = {}
        self.entities = {}
        self.origins = []
        self.planned = {}
        self.samples = {}
        self.observation_rows = []
        self.invalid = set()
        self.numeric = {}
        self.summary_rows = {}
        self.summary_fields = []

    def path(self, table):
        return self.cfg["tables"][table]["file"]

    def load(self):
        for name, spec in self.cfg["tables"].items():
            rows, count = self.bundle.table(spec)
            self.tables[name] = rows
            self.ev.table_counts[name] = dict(file=spec["file"], rows=count, selected=len(rows))
            for row in rows:
                before = len(self.ev.issues)
                if "task_version_field" in spec:
                    self.ev.equal(
                        row,
                        spec["task_version_field"],
                        self.cfg["task"]["version"],
                        key_of(row, ENTITY),
                        "stale_record",
                    )
                for metric, field in spec.get("unit_fields", {}).items():
                    self.ev.equal(
                        row,
                        field,
                        self.cfg["metrics"][metric]["unit"],
                        key_of(row, ENTITY),
                        "unit_mismatch",
                    )
                if len(self.ev.issues) != before:
                    row["_contract_valid"] = False
        reg = self.cfg["registry"]
        self.entities = indexed(
            self.ev, self.tables[reg], ENTITY, self.path(reg), exclude_ambiguous=True
        )
        check(self.entities, "Empty candidate registry")
        for name, spec in self.cfg["tables"].items():
            if "resolve_entity_by" not in spec:
                continue
            fields = spec["resolve_entity_by"]
            lookup = indexed(
                self.ev, self.entities.values(), fields, self.path(reg), exclude_ambiguous=True
            )
            for row in self.tables[name]:
                key = key_of(row, fields)
                if key not in lookup:
                    self.ev.issue(
                        "unresolved_entity",
                        self.path(name),
                        "+".join(fields),
                        "one registry entry",
                        key,
                        row=row["_row"],
                    )
                    row["_contract_valid"] = False
                    continue
                for field in ENTITY:
                    if field in row:
                        if not self.ev.equal(row, field, lookup[key][field], key):
                            row["_contract_valid"] = False
                    else:
                        row[field] = lookup[key][field]

    def lineage(self):
        cfg, ev = self.cfg, self.ev
        known = {}
        for entry in cfg["origins"]:
            rows = self.tables[entry["table"]]
            indexed(ev, rows, entry["key"], self.path(entry["table"]))
            for row in rows:
                key = key_of(row, ENTITY)
                identity = (tuple(entry["key"]), key_of(row, entry["key"]))
                if identity in known and known[identity] != entry["table"]:
                    ev.issue(
                        "repeated_origin",
                        row["_file"],
                        "+".join(entry["key"]),
                        "one origin record across tables",
                        identity[1],
                        row=row["_row"],
                        key=key,
                    )
                known[identity] = entry["table"]
                if key not in self.entities:
                    ev.issue(
                        "unknown_origin_entity",
                        row["_file"],
                        "target/candidate",
                        "registered entity",
                        key,
                        row=row["_row"],
                    )
                else:
                    check_fields(ev, row, self.entities[key], entry.get("match", {}), key)
                self.origins.append(row)
        coverage(
            ev,
            {key_of(r, ENTITY) for r in self.origins},
            self.entities,
            self.path(cfg["registry"]),
            ENTITY,
        )

    def plan(self):
        for kind, spec in self.cfg["kinds"].items():
            axes = axes_of(spec)
            check(
                bool(spec.get("artifact_path")) == bool(spec.get("artifact_hash")),
                f"{kind}: declare both artifact_path and artifact_hash",
            )
            check(axes and spec["metrics"], f"{kind}: declare axes and metrics")
            check(set(spec["metrics"]) <= self.cfg["metrics"].keys(), f"{kind}: unknown metric")
            for group in spec["plans"]:
                levels = group["levels"]
                check(set(levels) == set(axes), f"{kind}: plan must name every axis")
                for axis in axes:
                    check(
                        isinstance(levels[axis], list)
                        and levels[axis]
                        and all(isinstance(v, str) and v.strip() for v in levels[axis]),
                        f"{kind}/{axis}: levels must be nonempty strings",
                    )
                for entity, candidate in self.entities.items():
                    if matches(candidate, group.get("candidate_where", {})):
                        for vals in product(*(levels[a] for a in axes)):
                            key = (*entity, kind, *vals)
                            check(key not in self.planned, f"Overlapping sample plans: {key}")
                            self.planned[key] = group.get("attributes", {})
        check(self.planned, "Task defines no observations")

    def sample_key(self, row):
        kind = row.get("kind", "")
        axes = axes_of(self.cfg["kinds"][kind]) if kind in self.cfg["kinds"] else ()
        return (*key_of(row, ENTITY), kind, *key_of(row, axes))

    def register(self):
        ev, cfg = self.ev, self.cfg
        seen = Counter()
        source_files = defaultdict(set)
        for table in cfg["observations"]:
            fixed_kind = cfg["tables"][table].get("constants", {}).get("kind")
            if fixed_kind:
                source_files[fixed_kind].add(self.path(table))
            for row in self.tables[table]:
                key = self.sample_key(row)
                source_files[key[2]].add(row["_file"])
                self.observation_rows.append((key, row))
                seen[key] += 1
                if seen[key] > 1:
                    ev.issue(
                        "duplicate_observation",
                        row["_file"],
                        "observation_key",
                        "unique across registered sources",
                        key,
                        key=key,
                        row=row["_row"],
                    )
                    self.invalid.add(key)
                    continue
                self.samples[key] = row
                if key not in self.planned:
                    ev.issue(
                        "unexpected_key",
                        row["_file"],
                        "observation_key",
                        "planned observation",
                        key,
                        row=row["_row"],
                        key=key,
                    )
                    continue
                before = len(ev.issues)
                candidate = self.entities[key[:2]]
                spec = cfg["kinds"][row["kind"]]
                check_fields(ev, row, candidate, spec.get("match", {}), key)
                for field, expected in self.planned[key].items():
                    ev.equal(row, field, expected, key)
                for metric in spec["metrics"]:
                    self.numeric[key, metric] = number(ev, row, metric, cfg["metrics"][metric])
                row["evidence"] = "table_only"
                file_field = spec.get("artifact_path")
                if file_field and not row.get(file_field):
                    ev.issue(
                        "missing_artifact",
                        row["_file"],
                        file_field,
                        "nonempty artifact path",
                        row.get(file_field),
                        row=row["_row"],
                        key=key,
                    )
                elif file_field:
                    path = row[file_field]
                    checksum = self.bundle.file_hash(path)
                    if checksum is None:
                        ev.issue(
                            "missing_artifact",
                            row["_file"],
                            file_field,
                            "existing file",
                            path,
                            row=row["_row"],
                            key=key,
                        )
                    else:
                        if ev.equal(row, spec["artifact_hash"], checksum, key):
                            row["evidence"] = "artifact_hash_verified"
                if len(ev.issues) != before or row.get("_contract_valid") is False:
                    self.invalid.add(key)
        for key in sorted(self.planned.keys() - seen.keys()):
            files = source_files[key[2]] or {self.path(t) for t in cfg["observations"]}
            fields = ("target", "candidate", "kind", *axes_of(cfg["kinds"][key[2]]))
            ev.issue("missing_key", " + ".join(sorted(files)), "+".join(fields), key, None, key=key)
        self.ev.records["observation_rows"] = sum(seen.values())
        self.ev.records["duplicate_observations"] = sum(v - 1 for v in seen.values())

    def validator(self, spec):
        """A separate ledger, with declared provenance and independence, must cover its scope."""
        ev = self.ev
        table = spec["table"]
        relation = spec["evidence_class"]
        check(relation in ("same_origin", "separate_record"), f"Unknown evidence_class {relation}")
        if relation == "separate_record":
            sources = {r["_file"] for k, r in self.samples.items() if k[2] == spec["kind"]}
            hashes = {ev.inventory[n]["sha256"] for n in sources}
            digest = ev.inventory.get(self.path(table), {}).get("sha256")
            if digest in hashes:
                ev.issue(
                    "validation_source_reused",
                    self.path(table),
                    "sha256",
                    "separate validation ledger",
                    digest,
                )
        expected = {
            k
            for k in self.planned
            if matches(self.entities[k[:2]], spec.get("candidate_where", {}))
            and k[2] == spec["kind"]
            and matches(dict(zip(axes_of(self.cfg["kinds"][k[2]]), k[3:])), spec.get("where", {}))
        }
        check(expected, f"{table}: validation scope contains no planned observations")
        check(
            spec["metrics"]
            and set(spec["metrics"]) <= set(self.cfg["kinds"][spec["kind"]]["metrics"]),
            f"{table}: validation metrics must belong to the selected kind",
        )
        used = set()
        linked = 0
        for row in self.tables[table]:
            key = self.sample_key(row)
            if key in used:
                ev.issue(
                    "duplicate_validation",
                    row["_file"],
                    "observation_key",
                    "unique",
                    key,
                    row=row["_row"],
                    key=key,
                )
            used.add(key)
            if (
                key not in expected
                or key not in self.samples
                or key in self.invalid
                or row.get("_contract_valid") is False
            ):
                continue
            original = self.samples[key]
            linked += 1
            check_fields(ev, row, original, spec.get("match", {}), key)
            for name in spec["metrics"]:
                m = self.cfg["metrics"][name]
                compare(
                    ev,
                    row,
                    name,
                    self.numeric.get((key, name)),
                    m["tolerance"],
                    key,
                    metric=name,
                    unit=m["unit"],
                )
        coverage(ev, used, expected, self.path(table), ("observation_key",))
        self.ev.records.setdefault("validation_ledgers", []).append(
            dict(
                table=table,
                file=self.path(table),
                evidence_class=relation,
                relationship=spec["relationship"],
                rows=len(self.tables[table]),
                linked_rows=linked,
                scoped_keys=len(expected),
            )
        )

    def summaries(self):
        planned_by_kind = defaultdict(list)
        for key in self.planned:
            planned_by_kind[key[:3]].append(key)
        self.summary_rows = {key: dict(zip(ENTITY, key)) for key in sorted(self.entities)}
        for spec in self.cfg["summaries"]:
            table = spec["table"]
            scoped = {
                key
                for key, r in self.entities.items()
                if matches(r, spec.get("candidate_where", {}))
            }
            check(scoped and spec["checks"], f"{table}: empty summary scope or checks")
            for c in spec["checks"]:
                name = f"{table}.{c['field']}"
                check(name not in self.summary_fields, f"Ambiguous summary column {name}")
                self.summary_fields.append(name)
                check(
                    c["metric"] in self.cfg["kinds"][c["kind"]]["metrics"],
                    f"{name}: metric must belong to the selected kind",
                )
            rows = indexed(
                self.ev, self.tables[table], ENTITY, self.path(table), exclude_ambiguous=True
            )
            coverage(
                self.ev,
                rows,
                self.entities if spec.get("blank_else") else scoped,
                self.path(table),
                ENTITY,
            )
            for entity, row in rows.items():
                for c in spec["checks"]:
                    field, metric, kind = c["field"], c["metric"], c["kind"]
                    if entity not in scoped:
                        if spec.get("blank_else"):
                            self.ev.equal(row, field, "", entity, "unexpected_snapshot_value")
                        continue
                    axes = axes_of(self.cfg["kinds"][kind])
                    keys = [
                        k
                        for k in planned_by_kind[(*entity, kind)]
                        if matches(dict(zip(axes, k[3:])), c.get("where", {}))
                    ]
                    incomplete = [
                        k
                        for k in keys
                        if k in self.invalid or self.numeric.get((k, metric)) is None
                    ]
                    if not keys or incomplete:
                        self.ev.issue(
                            "incomplete_group",
                            row["_file"],
                            field,
                            "all planned values",
                            incomplete,
                            key=entity,
                            row=row["_row"],
                        )
                        continue
                    values = {k[3:]: self.numeric[k, metric] for k in keys}
                    value = hierarchical_median(values, axes, c["reduce"])
                    self.summary_rows[entity][f"{table}.{field}"] = str(value)
                    m = self.cfg["metrics"][metric]
                    compare(
                        self.ev,
                        row,
                        field,
                        value,
                        c.get("tolerance", m["tolerance"]),
                        entity,
                        metric=metric,
                        unit=m["unit"],
                    )

    def transfers(self):
        for rule in self.cfg.get("transfers", []):
            keys = rule["key"]
            left, right = rule["from"], rule["to"]
            a = indexed(
                self.ev,
                (r for r in self.tables[left] if matches(r, rule.get("from_where", {}))),
                keys,
                self.path(left),
            )
            b = indexed(
                self.ev,
                (r for r in self.tables[right] if matches(r, rule.get("to_where", {}))),
                keys,
                self.path(right),
            )
            wanted = a.keys() & b.keys() if rule.get("subset") else a.keys()
            coverage(self.ev, b, wanted, self.path(right), keys)
            for key in sorted(a.keys() & b.keys()):
                check_fields(self.ev, b[key], a[key], rule.get("match", {}), key)
                for dest, src in rule.get("numeric", {}).items():
                    expected = number(self.ev, a[key], src)
                    compare(self.ev, b[key], dest, expected, rule.get("tolerance", "1e-12"), key)

    def invariants(self):
        for rule in self.cfg.get("constraints", []):
            t = rule["table"]
            rows = [r for r in self.tables[t] if matches(r, rule.get("where", {}))]
            if "count" in rule and len(rows) != rule["count"]:
                self.ev.issue("row_count", self.path(t), "rows", rule["count"], len(rows))
            for fields in rule.get("unique", []):
                indexed(self.ev, rows, fields, self.path(t))
            for row in rows:
                for field, v in rule.get("equal", {}).items():
                    self.ev.equal(row, field, v, key_of(row, ENTITY))
                for field, regex in rule.get("patterns", {}).items():
                    if not re.fullmatch(regex, row.get(field, "")):
                        self.ev.issue(
                            "invalid_format",
                            row["_file"],
                            field,
                            regex,
                            row.get(field),
                            **location(row),
                        )
                for field, cfg in rule.get("basename", {}).items():
                    actual = PurePosixPath(row.get(field, "")).name
                    expected = row.get(cfg["field"], "") + cfg.get("suffix", "")
                    if actual != expected:
                        self.ev.issue(
                            "path_identity", row["_file"], field, expected, actual, **location(row)
                        )
                for relation in rule.get("differences", []):
                    a = number(self.ev, row, relation["left"])
                    b = number(self.ev, row, relation["right"])
                    if a is None or b is None:
                        continue
                    if "field" in relation:
                        compare(
                            self.ev,
                            row,
                            relation["field"],
                            a - b,
                            relation.get("tolerance", "1e-12"),
                            key_of(row, ENTITY),
                        )
                    elif a - b != Decimal(relation["equals"]):
                        self.ev.issue(
                            "offset_mismatch",
                            row["_file"],
                            relation["left"] + " - " + relation["right"],
                            relation["equals"],
                            str(a - b),
                            **location(row),
                        )

    def run(self):
        self.load()
        self.lineage()
        self.plan()
        self.register()
        for v in self.cfg.get("validations", []):
            self.validator(v)
        self.summaries()
        self.transfers()
        self.invariants()
