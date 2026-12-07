"""Command line interface.

Run `desphinx PATH...` to report markup in the Python files under
each path, or add `--fix` to rewrite what can be rewritten first. Add
`--docstring-style` to also rewrite field lists, and `--unsafe-fixes` to also
rewrite literal blocks to Python code blocks. Docstrings made from `#:` comments
are wrapped to ruff's `line-length`, or `--line-length`. The exit status is 1 if
anything was reported or rewritten, as for `ruff check --fix`.
"""

import argparse
import fnmatch
import functools
import sys
import tomllib
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from desphinx.checker import RULES, check, fix

__all__ = ["main"]

_SKIP_DIRS = {"__pycache__", "node_modules", "site", "build", "dist"}
_DEFAULT_LINE_LENGTH = 88


@functools.cache
def _ruff_line_length(directory: Path) -> int:
    """Read `line-length` from the ruff configuration ruff would use here.

    That is the first `.ruff.toml`, `ruff.toml`, or `pyproject.toml` with a
    `[tool.ruff]` table, in `directory` or above it. An `extend`ed file is not
    followed.
    """
    for name in (".ruff.toml", "ruff.toml", "pyproject.toml"):
        path = directory / name
        if not path.is_file():
            continue
        try:
            config = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        if name == "pyproject.toml":
            if "ruff" not in config.get("tool", {}):
                continue
            config = config["tool"]["ruff"]
        length = config.get("line-length")
        return length if isinstance(length, int) else _DEFAULT_LINE_LENGTH
    if directory.parent == directory:
        return _DEFAULT_LINE_LENGTH
    return _ruff_line_length(directory.parent)


def _python_files(paths: Iterable[Path], exclude: Sequence[str]) -> Iterator[Path]:
    def excluded(p: Path) -> bool:
        return any(fnmatch.fnmatch(p.as_posix(), pattern) for pattern in exclude)

    for path in paths:
        if path.is_dir():
            for p in sorted(path.rglob("*.py")):
                parts = p.relative_to(path).parts[:-1]
                skip = any(d.startswith(".") or d in _SKIP_DIRS for d in parts)
                if not skip and not excluded(p):
                    yield p
        elif not excluded(path):
            yield path


def _parser() -> argparse.ArgumentParser:
    rules = "\n".join(f"  {r.code}  {r.summary}" for r in RULES)
    parser = argparse.ArgumentParser(
        prog="desphinx",
        description="Find reStructuredText and Sphinx markup in Python docstrings "
        "and comments.",
        epilog=f"rules:\n{rules}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        default=[Path()],
        help="files or directories to check (default: the current directory)",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="rewrite the markup that has one Markdown equivalent",
    )
    parser.add_argument(
        "--unsafe-fixes",
        action="store_true",
        help="with --fix, also rewrite literal blocks to fenced blocks marked "
        "python, the Sphinx default",
    )
    parser.add_argument(
        "--docstring-style",
        choices=["google", "numpy", "sphinx"],
        help="the project's docstring style: field lists are rewritten to "
        "google or numpy sections by --fix, and not reported for sphinx",
    )
    parser.add_argument(
        "--line-length",
        type=int,
        metavar="N",
        help="with --fix, wrap docstrings made from #: comments to N columns "
        "(default: ruff's line-length, else 88)",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="skip files whose path matches GLOB; may be repeated",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line interface.

    Args:
        argv: Arguments, excluding the program name. Defaults to `sys.argv`.

    Returns:
        The exit status: 0 if nothing was found or fixed, otherwise 1.
    """
    parser = _parser()
    args = parser.parse_args(argv)
    if args.unsafe_fixes and not args.fix:
        parser.error("--unsafe-fixes requires --fix")
    style = args.docstring_style
    failed = False
    for path in _python_files(args.paths, args.exclude):
        source = path.read_text(encoding="utf-8")
        try:
            if args.fix:
                length = args.line_length or _ruff_line_length(path.resolve().parent)
                fixed = fix(
                    source, style=style, unsafe=args.unsafe_fixes, line_length=length
                )
                if fixed != source:
                    path.write_text(fixed, encoding="utf-8")
                    print(f"{path}: fixed")
                    source = fixed
                    failed = True
            findings = check(source, style=style)
        except SyntaxError as e:
            print(f"{path}: skipped, not valid Python ({e.msg})", file=sys.stderr)
            continue
        for finding in findings:
            print(f"{path}:{finding}")
        failed = failed or bool(findings)
    return int(failed)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
