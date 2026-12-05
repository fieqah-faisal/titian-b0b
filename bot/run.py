"""Launch the Titian Telegram bot.

    python bot/run.py

Thin wrapper so the package can be run without installation; the real logic
lives in titian_bot/app.py.
"""

import sys
from pathlib import Path

# Make the bot/ directory importable so "titian_bot" resolves when run directly.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from titian_bot.app import main  # noqa: E402

if __name__ == "__main__":
    main()
