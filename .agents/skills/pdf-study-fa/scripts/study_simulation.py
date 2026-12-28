"""Compile numeric models for an offline browser simulation."""

import ast
import html
import json
import math
import re

OPERATORS = {
    ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "**",
    ast.UAdd: "positive", ast.USub: "negative",
}
FUNCTIONS = {"abs": 1, "sqrt": 1, "log": 1, "exp": 1, "min": 2, "max": 2, "step": 1}


def number(value):
    return type(value) in (int, float) and abs(value) <= 1e12 and math.isfinite(value)


def expression(source, names):
    if not isinstance(source, str) or len(source) > 600:
        raise ValueError("A simulation formula must be at most 600 characters.")
    try:
        parsed = ast.parse(source.strip(), mode="eval")
    except SyntaxError as exc:
        raise ValueError("Invalid simulation formula.") from exc
    if sum(1 for _ in ast.walk(parsed)) > 260:
        raise ValueError("Simulation formula has too many operations.")

    def compile_node(node):
        if isinstance(node, ast.Constant) and number(node.value):
            return node.value
        if isinstance(node, ast.Name) and node.id in names:
            return node.id
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            return [OPERATORS[type(node.op)], compile_node(node.left), compile_node(node.right)]
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATORS:
            return [OPERATORS[type(node.op)], compile_node(node.operand)]
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords
                and FUNCTIONS.get(node.func.id) == len(node.args)):
            return [node.func.id, *(compile_node(arg) for arg in node.args)]
        raise ValueError("Use numeric constants, declared variables, arithmetic or supported math functions.")

    return compile_node(parsed.body)


def simulation_html(spec, notes):
    axis, controls, series = spec["axis"], spec["controls"], spec["series"]
    if not 1 <= len(controls) <= 6 or not 1 <= len(series) <= 4:
        raise ValueError("A simulation supports 1–6 sliders and 1–4 series.")
    names = set()
    for variable in (axis, *controls):
        name = variable["name"]
        if (not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,15}", name)
                or name in names or name in FUNCTIONS):
            raise ValueError("Simulation variable names must be unique lowercase identifiers.")
        names.add(name)
        low, high, step, value = (variable[key] for key in ("min", "max", "step", "default"))
        if (not all(number(item) for item in (low, high, step, value)) or not low <= value <= high
                or not 0 < step <= high - low or (high - low) / step > 10000
                or not math.isclose((value - low) / step, round((value - low) / step), abs_tol=1e-7)
                or not math.isclose((high - low) / step, round((high - low) / step), abs_tol=1e-7)):
            raise ValueError(f"Invalid slider domain or default for {name}.")
    discrete = spec.get("discrete", False)
    if type(discrete) is not bool:
        raise ValueError("Simulation discrete must be a boolean.")
    if discrete and (axis["max"] - axis["min"]) / axis["step"] > 120 + 1e-7:
        raise ValueError("Use up to 121 values on a discrete simulation axis.")
    readouts, markers, presets = (spec.get(key, []) for key in ("readouts", "markers", "presets"))
    if len(readouts) > 6 or len(markers) > 3 or len(presets) > 5:
        raise ValueError("Use up to 6 readouts, 3 markers and 5 presets.")
    for marker in markers:
        # A marker locates a result on the axis, so it cannot depend on the axis itself.
        expression(marker["formula"], names - {axis["name"]})
    ranges = {variable["name"]: variable for variable in (axis, *controls)}
    for preset in presets:
        if not preset["values"] or any(
                name not in ranges or not number(value)
                or not ranges[name]["min"] <= value <= ranges[name]["max"]
                or not math.isclose((value - ranges[name]["min"]) / ranges[name]["step"],
                                    round((value - ranges[name]["min"]) / ranges[name]["step"]), abs_tol=1e-6)
                for name, value in preset["values"].items()):
            raise ValueError("Each preset must set declared sliders to reachable values.")
    y_range = spec.get("y_range")
    if y_range is not None and (len(y_range) != 2 or not all(map(number, y_range)) or y_range[0] >= y_range[1]):
        raise ValueError("y_range must be [low, high].")
    model = {
        "domain": [axis["min"], axis["max"], axis["step"]],
        "axis": axis["name"],
        "series": [expression(item["formula"], names) for item in series],
        "discrete": discrete,
        "readouts": [expression(item["formula"], names) for item in readouts],
        "markers": [expression(item["formula"], names) for item in markers],
        "presets": [item["values"] for item in presets],
        "yRange": y_range,
    }

    def prose(key):
        value = spec[key]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Simulation {key} must be non-empty text.")
        return value

    def slider(variable, label):
        if not isinstance(label, str) or not label.strip():
            raise ValueError("Each slider needs a label with units when applicable.")
        attrs = " ".join(f'{field}="{variable[field]}"' for field in ("min", "max", "step"))
        return (f'<label><span>{notes.text(label)}</span><output dir="ltr"></output>'
                f'<input type="range" {attrs} value="{variable["default"]}" '
                f'data-variable="{variable["name"]}" dir="ltr"></label>')

    sliders = slider(axis, prose("axis_label")) + "".join(slider(item, item["label"]) for item in controls)
    results = []
    for index, item in enumerate(series):
        label = item["label"]
        if not isinstance(label, str) or not label.strip():
            raise ValueError("Each simulation series needs an informative label.")
        results.append(
            f'<li><span class="sim-series sim-series-{index}">{notes.text(label)}</span>'
            '<output dir="ltr"></output></li>'
        )
    data = html.escape(json.dumps(model, ensure_ascii=True, separators=(",", ":")), quote=True)
    x_label, y_label = notes.text(prose("axis_label")), notes.text(prose("value_label"))
    buttons = "".join(f'<button type="button" class="btn sim-preset" data-preset="{index}">{notes.text(item["label"])}</button>'
                      for index, item in enumerate(presets))
    marker_key = "".join(f'<li class="sim-marker-{index}"><span>{notes.text(item["label"])}</span><output dir="ltr"></output></li>'
                         for index, item in enumerate(markers))
    figures = "".join(f'<div><dt>{notes.text(item["label"])}</dt><dd><output dir="ltr"></output></dd></div>'
                      for item in readouts)
    return (f'<figure class="study-simulation" data-study-model="{data}">'
            f'<figcaption><strong>{notes.text(prose("title"))}</strong></figcaption>'
            f'<div class="sim-task">{notes.paragraphs(prose("activity"))}</div>'
            f'<div class="sim-presets" role="group" aria-label="سناریوهای آماده">{buttons}'
            '<button type="button" class="btn sim-reset">بازنشانی</button></div>'
            f'<div class="sim-bench"><div class="sim-stage"><div class="sim-y-label">{y_label}</div>'
            '<svg class="sim-chart" viewBox="0 0 580 260" role="img" aria-label="نمودار شبیه‌سازی"></svg>'
            f'<div class="sim-x-label">{x_label}</div></div>'
            f'<div class="sim-sliders">{sliders}</div></div>'
            f'<ul class="sim-results" aria-live="polite">{"".join(results)}</ul>'
            + (f'<ul class="sim-markers">{marker_key}</ul>' if marker_key else "")
            + (f'<dl class="sim-readouts">{figures}</dl>' if figures else "")
            + '<details class="sim-explain"><summary>پس از پیش‌بینی، توضیح نتیجه را ببینید</summary>'
            f'{notes.paragraphs(prose("interpretation"))}</details></figure>')
