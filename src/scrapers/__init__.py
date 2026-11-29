"""Scraper registry: feed slug -> scraper class, discovered in this package.

Adding a website means dropping a new module in here that defines an
``ArticleScraper`` subclass with a ``slug`` - no central list to edit, which is
what the vision asks for instead of an if/elif chain.
"""

from __future__ import annotations

import importlib
import pkgutil

from src.scraper import ArticleScraper


def _discover() -> dict[str, type[ArticleScraper]]:
    registry: dict[str, type[ArticleScraper]] = {}
    for module_info in pkgutil.iter_modules(__path__):
        module = importlib.import_module(f"{__name__}.{module_info.name}")
        for value in vars(module).values():
            if not isinstance(value, type) or not issubclass(value, ArticleScraper):
                continue
            if value.__module__ != module.__name__ or not value.slug:
                continue
            registry[value.slug] = value
    return registry


_REGISTRY: dict[str, type[ArticleScraper]] = _discover()


def scraper_class(slug: str) -> type[ArticleScraper] | None:
    """The scraper implementation for a feed slug, or None when missing."""
    return _REGISTRY.get(slug)


def known_slugs() -> list[str]:
    return sorted(_REGISTRY)
