"""Que789 i18n — English default, Thai optional."""

from __future__ import annotations

from typing import Any

from flask import g, request

from app.i18n.catalog import MESSAGES

COOKIE_NAME = "q789_lang"
SUPPORTED = ("en", "th")
DEFAULT_LANG = "en"


def normalize_lang(value: str | None) -> str:
    lang = (value or "").strip().lower()
    return lang if lang in SUPPORTED else DEFAULT_LANG


def get_locale() -> str:
    try:
        if hasattr(g, "locale"):
            return g.locale  # type: ignore[return-value]
    except RuntimeError:
        # No app context (e.g. background thread) — English default
        return DEFAULT_LANG
    lang = None
    try:
        lang = request.cookies.get(COOKIE_NAME)
        if not lang:
            lang = request.args.get("lang")
        if not lang and request.accept_languages:
            lang = request.accept_languages.best_match(["th", "en"])
        if not lang:
            lang = DEFAULT_LANG
    except RuntimeError:
        lang = DEFAULT_LANG
    try:
        g.locale = normalize_lang(lang)
        return g.locale
    except RuntimeError:
        return normalize_lang(lang)


def set_locale(lang: str) -> str:
    g.locale = normalize_lang(lang)
    return g.locale


def translate(key: str, lang: str | None = None, **kwargs: Any) -> str:
    """Look up message. Falls back to English, then the key itself."""
    locale = normalize_lang(lang or get_locale())
    entry = MESSAGES.get(key)
    if isinstance(entry, dict):
        text = entry.get(locale) or entry.get(DEFAULT_LANG) or key
    elif isinstance(entry, str):
        text = entry
    else:
        text = key
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError):
            pass
    return text


def t(key: str, **kwargs: Any) -> str:
    return translate(key, None, **kwargs)


_catalog_cache: dict[str, dict[str, str]] = {}
_catalog_version = id(MESSAGES)


def catalog_for(lang: str | None = None) -> dict[str, str]:
    """Flat dict of translations for the active language (for JS).

    MESSAGES is static, so build once per language and reuse.
    """
    locale = normalize_lang(lang or get_locale())
    cached = _catalog_cache.get(locale)
    if cached is not None:
        return cached
    out: dict[str, str] = {}
    for key, entry in MESSAGES.items():
        if isinstance(entry, dict):
            out[key] = entry.get(locale) or entry.get(DEFAULT_LANG) or key
        else:
            out[key] = str(entry)
    _catalog_cache[locale] = out
    return out


def inject_i18n() -> dict:
    lang = get_locale()
    return {
        "lang": lang,
        "t": t,
        "i18n_messages": catalog_for(lang),
        "supported_langs": SUPPORTED,
    }
