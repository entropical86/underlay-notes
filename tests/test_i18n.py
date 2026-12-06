"""Every translatable string must have a Dutch translation with the same {placeholders}."""
import ast
import os
import re
import string
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PKG = Path(__file__).resolve().parent.parent / "keep_engine"


def all_strings() -> set[str]:
    found = set()
    for f in PKG.glob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_" and node.args:
                a = node.args[0]
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    found.add(a.value)
    from keep_engine.model import COLOR_LABELS
    from keep_engine.theme import PRESETS
    found |= set(COLOR_LABELS.values()) | {label for _k, label, _v in PRESETS} | {"Colourful", "Dark", "Light"}
    return found


def fields(s: str) -> set[str]:
    return {f for _t, f, _s, _c in string.Formatter().parse(s) if f}


def test_every_string_has_dutch():
    from keep_engine.i18n_nl import NL
    missing = sorted(all_strings() - NL.keys())
    assert not missing, f"missing Dutch for: {missing}"


def test_placeholders_match():
    from keep_engine.i18n_nl import NL
    bad = [k for k, v in NL.items() if fields(k) != fields(v)]
    assert not bad, bad


def test_switching_language():
    from PySide6.QtGui import QGuiApplication
    QGuiApplication.instance() or QGuiApplication([])
    from keep_engine import i18n
    i18n.set_language("nl")
    assert i18n._("Snooze") == "Uitstellen"
    assert i18n._("Imported {n} note(s).").format(n=2) == "2 notitie(s) geïmporteerd."
    i18n.set_language("en")
    assert i18n._("Snooze") == "Snooze"


def _expected() -> set[str]:
    from keep_engine.google_ui import SETUP_STEPS
    from keep_engine.web_ui import PROTON_STEPS
    return all_strings() | {SETUP_STEPS, PROTON_STEPS}      # (these two go through _() as a variable)


def test_every_string_has_french_and_german():
    from keep_engine.i18n_de import DE
    from keep_engine.i18n_fr import FR
    from keep_engine.i18n_nl import NL
    want = _expected() | set(NL.keys())
    assert not sorted(want - FR.keys()), f"missing French for: {sorted(want - FR.keys())}"
    assert not sorted(want - DE.keys()), f"missing German for: {sorted(want - DE.keys())}"
    assert _expected() <= NL.keys()


def test_placeholders_match_french_and_german():
    from keep_engine.i18n_de import DE
    from keep_engine.i18n_fr import FR
    bad = [k for t in (FR, DE) for k, v in t.items() if fields(k) != fields(v)]
    assert not bad, bad


def test_switching_to_french_and_german():
    from PySide6.QtGui import QGuiApplication
    QGuiApplication.instance() or QGuiApplication([])
    from keep_engine import i18n
    try:
        for code, want in (("fr", "Nouvelle note"), ("de", "Neue Notiz"), ("nl", "Nieuwe notitie"), ("en", "New note")):
            assert i18n.set_language(code) == code and i18n._("New note") == want
        assert i18n.resolve("auto") in i18n.LANGS and i18n.resolve("xx") in i18n.LANGS
    finally:
        i18n.set_language("en")
