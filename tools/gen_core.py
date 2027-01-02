#!/usr/bin/env python3
"""Generate openapi/core.gen.yaml: the PMS core paths and schemas.

Inputs:
  tools/catalog/*.yaml      the core catalog (one entry per resource; see docs/style.md)
  <opms>/OpenPmsDentalBusiness/TableTypes/*.cs and the enums under OpenPmsDentalBusiness/
                            the Open PMS - Dental table classes, whose fields are the database columns

Usage: python3 tools/gen_core.py [--opms ../OpenPMS-Dental]

The table classes are read, not run: a field is a database column unless marked IsNotDbColumn; its C# type,
its CrudColumn attributes and its <summary> give the schema. Credentials are never emitted.
"""
import argparse, copy, glob, os, re, subprocess, sys
import yaml
import personal
from told import told, unused

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
COMMON = "common.yaml#/components"

# Fields that hold credentials or internal tamper stamps: never in the API (decisions.md, 2026-11-28).
CREDENTIAL = re.compile(r"^(Password|.*PassHash|.*PasswordHash|.*KeyHash|.*ApiKey|.*APIKey|.*Secret.*|.*Token|"
                        r"SecurityHash|LogHash|ChartLetterHash|.*PrivateKey.*|.*Salt)$")
MONEY = re.compile(r"(Fee|Amt|Amount|Price|Charge|Bal|Balance|Pay(?!Plan|Type|Num)|WriteOff|InsEst|Copay|Deductible|"
                   r"Cost|Discount|Est$|Total|Paid|Owed|Due|^MarketValue$|^Principal$|^AnnualMax$)", re.I)
# An amount of something else: a dose.
NOT_MONEY = {("VaccinePat", "AdministeredAmt")}
# Keys that v1 published before their class called them one: they stay a plain number, 0 for none. No type becomes nullable.
NEVER_NULL = {("PaySplit", "FSplitNum")}
CODE_TABLE = re.compile(r"^(HL70\d{3}|USPSAlphaStateCode)$")
INT32 = {"int": (None, None), "short": (-32768, 32767), "byte": (0, 255), "sbyte": (-128, 127)}

# ---------------------------------------------------------------- reading C#

def given_up(op, reason):
    """An operation that stays in v1 and that nothing serves (docs/style.md, "An operation given up")."""
    op["description"] = f"**Deprecated** and never served: {reason.strip()} It stays in `v1` because `v1` changes only by addition."
    op["deprecated"] = op["x-not-served"] = True


def strip_xml(text):
    text = re.sub(r"<see\s+cref=\"([^\"]+)\"\s*/>", r"\1", text)
    text = re.sub(r"</?(summary|remarks|para|c|code|b|i|br)\s*/?>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()

def enum_value(text, members):
    """A member's value as C# reads it: numbers, shifts and the names before it. None when that isn't enough."""
    text = re.sub(r"(?<![\w.])(0[xXbB][0-9a-fA-F_]+|\d+)[uUlL]+\b", r"\1", text)
    text = re.sub(r"(?<![\w.])0+(?=\d)", "", text)  # 090 is 90 there, and no number in Python
    try:
        return int(eval(text.strip(), {"__builtins__": {}}, {m: v for m, v in members if v is not None}))
    except Exception:
        return None

# What the server has before a published version of the program does: a value of an enum, and a permission that the Security window of the program's next version
# grants. Once the program has them they are read there, and the line here can go.
AHEAD_VALUES = {"EnumPermType": [("ImageShare", 10208)]}
AHEAD_GRANTABLE = ("EServicesSetup", "ImageShare")
# Values of an enum that a client of the API has and the program doesn't: it reads such a row as one of no kind. Their numbers stay free there.
ADDED_VALUES = {"UserOdFkeyType": [("ScreenSettings", 115)]}

def read_enums(opms):
    """name -> {members: [(name, value)], flags: bool, summary: str}"""
    enums = {}
    files = []
    for project in ("OpenPmsDentalBusiness", "CodeBase"):
        files += glob.glob(os.path.join(opms, project, "**", "*.cs"), recursive=True)
    for path in sorted(files):
        try:
            src = open(path, encoding="utf-8-sig", errors="replace").read()
        except OSError:
            continue
        for m in re.finditer(r"((?:[ \t]*///[^\n]*\n|[ \t]*\[[^\n]*\]\s*\n)*)[ \t]*public\s+enum\s+(\w+)\s*(?::\s*\w+)?\s*\{(.*?)\}",
                             src, re.S):
            pre, name, body = m.group(1), m.group(2), m.group(3)
            flags = "[Flags" in pre
            summary = strip_xml(" ".join(l.strip().lstrip("/") for l in pre.splitlines() if l.strip().startswith("///")))
            body = re.sub(r"//[^\n]*", "", body)
            body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
            body = re.sub(r"\[[^\]]*\]", "", body)
            members, nxt = [], 0
            for part in body.split(","):
                part = part.strip()
                if not part:
                    continue
                mm = re.match(r"^(\w+)\s*(?:=\s*(.+))?$", part, re.S)
                if not mm:
                    continue
                val = nxt
                if mm.group(2):
                    val = enum_value(mm.group(2), members)
                members.append((mm.group(1), val))
                nxt = (val + 1) if isinstance(val, int) else nxt + 1
            if members and name not in enums:
                for added, value in ADDED_VALUES.get(name, ()):
                    if any(m == added or v == value for m, v in members):
                        sys.exit(f"error: enum {name}: the program has {added} or {value} now")
                    members.append((added, value))
                for ahead, value in AHEAD_VALUES.get(name, ()):
                    has = dict(members)
                    if has.get(ahead, value) != value or (ahead not in has and value in has.values()):
                        sys.exit(f"error: enum {name}: the program has {ahead} or {value} otherwise")
                    if ahead not in has:
                        members.append((ahead, value))
                enums[name] = {"members": members, "flags": flags, "summary": summary}
    return enums

def read_tables(opms):
    """class name -> {summary, fields: [ {name, type, summary, attrs} ]} for classes deriving from TableBase."""
    tables = {}
    for path in sorted(glob.glob(os.path.join(opms, "OpenPmsDentalBusiness", "TableTypes", "*.cs"))):
        src = open(path, encoding="utf-8-sig", errors="replace").read()
        for cm in re.finditer(r"((?:[ \t]*///[^\n]*\n|[ \t]*\[[^\]]*\]\s*\n)*)[ \t]*public\s+(?:partial\s+)?class\s+(\w+)\s*:\s*TableBase\b[^{]*\{", src):
            name = cm.group(2)
            pre = cm.group(1)
            summary = strip_xml(" ".join(l.strip().lstrip("/") for l in pre.splitlines() if l.strip().startswith("///")))
            table_attr = re.search(r"CrudTable\(([^)]*)\)", pre)
            tname = name.lower()
            if table_attr:
                tn = re.search(r"TableName\s*=\s*\"(\w+)\"", table_attr.group(1))
                if tn:
                    tname = tn.group(1)
            # class body: from the brace to its matching close
            i, depth = cm.end(), 1
            while depth and i < len(src):
                depth += {"{": 1, "}": -1}.get(src[i], 0)
                i += 1
            body = src[cm.end():i - 1]
            fields, doc, attrs = [], [], []
            depth = 0
            prop = None  # the property that the line before began
            for line in body.splitlines():
                s = line.strip()
                # A column that a row may come without is a property over a private field: `get { return GetIfKnown(_name,nameof(Name)); }`.
                if prop and "GetIfKnown(" in s:
                    fields.append(prop)
                prop = None
                if depth == 0:
                    if s.startswith("///"):
                        doc.append(s[3:])
                        continue
                    if s.startswith("[") and s.endswith("]"):
                        attrs.append(s)
                        continue
                    code = re.sub(r"\s*//(?!/).*$", "", s)
                    fm = re.match(r"^public\s+([\w<>\[\],\. ?]+?)\s+(\w+)\s*(?:(\{)|(=(?!>).*)?;)$", code)  # `=>` is computed, no column
                    if fm and "(" not in fm.group(1):
                        # A column the program spells with a small first letter is served as all others are; MariaDB takes both.
                        field = {"type": fm.group(1).strip(), "name": fm.group(2)[0].upper() + fm.group(2)[1:],
                                 "summary": strip_xml(" ".join(doc)), "attrs": " ".join(attrs)}
                        if fm.group(3):
                            prop = field
                        else:
                            fields.append(field)
                depth += s.count("{") - s.count("}")
                if s and not s.startswith("///") and not (s.startswith("[") and s.endswith("]")):
                    doc, attrs = [], []
            tables[name] = {"summary": summary, "table": tname, "fields": fields, "file": os.path.basename(path)}
    for name, kept in kept_tables().items():
        tables.setdefault(name, kept)
    return tables

def kept_tables():
    """The tables that the program has no class for any more (tools/kept-tables.yaml), as read_tables gives them."""
    with open(os.path.join(HERE, "kept-tables.yaml"), encoding="utf-8") as fh:
        kept = yaml.safe_load(fh)
    return {name: {**t, "fields": [{"attrs": "", **f} for f in t["fields"]], "file": "kept-tables.yaml"} for name, t in kept.items()}

# ---------------------------------------------------------------- how long a text may be

def read_widths():
    """(table, column) in lower case -> the limit of its text, as a schema says it: characters, or bytes."""
    widths = {}
    for line in open(os.path.join(HERE, "column-widths.tsv"), encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        table, column, kind, n = line.split("\t")
        if kind in ("mediumtext", "longtext"):
            continue  # more than a request may have
        widths[table.lower(), column.lower()] = {"x-max-bytes" if kind.endswith("text") else "maxLength": int(n)}
    return widths

WIDTHS = read_widths()

def tsv(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as fh:
        return [l.rstrip("\n").split("\t") for l in fh if l.strip() and not l.startswith("#")]

COMPARE = {}  # (table class, parameter): (how it compares, column or None), from filters.tsv
for _cls, _name, _how, *_col in tsv("filters.tsv"):
    COMPARE[_cls, _name] = (_how, _col[0] if _col else None)
SHARED = {}  # the parameters of common.yaml
KEYS = {}  # table: {column: the index that begins with it}
SMALL = set()  # the table classes whose rows clients hold in memory

def write_keys(opms):
    """tools/table-keys.tsv, from the program's new database. Where only part of the program is checked out, the file stays as it is."""
    path = os.path.join(opms, "db", "init", "new-database.sql")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        made = re.findall(r"CREATE TABLE (?:IF NOT EXISTS )?`?(\w+)`? \((.*?)\n\)", fh.read(), re.S)
    lines = set()
    for table, body in made:
        for primary, name, column in re.findall(r"^\s*(?:(PRIMARY) KEY|(?:UNIQUE )?(?:KEY|INDEX) `?(\w+)`?)\s*\(`?(\w+)`?", body, re.M):
            lines.add(f"{table.lower()}\t{column}\t{primary or name}\n")
    with open(os.path.join(HERE, "table-keys.tsv"), "w", encoding="utf-8") as fh:
        fh.write("# GENERATED by tools/gen_core.py from the program's new database: the first column of each index.\n# table\tcolumn\tindex\n")
        fh.writelines(sorted(lines))

def read_keys():
    for table, column, index in tsv("table-keys.tsv"):
        KEYS.setdefault(table, {}).setdefault(column.lower(), index)
    with open(os.path.join(ROOT, "openapi", "reference.yaml"), encoding="utf-8") as fh:
        SMALL.update(l["Row"] for l in yaml.safe_load(fh)["paths"]["/referencedata"]["get"]["x-lists"])
    with open(os.path.join(ROOT, "openapi", "common.yaml"), encoding="utf-8") as fh:
        SHARED.update(yaml.safe_load(fh)["components"]["parameters"])

WORDS = {"StartsWith": "starts with this text", "Contains": "contains this text"}

# Lists whose rows the API keeps in a table of its own: the columns that an index of that table begins with.
IN_WHOLE_SAVES = {"Sheet", "SheetDef", "EFormDef", "Claim", "Procedure"}
OWN_KEYS = {"commloghist": {"commlognum": "CommlogNum", "patnum": "PatNum"}}

def compared(cls, table, param):
    """The parameter of a list with `x-filter`: what it compares, for a client that makes its queries from the specification."""
    if "$ref" in param:  # one that other operations share: here it says its own column
        param = copy.deepcopy(SHARED[param["$ref"].rsplit("/", 1)[-1]])
    keys = KEYS.get(table.lower()) or OWN_KEYS.get(table.lower())
    if keys is None:  # its rows are in no table that this knows: there is no query to make
        return param
    name = param["name"]
    if (cls, name) in COMPARE:
        how, column = COMPARE[cls, name]
        if how in WORDS and param["description"].endswith("is this value."):
            param["description"] = param["description"].removesuffix("is this value.") + WORDS[how] + "."
    else:
        how, column = ("From" if name == "DateTStamp" else "Equals"), name
    if how == "Special":
        param["x-filter"] = "Special"
        return param
    key = "small" if cls in SMALL else "none" if how == "Contains" else keys.get(column.lower(), "none")
    param["x-filter"] = {"Column": column, "Compare": how, "Key": key}
    return param
LIMITS = ("maxLength", "x-max-bytes")

def limit_columns(x):
    """A catalog's fields marked `x-column: table.Column`, whose name or place does not say it: the limit in the mark's place."""
    if isinstance(x, list):
        for v in x:
            limit_columns(v)
    elif isinstance(x, dict):
        column = x.pop("x-column", None)
        if column:
            x.update(WIDTHS[tuple(column.lower().split("."))])  # an unknown column is an error of the catalog
        for v in x.values():
            limit_columns(v)

def is_free_text(s):
    t = s.get("type")
    return (t == "string" or isinstance(t, list) and "string" in t) and not any(
        k in s for k in ("enum", "const", "format", "pattern", "readOnly", "contentEncoding", "x-any-length", *LIMITS))

def limit_requests(paths, schemas, table_of):
    """The limits of a request's own schemas: a text field with the name of a column of its resource's table goes there. One marked
    `x-any-length` comes from another system, and is shortened (docs/style.md)."""
    seen = set()
    def walk(x, table):
        if isinstance(x, list):
            for v in x:
                walk(v, table)
            return
        if not isinstance(x, dict):
            return
        ref = x.get("$ref", "")
        if ref.startswith("#/components/schemas/"):
            name = ref.rsplit("/", 1)[1]
            if name not in seen and name in schemas:
                seen.add(name)
                walk(schemas[name], table_of.get(name))
        for name, s in (x.get("properties") or {}).items():
            limit = WIDTHS.get((table, name.lower()))
            if limit and isinstance(s, dict) and is_free_text(s):
                s.update(limit)
        for k, v in x.items():
            if k != "properties":
                walk(v, table)
        for s in (x.get("properties") or {}).values():
            walk(s, table)
    for path, ops in paths.items():
        for op in ops.values():
            if isinstance(op, dict):
                walk(op.get("requestBody"), table_of.get(path))

# ---------------------------------------------------------------- schemas

def field_schema(f, enums, used_enums, warnings, cls, table):
    t, attrs, name, summ = f["type"], f["attrs"], f["name"], f["summary"]
    if "IsNotDbColumn" in attrs or "XmlIgnore" in attrs and "CrudColumn" not in attrs and t.startswith("List"):
        return None
    if CREDENTIAL.match(name):
        return "credential"
    desc = re.sub(r"^Enum\s*:\s*\w+\s*", "", summ).strip(" .") or None
    sch = {}
    special = re.search(r"SpecialType\s*=\s*CrudSpecialColType\.(\w+)", attrs)
    special = special.group(1) if special else ""
    nullable = False
    base = t.rstrip("?")
    if base in ("long",):
        sch = {"type": "integer", "format": "int64"}
        if re.search(r"\bFK\b", summ):
            nullable = (cls, name) not in NEVER_NULL
            ref = re.search(r"FK to (?:the )?(\w+)\.(\w+)", summ)
            if ref:
                sch["x-references"] = f"{ref.group(1)}.{ref.group(2)}"
    elif base in INT32:
        sch = {"type": "integer", "format": "int32"}
        lo, hi = INT32[base]
        if lo is not None:
            sch["minimum"], sch["maximum"] = lo, hi
    elif base == "bool":
        sch = {"type": "boolean"}
    elif base in ("double", "Double", "float", "decimal"):
        sch = {"type": "number"}
        if MONEY.search(name) and (cls, name) not in NOT_MONEY:
            sch["x-money"] = True
    elif base in ("string", "String"):
        sch = {"type": "string", **WIDTHS.get((table.lower(), name.lower()), {})}
    elif base == "DateTime":
        # DateTP (treatment planned) and DateTL (task list) are dates: their T is a word's, not "time".
        dt = special in ("DateT", "DateTEntry", "DateTEntryEditable", "TimeStamp") or (
            name not in ("DateTP", "DateTL") and re.search(r"DateT(?![a-z])|DateTime|TStamp", name))
        sch = {"type": "string", "format": "date-time" if dt else "date"}
        nullable = True
    elif base == "TimeSpan":
        sch = {"type": "string", "format": "duration-hms", "pattern": r"^-?\d{1,3}:\d{2}:\d{2}$"}
    elif base == "HorizontalAlignment":
        sch = {"type": "string", "enum": ["Left", "Center", "Right"]}
    elif base == "Interval":
        used_enums.add("__Interval")
        sch = {"$ref": "#/components/schemas/Interval"}
    elif base == "Color":
        sch = {"type": "integer", "format": "int32", "x-color": "ARGB"}
    elif base in enums:
        used_enums.add(base)
        ref = {"$ref": f"#/components/schemas/{base}"}
        sch = {"type": "array", "items": ref} if enums[base]["flags"] else ref
        # An HL7 code stored by its name is optional in the message: the program keeps -1 for one not chosen.
        if special == "EnumAsString" and CODE_TABLE.match(base):
            return {"oneOf": [ref, {"type": "null"}], **({"description": desc} if desc else {})}
    else:
        warnings.append(f"{cls}.{name}: type {t} not mapped; field left out")
        return None
    if nullable and "$ref" not in sch:
        sch["type"] = [sch["type"], "null"]
    ro = ("IsPriKey" in attrs or special in ("TimeStamp", "DateTEntry", "DateEntry")
          or name.startswith("SecDate") or name in ("SecUserNumEntry",))
    if ro:
        sch["readOnly"] = True
    if special == "ExcludeFromUpdate":
        sch["x-write-once"] = True
    if desc:
        if "$ref" in sch:
            sch = {"allOf": [sch], "description": desc, **{k: v for k, v in sch.items() if k != "$ref"}}
            sch["allOf"] = [{"$ref": sch["allOf"][0]["$ref"]}]
        else:
            sch["description"] = desc
    return sch

def enum_schema(name, e):
    names = [m for m, _ in e["members"]]
    # A server reads and stores the numbers: a name without one would be refused by it, and its rows answered as null.
    unread = [m for m, v in e["members"] if v is None]
    if unread:
        sys.exit(f"error: enum {name}: the value of {', '.join(unread)} can't be worked out (enum_value)")
    s = {"type": "string", "enum": names, "x-enum-values": dict(e["members"])}
    if e["summary"]:
        s["description"] = e["summary"]
    return s

def table_schemas(cls, t, res, enums, used_enums, warnings):
    props, excluded = {}, []
    exclude = set(res.get("exclude", []))
    for f in t["fields"]:
        if f["name"] in exclude:
            excluded.append(f["name"]); continue
        sch = field_schema(f, enums, used_enums, warnings, cls, t["table"])
        if sch == "credential":
            excluded.append(f["name"]); continue
        if sch is None:
            continue
        override = (res.get("field_descriptions") or {}).get(f["name"])
        if override is not None:
            if "allOf" in sch or "$ref" not in sch:
                sch["description"] = override
            else:
                sch = {"allOf": [sch], "description": override}
        props[f["name"]] = sch
    for name, ro in (res.get("read_only") or {}).items() if isinstance(res.get("read_only"), dict) else []:
        pass
    for name in res.get("read_only", []) if isinstance(res.get("read_only"), list) else []:
        if name in props:
            # A field a create requires but nothing changes later (the patient an allergy is for) is written once, and so is
            # one it only may give (create_writable: the clinic a fee is for).
            if name in res.get("create_required", []) or name in res.get("create_writable", []):
                props[name] = dict(props[name], **{"x-write-once": True})
            else:
                props[name] = dict(props[name], readOnly=True)
    # computed: fields the server works out when reading (no column), read only, marked `x-computed`.
    for name, sch in (res.get("computed") or {}).items():
        props[name] = dict(sch, readOnly=True, **{"x-computed": True})
    # beside: fields kept in a table of their own beside the row's, written with it, marked `x-beside`.
    for name, sch in (res.get("beside") or {}).items():
        props[name] = dict(sch, **{"x-beside": True})
    known = {f["name"] for f in t["fields"]} | set(props)
    for of in ("exclude", "read_only", "create_required", "create_writable", "update_writable"):
        warnings.extend(f"error: {cls}: {of} names {n}, which is no field" for n in res.get(of) or [] if n not in known)
    key = res.get("key") or next((n for n, s in props.items() if s.get("readOnly") and n.endswith("Num")), None)
    full = {"type": "object", "description": (res.get("description") or t["summary"] or cls).strip(),
            "x-table": t["table"], "properties": props}
    # left_out_without: fields a read answers only with a permission, marked `x-left-out-without`; what a write takes is not marked.
    rule = res.get("left_out_without")
    if rule:
        full["properties"] = props_read = dict(props)
        perm = rule["permission"]
        for name in rule["fields"]:
            sch = copy.deepcopy(props[name])
            if "$ref" in sch:
                sch = {"allOf": [sch]}
            said = sch.get("description", "")
            if "otherwise left out" not in said:
                if said and not said.endswith("."):
                    said += "."
                own = f", or {rule['own']}" if rule.get("own") else ""
                said = (said + f" Only for a signed-in user with `{perm}`{own}; otherwise left out, and always for a client "
                        "without a signed-in user.").strip()
            props_read[name] = dict(sch, description=said, **{"x-left-out-without": perm})
    if key:
        full["x-key"] = key
    # One that `computed` gives back in another form is answered.
    excluded = [n for n in excluded if n not in props]
    if excluded:
        full["x-excluded-fields"] = sorted(excluded)
    writable = {n: s for n, s in props.items() if not s.get("readOnly")}
    create = {"type": "object", "description": f"Fields for a new {cls}.", "properties": writable}
    req = [r for r in res.get("create_required", []) if r in writable]
    if req:
        create["required"] = req
    update = {"type": "object", "description": f"The {cls} fields to change; fields left out keep their value.",
              "minProperties": 1, "properties": {n: s for n, s in writable.items() if not s.get("x-write-once")}}
    # One that a whole save takes too (the sheet with its fields, the claim with its procedures): there nothing of the row itself may
    # have changed, so an empty object is taken. Changed alone, without a field, it is refused as before.
    if cls in IN_WHOLE_SAVES:
        del update["minProperties"]
        update["description"] += " As part of a whole save it may be empty; changed alone it has at least one (`400`)."
    # update_writable: read-only fields an update may still set (a window that changes them on a saved row), not a create.
    for name in res.get("update_writable", []):
        if name in props:
            update["properties"][name] = {k: copy.deepcopy(v) for k, v in props[name].items() if k != "readOnly"}
    # update_extra: members that an update alone takes and that are no fields of the table (a password beside its server).
    update["properties"].update(copy.deepcopy(res.get("update_extra") or {}))
    # mask_lengths: a field that is answered as a mask, which its dashes make longer than the column. It may be sent back so.
    for name, length in (res.get("mask_lengths") or {}).items():
        stored = props[name]["maxLength"]
        for of in (full, create, update):
            f = (of or {}).get("properties", {}).get(name)
            if f:
                of["properties"][name] = dict(f, maxLength=length)
                if of is not full:
                    said = f.get("description", "").rstrip(".")
                    of["properties"][name]["description"] = (f"{said}. " if said else "") + (
                        f"At most {stored} characters are stored; a mask that was read may be sent back with its {length} and is no change.")
    return full, create, update, key

# ---------------------------------------------------------------- paths

ERR = lambda *names: {code: {"$ref": f"{COMMON}/responses/{n}"} for code, n in names}
STD_READ = [("401", "Unauthorized"), ("403", "Forbidden")]

def json_ok(schema_ref, desc, etag=False):
    r = {"description": desc, "content": {"application/json": {"schema": schema_ref}}}
    if etag:
        r["headers"] = {"ETag": {"$ref": f"{COMMON}/headers/ETag"}}
    return r

def responses(ok_code, ok, *errs):
    r = {ok_code: ok}
    r.update(ERR(*errs))
    r["default"] = {"$ref": f"{COMMON}/responses/Problem"}
    return r

def answers_with(op, screens):
    """Makes a save one that can answer with a screen (docs/style.md): the header, the 422 that refuses it, and a 200 beside a 204."""
    op["x-screens"] = list(screens)
    op.setdefault("parameters", []).append({"$ref": f"{COMMON}/parameters/Screen"})
    r = op["responses"]
    r.setdefault("422", {"$ref": f"{COMMON}/responses/UnprocessableEntity"})
    if "204" in r:
        r["200"] = {"$ref": f"{COMMON}/responses/ScreenAlone"}
    op["responses"] = dict(sorted(r.items(), key=lambda kv: (kv[0] == "default", kv[0])))

TABLE_CLASSES = set()

def list_name(cls):
    """A list envelope's schema: `<cls>List`, or `<cls>Page` where a table class has that name (the list of
    tasks would otherwise take the name of the task list resource)."""
    return cls + ("Page" if cls + "List" in TABLE_CLASSES else "List")

def schema_from(spec, cls, key):
    """An action's request/response: a $ref name, 'self', 'list', 'none', or an inline schema."""
    if spec in (None, "none"):
        return None
    if spec == "self":
        return {"$ref": f"#/components/schemas/{cls}"}
    if spec == "list":
        return {"$ref": f"#/components/schemas/{list_name(cls)}"}
    if isinstance(spec, str):
        return {"$ref": spec if spec.startswith(("#", "common.yaml")) else f"#/components/schemas/{spec}"}
    return spec

def filter_param(flt, props, cls=None):
    """A filter's parameter. A name that is no field and stands in filters.tsv as `In` (`PatNums`) is made here: several values of its column."""
    if isinstance(flt, str) and flt not in props and COMPARE.get((cls, flt), ("",))[0] == "In":
        column = COMPARE[cls, flt][1]
        one = filter_param(column, props, cls) if column in props else None
        if one is None or "$ref" in one and one["$ref"].endswith("/DateTStamp"):
            return None
        item = one.get("schema") or {"type": "integer", "format": "int64", "minimum": 0 if column == "ClinicNum" else 1}
        if item.get("format") == "int64" and column != "ClinicNum":
            item = {**item, "minimum": 1}
        none = "; 0: without a clinic" if column == "ClinicNum" else ""
        return {"name": flt, "in": "query", "description": f"Only items whose {column} is one of these (at most 1000{none}).", "style": "form", "explode": False,
                "schema": {"type": "array", "items": item, "minItems": 1, "maxItems": 1000}}
    if isinstance(flt, dict):
        p = {"name": flt["name"], "in": "query", "description": flt.get("description", ""), "schema": flt.get("schema", {"type": "string"})}
        if flt.get("required"):
            p["required"] = True
        for k in ("style", "explode"):  # array filters: style form, explode false (A,B,C)
            if k in flt:
                p[k] = flt[k]
        return p
    if flt in ("DateTStamp", "ClinicNum", "PatNum"):
        return {"$ref": f"{COMMON}/parameters/{flt}"}
    s = props.get(flt)
    if s is None:
        return None
    sch = dict(s)
    # A search for a longer text is no error: it finds nothing.
    for k in ("readOnly", "description", "x-write-once", "x-references", "x-money", *LIMITS):
        sch.pop(k, None)
    if isinstance(sch.get("type"), list):
        sch["type"] = [x for x in sch["type"] if x != "null"][0]
    if "allOf" in sch:
        sch = sch["allOf"][0]
    return {"name": flt, "in": "query", "description": f"Only items whose {flt} is this value.", "schema": sch}

def build(catalog, tables, enums):
    paths, schemas, warnings, used_enums, tags = {}, {}, [], set(), []
    events = []
    event_texts = {}  # what the actions say of an event
    seen_ops = set()
    trees = []
    saved_by = {}  # {table class: {create|update|delete: [operationIds]}}: the save that writes the row as its window does
    table_of = {}  # of a resource's own schemas and paths: its table
    def opid(x):
        if x in seen_ops:
            warnings.append(f"duplicate operationId {x}")
        seen_ops.add(x); return x
    for domain in catalog:
        tag = domain["tag"]
        known = next((t for t in tags if t["name"] == tag), None)
        if known is None:
            tags.append({"name": tag, "description": domain.get("description", "")})
        elif domain.get("description") and not known["description"]:
            known["description"] = domain["description"]
        for res in domain["resources"]:
            # composite: true is a computed view over several tables (no table, no CRUD, no events):
            # only `actions` (GET views on `key`, e.g. PatNum) and the schemas in `schemas:`.
            composite = bool(res.get("composite"))
            cls = res.get("table")
            p = "/" + res["path"].strip("/")
            since = str(res.get("since", "1.0"))
            perms = res.get("permissions", {})
            if not composite and cls not in tables:
                warnings.append(f"{p}: table class {cls} not found"); continue
            if composite:
                full, key = {"properties": {}}, res.get("key")
            else:
                full, create, update, key = table_schemas(cls, tables[cls], res, enums, used_enums, warnings)
                schemas[cls] = full
                schemas[cls + "Create"] = create
                schemas[cls + "Update"] = update
                # Where the resource has a schema of that name for the rows its actions answer, a page of the list has a name of its own.
                page = cls + "Page" if list_name(cls) in (res.get("schemas") or {}) else list_name(cls)
                schemas[page] = {"type": "object", "required": ["Items", "Next", "ServerDateTime"], "properties": {
                    "Items": {"type": "array", "items": {"$ref": f"#/components/schemas/{cls}"}},
                    "Next": {"$ref": f"{COMMON}/schemas/NextLink"},
                    "ServerDateTime": {"$ref": f"{COMMON}/schemas/ServerDateTime"}}}
            noun = res.get("noun") or cls
            plural = res.get("plural") or (noun + "s" if not noun.endswith("s") else noun + "es")
            # retired: {create|update|delete: reason}: an operation a published version had and nothing serves; v1 keeps it, deprecated. An action says `retired: reason`.
            retired = res.get("retired") or {}
            ops = [] if composite else [*res.get("ops", []), *retired]
            props = full["properties"]
            coll, item = {}, {}
            if "list" in ops:
                params = [{"$ref": f"{COMMON}/parameters/Offset"}, {"$ref": f"{COMMON}/parameters/Limit"}]
                auto = []
                if any(n in props for n in ("DateTStamp",)):
                    auto.append("DateTStamp")
                if "ClinicNum" in props:
                    auto.append("ClinicNum")
                if "PatNum" in props and key != "PatNum":
                    auto.append("PatNum")
                for flt in auto + [f for f in res.get("filters", []) if f not in auto]:
                    fp = filter_param(flt, props, cls)
                    if fp: params.append(compared(cls, tables[cls]["table"], fp))
                    else: warnings.append(f"{p}: filter {flt} is not a field")
                # parts: {Name: what}: what else each row has when the list is asked for it. No filter, so without `x-filter`.
                if res.get("parts"):
                    said = " ".join(f"`{name}`: {what[0].lower()}{what[1:].strip()}" for name, what in res["parts"].items())
                    params.append({"name": "Parts", "in": "query", "description": f"What else each item has. {said} Left out, nothing.", "style": "form", "explode": False,
                                   "schema": {"type": "array", "items": {"type": "string", "enum": list(res["parts"])}}})
                coll["get"] = {"operationId": opid("list" + plural), "summary": f"List {res.get('label', plural)}.",
                               "tags": [tag], "x-since": since, "x-permission": perms.get("list", perms.get("read", [])),
                               "parameters": params,
                               "responses": responses("200", json_ok({"$ref": f"#/components/schemas/{page}"}, "A page of items."), *STD_READ, ("400", "BadRequest"))}
            if "create" in ops:
                coll["post"] = {"operationId": opid("create" + noun), "summary": f"Create a {res.get('label_one', noun)}.",
                                "tags": [tag], "x-since": since, "x-permission": perms.get("create", []),
                                "parameters": [{"$ref": f"{COMMON}/parameters/IdempotencyKey"}] + (
                                    # create_if_match: a create that can save over a row that is there; the header's description.
                                    [{"name": "If-Match", "in": "header", "required": False, "schema": {"type": "string"}, "description": res["create_if_match"]}]
                                    if res.get("create_if_match") else []),
                                "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": "#/components/schemas/" + res.get("create_request", cls + "Create")}}}},  # create_request: a schema in `schemas:` (e.g. allOf the Create schema plus options)
                                "responses": responses("201", {"description": "Created.", "headers": {"ETag": {"$ref": f"{COMMON}/headers/ETag"}, "Location": {"$ref": f"{COMMON}/headers/Location"}},
                                                               "content": {"application/json": {"schema": {"$ref": "#/components/schemas/" + res.get("create_response", cls)}}}},  # create_response, update_response: the record with more beside it (allOf); the ETag is the record's
                                                       ("400", "BadRequest"), *STD_READ, ("409", "Conflict"), *([("412", "PreconditionFailed")] if res.get("create_if_match") else []), ("422", "UnprocessableEntity"))}
                if res.get("create_existing"):  # when a create answers a row that is there already, instead of 409
                    coll["post"]["responses"]["200"] = json_ok({"$ref": f"#/components/schemas/{cls}"}, res["create_existing"], etag=True)
            if key and any(o in ops for o in ("get", "update", "delete")):
                kp = {"name": key, "in": "path", "required": True, "schema": {"type": "integer", "format": "int64", "minimum": 1}}
                if "get" in ops:
                    item["get"] = {"operationId": opid("get" + noun), "summary": f"Get one {res.get('label_one', noun)}.", "tags": [tag],
                                   "x-since": since, "x-permission": perms.get("get", perms.get("read", [])),
                                   "responses": responses("200", json_ok({"$ref": f"#/components/schemas/{cls}"}, "The item.", etag=True), *STD_READ, ("404", "NotFound"))}
                if "update" in ops:
                    item["put"] = {"operationId": opid("update" + noun), "summary": f"Update a {res.get('label_one', noun)}: only the fields sent change.",
                                   "tags": [tag], "x-since": since, "x-permission": perms.get("update", []),
                                   "parameters": [{"$ref": f"{COMMON}/parameters/IfMatch"}],
                                   "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": "#/components/schemas/" + res.get("update_request", cls + "Update")}}}},  # update_request: as create_request; such an update may be refused
                                   "responses": responses("200", json_ok({"$ref": "#/components/schemas/" + res.get("update_response", cls)}, "The updated item.", etag=True),
                                                          ("400", "BadRequest"), *STD_READ, ("404", "NotFound"), *([("409", "Conflict")] if res.get("update_request") or res.get("update_conflict") else []), ("412", "PreconditionFailed"), ("422", "UnprocessableEntity"))}
                if "delete" in ops:
                    item["delete"] = {"operationId": opid("delete" + noun), "summary": f"Delete a {res.get('label_one', noun)}.",
                                      "tags": [tag], "x-since": since, "x-permission": perms.get("delete", []),
                                      "parameters": [{"$ref": f"{COMMON}/parameters/IfMatch"}],
                                      "responses": responses("204", {"description": "Deleted."}, *STD_READ, ("404", "NotFound"), ("409", "Conflict"), ("412", "PreconditionFailed"))}
                if item:
                    item["parameters"] = [kp]
            # x-simple: which of the five operations that are alike for every table it is (docs/simple-operations.md).
            for verb, op in (("list", coll.get("get")), ("create", coll.get("post")), ("get", item.get("get")), ("update", item.get("put")), ("delete", item.get("delete"))):
                if op:
                    op["x-simple"] = verb
            for verb, by in (res.get("saved_by") or {}).items():
                saved_by.setdefault(cls, {}).setdefault(verb, []).extend(by)
            evname = res.get("event") or res["path"].strip("/").split("/")[0].rstrip("s")
            for verb, needs in (("created", "create"), ("updated", "update"), ("deleted", "delete")):
                if not composite and (needs in ops or (verb == "updated" and (res.get("actions") or res.get("whole_list"))) or (verb != "deleted" and res.get("tree"))
                                      or verb in res.get("also_emits", [])):  # also_emits: a verb only an action does
                    events.append({"Type": f"{evname}.{verb}", "Resource": p, "Description": f"A {res.get('label_one', noun)} was {verb}.",
                                   "Permission": res.get("event_permission", {}).get(f"{evname}.{verb}", perms.get("read", []))})  # event_permission: who else hears of it
            # descriptions: {list|create|get|update|delete: text}; billing_write: [ops] or {op: true | "when ..."}
            # marks the operations that change the ledger or insurance (x-billing-write, docs/decisions.md).
            bw = res.get("billing_write") or {}
            bw = bw if isinstance(bw, dict) else {v: True for v in bw}
            for verb, op in (("list", coll.get("get")), ("create", coll.get("post")), ("get", item.get("get")),
                             ("update", item.get("put")), ("delete", item.get("delete"))):
                if op and verb == "list" and res.get("list_certificate_alone"):  # as an action's `certificate_alone`
                    op["security"] = [{"clientCertificate": [], "bearerToken": []}, {"clientCertificate": []}]
                if op and (res.get("descriptions") or {}).get(verb):
                    op["description"] = res["descriptions"][verb]
                if op and bw.get(verb):
                    op["x-billing-write"] = True
                    if isinstance(bw[verb], str):
                        op["x-billing-write-when"] = bw[verb]
                if op and verb in retired:
                    given_up(op, retired[verb])
            # list_changed_by: the plain list is a screen (`x-changed-by`) for a client that asks by patient, and says in `Covers` whose rows it has then (list_covers: in other words).
            if res.get("list_changed_by"):
                coll["get"]["x-changed-by"] = res["list_changed_by"]
                schemas[page]["properties"]["Covers"] = {"$ref": f"{COMMON}/schemas/Covers", "description": res.get("list_covers") or "The patients asked for (`PatNum`, `PatNums`); left out without them."}
            # get_changed_by: the plain get is a screen (`x-changed-by`) for a client that asks for a part of it (`op_query`), which each of its entries then names in `When`.
            if res.get("get_changed_by"):
                item["get"]["x-changed-by"] = res["get_changed_by"]
            # store: [create|update|delete]: the operation reads or writes the file store, which may be away (an action says `store: true`).
            for verb, op in (("create", coll.get("post")), ("update", item.get("put")), ("delete", item.get("delete"))):
                if op and verb in (res.get("store") or []):
                    op["responses"]["503"] = {"$ref": f"{COMMON}/responses/ServiceUnavailable"}
            # screens: {create|update|delete|save: [operationIds]} (save: of its `tree`): the screens the operation can answer with (`x-screens`; an action says `screens: [...]`).
            for verb, op in (("create", coll.get("post")), ("update", item.get("put")), ("delete", item.get("delete"))):
                if op and verb in (res.get("screens") or {}):
                    answers_with(op, res["screens"][verb])
            # more_events: [{Type, Description, Permission?}]: events of the resource beside created, updated and deleted that no single action emits;
            # who may read the resource hears them, unless Permission names others.
            for e in res.get("more_events") or []:
                events.append({"Type": e["Type"], "Resource": p, "Description": e["Description"], "Permission": e.get("Permission", perms.get("read", []))})
            # signal_header: [create|update|delete]: the answer names the signals the operation wrote in a header, where its body does not.
            for verb, op in (("create", coll.get("post")), ("update", item.get("put")), ("delete", item.get("delete"))):
                if op and verb in (res.get("signal_header") or []):
                    ok = op["responses"][{"create": "201", "update": "200", "delete": "204"}[verb]]
                    ok.setdefault("headers", {})["Openpms-Signal-Nums"] = {"$ref": f"{COMMON}/headers/SignalNums"}
            # answer_headers: {create|update|delete: {header: name in common.yaml's headers}}: what the answer says beside its body, or without one.
            for verb, op in (("create", coll.get("post")), ("update", item.get("put")), ("delete", item.get("delete"))):
                for header, shared in ((res.get("answer_headers") or {}).get(verb) or {}).items() if op else []:
                    ok = op["responses"][{"create": "201", "update": "200", "delete": "204"}[verb]]
                    ok.setdefault("headers", {})[header] = {"$ref": f"{COMMON}/headers/{shared}"}
            # op_query: {get|create|update|delete: [filter specs]}: optional query parameters of a generated operation (a caller's case, e.g. `Context`).
            for verb, op in (("get", item.get("get")), ("create", coll.get("post")), ("update", item.get("put")), ("delete", item.get("delete"))):
                for q in ((res.get("op_query") or {}).get(verb) or []) if op else []:
                    fp = filter_param(q, props)
                    if fp: op.setdefault("parameters", []).append(fp)
                    else: warnings.append(f"{p}: op_query {verb} {q} is not a field")
            # whole_list: {order: text, place: field, fields: {name: schema}, item_fields: {name: schema}, description: text}: a list the
            # program saves whole (docs/style.md, "Lists saved whole"): GET <path>/All and PUT <path>. `place` is the field an
            # item's place in the list sets, which is therefore not sent.
            whole = res.get("whole_list")
            if whole is not None:
                label, wl, item_name = res.get("label", plural), cls + "WholeList", cls + "ListItem"
                fields = {k: v for k, v in update["properties"].items() if k != whole.get("place")}
                schemas[item_name] = {"type": "object", "x-core": True, "required": list(fields),
                    "description": f"One of the {label} in `replace{plural}`: every field it writes, and its key, left out or `null` for a new one.",
                    "properties": {key: {"type": ["integer", "null"], "format": "int64", "description": "The row's key; left out or `null` for a new one."},
                                   **fields, **(whole.get("item_fields") or {})}}
                extra = whole.get("fields") or {}
                schemas[wl] = {"type": "object", "x-core": True, "required": ["Items", *extra], "description": f"All {label}, hidden ones too, {whole['order']}.",
                    "properties": {"Items": {"type": "array", "items": {"$ref": f"#/components/schemas/{cls}"}}, **extra}}
                schemas[wl + "Update"] = {"type": "object", "x-core": True, "required": ["Items"],
                    "description": f"The {label} as they are to be, {whole['order']}." + (" A field beside `Items` left out does not change." if extra else ""),
                    "properties": {"Items": {"type": "array", "items": {"$ref": f"#/components/schemas/{item_name}"}}, **extra}}
                w_since = str(whole.get("since", since))
                for verb in ("create", "update", "delete"):
                    saved_by.setdefault(cls, {}).setdefault(verb, []).append("replace" + plural)
                paths[f"{p}/All"] = {"get": {"operationId": opid("getAll" + plural), "summary": f"All {label} at once, with one ETag.", "tags": [tag], "x-since": w_since,
                    "x-permission": perms.get("read", []),
                    "description": f"Every one of the {label}, hidden ones too, {whole['order']}, unpaged; its `ETag` is what `replace{plural}` takes.",
                    "responses": responses("200", json_ok({"$ref": f"#/components/schemas/{wl}"}, "The whole list.", etag=True), *STD_READ)}}
                coll["put"] = {"operationId": opid("replace" + plural), "summary": f"Save the {label} as a whole.", "tags": [tag], "x-since": w_since,
                    "x-permission": perms.get("update", []),
                    "description": (whole.get("description", "").strip() + " " if whole.get("description") else "")
                        + (f"`{whole['place']}` is each item's place. " if whole.get("place") else "")
                        + "An item with its key is that row, one without is new, and a row left out is deleted. Everything is checked before the first write, and "
                          "an error names its item by place (`Items[3].Name`). A field sent as it is served is neither checked nor written. `409` `in_use` when a "
                          "row left out is in use. The answer is the list as stored, in the order sent. Should a save stop part-way, the list has changed: "
                          "the same request is then refused with `412`, and never adds a row twice.",
                    "parameters": [{"$ref": f"{COMMON}/parameters/IfMatch"}, {"$ref": f"{COMMON}/parameters/IdempotencyKey"}],
                    "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{wl}Update"}}}},
                    "responses": responses("200", json_ok({"$ref": f"#/components/schemas/{wl}"}, "The list as stored.", etag=True),
                                           ("400", "BadRequest"), *STD_READ, ("409", "Conflict"), ("412", "PreconditionFailed"), ("422", "UnprocessableEntity"))}
            # reorder: <field>: POST <path>/Reorder sets that field, a row's place in its list, on many rows at once (docs/style.md).
            place = res.get("reorder")
            if place:
                label = res.get("label", plural)
                paths[f"{p}/Reorder"] = {"post": {"operationId": opid("reorder" + plural), "summary": f"Move {label} in their list.", "tags": [tag], "x-since": since,
                    "x-permission": perms.get("update", []),
                    "description": f"Sets `{place}`, the place, of each row sent; the others keep theirs. Everything is checked before the first write, and an error names its item by "
                        f"place (`Items[3].{key}`). A row already at its place is not written. Emits the updated event for each row written.",
                    "parameters": [{"$ref": f"{COMMON}/parameters/IdempotencyKey"}],
                    "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "required": ["Items"], "properties": {
                        "Items": {"type": "array", "minItems": 1, "items": {"type": "object", "required": [key, place], "properties": {
                            key: {"type": "integer", "format": "int64", "description": "The row."},
                            place: {**{k: v for k, v in update["properties"][place].items() if k in ("type", "format")}, "minimum": 0, "description": "Its place, from 0."}}}}}}}}},
                    "responses": responses("204", {"description": "Moved."}, ("400", "BadRequest"), *STD_READ, ("422", "UnprocessableEntity"))}}
            # tree: {description, save, whole, children: [{as, table, parent, order, save, whole, children}]}: a row the program saves with the rows
            # below it (docs/style.md, "A record saved with its rows"): GET <path>/{key}/Whole and POST <path>/Save. Built after every resource is read.
            if res.get("tree") is not None:
                trees.append((res["tree"], cls, key, noun, p, tag, perms, res))
            if res.get("keyed_update") and "put" in item:  # its update takes an Idempotency-Key (style.md)
                item["put"]["parameters"].append({"$ref": f"{COMMON}/parameters/IdempotencyKey"})
            if coll: paths[p] = coll
            if item: paths[f"{p}/{{{key}}}"] = item
            for a in res.get("actions", []):
                if True in a or "on" in a:
                    warnings.append(f"{p} action {a['name']}: use scope: item|collection, not on:")
                on_item = a.get("scope", "item") == "item"
                ap = f"{p}/{{{key}}}" if on_item else p  # name "" (with an operationId): the resource path itself
                ap = f"{ap}/{a['name']}" if a["name"] else ap
                method = a.get("method", "POST").lower()
                op = {"operationId": opid(a.get("operationId") or (a["name"][0].lower() + a["name"][1:] + noun)),
                      "summary": a["summary"], "tags": [tag], "x-since": str(a.get("since", since)),
                      "x-permission": a.get("permission", perms.get("update", []))}
                if a.get("description"): op["description"] = a["description"]
                if a.get("retired"): given_up(op, a["retired"])
                if a.get("deprecated"): op["deprecated"] = True  # kept in v1 (additive only), not to be used by new clients
                if a.get("billing_write"):
                    op["x-billing-write"] = True
                    if isinstance(a["billing_write"], str):
                        op["x-billing-write-when"] = a["billing_write"]
                if a.get("event"):  # a specific event this action emits (style.md, Events)
                    emitted = next((e for e in events if e["Type"] == a["event"]), None)
                    if emitted is None:
                        emitted = {"Type": a["event"], "Resource": p, "Description": a["summary"],
                                   "Permission": res.get("event_permission", {}).get(a["event"], perms.get("read", []))}
                        events.append(emitted)
                    # event_description: one text for the event, whichever actions say it, also in place of the plain operations' own.
                    said = a.get("event_description")
                    if said and event_texts.setdefault(a["event"], said) != said:
                        warnings.append(f"error: {p}: the event {a['event']} has two texts: {said}")
                    emitted["Description"] = said or emitted["Description"]
                params = []
                if on_item:  # key_minimum: 0 where a query parameter names in its place what has no row yet
                    params.append({"name": key, "in": "path", "required": True, "schema": {"type": "integer", "format": "int64", "minimum": a.get("key_minimum", 1)}})
                for q in a.get("path_params", []):  # what the action's name has in braces beside the key (`Categories/{Category}`)
                    params.append({"name": q["name"], "in": "path", "required": True, "schema": q["schema"],
                                   **({"description": q["description"]} if q.get("description") else {})})
                for q in a.get("query", []):
                    fp = filter_param(q, props)
                    if fp: params.append(fp)
                if a.get("reads_only"):  # a POST that only reads, as what it is asked is personal (docs/style.md)
                    op["x-reads-only"] = True
                elif method == "post" or a.get("keyed"):  # keyed: a PUT that takes an Idempotency-Key (style.md)
                    params.append({"$ref": f"{COMMON}/parameters/IdempotencyKey"})
                if a.get("certificate_alone"):  # with a session, or without one by a registered client's certificate
                    op["security"] = [{"clientCertificate": [], "bearerToken": []}, {"clientCertificate": []}]
                if a.get("signer"):  # 1: another person's session may sign (Openpms-Signer); 2: a second one too; required: always sent; many: several of them (style.md)
                    op["x-signer"] = a["signer"]
                    params.append({"$ref": f"{COMMON}/parameters/Signer"} if a["signer"] in (1, 2) else
                                  {"name": "Openpms-Signer", "in": "header", "required": False, "schema": {"type": "string"},
                                   "description": "As the shared header of that name, for one person or more: `Bearer <access token>` of each, at most 10, separated by commas. Rows that name nobody are the first one's, unless the operation says otherwise; the signed-in user needs no place here."}
                                  if a["signer"] == "many" else
                                  {"name": "Openpms-Signer", "in": "header", "required": True, "schema": {"type": "string"},
                                   "description": "`Bearer <access token>` of the person who signs, as in the shared header of that name."})
                    if a["signer"] == 2:
                        params.append({"$ref": f"{COMMON}/parameters/Signer2"})
                if a.get("if_match") == "optional":  # one that also makes a new record, which has no ETag yet
                    params.append({"name": "If-Match", "in": "header", "required": False, "schema": {"type": "string"},
                                   "description": "The `ETag` the record was read with; required unless the request makes a new one. Refused with 412 if it has changed since."})
                elif isinstance(a.get("if_match"), str):  # one that may be sent without: the header's description
                    params.append({"name": "If-Match", "in": "header", "required": False, "schema": {"type": "string"}, "description": a["if_match"]})
                elif a.get("if_match"):  # an action that changes something read first: If-Match of the ETag it was read with (412 when it moved)
                    params.append({"$ref": f"{COMMON}/parameters/IfMatch"})
                if params: op["parameters"] = params
                req = schema_from(a.get("request"), cls, key)
                if a.get("multipart"):  # a file with its description: {part, types}: `request` is the JSON part of that name, `File` the bytes
                    op["requestBody"] = {"required": True, "content": {"multipart/form-data": {
                        "schema": {"type": "object", "required": [a["multipart"]["part"], "File"], "properties": {
                            a["multipart"]["part"]: req, "File": {"type": "string", "contentMediaType": "application/octet-stream"}}},
                        "encoding": {a["multipart"]["part"]: {"contentType": "application/json"}, "File": {"contentType": a["multipart"]["types"]}}}}}
                elif req is not None:
                    op["requestBody"] = {"required": not a.get("request_optional"), "content": {"application/json": {"schema": req}}}  # request_optional: the body may be left out
                elif method == "post":
                    op["x-no-body"] = True  # an action that needs nothing but its path
                resp = schema_from(a.get("response", "self"), cls, key)
                ok = ({"description": a.get("response_description", "Done.")} if resp is None
                      else json_ok(resp, a.get("response_description", "The result."), etag=bool(a.get("etag"))))
                if a.get("file"):  # the answer is a file's bytes, with its own media type
                    ok = {"description": a.get("response_description", "The file."), "headers": {"ETag": {"$ref": f"{COMMON}/headers/ETag"}},
                          "content": {"application/octet-stream": {"schema": {"type": "string", "contentMediaType": "application/octet-stream"}}}}
                errs = [("400", "BadRequest"), *STD_READ, ("404", "NotFound")] + ([("409", "Conflict"), ("422", "UnprocessableEntity")] if method in ("post", "put") else [])
                if a.get("reads_only"):
                    errs = [("400", "BadRequest"), *STD_READ, ("422", "UnprocessableEntity")]
                if a.get("if_match") or a.get("tells_changed"):  # tells_changed: no If-Match, but what the client saw stands in the body
                    errs.append(("412", "PreconditionFailed"))
                if a.get("created"):  # an action that makes a record answers as `create` does: 201 with its place
                    ok = {"description": "Created.", "headers": {"ETag": {"$ref": f"{COMMON}/headers/ETag"}, "Location": {"$ref": f"{COMMON}/headers/Location"}}, "content": ok["content"]}
                op["responses"] = responses("201" if a.get("created") else "204" if resp is None and not a.get("file") else "200", ok, *errs)
                if a.get("created") == "was_200":  # published with 200 first, and nothing published goes
                    op["responses"] = {"200": {"description": "As `201`, which is what the server answers. A client takes both.", "content": ok["content"]}, **op["responses"]}
                if a.get("file"):
                    op["parameters"].append({"name": "Range", "in": "header", "schema": {"type": "string", "examples": ["bytes=0-"]}, "description": "A part of the file, for a video."})
                    op["responses"]["206"] = {"description": "The part of the file asked for with `Range`.", "content": ok["content"]}
                if a.get("store"):  # it reads or writes the file store, which may be away
                    op["responses"]["503"] = {"$ref": f"{COMMON}/responses/ServiceUnavailable"}
                for status in a.get("refuses", []):  # a refusal that its method doesn't have by itself
                    op["responses"][str(status)] = {"$ref": f"{COMMON}/responses/" + {409: "Conflict", 422: "UnprocessableEntity", 503: "ServiceUnavailable"}[status]}
                if a.get("changed_by"):  # a screen: which events change it (docs/style.md, x-changed-by)
                    op["x-changed-by"] = a["changed_by"]
                if a.get("screens"):
                    answers_with(op, a["screens"])
                if ap in paths and method in paths[ap]:
                    warnings.append(f"duplicate {method} {ap}")
                paths.setdefault(ap, {})[method] = op
                if not composite:
                    table_of[ap] = tables[cls]["table"].lower()
            for s_name, s in (res.get("schemas") or {}).items():
                schemas[s_name] = dict(s, **{"x-core": True}) if isinstance(s, dict) and "$ref" not in s else s
                if not composite:
                    table_of[s_name] = tables[cls]["table"].lower()
    # read_as: what a field of an enum answers for a stored value that the enum doesn't have: `none` (null) or `text` (the stored
    # text, for an enum stored by its names). Filters and writes, made above, take the enum's values only.
    for res in (r for domain in catalog for r in domain["resources"]):
        for name, how in (res.get("read_as") or {}).items():
            fields = schemas[res["table"]]["properties"]
            desc = fields[name].get("description", "").strip(": ")
            sch = {"type": "string"} if how["as"] == "text" else {"anyOf": [fields[name].get("allOf", [fields[name]])[0], {"type": "null"}]}
            fields[name] = dict(sch, description=how["why"] if desc in ("", "Enum") else f"{desc}. {how['why']}")
    def level(node, cls, key, what):
        """The `<cls>Whole` and `<cls>Save` schemas of one level of a tree, and of the levels below it."""
        whole, save = dict(node.get("whole") or {}), dict(node.get("save") or {})
        for child in node.get("children", []):
            c = child["table"]
            ckey = schemas[c]["x-key"]
            level(child, c, ckey, f"One row of `{child['as']}`")
            deep = child.get("children") or child.get("whole")
            whole[child["as"]] = {"type": "array", "items": {"$ref": f"#/components/schemas/{c}" + ("Whole" if deep else "")}, "description": child.get("order", "Its rows.")}
            save[child["as"]] = {"type": "array", "maxItems": 1000, "items": {"$ref": f"#/components/schemas/{c}Save"},
                                 "description": "Every row it is to have: one with its key is that row, one without is new, and a row left out is deleted."}
        if whole:
            schemas[cls + "Whole"] = {"x-core": True, "description": f"{what}, with the rows below it.",
                                      "allOf": [{"$ref": f"#/components/schemas/{cls}"}, {"type": "object", "properties": whole}]}
        fields = {n: v for n, v in schemas[cls + "Update"]["properties"].items() if n not in (node.get("parent"), key) and n not in node.get("exclude", [])}
        schemas[cls + "Save"] = {"type": "object", "x-core": True, "description": f"{what} as it is to be. A field left out keeps its value; on a new row it takes the program's default.",
            "required": [ch["as"] for ch in node.get("children", [])] + node.get("required", []),
            "properties": {key: {"type": ["integer", "null"], "format": "int64", "description": "The row's key; left out, `null` or 0 for a new one."}, **fields, **save}}
        if not schemas[cls + "Save"]["required"]: del schemas[cls + "Save"]["required"]
    for node, cls, key, noun, p, tag, perms, res in trees:
        one = res.get("label_one", noun)
        level(node, cls, key, f"A {one}")
        since = str(node.get("since", res.get("since", "1.0")))
        for verb in ("update",) if node.get("no_new") else ("create", "update"):
            saved_by.setdefault(cls, {}).setdefault(verb, []).append("save" + noun)
        below = list(node.get("children", []))
        while below:  # a row left out is deleted
            child = below.pop()
            below += child.get("children", [])
            for verb in ("create", "update", "delete"):
                saved_by.setdefault(child["table"], {}).setdefault(verb, []).append("save" + noun)
        paths[f"{p}/{{{key}}}/Whole"] = {"get": {"operationId": opid(f"get{noun}Whole"), "summary": f"Get one {one} with its rows.", "tags": [tag], "x-since": since,
            "x-permission": perms.get("whole", perms.get("read", [])), "description": f"The {one} and every row it is saved with; its `ETag` is what `save{noun}` takes.",
            "parameters": [{"name": key, "in": "path", "required": True, "schema": {"type": "integer", "format": "int64", "minimum": 1}}],
            "responses": responses("200", json_ok({"$ref": f"#/components/schemas/{cls}Whole"}, "The record with its rows.", etag=True), *STD_READ, ("404", "NotFound"))}}
        gone = paths.get(f"{p}/{{{key}}}", {}).get("delete")
        if gone:
            gone["description"] = (gone.get("description", "").strip() + f" Its rows go with it. `If-Match` is the `ETag` of `get{noun}Whole` or of the {one} alone.").strip()
        answer = f"{cls}Whole"
        if node.get("answer"):  # what the save alone tells, beside the record as `Whole` shows it; no part of its `ETag`
            answer = f"{cls}Saved"
            schemas[answer] = {"x-core": True, "description": f"A {one} as stored, and what its save did.",
                               "allOf": [{"$ref": f"#/components/schemas/{cls}Whole"}, {"type": "object", "properties": dict(node["answer"])}]}
        paths[f"{p}/Save"] = {"post": {"operationId": opid(f"save{noun}"), "summary": f"Save a {one} with its rows.", "tags": [tag], "x-since": since,
            "x-permission": perms.get("update", perms.get("save", [])),
            "description": (node.get("description", "").strip() + " " if node.get("description") else "")
                + (f"`{key}` is required. `If-Match` is" if node.get("no_new") else f"`{key}` 0 or left out makes a new one; otherwise `If-Match` is")  # no_new: another operation makes one
                + f" the `ETag` of `get{noun}Whole`, or of the last save. Everything is checked before the first write, "
                  "and an error names its row by place (`Items[3].Name`). A field sent as it is served is neither checked nor written. The answer is the record as stored. Should a save "
                  "stop part-way, the record has changed: the same request is then refused with `412`.",
            "parameters": [{"$ref": f"{COMMON}/parameters/IdempotencyKey"},
                           {"name": "If-Match", "in": "header", "required": False, "schema": {"type": "string"},
                            "description": f"The `ETag` of the record with its rows as last read; required unless `{key}` is 0 or left out. The save is refused with 412 if it has changed since."}],
            "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{cls}Save"}}}},
            "responses": responses("200", json_ok({"$ref": f"#/components/schemas/{answer}"}, "The record as stored.", etag=True),
                                   ("400", "BadRequest"), *STD_READ, ("404", "NotFound"), ("409", "Conflict"), ("412", "PreconditionFailed"), ("422", "UnprocessableEntity"))}}
        if "save" in (res.get("screens") or {}):
            answers_with(paths[f"{p}/Save"]["post"], res["screens"]["save"])
    for e in sorted(used_enums):
        if e == "__Interval":
            schemas["Interval"] = {"type": "object", "x-core": True, "description": "A length of time in years, months, weeks and days, as a recall interval is.",
                                   "properties": {k: {"type": "integer", "minimum": 0} for k in ("Years", "Months", "Weeks", "Days")}}
            continue
        schemas[e] = enum_schema(e, enums[e])
    limit_requests(paths, schemas, table_of)
    for cls, by in saved_by.items():
        schemas[cls]["x-saved-by"] = {verb: sorted(set(by[verb])) for verb in ("create", "update", "delete") if verb in by}
    for item in paths.values():
        for op in item.values():
            for p in op.get("parameters", []) if isinstance(op, dict) else []:
                if p.get("in") == "query" and personal.is_personal(op["operationId"], p):
                    p["x-personal"] = True
    return paths, schemas, tags, warnings, events

def grantable(opms):
    """The permissions the program's Security window can grant: the nodes of its tree."""
    src = open(os.path.join(opms, "OpenPmsDental", "User Controls", "UserControlSecurityTree.cs"), encoding="utf-8-sig").read()
    return sorted({*re.findall(r"SetNode\(\s*EnumPermType\.(\w+)", src), *AHEAD_GRANTABLE})

def warn_if_behind(opms):
    """GitHub's check reads the program's main. A checkout that differs from it makes files that the check calls stale."""
    parts = ["OpenPmsDentalBusiness", "CodeBase", "OpenPmsDental/User Controls"]
    if subprocess.run(["git", "-C", opms, "diff", "--quiet", "HEAD", "origin/main", "--", *parts], stderr=subprocess.DEVNULL).returncode == 1:
        print(f"warning: {opms} isn't the program's main, which GitHub's check reads: update it, or name a copy of main with --opms")

# Said of a record whatever its operations are: who may do one that it hasn't got, and what it is called.
SAID_AHEAD = re.compile(r" permissions (list|get|read|create|update|delete|save|whole)(: \w+)?$| (label|label_one)$")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--opms", default=os.path.join(os.path.dirname(ROOT), "OpenPMS-Dental"))
    ap.add_argument("--catalog", nargs="*", help="catalog files (default: tools/catalog/*.yaml)")
    ap.add_argument("--out", default=os.path.join(ROOT, "openapi", "core.gen.yaml"))
    args = ap.parse_args()
    if not os.path.isdir(os.path.join(args.opms, "OpenPmsDentalBusiness")):
        sys.exit(f"Open PMS - Dental source not found at {args.opms} (use --opms)")
    warn_if_behind(args.opms)
    tables, enums = read_tables(args.opms), read_enums(args.opms)
    write_keys(args.opms)
    read_keys()
    TABLE_CLASSES.update(tables)
    catalog = []
    for path in args.catalog or sorted(f for f in glob.glob(os.path.join(HERE, "catalog", "*.yaml")) if not os.path.basename(f).startswith("_")):
        try:
            catalog.extend(yaml.safe_load(open(path))["domains"])
            limit_columns(catalog)
        except Exception as exc:
            print(f"error: {path}: {exc}"); return 1
    if args.out == ap.get_default("out"):
        with open(os.path.join(HERE, "grantable.txt"), "w") as fh:
            fh.write("# GENERATED by tools/gen_core.py from the program's Security window: the permissions an administrator can grant.\n")
            fh.write("\n".join(grantable(args.opms)) + "\n")
    catalog = told(catalog)
    paths, schemas, tags, warnings, events = build(catalog, tables, enums)
    out = {"x-generated": "by tools/gen_core.py from tools/catalog/ and the Open PMS - Dental table classes; do not edit",
           "x-tags": tags, "x-events": events, "paths": dict(sorted(paths.items())), "components": {"schemas": dict(sorted(schemas.items()))}}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as fh:
        fh.write("# GENERATED by tools/gen_core.py. Do not edit: change tools/catalog/ and regenerate.\n")
        yaml.safe_dump(out, fh, sort_keys=False, allow_unicode=True, width=120)
    left = [u for u in unused(catalog) if not SAID_AHEAD.search(u)]
    n_res = sum(len(d["resources"]) for d in catalog)
    print(f"{n_res} resources, {len(paths)} paths, {len(schemas)} schemas; {len(tables)} tables and {len(enums)} enums read")
    warnings.extend(f"error: the catalog says it and nothing uses it: {u}" for u in left)
    for w in warnings:
        print(w if w.startswith("error") else f"warning: {w}")
    return 1 if any(w.startswith(("duplicate", "error")) or "not found" in w for w in warnings) else 0

if __name__ == "__main__":
    sys.exit(main())
