"""Tiny translation layer. English text is the key; the other languages live in i18n_nl.py
(Dutch), i18n_fr.py (French) and i18n_de.py (German).

Usage:  from .i18n import _      then      _("Delete note…")
Strings with values use str.format:  _("Imported {n} notes").format(n=3)

Language setting: "auto" (follow Windows), "en", "nl", "fr" or "de". KEEPENGINE_DEFAULT_LANG (or
UNDERLAY_DEFAULT_LANG) can set the default for a fresh start; tests use it.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QLocale

LANGS = ("en", "nl", "fr", "de")
SETTINGS = ("auto",) + LANGS
_lang = "en"
_tables: dict[str, dict] = {}


def default_setting() -> str:
    v = os.environ.get("UNDERLAY_DEFAULT_LANG") or os.environ.get("KEEPENGINE_DEFAULT_LANG") or "auto"
    return v if v in SETTINGS else "auto"


def resolve(setting: str) -> str:
    if setting in LANGS:
        return setting
    lang = QLocale.system().language()
    return {QLocale.Dutch: "nl", QLocale.French: "fr", QLocale.German: "de"}.get(lang, "en")


def set_language(setting: str) -> str:
    global _lang
    _lang = resolve(setting)
    QLocale.setDefault(locale())
    return _lang


def current() -> str:
    return _lang


_QT_LANG = {"nl": (QLocale.Dutch, QLocale.Belgium), "fr": (QLocale.French, QLocale.Belgium),
            "de": (QLocale.German, QLocale.Germany)}


def locale() -> QLocale:
    sys_loc = QLocale.system()
    if _lang in _QT_LANG:
        language, fallback_country = _QT_LANG[_lang]
        country = sys_loc.territory() if sys_loc.language() == language else fallback_country
        return QLocale(language, country)
    return sys_loc if sys_loc.language() == QLocale.English else QLocale(QLocale.English, QLocale.UnitedKingdom)


def table(lang: str) -> dict:
    if lang not in _tables:
        if lang == "nl":
            from .i18n_nl import NL as t
        elif lang == "fr":
            from .i18n_fr import FR as t
        elif lang == "de":
            from .i18n_de import DE as t
        else:
            t = {}
        _tables[lang] = t
    return _tables[lang]


def _(text: str) -> str:
    if _lang == "en":
        return text
    return table(_lang).get(text, text)
