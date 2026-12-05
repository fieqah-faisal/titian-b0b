"""Check configuration before running the bot.

    python bot/preflight.py

Thin wrapper; the real checks live in titian_bot/preflight.py.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from titian_bot.preflight import main  # noqa: E402

if __name__ == "__main__":
    main()
