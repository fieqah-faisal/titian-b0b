"""Module entry point: ``python -m backend`` dispatches to the CLI.

The CLI implementation lands in Task 11 (``backend/cli.py``). Until then this
dispatcher imports it lazily and fails gracefully with a clear message rather
than an opaque traceback, so ``python -m backend`` is runnable from the start.
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        from backend import cli  # lazy import: CLI module arrives in Task 11
    except ImportError:
        sys.stderr.write(
            "backend CLI is not available yet "
            "(backend/cli.py is implemented in a later task).\n"
        )
        return 1
    return cli.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
