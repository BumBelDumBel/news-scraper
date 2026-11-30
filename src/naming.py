"""Naming rule: how a feed name becomes a folder and a scraper module name.

Kept in one module because the same slug is needed by the config reader (feed
identity), by the scraper registry (module lookup), by the saver (folder) and
by the index (source field).

Article file names are no longer derived from anything: they are uuid4s, and
export/index.json records what each one is.
"""

from __future__ import annotations

import re
import unicodedata


def slug(name: str) -> str:
    """Lower-case feed name usable as a folder and module name.

    'Spiegel Online' -> 'spiegel_online', 'Süddeutsche' -> 'suddeutsche'.
    Accents are stripped by NFKD decomposition, everything that is not a
    letter or a digit collapses into a single underscore.
    """
    decomposed = unicodedata.normalize("NFKD", name)
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    ascii_only = ascii_only.replace("ß", "ss")
    candidate = re.sub(r"[^a-z0-9]+", "_", ascii_only.lower()).strip("_")
    if not candidate:
        raise ValueError(f"feed name {name!r} has no usable characters for a slug")
    return candidate


def normalised_title(title: str | None) -> str:
    """Trim and collapse inner whitespace, as the markdown heading wants it."""
    return re.sub(r"\s+", " ", title or "").strip()
