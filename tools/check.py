#!/usr/bin/env python3
"""Check dist/openapi.yaml against OpenAPI 3.1's structure and the rules in docs/style.md.

Run tools/bundle.py first. Exit status 1 on any error; warnings do not fail.
"""
import argparse, os, re, sys
import yaml

import bundle, personal, preferences

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
METHODS = ("get", "put", "post", "delete", "patch")
PART_PREFIXES = ("System", "Auth", "Audit", "Scheduling", "Forms", "PatientMe", "Frontdesk", "Comm",
                 "Clearinghouse", "Workflow", "Speech", "Payments", "Analytics", "Report", "Reference")
STANDARD_LOWER = {"Problem", "FieldError"}  # RFC 9457 member names stay lowercase
FORBIDDEN_FIELD = re.compile(r"^(Password|PasswordHash|.*PassHash|.*PrivateKey|ApiKey|APIKeyHash|XChargeToken|PayConnectToken|PaySimpleToken)$", re.I)
# Members that are never logged or shown by a client, in a request or an answer: x-secret (docs/style.md).
SECRET_FIELD = re.compile(r"^(.*Password|.*Secret|.*Token|ApiKey|AuthKey|ClientKey|ClinicKey|SubscriptionKey|Pin)$")
# The only answers that carry a credential (docs/decisions.md, 2026-12-24 to 2026-12-30): the schema, its field, and
# the one operation that may answer it. Nothing else may refer to that schema. Where two operations answer it inside a schema of
# their own (2026-12-29), these schemas are named, and the text of the member says that no other answer has it.
SHOWN_CREDENTIALS = (
    ("SupplierPassword", "Password", "showSupplierPassword"),
    ("ErxCredentials", "Password", "showErxCredentials"),
    ("XChargeToken", "Token", "showCreditCardXChargeToken"),
    ("ProgramLinkCredentials", "Password", "showProgramLinkCredentials"),
    ("ProgramLinkCredentials", "ApiKey", "showProgramLinkCredentials"),
    ("ProgramLinkCredentials", "CardToken", "showProgramLinkCredentials"),
    ("ProgramLinkToken", "Token", "getProgramLinkToken"),
    ("LegacySignIn", "Password", ("LegacyClaimSend", "LegacyRequest")),
)
PASCAL = re.compile(r"^[A-Z][A-Za-z0-9]*$")
COLUMN = re.compile(r"^[A-Z][A-Za-z0-9_]*$")  # core fields keep their database column names
CAMEL = re.compile(r"^[a-z][A-Za-z0-9]*$")

# Granted to an implementation's own service accounts, never to staff in the Security window.
SERVICE_PERMISSIONS = {"PatientPortal"}
# Granted in another of the program's windows than the Security window (FormDashboardWidgetSetup, one per widget).
GRANTED_ELSEWHERE = {"DashboardWidget"}

def names_in(path):
    """The names of a list file: one a line, `#` starts a comment."""
    with open(os.path.join(ROOT, "tools", path), encoding="utf-8") as fh:
        return {l.split("#")[0].strip() for l in fh} - {""}

def resolve(doc, ref):
    if not ref.startswith("#/"):
        return None
    node = doc
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node

def walk(node, fn, where=""):
    if isinstance(node, dict):
        fn(node, where)
        for k, v in node.items():
            walk(v, fn, f"{where}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, fn, f"{where}/{i}")

def fields_of(doc, schema):
    """The names of a schema's properties, those of the schemas it is made of included."""
    if "$ref" in schema:
        schema = resolve(doc, schema["$ref"]) or {}
    names = set(schema.get("properties") or {})
    for part in schema.get("allOf") or []:
        names |= fields_of(doc, part)
    return names

def member_of(doc, schema, name):
    """The schema of a property, wherever it stands among the schemas that this one is made of; None when there is none."""
    if "$ref" in schema:
        schema = resolve(doc, schema["$ref"]) or {}
    if name in (schema.get("properties") or {}):
        found = schema["properties"][name]
        if len(found.get("allOf") or []) == 1:  # a reference with words of its own
            found = found["allOf"][0]
        return resolve(doc, found["$ref"]) if "$ref" in found else found
    return next(filter(None, (member_of(doc, part, name) for part in schema.get("allOf") or [])), None)

# Preferences of the practice's database that the program's own list does not have, as only a service writes them.
WRITTEN_ELSEWHERE = {"FamilyBalancerDateLastRun", "OpenDentalServiceHeartbeat", "RecurringChargesAutomatedLastDateTime", "SignalLastClearedDate"}

# Old credentials that the list of preferences has all the same, said as 1 or 0 and never as stored: its `Rows` names them.
ONLY_WHETHER = {"DistributorKey"}

def check_lists(doc, op, w, E):
    """`x-lists` of getReferenceData: each list's row, fields, order and events exist, and every signed-in user hears its events."""
    schemas = doc["components"]["schemas"]
    events = {e["Type"]: e.get("Permission") or [] for e in doc.get("x-events", [])}
    names = [l.get("Name") for l in op["x-lists"]]
    known = schemas.get("ReferenceListName", {}).get("enum", [])
    rows, rules = preferences.read()
    prefs = {r["PrefName"] for r in rows}
    credentials = {r["PrefName"] for r in rows if r["Type"] == "secret"} | set(rules["old_credentials"])
    if names != known:
        E(f"{w}: x-lists and ReferenceListName differ: {sorted(set(map(str, names)) ^ set(map(str, known))) or 'their order'}")
    for l in op["x-lists"]:
        at = f"{w}: list {l.get('Name')}"
        extra = set(l) - {"Name", "Row", "Order", "Without", "Fields", "PerUser", "Rows", "WithoutRows", "OnlyRows", "Events"}
        if extra: E(f"{at}: unknown {sorted(extra)}")
        if l.get("Row") not in schemas:
            E(f"{at}: no schema {l.get('Row')}"); continue
        fields = fields_of(doc, schemas[l["Row"]])
        if "Without" in l and "Fields" in l: E(f"{at}: Without or Fields, not both")
        for f in [*l.get("Without", []), *l.get("Fields", []), *(o.removesuffix(" DESC") for o in l.get("Order", []))]:
            if f not in fields: E(f"{at}: {l['Row']} has no field {f}")
        if "SSN" in fields and "SSN" not in l.get("Without", []): E(f"{at}: answers SSN")
        gone = l.get("WithoutRows", [])
        if gone != sorted(set(gone)): E(f"{at}: WithoutRows is not in order, or names a row twice")
        if only := l.get("OnlyRows"):
            if only != sorted(set(only)): E(f"{at}: OnlyRows is not in order, or names a row twice")
            if strange := sorted(set(only) & credentials | set(only) - prefs - WRITTEN_ELSEWHERE): E(f"{at}: OnlyRows names a credential or no preference: {strange}")
            both = [o["Name"] for o in op["x-lists"] if o is not l and o["Row"] == l["Row"] and not set(only) <= set(o.get("WithoutRows", []))]
            if both: E(f"{at}: its rows are in {both} too")
        elif l["Row"] in ("Pref", "ClinicPref"):
            whether = ONLY_WHETHER if l["Name"] == "Prefs" else set()
            if unsaid := sorted(n for n in whether if n in gone or f"`{n}`" not in l.get("Rows", "")): E(f"{at}: Rows doesn't say how these are answered, or WithoutRows has them: {unsaid}")
            if missing := sorted(credentials - set(gone) - whether): E(f"{at}: WithoutRows lacks credentials: {missing}")
            if strange := sorted(set(gone) - credentials - prefs - WRITTEN_ELSEWHERE): E(f"{at}: WithoutRows names no preference: {strange}")
        for t in l.get("Events") or [None]:
            hit = [e for e in events if t and (e == t or t.endswith(".*") and e.startswith(t[:-1]))]
            if not hit: E(f"{at}: no event {t}")
            for e in hit:
                if events[e]: E(f"{at}: event {e} is not for everybody who may have the list")

CHANGED_BY = {"PatNum", "Day", "ClinicNum", "TaskListNum", "EmailAddressNum", "UserNum", "Key", "All"}
UNHEARD = "system.screens_changed"  # what a caller gets in place of an event that changes a screen of theirs and needs a permission they lack
CHANGED_ALSO = {"Date", "Clock", "Rights", "NewRows", "Preferences"}

def check_changed_by(doc, op, m, w, params, E):
    """`x-changed-by` of a screen: the event types and preferences exist, and the client has what each event is compared with."""
    c = op["x-changed-by"]
    if m != "get" and not op.get("x-reads-only"): E(f"{w}: x-changed-by is for a GET, or for a POST with x-reads-only")
    if op.get("x-as-of") == "none": E(f"{w}: x-changed-by and x-as-of: none exclude each other")
    if not isinstance(c, dict) or "Events" not in c or set(c) - {"Events", "Also", "Preferences"}:
        E(f"{w}: x-changed-by has Events, and may have Also and Preferences"); return
    known, seen = {e["Type"]: e.get("Permission") or [] for e in doc.get("x-events", [])}, set()
    unheard = set()  # types that somebody who may read the screen is not sent: any one of the permissions suffices, for both
    answer = op.get("responses", {}).get("200", {}).get("content", {}).get("application/json", {}).get("schema", {})
    fields = fields_of(doc, answer)
    asked = fields_of(doc, op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {}))
    names = {p["name"] for p in params}
    told = member_of(doc, answer, "Parts")  # what the answer says it has, where the server and not the request chooses
    if told and "Parts" not in names:
        row = told.get("items", {})
        parts = set((resolve(doc, row["$ref"]) if "$ref" in row else row).get("enum", []))
    else:
        parts = set()
    always = {(t, e.get("By")) for e in c["Events"] if isinstance(e, dict) and "When" not in e for t in e.get("Types") or []}
    for e in c["Events"]:
        if not isinstance(e, dict) or set(e) - {"When", "With"} != {"Types", "By"} or e["By"] not in CHANGED_BY or not e["Types"]:
            E(f"{w}: x-changed-by: each of Events has Types and By ({', '.join(sorted(CHANGED_BY))}), and may have When and With"); continue
        if "With" in e:
            of = next((p for p in params if p["name"] == e["With"] and p["in"] == "query"), {})
            if of.get("schema", {}).get("type") != "array": E(f"{w}: x-changed-by: With names {e['With']}, no query parameter that takes several numbers")
        if "When" in e:
            if not isinstance(e["When"], list) or not e["When"]: E(f"{w}: x-changed-by: When is a list of names"); continue
            for n in e["When"]:
                if n not in {p["name"] for p in params if p["in"] == "query" and not p.get("required")} | set(c.get("Preferences", [])) | parts:
                    E(f"{w}: x-changed-by: When names {n}, neither an optional query parameter nor one of Preferences nor one of the answer's Parts")
        for t in e["Types"]:
            if (t, e["By"]) in seen: E(f"{w}: x-changed-by names {t} twice for {e['By']}")
            if (t, "All") in always and (e["By"] != "All" or "When" in e): E(f"{w}: x-changed-by: {t} for All needs no other line")
            seen.add((t, e["By"]))
            hit = [k for k in known if k == t or t.endswith(".*") and k.startswith(t[:-1])]
            if not hit: E(f"{w}: x-changed-by: no event {t}")
            if any(known[k] and not set(op.get("x-permission") or ["(everybody)"]) <= set(known[k]) for k in hit): unheard.add(t)
        if e["By"] == "PatNum" and "Covers" not in fields and "PatNum" not in names: E(f"{w}: x-changed-by PatNum: the answer has no Covers")
        if e["By"] == "ClinicNum" and not names & {"ClinicNum", "ClinicNums"}: E(f"{w}: x-changed-by ClinicNum: the operation takes no clinic")
        if e["By"] == "TaskListNum" and "TaskListNums" not in fields and "TaskListNum" not in names: E(f"{w}: x-changed-by TaskListNum: neither the operation nor its answer says the lists")
        if e["By"] == "EmailAddressNum" and "EmailAddressNum" not in names | set(asked): E(f"{w}: x-changed-by EmailAddressNum: the operation takes no mailbox")
        if e["By"] == "Key" and not any(p["in"] == "path" for p in params): E(f"{w}: x-changed-by Key: the operation is not about one record")
        if e["By"] == "Day" and not any(p.get("schema", {}).get("format") == "date" for p in params): E(f"{w}: x-changed-by Day: the operation takes no date")
    if covers := member_of(doc, answer, "Covers"):  # published as a list in one operation, which keeps it
        shape = "array" if op["operationId"] == "getFamilyModule" else "object"
        if covers.get("type") != shape or shape == "object" and "PatNums" not in covers.get("properties", {}): E(f"{w}: Covers is the schema Covers of common.yaml")
    general = {by for t, by in seen if t == UNHEARD}
    if unheard and not general: E(f"{w}: x-changed-by: not everybody who may read it hears {sorted(unheard)}: add {UNHEARD}")
    if general and not unheard: E(f"{w}: x-changed-by: {UNHEARD} stands for no type here")
    also, prefs = c.get("Also", []), c.get("Preferences", [])
    if strange := set(also) - CHANGED_ALSO: E(f"{w}: x-changed-by: Also has {sorted(strange)}")
    if "NewRows" in also and not {"Items", "Covers"} <= set(fields): E(f"{w}: x-changed-by: NewRows is for a list, with Items and Covers")
    if ("Preferences" in also) != bool(prefs): E(f"{w}: x-changed-by: Preferences in Also, and the list of their names, go together")
    listed = {r["PrefName"] for r in preferences.read()[0]}
    if strange := sorted(set(prefs) - listed): E(f"{w}: x-changed-by names no preference: {strange}")

def check_named_by_post(doc, s, op, w, E):
    """A read by POST in `x-screens`: each member of its body can stand in the header `Openpms-Screen`, or is personal and says so."""
    body = op["requestBody"]["content"]["application/json"]["schema"]
    body = resolve(doc, body["$ref"]) if "$ref" in body else body
    of = lambda x: resolve(doc, x["$ref"]) if "$ref" in x else x
    kinds = lambda x: {x.get("type")} if isinstance(x.get("type"), str) else set(x.get("type") or [])
    if body.get("type") != "object" or "allOf" in body: E(f"{w}: x-screens names {s}, whose body is no plain object")
    for name, member in (body.get("properties") or {}).items():
        member = of(member)
        one = of(member["items"]) if "array" in kinds(member) else member
        if member.get("x-personal"):
            if name in body.get("required", []): E(f"{w}: x-screens names {s}, which can't be asked without the personal {name}")
        elif not kinds(one) & {"string", "integer", "boolean"}: E(f"{w}: x-screens names {s}: {name} can't stand in a header")
        elif "string" in kinds(one) and "enum" not in one and one.get("format") != "date": E(f"{w}: x-screens names {s}: {name} is a free text: x-personal")

def check_screens(doc, op, m, w, names, gets, by_post, E):
    """`x-screens` of a save: the GETs exist, the header is taken, and there is an answer that can hold the screen."""
    screens, responses = op["x-screens"], op.get("responses", {})
    if m == "get": E(f"{w}: x-screens is for a save")
    if not isinstance(screens, list) or not screens or len(set(screens)) != len(screens):
        E(f"{w}: x-screens is a list of operationIds, each once"); return
    for s in screens:
        if s in by_post: check_named_by_post(doc, s, by_post[s], w, E)
        elif s not in gets: E(f"{w}: x-screens names {s}, which is no GET and no POST with x-reads-only")
    if ("header", "Openpms-Screen") not in names: E(f"{w}: x-screens without the parameter Openpms-Screen")
    if "422" not in responses: E(f"{w}: x-screens without a 422 (screen_not_offered)")
    if op.get("x-as-of") == "none": E(f"{w}: x-screens and x-as-of: none exclude each other")
    if "204" in responses and "200" not in responses: E(f"{w}: x-screens on a 204 needs a 200 for the screen")
    for code in ("200", "201"):
        r = responses.get(code)
        if r is None: continue
        r = resolve(doc, r["$ref"]) if "$ref" in r else r
        s = ((r or {}).get("content") or {}).get("application/json", {}).get("schema", {})
        s = resolve(doc, s["$ref"]) if "$ref" in s else s
        if not s or s.get("type") != "object" and "allOf" not in s: E(f"{w}: x-screens needs an answer that is an object ({code})")

def check_simple(doc, op, m, p, w, params, E):
    """A simple operation keeps to what docs/simple-operations.md says once for all of them."""
    verb, names = op["x-simple"], {(q.get("in"), q.get("name")) for q in params}
    shapes = {"list": ("get", 0), "create": ("post", 0), "get": ("get", 1), "update": ("put", 1), "delete": ("delete", 1)}
    if verb not in shapes: return E(f"{w}: x-simple {verb}, not one of {', '.join(shapes)}")
    if (m, p.count("{")) != shapes[verb] or p.count("/") != 1 + shapes[verb][1] or not op["operationId"].startswith(verb): E(f"{w}: x-simple {verb} on another shape")
    answer = op["responses"].get({"create": "201", "delete": "204"}.get(verb, "200"))
    if answer is None: return E(f"{w}: x-simple {verb} without its answer")
    if verb == "list":
        if not {("query", "Offset"), ("query", "Limit")} <= names: E(f"{w}: a simple list takes Offset and Limit")
        if not {"Items", "Next", "ServerDateTime"} <= members(doc, answer): E(f"{w}: a simple list answers Items, Next and ServerDateTime")
    elif verb != "delete" and "ETag" not in answer.get("headers", {}): E(f"{w}: a simple {verb} answers an ETag")
    if verb == "create" and "Location" not in answer.get("headers", {}): E(f"{w}: a simple create answers a Location")

def members(doc, answer):
    """The names of the members of an answer's object."""
    parts, names = [answer.get("content", {}).get("application/json", {}).get("schema", {})], set()
    while parts:
        s = parts.pop()
        s = resolve(doc, s["$ref"]) if "$ref" in s else s
        names |= set(s.get("properties", {}))
        parts += s.get("allOf", [])
    return names

def check_taken_out(doc, op_ids, E):
    """An operation that was taken out (tools/taken-out.tsv) doesn't come back under its name, and no text sends a reader to it."""
    gone = {}
    with open(os.path.join(ROOT, "tools", "taken-out.tsv"), encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("#") or not line.strip(): continue
            name, method, path, why, instead = line.rstrip("\n").split("\t")
            if name in gone: E(f"tools/taken-out.tsv: {name} stands twice")
            if why not in ("never served", "planned", "unused") or why != "unused" and (why == "never served") != bool(instead): E(f"tools/taken-out.tsv: {name} needs `never served` with what does it instead, `planned`, or `unused`")
            gone[name] = f"{method} {path}"
            for other in re.findall(r"\b[a-z]+[A-Z]\w*", instead):
                if other not in op_ids: E(f"tools/taken-out.tsv: {name} names {other}, which is no operation")
    for name in sorted(set(gone) & set(op_ids)): E(f"{name} was taken out (tools/taken-out.tsv): a new operation gets a name of its own")
    names = re.compile(r"\b(" + "|".join(map(re.escape, gone)) + r")\b")
    def chk(node, where):
        for k, v in node.items():
            if k in ("description", "summary", "Description") and isinstance(v, str):
                for name in sorted(set(names.findall(v))): E(f"{where}: names {name}, which was taken out (tools/taken-out.tsv)")
    walk(doc, chk)

def check_subjects(doc, tags, E):
    """Each tag stands in exactly one subject (`x-tagGroups`), as the reference is ordered by them."""
    placed = [t for g in doc.get("x-tagGroups", []) for t in g["tags"]]
    for t in sorted(set(placed) - tags): E(f"openapi/openapi.yaml: x-tagGroups has {t}, which is no tag")
    for t in sorted(tags):
        if placed.count(t) != 1: E(f"openapi/openapi.yaml: tag {t} stands in {placed.count(t) or 'no'} subject{'s' if placed.count(t) > 1 else ''} of x-tagGroups, not in one")

def check_saved_by(doc, E):
    """The saves a table's rows are better written with (`x-saved-by`) are there, write, and are served."""
    ops = {op["operationId"]: (m, op) for item in doc["paths"].values() for m, op in item.items() if m in METHODS and "operationId" in op}
    for name, s in doc["components"]["schemas"].items():
        for verb, saves in s.get("x-saved-by", {}).items():
            if verb not in ("create", "update", "delete"): E(f"schema {name}: x-saved-by has {verb}")
            for o in saves:
                m, op = ops.get(o, (None, {}))
                if m not in ("post", "put") or op.get("x-reads-only") or op.get("x-simple"): E(f"schema {name}: x-saved-by names {o}, which is no save")
                elif op.get("deprecated"): E(f"schema {name}: x-saved-by names {o}, which is deprecated")

def check_reads_only(op, m, w, names, E):
    """`x-reads-only`: a POST that only reads. It has nothing that belongs to a save, and says what it is by this mark alone."""
    if op["x-reads-only"] is not True or m != "post": E(f"{w}: x-reads-only is true, on a POST")
    for h in ("Idempotency-Key", "If-Match", "Openpms-Screen", "Openpms-Signer"):
        if ("header", h) in names: E(f"{w}: x-reads-only, but takes {h}")
    for x in ("x-no-idempotency", "x-no-body", "x-billing-write", "x-screens", "x-signer"):
        if x in op: E(f"{w}: x-reads-only and {x} exclude each other")
    if "requestBody" not in op: E(f"{w}: x-reads-only without a body: a GET does it")
    if set(op.get("responses", {})) & {"201", "202", "204", "409", "412"} or "200" not in op.get("responses", {}):
        E(f"{w}: x-reads-only answers 200, and nothing that a save answers")

def check_reports(doc, reports, anyone, grantable, E):
    """The catalogue of reports (`x-reports`, one file each in openapi/reports)."""
    schemas = doc["components"]["schemas"]
    def fits(value, schema, at):
        """As far as the catalogue needs it: the members, their types and the words of an enum."""
        s = resolve(doc, schema["$ref"]) if "$ref" in schema else schema
        kinds = s.get("type"); kinds = kinds if isinstance(kinds, list) else [kinds]
        is_kind = {"string": isinstance(value, str), "boolean": isinstance(value, bool), "array": isinstance(value, list),
                   "object": isinstance(value, dict), "null": value is None, None: True}
        if not any(is_kind[k] for k in kinds): return E(f"{at}: {value!r} is not {' or '.join(map(str, kinds))}")
        if "enum" in s and value not in s["enum"]: E(f"{at}: {value!r} is none of {', '.join(map(str, s['enum']))}")
        if isinstance(value, list) and "items" in s:
            for i, x in enumerate(value): fits(x, s["items"], f"{at}[{i}]")
        if isinstance(value, dict) and "properties" in s:
            for k in set(value) ^ set(s["properties"]): E(f"{at}: {k} is {'unknown' if k in value else 'missing'}")
            for k, x in value.items():
                if k in s["properties"]: fits(x, s["properties"][k], f"{at}.{k}")
    def once(names, at):
        for n in sorted({n for n in names if names.count(n) > 1}, key=str): E(f"{at}: {n} stands twice")
        for n in names:
            if not re.match(r"^[A-Z][A-Za-z0-9]*$", str(n)): E(f"{at}: {n} is not PascalCase")
    for r in reports:
        at = f"report {r['Report']}"
        fits(r, schemas["ReportDefinition"], at)
        for p in r["Permissions"] + [r["AllProviders"]] * bool(r["AllProviders"]):
            if p not in grantable: E(f"{at}: nobody can be granted {p}")
        if not r["Permissions"] or not set(r["Permissions"]) & set(anyone): E(f"{at}: Permissions has none of the catalogue's x-permission")
        if r["Entries"] and "Reports" not in r["Permissions"]: E(f"{at}: Entries are for the permission Reports")
        once([e["InternalName"] for e in r["Entries"]], f"{at}: Entries")
        if r["AllProviders"] and not any(f["Name"] == "ProvNums" for f in r["Fields"]): E(f"{at}: AllProviders without the field ProvNums")
        once([f["Name"] for f in r["Fields"]], f"{at}: Fields"); once([o["Name"] for o in r["Options"]], f"{at}: Options")
        once([t["Key"] for t in r["Tables"]], f"{at}: Tables"); once([t["Key"] for t in r["Totals"]], f"{at}: Totals"); once([n["Code"] for n in r["Notes"]], f"{at}: Notes")
        for o in r["Options"]:
            w = f"{at}: {o['Name']}"
            if (o["Kind"] in ("Choice", "Choices")) != bool(o["Values"]): E(f"{w}: Values are for a Choice or Choices, and these have them")
            if (o["Kind"] == "Conditions") != bool(o["Conditions"]): E(f"{w}: Conditions are for that kind, and it has them")
            if (o["Kind"] in ("Definition", "Definitions")) != bool(o["Category"]): E(f"{w}: Category is for definitions, and they have one")
            if o["Kind"] == "Choice" and o["Default"] not in (o["Values"] or []): E(f"{w}: the default is none of its values")
            if o["Kind"] == "Choices":
                if o["Default"] and not set(o["Default"]) <= set(o["Values"]): E(f"{w}: the default is none of its values")
                once(o["Values"], w)
            once([c["Field"] for c in o["Conditions"] or []], w)
            for c in o["Conditions"] or []:
                if (c["Kind"] == "Choice") != bool(c["Values"]) or (c["Kind"] == "Definition") != bool(c["Category"]): E(f"{w}: {c['Field']}: Values are for a Choice, Category for a Definition")
            if o["Kind"] == "YesNo" and isinstance(o["Default"], bool) == bool(o["DefaultPreference"]): E(f"{w}: true, false or a DefaultPreference")
            if o["MayBeEmpty"] and o["Kind"] not in ("Definitions", "Users"): E(f"{w}: MayBeEmpty is for a list")
        summed = {}
        for t in r["Tables"]:
            w, columns = f"{at}: {t['Key']}", [c["Key"] for c in t["Columns"]]
            once(columns, w)
            for c in t["Columns"]:
                if c["IsSum"] and (c["Kind"] not in ("Money", "Number", "Count") or c["IsList"]): E(f"{w}.{c['Key']}: no sum of {c['Kind']}")
                if c["IsSum"]: summed[f"{t['Key']}.{c['Key']}"] = c["Kind"]
            if t["GroupBy"] and (t["GroupBy"] not in columns or [o for o in t["Order"] if o in columns][:1] != [t["GroupBy"]]): E(f"{w}: it is grouped by a column, and that is the first of its order")
            for o in (o.removeprefix("-") for o in t["Order"]):
                if o not in columns + ["LastName", "FirstName", "CategoryOrder", "ProviderAbbr", "ProviderOrder", "ClinicName", "ClinicOrder", "AccountOrder", "Birthday"]: E(f"{w}: the order names {o}, which is no column")
            if not t["Order"]: E(f"{w}: no order")
            if not any(c["Key"] == (t["Order"] or [None])[-1] or c["Key"] in t["Order"] and c["Kind"] in REPORT_KEYS for c in t["Columns"]): E(f"{w}: the order has no key")
        for t in r["Totals"]:
            for o in t["Of"] + t["Less"]:
                if summed.get(o) != t["Kind"]: E(f"{at}: {t['Key']} adds or takes off {o}, which is no column of {t['Kind']} with a sum")

REPORT_KEYS = {"Patient", "Claim", "Procedure", "Appointment", "PayPlan", "ClaimPayment", "Payment"}

COMPARES = {"Equals", "In", "From", "To", "Before", "After", "StartsWith", "Contains", "IsSet", "IsNotSet"}

def check_filters(doc, op, w, E, slow):
    """The filters of a list that say what they compare (`x-filter`, on every list tools/gen_core.py makes); one that no index serves is
    added to `slow`."""
    params = [resolve(doc, p["$ref"]) if "$ref" in p else p for p in op.get("parameters", [])]
    if not any("x-filter" in p for p in params): return
    answer = resolve(doc, op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"])
    fields = resolve(doc, answer["properties"]["Items"]["items"]["$ref"])["properties"]
    for p in params:
        f, at = p.get("x-filter"), f"{w}: filter {p.get('name')}"
        if p.get("in") != "query" or p["name"] in ("Offset", "Limit", "Parts") or f == "Special": continue
        if not isinstance(f, dict) or set(f) != {"Column", "Compare", "Key"}:
            E(f"{at}: x-filter is Special, or Column, Compare and Key (tools/filters.tsv)"); continue
        if f["Compare"] not in COMPARES: E(f"{at}: compares {f['Compare']}")
        if f["Column"] not in fields: E(f"{at}: the row has no field {f['Column']}")
        kind, form = p["schema"].get("type"), p["schema"].get("format", "")
        if (f["Compare"] == "In") != (kind == "array"): E(f"{at}: In is for several values, and several values are In")
        if f["Compare"] in ("IsSet", "IsNotSet") and kind != "boolean": E(f"{at}: {f['Compare']} is for true and false")
        if f["Compare"] in ("From", "To", "Before", "After") and not form.startswith("date"): E(f"{at}: {f['Compare']} is for a date")
        if f["Key"] == "none": slow.add(f"{op['operationId']}.{p['name']}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", nargs="?", default=os.path.join(ROOT, "dist", "openapi.yaml"))
    ap.add_argument("--assume-core", action="store_true",
                    help="treat unresolved references to core table schemas as warnings (while the core catalog is incomplete)")
    args = ap.parse_args()
    doc = yaml.safe_load(open(args.path))
    core_names = set()
    if args.assume_core:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import gen_core
        tables = gen_core.read_tables(os.path.join(os.path.dirname(ROOT), "OpenPMS-Dental"))
        core_names = {n + s for n in tables for s in ("", "Create", "Update", "List")}
    errors, warnings = [], []
    grantable, known, ungrantable = names_in("grantable.txt") | SERVICE_PERMISSIONS | GRANTED_ELSEWHERE, names_in("ungrantable-known.txt"), set()
    E, W = errors.append, warnings.append

    if doc.get("openapi") != "3.1.0": E("openapi must be 3.1.0")
    for k in ("info", "paths", "components"):
        if k not in doc: E(f"missing {k}")
    tags = {t["name"] for t in doc.get("tags", [])}
    if not args.assume_core: check_subjects(doc, tags, E)
    check_saved_by(doc, E)

    # YAML 1.1 turns bare Yes/No/On/Off into booleans: a string enum must never contain one
    def chk_enum(node, where):
        if "enum" in node and any(isinstance(v, bool) for v in node["enum"]):
            E(f"enum at {where} contains a boolean (quote Yes/No/On/Off in YAML)")
    walk(doc, chk_enum)

    # an unquoted comma in a flow mapping's description ({type: string, description: A, b.}) splits it:
    # YAML reads the rest as keys with no value. Outside examples and defaults, a key beside a description
    # never has a null value, and a property is never null.
    VALUE_KEYS = ("example", "examples", "default", "const", "enum", "x-reports")  # the last is checked by check_reports
    def chk_broken_description(node, where):
        if isinstance(node, dict):
            has_desc = isinstance(node.get("description", node.get("Description")), str)
            for k, v in node.items():
                if v is None and k not in VALUE_KEYS and (has_desc or where.endswith("/properties")):
                    E(f"key {str(k)!r} at {where} has no value: a description broken by an unquoted comma? (quote it)")
                if k not in VALUE_KEYS:
                    chk_broken_description(v, f"{where}/{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                chk_broken_description(v, f"{where}/{i}")
    chk_broken_description(doc, "")

    # A client's language may make one name of two that differ only in capitals (`Count` beside `count`).
    seen = {}
    for name in doc["components"]["schemas"]["Problem"]["properties"]:
        other = seen.setdefault(name.lower(), name)
        if other != name: E(f"Problem: {name} and {other} differ only in capitals")

    # YAML 1.1 also turns a bare Yes/No/On/Off key or required name into a boolean: a property is always named by a string
    def chk_bool_names(node, where):
        for k in node:
            if isinstance(k, bool):
                E(f"key {k!r} at {where} is a boolean (quote Yes/No/On/Off in YAML)")
        req = node.get("required")
        if isinstance(req, list) and any(not isinstance(r, str) for r in req):
            E(f"required at {where} names a non-string (quote Yes/No/On/Off in YAML)")
    walk(doc, chk_bool_names)

    # an object's required names only properties it defines (a schema combined by allOf/oneOf/anyOf may name its parts')
    def chk_required(node, where):
        req, props = node.get("required"), node.get("properties")
        if isinstance(req, list) and isinstance(props, dict) and not any(k in node for k in ("allOf", "oneOf", "anyOf")) \
                and "/allOf/" not in where + "/":
            for r in req:
                if r not in props: E(f"required {r!r} at {where} is not one of its properties")
    walk(doc, chk_required)

    # every $ref resolves
    def chk_ref(node, where):
        r = node.get("$ref")
        if isinstance(r, str) and resolve(doc, r) is None:
            if r.rsplit("/", 1)[-1] in core_names:
                W(f"core schema not generated yet: {r}")
            else:
                E(f"unresolved $ref {r} at {where}")
    walk(doc, chk_ref)

    # operations
    op_ids, slow, in_url = {}, set(), set()
    gets = {item["get"].get("operationId") for item in doc["paths"].values() if "get" in item}
    by_post = {item["post"].get("operationId"): item["post"] for item in doc["paths"].values() if item.get("post", {}).get("x-reads-only")}
    for p, item in doc["paths"].items():
        if not p.startswith("/"): E(f"path {p} must start with /")
        if p != p.lower() and not re.search(r"/[A-Z][A-Za-z]+$|/[A-Z][A-Za-z]+/", p) and "{" not in p:
            W(f"path {p}: segments should be lowercase except PascalCase actions")
        tmpl = set(re.findall(r"\{(\w+)\}", p))
        item_params = item.get("parameters", [])
        for m in METHODS:
            op = item.get(m)
            if not op: continue
            w = f"{m.upper()} {p}"
            oid = op.get("operationId")
            if not oid: E(f"{w}: no operationId")
            elif not CAMEL.match(oid): E(f"{w}: operationId {oid} is not camelCase")
            elif oid in op_ids: E(f"{w}: operationId {oid} also used by {op_ids[oid]}")
            else: op_ids[oid] = w
            for k in ("summary", "tags", "x-since", "x-permission", "responses"):
                if k not in op: E(f"{w}: no {k}")
            perms = op.get("x-permission", [])
            if not isinstance(perms, list): E(f"{w}: x-permission must be a list")
            elif perms and not grantable.intersection(perms):
                ungrantable.add(oid)
                if oid not in known: E(f"{w}: nobody can be granted {' or '.join(perms)}: the program only writes it in its security log (tools/grantable.txt)")
            for t in op.get("tags", []):
                if t not in tags: E(f"{w}: tag {t} is not declared")
            if "x-lists" in op: check_lists(doc, op, w, E)
            if "x-reports" in op: check_reports(doc, op["x-reports"], op["x-permission"], grantable, E)
            if m == "get": check_filters(doc, op, w, E, slow)
            if op.get("x-as-of", "none") != "none": E(f"{w}: x-as-of can only be none")
            if "default" not in op.get("responses", {}): E(f"{w}: no default response")
            params = item_params + op.get("parameters", [])
            params = [q for q in (resolve(doc, p["$ref"]) if "$ref" in p else p for p in params) if q is not None]
            names = set()
            for prm in params:
                names.add((prm.get("in"), prm.get("name")))
            for prm in params:
                if prm.get("in") != "query": continue
                at = f"{op.get('operationId')}.{prm.get('name')}"
                if bool(prm.get("x-personal")) != personal.is_personal(op.get("operationId"), prm):
                    E(f"{at}: {'without' if not prm.get('x-personal') else 'has'} x-personal, against tools/personal.txt")
                elif prm.get("x-personal"): in_url.add(at)
            if "x-simple" in op: check_simple(doc, op, m, p, w, params, E)
            if "x-changed-by" in op: check_changed_by(doc, op, m, w, params, E)
            if "x-screens" in op: check_screens(doc, op, m, w, names, gets, by_post, E)
            elif ("header", "Openpms-Screen") in names: E(f"{w}: takes Openpms-Screen without x-screens")
            for t in tmpl:
                if ("path", t) not in names: E(f"{w}: path parameter {{{t}}} not declared")
            if m in ("put", "delete") and ("header", "If-Match") not in names and not op.get("x-no-if-match"):
                E(f"{w}: PUT and DELETE require If-Match")
            if "x-reads-only" in op: check_reads_only(op, m, w, names, E)
            elif m == "post" and ("header", "Idempotency-Key") not in names and not op.get("x-no-idempotency"):
                E(f"{w}: POST must accept Idempotency-Key")
            if m in ("post", "put", "patch") and "requestBody" not in op and not op.get("x-no-body"):
                W(f"{w}: no requestBody")

    if not args.assume_core: check_taken_out(doc, op_ids, E)

    for oid in sorted(known - ungrantable):
        E(f"tools/ungrantable-known.txt: {oid} is right now, or gone: take it off the list")

    published = names_in("personal-in-url.txt")
    for f in sorted(in_url - published):
        E(f"{f}: something personal in a URL: make it a POST with x-reads-only (docs/style.md)")
    for f in sorted(published - in_url):
        E(f"tools/personal-in-url.txt: {f} is gone: take it off the list")

    allowed = names_in("filters-without-key.txt")
    for f in sorted(slow - allowed):
        E(f"{f}: no index begins with its column, so alone it reads the whole table (docs/style.md, x-filter)")
    for f in sorted(allowed - slow):
        E(f"tools/filters-without-key.txt: {f} has an index now, or is gone: take it off the list")

    # the parts: a file with operations is one, and an implementation names those it serves in its capabilities
    root, files = bundle.load_parts()
    of_files = {f[:-5].removesuffix(".gen") for f in files} - {"common"}
    in_order = {p.removesuffix(".gen") for p in root.get("x-parts", [])} - {"common"}
    named = set(resolve(doc, "#/components/schemas/SystemPart/properties/Name/enum") or [])
    for p in sorted(of_files - in_order):
        E(f"openapi/openapi.yaml: x-parts lacks {p}, which has a file")
    # "payments" is a part's name in answers of a released version; its operations are planned (docs/guide.md).
    for p in sorted((of_files ^ named) - ({"payments"} - of_files)):
        E(f"schema SystemPart: Name {'has' if p in named else 'lacks'} {p}, {'which is no part' if p in named else 'a part of openapi/'}")

    # schemas
    for name, s in doc["components"].get("schemas", {}).items():
        core = "x-table" in s or s.get("x-core") or name.endswith(("Create", "Update", "List", "Page")) and (name[:-6] in doc["components"]["schemas"] or name[:-4] in doc["components"]["schemas"])
        is_enum = s.get("type") == "string" and "enum" in s
        if not core and not is_enum and not name.startswith(PART_PREFIXES) and name not in STANDARD_LOWER | {"ServerDateTime", "Covers", "ScreenResult", "NextLink", "Signature", "SignaturePoint", "RecordReference"}:
            W(f"schema {name}: a part's schema should start with its part prefix")
        for pname, pschema in (s.get("properties") or {}).items():
            if FORBIDDEN_FIELD.match(pname) and (name, pname) not in [c[:2] for c in SHOWN_CREDENTIALS] and not (isinstance(pschema, dict) and pschema.get("writeOnly")):
                E(f"schema {name}: credential field {pname} must not appear (a request-only field must be writeOnly)")
            rule = COLUMN if core else PASCAL
            if name not in STANDARD_LOWER and not rule.match(pname): E(f"schema {name}: property {pname} is not PascalCase")

    # a member with a secret says so wherever it stands, also in a schema written into an operation
    def secrets(n, where):
        for pname, p in (n.get("properties") or {}).items() if isinstance(n.get("properties"), dict) else ():
            if SECRET_FIELD.match(pname) and isinstance(p, dict) and "string" in str(p.get("type", "string")) and not p.get("x-secret") and "enum" not in p and "$ref" not in p:
                E(f"{where}: {pname} holds a secret and needs x-secret: true")
    for name, s in doc["components"].get("schemas", {}).items():
        walk(s, lambda n, _w, name=name: secrets(n, f"schema {name}"))
    for path, item in doc["paths"].items():
        for m, op in item.items():
            if m in METHODS:
                walk(op, lambda n, _w, oid=op.get("operationId"): secrets(n, oid))

    for shown, _field, shown_in in SHOWN_CREDENTIALS:
        shown_ref, uses = f"#/components/schemas/{shown}", set()
        for path, item in doc["paths"].items():
            for m, op in item.items():
                if m in METHODS:
                    walk(op, lambda n, _w, oid=op.get("operationId"): n.get("$ref") == shown_ref and uses.add(oid))
        for part, named in doc["components"].items():
            for holder, s in named.items():
                walk(s, lambda n, _w, holder=holder: n.get("$ref") == shown_ref and uses.add(holder))
        only = {shown_in} if isinstance(shown_in, str) else set(shown_in)
        if uses - only:
            E(f"schema {shown}: only {', '.join(sorted(only))} may answer it, not {sorted(map(str, uses - only))}")

    for w in warnings: print("warning:", w)
    for e in errors: print("error:", e)
    print(f"{len(op_ids)} operations checked: {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0

if __name__ == "__main__":
    sys.exit(main())
