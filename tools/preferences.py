#!/usr/bin/env python3
"""The program's preferences, one row for each key, as `savePreferences` takes them.

tools/catalog/preferences/api-preferences.tsv is the program's own list (OpenPMS-Dental, docs/specs/api-preferences.tsv),
copied unchanged; rules.yaml beside it holds what the list cannot say. When the list changes: copy it again and run
tools/gen_docs.py; the implementation makes its table from the same two files through `read()`.

Usage: python3 tools/preferences.py            counts, and an error for anything not understood
"""
import csv, os, re, sys
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "catalog", "preferences")
SOURCE = os.path.join(DIR, "api-preferences.tsv")
COLUMNS = ["PrefName", "OwnerArea", "Kind", "Permission", "Type", "Allowed", "Default", "WrittenBy", "ThenAtOnce", "OtherWriters", "Notes"]
TYPES = {"bool", "int", "long", "double", "enum", "date", "time", "string", "list", "secret"}
KINDS = {"window", "other", "program"}
ESCAPES = {"\\n": "\n", "\\t": "\t", "\\\\": "\\"}


def unescape(text):
    return re.sub(r"\\[nt\\]", lambda m: ESCAPES[m.group()], text)


def grantable():
    with open(os.path.join(HERE, "grantable.txt")) as fh:
        return {l.strip() for l in fh if l.strip() and not l.startswith("#")}


def permission(row, rules, known):
    """The permission as (`any` | `all`, names)."""
    named = rules["permission_of"].get(row["PrefName"]) or rules["permissions"].get(row["Permission"])
    if named:
        (how, names), = named.items()
    elif row["Permission"] in ("none", ""):
        how, names = "any", []
    else:
        how, names = "any", row["Permission"].split("|")
    for n in names:
        if n not in known:
            raise ValueError(f"{row['PrefName']}: the permission {row['Permission']!r} is not understood ({n!r})")
    return how, names


def owner(row, rules):
    """The operation that writes the key with its own rows, if one does."""
    for op, names in rules["operations"].items():
        if row["PrefName"] in names:
            return op
    # "mergeX moves it" and "saveX (coming): its own window" write the key too, and leave it to savePreferences.
    for part in filter(None, row["WrittenBy"].split("; ")):
        m = re.fullmatch(r"(\w+)(?: \((?:coming|designed)\))?", part)
        if m and m[1] not in rules["not_taken_by"]:
            return m[1]
    return None


def words(row):
    """What the window calls the setting, where the list has it and ticked is 1."""
    if "the other way round" in row["Notes"]:
        return None
    m = re.match(r'(?:page [^;"]*; )?"(.+?)"(?=;|\.|$)', row["Notes"])
    return m and m[1]


def read(source=SOURCE):
    """Every row with `Default` unescaped (None for no row in a new database), and with
    How (`any` | `all`), Permissions, LogPermission, Words, Goes (`save` | `program` | `stays` | an operation), Remark."""
    with open(os.path.join(DIR, "rules.yaml")) as fh:
        rules = yaml.safe_load(fh)
    known = grantable()
    rows, seen = [], set()
    with open(source, encoding="utf-8", newline="") as fh:
        table = csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)
        if table.fieldnames not in (COLUMNS, COLUMNS + ["Words"]):  # the second is the list that is to come; then the only one
            raise ValueError(f"other columns than expected: {table.fieldnames}")
        for row in table:
            name = row["PrefName"]
            if None in row or None in row.values() or not re.fullmatch(r"\w+", name) or name in seen:
                raise ValueError(f"{name}: not a row of {len(table.fieldnames)} columns, or listed twice")
            seen.add(name)
            if row["Type"] not in TYPES or row["Kind"] not in KINDS:
                raise ValueError(f"{name}: type {row['Type']!r} or kind {row['Kind']!r} is not known")
            row["Default"] = None if "no row in a new database" in row["Notes"] else unescape(row["Default"])
            row["Goes"] = "save"
            if row["Kind"] == "program":
                row["Goes"] = "program"
            elif any(name == s or s.endswith("*") and name.startswith(s[:-1]) for s in rules["stays_with_the_program"]):
                row["Goes"] = "stays"
            elif op := owner(row, rules):
                row["Goes"] = op
            row["How"], row["Permissions"] = permission(row, rules, known) if row["Kind"] != "program" else ("any", [])
            m = re.search(r"logged \((\w+)\)", row["Allowed"] + "; " + row["Notes"])
            row["LogPermission"] = m[1] if m else None
            row["Words"] = rules["words"].get(name) or row.get("Words") or words(row)
            row["Remark"] = rules["notes"].get(name, "")
            rows.append(row)
    named = [*rules["permission_of"], *rules["notes"], *rules["words"], *(n for ns in rules["operations"].values() for n in ns)]
    named += [s for s in rules["stays_with_the_program"] if not s.endswith("*")]
    if missing := [n for n in named if n not in seen]:
        raise ValueError(f"rules.yaml names keys the list does not have: {missing}")
    if listed := [n for n in rules["old_credentials"] if n in seen]:
        raise ValueError(f"rules.yaml calls these old, and the list has them: {listed}")
    return rows, rules


def markdown():
    """The reference page docs/reference/preference-keys.md."""
    rows, rules = read()

    def cell(text):
        return re.sub(r"\s+", " ", text or "").replace("|", "\\|").replace("<", "&lt;").strip()

    def short(text):
        text = cell(text)
        return text if len(text) <= 60 else text[:57] + "..."

    def perm(r):
        joint = " and " if r["How"] == "all" else " or "
        return joint.join(f"`{p}`" for p in r["Permissions"]) or "any signed-in user"

    def table(chosen):
        out = ["| PrefName | Type | Value | New database | Permission | Notes |", "|---|---|---|---|---|---|"]
        for r in chosen:
            default = "no row" if r["Default"] is None else f"`{short(r['Default'])}`" if r["Default"].strip() else ""
            notes = " ".join(filter(None, [r["Words"] and f"\"{cell(r['Words'])}\".", r["Remark"]]))
            kind = "credential" if r["Type"] == "secret" else r["Type"]
            out.append(f"| `{r['PrefName']}` | {kind} | {cell(r['Allowed'])} | {default} | {perm(r)} | {notes} |")
        return out + [""]

    saved = [r for r in rows if r["Goes"] == "save"]
    lines = [
        "<!-- GENERATED by tools/gen_docs.py from tools/catalog/preferences/. Do not edit. -->", "# The keys of `savePreferences`", "",
        f"The program writes {len(rows)} preferences. `savePreferences` takes {len(saved)} of them, each with the permission and the value",
        "of its row here. A new release may add keys and limits.", "",
        "## Saved by `savePreferences`", "",
        "### In the Preferences window", "", *table(r for r in saved if r["Kind"] == "window"),
        "### In other windows", "", *table(r for r in saved if r["Kind"] == "other"),
        "## Written by another operation (`409` `use_other_operation`)", "", "| PrefName | Operation |", "|---|---|",
        *(f"| `{r['PrefName']}` | `{r['Goes']}` |" for r in rows if r["Goes"] not in ("save", "program", "stays")), "",
        "## Stay with the program (`422` `stays_with_the_program`)", "",
        "How the program itself reaches a database, and Central Manager's own settings.", "",
        ", ".join(f"`{r['PrefName']}`" for r in rows if r["Goes"] == "stays") + ".", "",
        "## Written by the program or a job alone (`409` `use_other_operation`)", "",
        ", ".join(f"`{r['PrefName']}`" for r in rows if r["Goes"] == "program") + ".", "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        all_rows, _ = read()
    except ValueError as e:
        sys.exit(f"error: {e}")
    goes = {}
    for r in all_rows:
        goes[r["Goes"]] = goes.get(r["Goes"], 0) + 1
    print(f"{len(all_rows)} preferences: " + ", ".join(f"{n} {g}" for g, n in sorted(goes.items())))
