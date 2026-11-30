"""Naming rules: how a feed becomes a folder and how an article becomes a file name.

Kept in one module because the same slug is needed by the config reader (feed
identity), by the scraper registry (module lookup) and by the saver (folder).

Publish dates keep the UTC offset the feed states; nothing is converted to local
or UTC time, so the file name shows the wall clock of the newsroom.

``ARTICLE_ID_LENGTH = 12`` encodes only the first 9 bytes of the title, so two
same-minute items sharing a title prefix collide on one file name. That defect is
known and deliberately unfixed.
"""

from __future__ import annotations

import base64
import re
import unicodedata
from datetime import datetime

#: Characters that are unsafe in a base64-derived id: '/' would split the path,
#: '+' and '=' are replaced so the id also stays free of underscores and hyphens.
_UNSAFE_BASE64 = str.maketrans({"+": "0", "/": "0", "=": "0"})

ARTICLE_ID_LENGTH = 12
FILE_NAME_FORMAT = "%Y-%m-%d %H-%M"  # ':' is reserved on Windows, so hh-mm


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
    """Trim and collapse inner whitespace, so a re-run yields the same id."""
    return re.sub(r"\s+", " ", title or "").strip()


def article_id(title: str) -> str:
    """First 12 characters of the base64 of the title, made file-name safe."""
    encoded = base64.b64encode(normalised_title(title).encode("utf-8")).decode("ascii")
    return encoded.translate(_UNSAFE_BASE64)[:ARTICLE_ID_LENGTH]


def file_stem(published: datetime, title: str) -> str:
    """'YYYY-MM-DD hh-mm <article-id>' in the publish date's own timezone."""
    return f"{published.strftime(FILE_NAME_FORMAT)} {article_id(title)}"
