"""Allow running `python -m pingling`."""
from __future__ import annotations

import sys

from pingling.cli import main

if __name__ == "__main__":
    sys.exit(main())

