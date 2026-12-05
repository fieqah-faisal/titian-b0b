"""Put bot/ on sys.path so tests can import the titian_bot package."""

import sys
from pathlib import Path

# bot/ is the parent of tests/; adding it makes "import titian_bot" work.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
