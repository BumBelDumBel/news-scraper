"""Makes the repository importable from the test package.

pytest already puts the repo root on sys.path, but the import here pins that
explicitly so the suite also runs when pytest is started from a sub directory.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
