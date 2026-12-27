"""Which query parameters hold something personal (tools/personal.txt): tools/gen_core.py marks them with `x-personal`, tools/check.py asks for the mark."""
import os

NAMES, EXCEPT = set(), set()
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "personal.txt")) as f:
    for line in f:
        if line.strip() and not line.startswith("#"):
            (EXCEPT if "." in line else NAMES).add(line.strip())

def is_personal(operation, param):
    """By the parameter's name, or the column whose value its filter compares."""
    f = param.get("x-filter")
    column = f.get("Column") if isinstance(f, dict) and f["Compare"] not in ("IsSet", "IsNotSet") else None
    return f"{operation}.{param['name']}" not in EXCEPT and bool({param["name"], column} & NAMES)
