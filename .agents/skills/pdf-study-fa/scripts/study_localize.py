"""Separate translatable prose from reviewed structure, then merge it back."""
from collections import Counter
import re

INLINE = re.compile(r"\\\(.*?\\\)", re.S)
LATIN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٫", "0123456789.")


def prose_slots(value, fields, path="", prose=False):
    """Yield (path, text) for each learner-facing string in reading order."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from prose_slots(item, fields, f"{path}.{key}" if path else key, key in fields)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from prose_slots(item, fields, f"{path}[{index}]", prose)
    elif prose and isinstance(value, str):
        yield path, value


def merge(value, translated, fields, path="", prose=False):
    if isinstance(value, dict):
        return {key: merge(item, translated, fields, f"{path}.{key}" if path else key, key in fields)
                for key, item in value.items()}
    if isinstance(value, list):
        return [merge(item, translated, fields, f"{path}[{index}]", prose) for index, item in enumerate(value)]
    if prose and isinstance(value, str):
        if path not in translated:
            raise ValueError(f"Missing Persian text for {path}.")
        return translated[path]
    return value


def read_slots(path):
    """Read passages, each introduced by a line '@@ path'.

    Plain text avoids double escaping of LaTeX while translating.
    """
    records = {}
    for chunk in path.read_text(encoding="utf-8-sig").split("\n@@ "):
        chunk = chunk.removeprefix("@@ ")
        if not chunk.strip():
            continue
        key, _, text = chunk.partition("\n")
        if key.strip() in records:
            raise ValueError(f"{path.name}: duplicate slot {key.strip()}.")
        records[key.strip()] = text.strip()
    return records


def write_slots(path, slots):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"@@ {key}\n{text}\n\n" for key, text in slots), encoding="utf-8")


def pair(english, draft):
    """Give ordered draft passages, separated by lines holding only '@@', the English keys."""
    passages = [item.strip() for item in re.split(r"(?m)^@@[ \t]*$", draft) if item.strip()]
    if len(passages) != len(english):
        shown = "\n".join(f"{key} | {source[:50]} | {text[:50]}"
                          for (key, source), text in zip(english.items(), passages))
        raise ValueError(f"{len(english)} English passages but {len(passages)} in the draft.\n{shown}")
    problems = [f"{key}: formulas differ" for (key, source), text in zip(english.items(), passages)
                if Counter(INLINE.findall(source)) != Counter(INLINE.findall(text))]
    if problems:
        raise ValueError("\n".join(problems))
    return list(zip(english, passages))


def number_differences(english, translated):
    """List passages whose digits outside formulas and footnotes differ. Some are legitimate."""
    def numbers(text):
        text = re.sub(r"\[\[.*?\]\]", "", INLINE.sub("", text)).translate(LATIN_DIGITS)
        return Counter(re.findall(r"\d+(?:\.\d+)?", text))

    found = []
    for key, source in english.items():
        before, after = numbers(source), numbers(translated.get(key, ""))
        if before != after:
            found.append(f"{key}: English {sorted((before - after).elements())}, Persian {sorted((after - before).elements())}")
    return found
