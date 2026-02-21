"""Allow running as ``python -m focusflow.backend`` or ``python -m backend``."""

import sys
from pathlib import Path

# Ensure the focusflow root is on sys.path so sibling-package imports
# (e.g.  focusflow.ui) resolve when running as ``python -m backend``.
_root = str(Path(__file__).resolve().parent.parent)
if _root not in sys.path:
    sys.path.insert(0, str(Path(_root).parent))

from focusflow.backend.main import main  # noqa: E402

main()
