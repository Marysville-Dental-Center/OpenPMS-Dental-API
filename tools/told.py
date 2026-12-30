"""What the catalog says and the generator doesn't use: a key that is misspelled or stands where nothing reads it goes missing without a word.

`Told.of(x)` is `x` with its mappings and lists as ones that remember which of their keys and items were asked for; `unused()` gives the rest,
once everything is written. What is copied or written whole counts as used whole (a schema, a list of permissions). So there is no second list
of the keys that the generator knows.
"""
import copy

import yaml


class _Map(dict):
    def __init__(self, items):
        super().__init__(items)
        self.asked, self.whole = set(), False

    def _all(self):
        self.whole = True
        return self

    def __getitem__(self, k):
        self.asked.add(k)
        return super().__getitem__(k)

    def get(self, k, default=None):
        self.asked.add(k)
        return super().get(k, default)

    def __contains__(self, k):
        # Whether it is there isn't yet what it says: `in` alone uses only a key without a value.
        if super().__contains__(k) and super().get(k) is None:
            self.asked.add(k)
        return super().__contains__(k)

    def __iter__(self):
        return dict.__iter__(self._all())

    def keys(self):
        return dict.keys(self._all())

    def values(self):
        return dict.values(self._all())

    def items(self):
        return dict.items(self._all())

    def __deepcopy__(self, memo):
        memo[id(self)] = out = {}
        out.update((k, copy.deepcopy(v, memo)) for k, v in self.items())
        return out


class _List(list):
    def __init__(self, items):
        super().__init__(items)
        self.asked, self.whole = [], False

    def _all(self):
        self.whole = True
        return self

    def __contains__(self, x):
        self.asked.append(x)
        return super().__contains__(x)

    def __getitem__(self, i):
        self.whole = True
        return super().__getitem__(i)

    def __iter__(self):
        return list.__iter__(self._all())

    def __add__(self, other):
        return [*self, *other]

    def __radd__(self, other):
        return [*other, *self]

    def __deepcopy__(self, memo):
        memo[id(self)] = out = []
        out.extend(copy.deepcopy(v, memo) for v in self)
        return out


yaml.SafeDumper.add_representer(_Map, yaml.representer.SafeRepresenter.represent_dict)
yaml.SafeDumper.add_representer(_List, yaml.representer.SafeRepresenter.represent_list)


def told(x, seen=None):
    """`x` with what remembers in place of its mappings and lists; one that stands in two places (an alias) stays one."""
    seen = {} if seen is None else seen
    if id(x) in seen:
        return seen[id(x)]
    if isinstance(x, dict):
        seen[id(x)] = _Map((k, told(v, seen)) for k, v in x.items())
    elif isinstance(x, list):
        seen[id(x)] = _List(told(v, seen) for v in x)
    else:
        return x
    return seen[id(x)]


def unused(x, at=""):
    """The places in `x` that nothing asked for, each as the way to it."""
    if isinstance(x, _Map):
        # What an entry is, for whoever looks for it: its path or its name.
        for k, v in dict.items(x):
            here = f"{at} {k}".strip()
            if not x.whole and k not in x.asked:
                yield here
            else:
                yield from unused(v, here)
    elif isinstance(x, _List):
        for v in list.__iter__(x):
            if isinstance(v, _Map):
                name = next((dict.get(v, k) for k in ("path", "name", "tag", "Type") if dict.get(v, k)), "")
                yield from unused(v, f"{at} {name}".strip())
            elif isinstance(v, _List):
                yield from unused(v, at)
            elif not x.whole and v not in x.asked:
                yield f"{at}: {v}"
