"""python -m codearena examples/sorting_contest.py"""

from __future__ import annotations

import runpy
import sys


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print("Usage: python -m codearena <script.py>")
        print("       python examples/sorting_contest.py")
        return
    runpy.run_path(args[0], run_name="__main__")


if __name__ == "__main__":
    main()
