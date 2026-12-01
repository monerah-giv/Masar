#!/usr/bin/env python3
"""CloudKit schema for the SwiftData models, without a Mac or a development build.

SwiftData syncs through NSPersistentCloudKitContainer, which stores each @Model class as the
record type CD_<Class> with one CD_<property> field per stored property, plus CD_entityName.
String properties also get CD_<property>_ckAsset (ASSET): long strings are moved into an asset.

    python3 tools/ck_schema.py print                      # the record types for our models
    python3 tools/ck_schema.py merge current.ckdb out.ckdb # add any missing record types/fields
    python3 tools/ck_schema.py check exported.ckdb        # fail if anything is missing

The App Store workflow never touches CloudKit; .github/workflows/cloudkit.yml runs these with
`xcrun cktool` (docs/APPSTORE.md, section 7). Production schema is additive only: fields can be
added later but never removed, so this always produces a superset of what the models need.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RECORDS = ROOT / "ios/Masar/Persistence/Records.swift"
SWIFT_TYPES = {"String": "STRING", "Date": "TIMESTAMP", "Int": "INT64", "Bool": "INT64", "Double": "DOUBLE"}
SYSTEM = [('"___createTime"', "TIMESTAMP"), ('"___createdBy"', "REFERENCE"), ('"___etag"', "STRING"),
          ('"___modTime"', "TIMESTAMP"), ('"___modifiedBy"', "REFERENCE"), ('"___recordID"', "REFERENCE QUERYABLE")]
GRANTS = ['GRANT WRITE TO "_creator"', 'GRANT CREATE TO "_icloud"', 'GRANT READ TO "_world"']


def models(source=None):
    """{record type: {field: type}} for every @Model class in Records.swift."""
    src = source if source is not None else RECORDS.read_text(encoding="utf-8")
    out = {}
    for m in re.finditer(r"@Model\s+(?:final\s+)?class\s+(\w+)\s*\{(.*?)\n\}", src, re.S):
        name, body = m.groups()
        fields = {"CD_entityName": "STRING"}
        # stored properties only: `var x: T = default` at class level (computed ones have `{`)
        for p, t in re.findall(r"^    var (\w+): (\w+) = [^{\n]+$", body, re.M):
            if t not in SWIFT_TYPES:
                sys.exit(f"{name}.{p}: type {t} has no CloudKit mapping here; add it to SWIFT_TYPES")
            fields[f"CD_{p}"] = SWIFT_TYPES[t]
            if t == "String":
                fields[f"CD_{p}_ckAsset"] = "ASSET"
        out[f"CD_{name}"] = fields
    if not out:
        sys.exit(f"no @Model classes found in {RECORDS}")
    return out


def record_type(name, fields):
    lines = [f"{n:<24}{t}" for n, t in SYSTEM] + [f"{n:<24}{t}" for n, t in sorted(fields.items())] + GRANTS
    return f"    RECORD TYPE {name} (\n" + ",\n".join("        " + l for l in lines) + "\n    );\n"


def parse(text):
    """{record type: set of field names} from a .ckdb file."""
    types = {}
    for m in re.finditer(r"RECORD TYPE\s+(\w+)\s*\((.*?)\n\s*\);", text, re.S):
        names = set()
        for line in m.group(2).splitlines():
            line = line.strip().rstrip(",")
            if line and not line.startswith(("GRANT", "//")):
                names.add(line.split()[0].strip('"'))
        types[m.group(1)] = names
    return types


def merge(current, wanted):
    """Append missing record types and add missing fields to existing ones."""
    text = current if "DEFINE SCHEMA" in current else "DEFINE SCHEMA\n\n" + current
    have = parse(text)
    added = []
    for name, fields in wanted.items():
        if name not in have:
            text = text.rstrip() + "\n\n" + record_type(name, fields)
            added.append(name)
            continue
        missing = {f: t for f, t in fields.items() if f not in have[name]}
        if missing:
            block = re.search(rf"RECORD TYPE\s+{name}\s*\(", text)
            insert = "".join(f"\n        {f:<24}{t}," for f, t in sorted(missing.items()))
            text = text[:block.end()] + insert + text[block.end():]
            added += [f"{name}.{f}" for f in missing]
    return text, added


def check(text, wanted):
    have = parse(text)
    return [f"{n}.{f}" if n in have else n for n, fs in wanted.items()
            for f in (fs if n in have else [None]) if n not in have or f not in have[n]]


def main():
    cmd = sys.argv[1:2]
    wanted = models()
    if cmd == ["print"]:
        print("DEFINE SCHEMA\n\n" + "\n".join(record_type(n, f) for n, f in wanted.items()), end="")
    elif cmd == ["merge"] and len(sys.argv) == 4:
        cur = pathlib.Path(sys.argv[2])
        text, added = merge(cur.read_text(encoding="utf-8") if cur.exists() else "", wanted)
        pathlib.Path(sys.argv[3]).write_text(text, encoding="utf-8")
        print("adding: " + (", ".join(added) if added else "nothing, the schema already has every model"))
    elif cmd == ["check"] and len(sys.argv) == 3:
        missing = check(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"), wanted)
        if missing:
            sys.exit("missing from the schema: " + ", ".join(missing))
        print("schema has " + ", ".join(f"{n} ({len(f)} fields)" for n, f in wanted.items()))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
