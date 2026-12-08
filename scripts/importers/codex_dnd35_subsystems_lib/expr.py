"""Template evaluation for translated rules. No eval(): a small arithmetic
interpreter over the sheet's parameters.

"{attack}"              -> the parameter itself (int or dice text)
"{13+str}"              -> an integer
"{dice(1,6,level)}"     -> "1d6+5"
"{min(level,10)}d6"     -> "5d6"
"""

import ast
import re

FUNCS = {"min": min, "max": max}
TEMPLATE = re.compile(r"\{([^{}]+)\}")


def dice(n, sides, plus=0):
    if n < 1:
        raise ValueError("dice count below 1")
    text = f"{n}d{sides}"
    if plus:
        text += f"{'+' if plus > 0 else '-'}{abs(plus)}"
    return text


def _eval(node, env):
    if isinstance(node, ast.Expression):
        return _eval(node.body, env)
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise KeyError("missing parameter " + node.id)
        return env[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval(node.operand, env)
    if isinstance(node, ast.BinOp):
        a, b = _eval(node.left, env), _eval(node.right, env)
        if type(a) is not int or type(b) is not int:
            raise ValueError("arithmetic on a non-integer parameter")
        op = type(node.op)
        if op is ast.Add:
            return a + b
        if op is ast.Sub:
            return a - b
        if op is ast.Mult:
            return a * b
        if op is ast.FloorDiv:
            return a // b
        raise ValueError("unsupported operator")
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        args = [_eval(a, env) for a in node.args]
        if node.func.id in FUNCS:
            return FUNCS[node.func.id](*args)
        if node.func.id == "dice":
            return dice(*args)
        raise ValueError("unknown function " + node.func.id)
    raise ValueError("unsupported expression")


def evaluate(text, env):
    return _eval(ast.parse(text, mode="eval"), env)


def names(text):
    """Parameter names a template string uses."""
    out = set()
    for m in TEMPLATE.finditer(text):
        tree = ast.parse(m[1], mode="eval")
        called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and id(node) not in called:
                out.add(node.id)
    return out


def render(value, env):
    """Replace every template in a rule (recursively)."""
    if isinstance(value, dict):
        return {k: render(v, env) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, env) for v in value]
    if not isinstance(value, str) or "{" not in value:
        return value
    whole = TEMPLATE.fullmatch(value)
    if whole:
        return evaluate(whole[1], env)
    return TEMPLATE.sub(lambda m: str(evaluate(m[1], env)), value)


def used(value):
    if isinstance(value, dict):
        return set().union(*[used(v) for v in value.values()]) if value else set()
    if isinstance(value, list):
        return set().union(*[used(v) for v in value]) if value else set()
    if isinstance(value, str) and "{" in value:
        return names(value)
    return set()
