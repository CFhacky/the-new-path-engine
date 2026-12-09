"""Source normalization. No character-specific branches. Preserve the source in the report."""

from copy import deepcopy
import re

ALIASES = {
    "3.5": "35",
    "3.5e": "35",
    "dnd35": "35",
    "d&d 3.5e": "35",
    "gurps": "gurps4",
    "gurps 4e": "gurps4",
    "5.0": "5e",
    "5e 2024": "5e24",
    "ad&d": "adnd1",
    "ad&d 2e": "adnd2",
    "pathfinder": "pf1",
    "pathfinder 1e": "pf1",
    "pathfinder 2e": "pf2",
    "pf2e": "pf2",
    "pf1e": "pf1",
    "3.0": "3e",
    "odnd": "basic",
    "bx": "basic",
    "becmi": "basic",
    "dnd4": "4e",
}
ATTRS = ("str", "dex", "con", "int", "wis", "cha")


def normalize(raw):
    obj = deepcopy(raw)
    if isinstance(obj.get("system"), str):
        key = obj["system"].strip().lower()
        obj["system"] = ALIASES.get(key, key)
    for group in ("attributes", "classes", "saves"):
        if group in obj:
            lower = {k.lower(): v for k, v in obj[group].items()}
            if len(lower) != len(obj[group]):
                raise ValueError("ambiguous " + group)
            obj[group] = lower
    if "class" in obj and "level" in obj and "classes" not in obj:
        obj["classes"] = {obj.pop("class").lower(): obj["level"]}
    return obj


def map_export(obj, layout):
    """Portable field maps for local exports. Paths are lists of literal keys or indices."""
    if set(layout) - {"system", "fields", "source", "optional"}:
        raise ValueError("unknown layout field")
    # "optional": destinations a record may lack (a 5e row without an
    # alignment); a missing one is left out, never filled in.
    optional = set(layout.get("optional", ()))
    out = {
        "system": layout["system"],
        "unparsed": ["Mapped export. Inspect original source for fields outside the layout."],
    }
    for dest, path in layout["fields"].items():
        if not isinstance(path, list) or not path:
            raise ValueError("empty source path")
        val = obj
        if dest in optional and not (isinstance(obj, dict) and path[0] in obj):
            continue
        for step in path:
            if not isinstance(val, (dict, list)):
                raise ValueError("path crosses scalar " + dest)
            if isinstance(val, list) and (
                not isinstance(step, int) or step < 0 or step >= len(val)
            ):
                raise ValueError("invalid list index " + dest)
            val = val[step]
        cursor = out
        keys = dest.split(".")
        for key in keys[:-1]:
            cursor = cursor.setdefault(key, {})
        if keys[-1] in cursor:
            raise ValueError("duplicate destination " + dest)
        cursor[keys[-1]] = deepcopy(val)
    return out


def edition_notes(system, src):
    """Return actionable review items, without converting unrelated units."""
    if system in ("5e", "5e24"):
        return [
            "Rebuild bounded totals from the target class, ranks and equipment.",
            "Strength saves depend on function. Use a contest for grabs and shoves.",
            "Review concentration, rest cadence, extra actions and named feature text.",
        ]
    if system in ("adnd1", "adnd2", "basic"):
        return [
            "Supply the source AC convention and base. Preserve legacy save categories.",
            "Rebuild classes, progression and saves. THAC0 is a total, not BAB.",
        ]
    if system == "4e":
        return [
            "Separate half-level bonuses. Translate powers, defenses and recharge windows individually."
        ]
    if system == "pf2":
        return [
            "Separate proficiency rank and level. Review degrees of success, traits and three-action costs."
        ]
    if system == "pf1":
        return [
            "Check archetypes, consolidated skills, CMB/CMD and action costs against the target chassis."
        ]
    if system == "3e":
        return [
            "Check revised class tables, skill splits, feats, spell text and action terminology."
        ]
    if system == "gurps4":
        return ["Keep native HP, FP, attributes and skills. Supply d20 totals for the fused layer."]
    return []


def apply_recipe(recipe, sources):
    """Resolve an explicit, reusable mapping against the original inputs.

    A path starts with the zero-based source number. Arithmetic is integer-only.
    There is no evaluation of source text, dynamic attribute access or file access.
    """

    def number(x):
        if not isinstance(x, int) or abs(x) > 10**9:
            raise ValueError("recipe needs a bounded integer")
        return x

    def expand(x, depth=0):
        if depth > 32:
            raise ValueError("recipe too deep")
        if isinstance(x, list):
            return [expand(v, depth + 1) for v in x]
        if not isinstance(x, dict):
            return x
        if "$field" in x:
            if len(x) != 1 or not isinstance(x["$field"], list) or len(x["$field"]) < 2:
                raise ValueError("invalid source reference")
            value = sources
            for key in x["$field"]:
                if isinstance(value, list) and (
                    not isinstance(key, int) or not 0 <= key < len(value)
                ):
                    raise ValueError("invalid source index")
                if not isinstance(value, (list, dict)):
                    raise ValueError("source path crosses scalar")
                value = value[key]
            return deepcopy(value)
        if "$calc" in x:
            if len(x) != 1 or not isinstance(x["$calc"], list) or len(x["$calc"]) < 2:
                raise ValueError("invalid calculation")
            op, *args = x["$calc"]
            args = [number(expand(v, depth + 1)) for v in args]
            if op == "add":
                return number(sum(args))
            if op == "min":
                return min(args)
            if op == "max":
                return max(args)
            if op == "mod35" and len(args) == 1:
                return (args[0] - 10) // 2
            if op == "subtract" and len(args) == 2:
                return number(args[0] - args[1])
            if op == "multiply" and len(args) == 2:
                return number(args[0] * args[1])
            if op == "floor_divide" and len(args) == 2 and args[1] > 0:
                return args[0] // args[1]
            raise ValueError("unknown calculation or invalid operands " + str(op))
        if any(k.startswith("$") for k in x):
            raise ValueError("unknown recipe operator")
        return {k: expand(v, depth + 1) for k, v in x.items()}

    return expand(recipe)
