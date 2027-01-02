#!/usr/bin/env python3
"""Bundle openapi/ into dist/openapi.yaml: one file with every path and component.

The root (openapi/openapi.yaml) gives info, servers, security and the order of the parts; every other file
in openapi/ is a part with `x-tags`, `paths` and `components`. References into `common.yaml` and
`core.gen.yaml` are rewritten to local ones. A path, an operation or a component name defined twice is an
error, so the bundle is always unambiguous.

The reports (openapi/reports/<Report>.yaml, one file each) become the list `x-reports` of the operation that has
`x-reports: true`, in the form in which `listReportDefinitions` answers them: what a file leaves out is filled in.
"""
import argparse, glob, os, sys
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "openapi")
SECTIONS = ("schemas", "parameters", "headers", "responses", "requestBodies", "securitySchemes", "examples")

def rewrite(node, part, errors):
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == "$ref" and isinstance(v, str):
                if v.startswith("#/"):
                    out[k] = v
                elif "#/" in v:
                    f, frag = v.split("#", 1)
                    if f not in ("common.yaml", "core.gen.yaml"):
                        errors.append(f"{part}: reference to another part's file: {v}")
                    out[k] = "#" + frag
                else:
                    errors.append(f"{part}: unsupported reference {v}")
                    out[k] = v
            else:
                out[k] = rewrite(v, part, errors)
        return out
    if isinstance(node, list):
        return [rewrite(x, part, errors) for x in node]
    return node

def filled(entry, defaults):
    """`entry` with every member of `defaults`, in their order; members it should not have come last, for tools/check.py to name."""
    out = {k: entry.get(k, v) for k, v in defaults.items()}
    out.update({k: v for k, v in entry.items() if k not in out})
    return out

def reports():
    """The catalogue of reports, by name, each as `ReportDefinition` has it."""
    out = []
    for f in sorted(glob.glob(os.path.join(SRC, "reports", "*.yaml"))):
        r = filled(yaml.safe_load(open(f)), {"Report": None, "Description": None, "Permissions": [], "Entries": [], "IsLogged": False, "AllProviders": None, "Fields": [], "Options": [],
                                             "Tables": [], "Totals": [], "Notes": [], "Cut": None})
        r["Entries"] = [filled(x, {"InternalName": None, "Only": None}) for x in r["Entries"]]
        r["Fields"] = [filled(x, {"Name": None, "Default": None, "Description": None}) for x in r["Fields"]]
        r["Options"] = [filled(x, {"Name": None, "Kind": None, "Values": None, "Category": None, "Conditions": None, "Default": None, "DefaultPreference": None,
                                   "MayBeEmpty": False, "Description": None}) for x in r["Options"]]
        for o in r["Options"]:
            if o["Conditions"]:
                o["Conditions"] = [filled(x, {"Field": None, "Kind": None, "Values": None, "Category": None, "TakesDates": False, "ValueKinds": None, "Description": None}) for x in o["Conditions"]]
        r["Tables"] = [filled(x, {"Key": None, "When": None, "Description": None, "Columns": [], "GroupBy": None, "Order": []}) for x in r["Tables"]]
        for t in r["Tables"]:
            t["Columns"] = [filled(x, {"Key": None, "Kind": None, "IsList": False, "IsSum": False, "When": None, "Description": None}) for x in t["Columns"]]
        r["Totals"] = [filled(x, {"Key": None, "Kind": "Money", "When": None, "Description": None, "Of": [], "Less": []}) for x in r["Totals"]]
        r["x-file"] = os.path.basename(f)[:-5]
        out.append(r)
    return out

def load_parts(only=None):
    root = yaml.safe_load(open(os.path.join(SRC, "openapi.yaml")))
    order = root.get("x-parts", [])
    files = [f"{p}.yaml" for p in order]
    others = sorted(os.path.basename(f) for f in glob.glob(os.path.join(SRC, "*.yaml")))
    for f in others:
        if f not in files and f != "openapi.yaml":
            files.append(f)
    if only:
        files = [f for f in files if f[:-5] in only]
    return root, files

def bundle(only=None, core=None):
    root, files = load_parts(only)
    errors = []
    out = {k: v for k, v in root.items() if k != "x-parts"}
    out["tags"] = list(root.get("tags", []))
    out["paths"], out["components"] = {}, {s: {} for s in SECTIONS}
    out["webhooks"] = {}
    out["x-events"] = []
    event_types = set()
    tag_names = {t["name"] for t in out["tags"]}
    for f in files:
        path = core if (core and f == "core.gen.yaml") else os.path.join(SRC, f)
        if not os.path.exists(path):
            print(f"warning: part {f} does not exist yet"); continue
        part = yaml.safe_load(open(path)) or {}
        extra = set(part) - {"x-tags", "x-events", "paths", "components", "webhooks", "x-generated"}
        if extra:
            errors.append(f"{f}: unexpected top-level keys {sorted(extra)}")
        part = rewrite(part, f, errors)
        for t in part.get("x-tags", []):
            if t["name"] in tag_names:
                errors.append(f"{f}: tag {t['name']} defined twice")
            tag_names.add(t["name"]); out["tags"].append(t)
        for ev in part.get("x-events", []):
            if ev["Type"] in event_types:
                errors.append(f"{f}: event type {ev['Type']} declared twice")
            event_types.add(ev["Type"]); out["x-events"].append(ev)
        for p, item in (part.get("paths") or {}).items():
            for op in item.values():
                if isinstance(op, dict) and op.get("x-reports") is True:
                    op["x-reports"] = reports()
                    for r in op["x-reports"]:
                        if r.pop("x-file") != r["Report"]:
                            errors.append(f"openapi/reports: the file of {r['Report']} has another name")
            if p in out["paths"]:
                errors.append(f"{f}: path {p} already defined")
            out["paths"][p] = item
        for w, item in (part.get("webhooks") or {}).items():
            if w in out["webhooks"]:
                errors.append(f"{f}: webhook {w} already defined")
            out["webhooks"][w] = item
        for sec, comps in (part.get("components") or {}).items():
            if sec not in SECTIONS:
                errors.append(f"{f}: unknown components section {sec}"); continue
            for name, c in comps.items():
                if name in out["components"][sec] and out["components"][sec][name] != c:
                    errors.append(f"{f}: components.{sec}.{name} already defined differently")
                out["components"][sec][name] = c
    # stricter.tsv: a version before the one that serves the second operation asks for less in the first (docs/style.md).
    by_id = {o["operationId"]: o for i in out["paths"].values() for m, o in i.items() if isinstance(o, dict) and "operationId" in o}
    if not only:
        for line in open(os.path.join(ROOT, "tools", "stricter.tsv")):
            if line.startswith("#") or not line.strip():
                continue
            name, begins = line.rstrip("\n").split("\t")
            if name not in by_id or begins not in by_id:
                errors.append(f"tools/stricter.tsv: {name} or {begins} is no operation"); continue
            said = by_id[name].get("description", "").rstrip()
            by_id[name]["description"] = (said + "\n\n" if said else "") + f"A version of the service before the one that serves `{begins}` is less strict here."
    # The tags stand in the order of the subjects (`x-tagGroups` in openapi/openapi.yaml), so every reader shows them so.
    place = {t: i for i, t in enumerate(t for g in root.get("x-tagGroups", []) for t in g["tags"])}
    out["tags"].sort(key=lambda t: place.get(t["name"], len(place)))
    out["components"] = {s: dict(sorted(v.items())) for s, v in out["components"].items() if v}
    if not out["webhooks"]:
        del out["webhooks"]
    return out, errors

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parts", nargs="*", help="only these parts (names without .yaml)")
    ap.add_argument("--core", help="use this file as core.gen.yaml")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist", "openapi.yaml"))
    args = ap.parse_args()
    out, errors = bundle(args.parts, args.core)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as fh:
        fh.write("# GENERATED by tools/bundle.py from openapi/. Do not edit.\n")
        yaml.safe_dump(out, fh, sort_keys=False, allow_unicode=True, width=120)
    ops = sum(1 for i in out["paths"].values() for m in i if m in ("get", "put", "post", "delete", "patch"))
    print(f"{os.path.relpath(args.out, ROOT)}: {len(out['paths'])} paths, {ops} operations, "
          f"{len(out['components'].get('schemas', {}))} schemas, {len(out['tags'])} tags")
    for e in errors:
        print("error:", e)
    return 1 if errors else 0

if __name__ == "__main__":
    sys.exit(main())
