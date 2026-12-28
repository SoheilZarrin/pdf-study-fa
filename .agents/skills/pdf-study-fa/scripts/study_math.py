"""Render explicitly delimited prose math as local, sanitized MathML."""

import html
import re
from xml.etree import ElementTree as ET

from latex2mathml.converter import convert

INLINE_MATH = re.compile(r"\\\((.+?)\\\)", re.DOTALL)
RAW_MATH = re.compile(
    r"[A-Za-z\u0370-\u03ff][\w]*[_^](?:\{|[A-Za-z0-9\u0370-\u03ff])"
    r"|\\(?:frac|sum|prod|int|sqrt|mathbb|mathrm|alpha|beta|pi|omega)\b"
)
SAFE_ATTRIBUTES = set((
    "xmlns display mathvariant mathsize mathcolor mathbackground stretchy symmetric "
    "fence separator form accent accentunder lspace rspace minsize maxsize width "
    "height depth bevelled linethickness columnalign columnspacing rowalign "
    "rowspacing columnlines rowlines notation scriptlevel displaystyle movablelimits largeop"
).split())


def mathml(latex, *, display="block"):
    if display not in {"block", "inline"}:
        raise ValueError("Math display must be block or inline.")
    tree = ET.fromstring(convert(latex, display=display))

    def emit(node):
        if not node.tag.startswith("{http://www.w3.org/1998/Math/MathML}"):
            raise ValueError("Formula conversion produced non-MathML markup.")
        tag = node.tag.split("}", 1)[1]
        if tag in {"annotation", "annotation-xml", "maction"}:
            raise ValueError(f"Unexpected math element: {tag}.")
        attrs = (' xmlns="http://www.w3.org/1998/Math/MathML"' if node is tree else '')
        attrs += "".join(f' {key}="{html.escape(value, quote=True)}"'
                        for key, value in node.attrib.items() if key in SAFE_ATTRIBUTES)
        body = html.escape(node.text or "") + "".join(emit(child) for child in node)
        return f"<{tag}{attrs}>{body}</{tag}>" + html.escape(node.tail or "")

    return emit(tree)


def prose_segments(value):
    """Yield (is_math, content), rejecting unclosed delimiters and raw TeX."""
    start = 0
    for match in INLINE_MATH.finditer(value):
        text = value[start:match.start()]
        _check_prose(text)
        yield False, text
        formula = match[1].strip()
        if not formula or r"\(" in formula:
            raise ValueError("Use one non-empty LaTeX expression per inline math pair.")
        yield True, formula
        start = match.end()
    text = value[start:]
    _check_prose(text)
    yield False, text


def _check_prose(value):
    if r"\(" in value or r"\)" in value:
        raise ValueError("Unbalanced inline math delimiters: use \\( ... \\).")
    match = RAW_MATH.search(value)
    if match:
        raise ValueError(f"Raw math notation {match[0]!r} in prose; put the formula inside \\( ... \\) or a latex field.")


def inline_math(latex):
    return ('<span class="study-inline-math" dir="ltr" data-latex="'
            + html.escape(latex, quote=True) + '">'
            + mathml(latex, display="inline") + '</span>')
