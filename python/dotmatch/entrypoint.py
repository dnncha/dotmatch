"""Public CLI compatibility wrapper delegating to ``dotmatch.cli.main``."""
from __future__ import annotations

from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    from . import cli

    return cli.main(argv)
