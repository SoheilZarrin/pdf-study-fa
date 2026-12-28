"""Verify declared algebra and numbers with SymPy, without evaluating free code."""
import ast
import itertools
import math

import sympy

FUNCTIONS = {"sqrt": sympy.sqrt, "log": sympy.log, "exp": sympy.exp, "abs": sympy.Abs,
             "min": sympy.Min, "max": sympy.Max, "step": lambda x: sympy.Piecewise((1, x >= 0), (0, True))}
KINDS = {"identity", "minimum", "maximum", "numeric", "inequality", "simulation"}


def parse(source, positive=()):
    if not isinstance(source, str) or not 0 < len(source) <= 1500:
        raise ValueError("A checked expression must be 1–1500 characters.")

    def walk(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return sympy.nsimplify(node.value, rational=True)
        if isinstance(node, ast.Name):
            return sympy.Symbol(node.id, real=True, positive=True if node.id in positive else None)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = walk(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp):
            a, b = walk(node.left), walk(node.right)
            for kind, action in ((ast.Add, lambda: a + b), (ast.Sub, lambda: a - b), (ast.Mult, lambda: a * b),
                                 (ast.Div, lambda: a / b), (ast.Pow, lambda: a ** b)):
                if isinstance(node.op, kind):
                    return action()
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS:
            return FUNCTIONS[node.func.id](*map(walk, node.args))
        raise ValueError(f"Unsupported syntax in checked expression: {source!r}")

    try:
        return walk(ast.parse(source.strip(), mode="eval").body)
    except SyntaxError as exc:
        raise ValueError(f"Invalid checked expression: {source!r}") from exc


def is_zero(expression):
    if sympy.simplify(expression) == 0:
        return True
    names = sorted(expression.free_symbols, key=str)
    if not names:
        return abs(float(expression)) < 1e-9
    # Exact simplification can stall. Rational sample points still refute false claims.
    for offset in range(4):
        point = {s: sympy.Rational(3 + 2 * i + offset, 5 + i) for i, s in enumerate(names)}
        if abs(sympy.N(expression.subs(point), 30)) > 1e-15:
            return False
    return True


def samples(spec):
    ranges = spec.get("ranges")
    if not isinstance(ranges, dict) or not ranges:
        raise ValueError("Give ranges as {name: [low, high]}.")
    axes = [[low + (high - low) * share for share in (.02, .27, .5, .74, .98)] for low, high in ranges.values()]
    points = itertools.product(*axes)
    return [dict(zip(ranges, point)) for point in itertools.islice(points, 0, None, max(1, math.prod(map(len, axes)) // 400))]


def value_at(expression, point):
    return float(expression.subs({s: point[str(s)] for s in expression.free_symbols}))


def compiled(expression):
    """Turn an expression into a fast numeric function of a point. Many points share one compilation."""
    names = sorted(expression.free_symbols, key=str)
    function = sympy.lambdify(names, expression, modules="math")
    return lambda point: float(function(*(point[str(name)] for name in names)))


def run_check(spec, simulation=None):
    kind, positive = spec.get("kind"), spec.get("positive", [])
    if kind not in KINDS:
        raise ValueError(f"Unknown check kind {kind!r}.")
    if kind == "identity":
        return is_zero(parse(spec["left"], positive) - parse(spec["right"], positive))
    if kind in {"minimum", "maximum"}:
        objective = parse(spec["objective"], positive)
        symbol = parse(spec["variable"], positive)
        solution = parse(spec["solution"], positive)
        first = sympy.diff(objective, symbol).subs(symbol, solution)
        second = sympy.diff(objective, symbol, 2).subs(symbol, solution)
        signs = [value_at(second, p) for p in samples(spec)]
        return is_zero(first) and all(v > 0 if kind == "minimum" else v < 0 for v in signs)
    if kind == "numeric":
        actual = value_at(parse(spec["expression"]), spec.get("values", {}))
        return abs(actual - spec["expected"]) <= spec.get("tolerance", 1e-9)
    if kind == "inequality":
        gap = parse(spec["right"]) - parse(spec["left"])
        return all(value_at(gap, p) > 0 for p in samples(spec))
    if simulation is None:
        raise ValueError("A simulation check must point at a lesson block with a simulation.")
    group = simulation[spec.get("group", "series")]
    formula, model = parse(group[spec["index"]]["formula"]), parse(spec["equals"])
    variables = [simulation["axis"], *simulation["controls"]]
    points = samples({"ranges": {v["name"]: [v["min"], v["max"]] for v in variables}})
    points.append({v["name"]: v["default"] for v in variables})
    formula, model = compiled(formula), compiled(model)
    checked = 0
    for point in points:
        try:
            a, b = formula(point), model(point)
        except (TypeError, ValueError, ZeroDivisionError, OverflowError):
            continue
        checked += 1
        if abs(a - b) > 1e-8 * max(1, abs(a), abs(b)):
            return False
    return checked > 0


def check_outcome(job):
    """Return an empty string for a verified claim, otherwise the reason it failed."""
    check, simulation = job
    try:
        return "" if run_check(check, simulation) else "FALSE"
    except (ValueError, TypeError, ZeroDivisionError, KeyError, IndexError) as exc:
        return str(exc) or type(exc).__name__
