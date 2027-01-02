#!/usr/bin/env python3
"""The program's preferences, one row for each key, as `savePreferences` takes them.

tools/catalog/preferences/api-preferences.tsv is the program's own list (OpenPMS-Dental, docs/specs/api-preferences.tsv),
copied unchanged; rules.yaml beside it holds what the list cannot say, and the few keys that the program doesn't know (`of_the_web_app`). When the list changes: copy it again and run
tools/gen_docs.py; the implementation makes its table from the same two files through `read()`.

Usage: python3 tools/preferences.py            counts, and an error for anything not understood
"""
import csv, os, re, sys
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "catalog", "preferences")
SOURCE = os.path.join(DIR, "api-preferences.tsv")
COLUMNS = ["PrefName", "OwnerArea", "Kind", "Permission", "Type", "Allowed", "Default", "WrittenBy", "ThenAtOnce", "OtherWriters", "Notes", "Words",
           "Reversed"]
TYPES = {"bool", "int", "long", "double", "enum", "date", "time", "string", "list", "secret", "json"}
KINDS = {"window", "other", "program", "web"}
# What the Notes say of a value that any signed-in member of staff may save without the key's permission.
OPEN = {"any for today's date alone, by itself in a save": "today"}
ESCAPES = {"\\n": "\n", "\\t": "\t", "\\\\": "\\"}


def unescape(text):
    return re.sub(r"\\[nt\\]", lambda m: ESCAPES[m.group()], text)


def grantable():
    with open(os.path.join(HERE, "grantable.txt")) as fh:
        return {l.strip() for l in fh if l.strip() and not l.startswith("#")}


def permission(row, known):
    """Who may save the key: (`everybody` | `all` | `one` | `nobody`, the permissions). An empty one is nobody: the key must
    be refused for another reason, and only the word `any` opens one to every signed-in user."""
    text = row["Permission"]
    if row["Goes"] in ("program", "stays") and text == "":
        return "nobody", []
    if text == "any":
        return "everybody", []
    how, names = ("all", text.split(" and ")) if " and " in text else ("one", text.split("|"))
    for n in names:
        if n not in known:
            raise ValueError(f"{row['PrefName']}: the permission {text!r} is not understood ({n!r})")
    return how, names


def also_needs(name, rules, known):
    """The permissions one of which a key needs besides its own, and the new values it needs it for (none named: every one); None without."""
    if (more := rules["also_needs"].get(name)) is None:
        return None
    perms, values = more["permission"].split("|"), more["values"]
    if not all(p in known for p in perms) or not (values == "any" or values and all(isinstance(v, str) for v in values)):
        raise ValueError(f"{name}: also_needs {more!r} is not understood")
    return perms, [] if values == "any" else values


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


def read(source=SOURCE):
    """Every row with `Default` unescaped (None for no row in a new database), and with Goes (`save` | `program` | `stays` |
    an operation), Who and Permissions, AlsoNeeds, StaffOnly, OpenToStaff (its value in a save of that key alone), LogPermission (None: the key's own), Reversed (whether the box is ticked at `0`), Remark."""
    with open(os.path.join(DIR, "rules.yaml")) as fh:
        rules = yaml.safe_load(fh)
    known = grantable()
    rows, seen, called = [], set(), {}
    with open(source, encoding="utf-8", newline="") as fh:
        table = csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)
        if table.fieldnames != COLUMNS:
            raise ValueError(f"other columns than expected: {table.fieldnames}")
        listed = list(table)
        if any(row["Kind"] == "web" for row in listed):
            raise ValueError("the program's list has a key of the web app's kind")
        # Behind the program's own, so that the place of none of them changes.
        added = [{**dict.fromkeys(COLUMNS, ""), **more, "PrefName": name, "Kind": "web"} for name, more in rules["of_the_web_app"].items()]
        for row in listed + added:
            name = row["PrefName"]
            if None in row or None in row.values() or not re.fullmatch(r"\w+", name) or name in seen:
                raise ValueError(f"{name}: not a row of {len(COLUMNS)} columns, or listed twice")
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
            row["Who"], row["Permissions"] = permission(row, known)
            row["AlsoNeeds"] = also_needs(name, rules, known)
            if row["AlsoNeeds"] and (row["Goes"] != "save" or set(row["AlsoNeeds"][0]) & set(row["Permissions"])):
                raise ValueError(f"{name}: also_needs a permission it has already, or a key that is not saved here")
            row["StaffOnly"] = name in rules["staff_only"]
            row["OpenToStaff"] = next((v for says, v in OPEN.items() if says in row["Notes"]), None)
            if row["OpenToStaff"] is None and re.search(r"\bany (for|while)\b", row["Notes"]):
                raise ValueError(f"{name}: what its Notes open to any user is not understood")
            m = re.search(r"logged \((\w+)\)|log line under (\w+)", "; ".join((row["Allowed"], row["ThenAtOnce"], row["Notes"])))
            row["LogPermission"] = (m[1] or m[2]) if m else rules["logged_under"].get(name)
            if m and name in rules["logged_under"]:
                raise ValueError(f"{name}: the list says itself what its log line is under: take it out of rules.yaml")
            if row["Permissions"] == [row["LogPermission"]]:
                row["LogPermission"] = None
            if row["Reversed"] not in ("", "1") or (row["Reversed"] == "1") != ("the other way round" in row["Notes"]):
                raise ValueError(f"{name}: Reversed is {row['Reversed']!r}, and its Notes say otherwise")
            row["Reversed"] = row["Reversed"] == "1"
            if row["Reversed"] and row["Type"] != "bool":
                raise ValueError(f"{name}: only a box can be stored the other way round")
            if len(row["Words"]) > 100 or row["Words"] != row["Words"].strip():
                raise ValueError(f"{name}: its words are at most 100 characters, without a blank around them")
            if not row["Words"] and row["Goes"] == "save" and name not in rules["without_words"]:
                raise ValueError(f"{name}: the log line has no words for it")
            if row["Words"] and row["Words"] in called:
                raise ValueError(f"{name}: the same words as {called[row['Words']]}")
            called[row["Words"]] = name
            row["Remark"] = rules["notes"].get(name, "")
            rows.append(row)
    named = [*rules["notes"], *rules["without_words"], *rules["staff_only"], *rules["also_needs"], *rules["logged_under"], *(n for ns in rules["operations"].values() for n in ns)]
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
        joint = " and " if r["Who"] == "all" else " or "
        own = ("any signed-in member of staff" if r["StaffOnly"] else "any signed-in user") if r["Who"] == "everybody" else joint.join(f"`{p}`" for p in r["Permissions"])
        if r["AlsoNeeds"] is None:
            return own
        more, values = r["AlsoNeeds"]
        return f"{own}; and " + " or ".join(f"`{p}`" for p in more) + (" for the value " + " or ".join(f"`{v}`" for v in values) if values else "")

    def table(chosen):
        out = ["| PrefName | Type | Value | New database | Permission | Notes |", "|---|---|---|---|---|---|"]
        for r in chosen:
            default = "no row" if r["Default"] is None else f"`{short(r['Default'])}`" if r["Default"].strip() else ""
            notes = " ".join(filter(None, [r["Words"] and f"\"{cell(r['Words'])}\".", r["Reversed"] and "The box is ticked at `0`.", r["Remark"]]))
            kind = "credential" if r["Type"] == "secret" else r["Type"]
            out.append(f"| `{r['PrefName']}` | {kind} | {cell(r['Allowed'])} | {default} | {perm(r)} | {notes} |")
        return out + [""]

    saved = [r for r in rows if r["Goes"] == "save"]
    lines = [
        "<!-- GENERATED by tools/gen_docs.py from tools/catalog/preferences/. Do not edit. -->", "# The keys of `savePreferences`", "",
        f"The program writes {sum(r['Kind'] != 'web' for r in rows)} preferences. `savePreferences` takes {sum(r['Kind'] != 'web' for r in saved)} of them, and those of the web app, each with the permission and the value",
        "of its row here. A new release may add keys and limits.", "",
        "## Saved by `savePreferences`", "",
        "### In the Preferences window", "", *table(r for r in saved if r["Kind"] == "window"),
        "### In other windows", "", *table(r for r in saved if r["Kind"] == "other"),
        "### Of the web app", "", "The Windows app doesn't know these. A database where nobody has saved one has no row for it, which reads as blank.", "",
        *table(r for r in saved if r["Kind"] == "web"), *rules["of_the_web_app_text"].strip().split("\n"), "",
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
