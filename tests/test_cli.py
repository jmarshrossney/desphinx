import subprocess
import sys

import pytest

from desphinx.cli import main


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "clean.py").write_text('"""Use `x`."""\n')
    (tmp_path / "pkg" / "dirty.py").write_text('"""Use ``x``.\n\nExample::\n"""\n')
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "lib.py").write_text('"""Use ``x``."""\n')
    return tmp_path


def test_clean_file_exits_zero(tree, capsys):
    assert main([str(tree / "pkg" / "clean.py")]) == 0
    assert capsys.readouterr().out == ""


def test_findings_exit_one_and_name_the_file(tree, capsys):
    assert main([str(tree)]) == 1
    out = capsys.readouterr().out.splitlines()
    dirty = tree / "pkg" / "dirty.py"
    assert out == [
        f"{dirty}:1:8: RST004 reST double-backtick literal; use single backticks",
        f"{dirty}:3:8: RST003 reST literal block; use a fenced code block",
    ]


def test_hidden_directories_are_skipped(tree, capsys):
    main([str(tree)])
    assert ".venv" not in capsys.readouterr().out


def test_exclude(tree, capsys):
    assert main([str(tree), "--exclude", "*/dirty.py"]) == 0


def test_fix_rewrites_and_still_fails(tree, capsys):
    dirty = tree / "pkg" / "dirty.py"
    assert main(["--fix", str(dirty)]) == 1
    assert dirty.read_text() == '"""Use `x`.\n\nExample::\n"""\n'
    out = capsys.readouterr().out.splitlines()
    assert out == [
        f"{dirty}: fixed",
        f"{dirty}:3:8: RST003 reST literal block; use a fenced code block",
    ]
    assert main(["--fix", str(dirty)]) == 1


def test_fix_on_clean_file_exits_zero(tree):
    assert main(["--fix", str(tree / "pkg" / "clean.py")]) == 0


def test_invalid_python_is_skipped(tmp_path, capsys):
    bad = tmp_path / "bad.py"
    bad.write_text("def (:\n")
    assert main([str(bad)]) == 0
    assert "skipped, not valid Python" in capsys.readouterr().err


def test_runs_as_a_module(tree):
    result = subprocess.run(
        [sys.executable, "-m", "desphinx", str(tree / "pkg")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "RST003" in result.stdout


def test_own_source_is_clean():
    assert main(["src", "tests"]) == 0


def test_unsafe_fixes_requires_fix(tree):
    with pytest.raises(SystemExit) as exc:
        main(["--unsafe-fixes", str(tree)])
    assert exc.value.code == 2


def test_fix_flags_pass_through(tmp_path, capsys):
    path = tmp_path / "m.py"
    path.write_text('"""Doc.\n\n:param x: The x.\n\nExample::\n\n    f(x)\n"""\n')
    args = ["--fix", "--unsafe-fixes", "--docstring-style", "google", str(path)]
    assert main(args) == 1
    assert path.read_text() == (
        '"""Doc.\n\nArgs:\n    x: The x.\n\nExample:\n\n```python\nf(x)\n```\n"""\n'
    )
    assert main(args) == 0


def test_sphinx_style_does_not_report_field_lists(tmp_path):
    path = tmp_path / "m.py"
    path.write_text('"""Doc.\n\n:param x: The x.\n"""\n')
    assert main([str(path)]) == 1
    assert main(["--docstring-style", "sphinx", str(path)]) == 0


@pytest.mark.parametrize(
    ("config", "name"),
    [
        ("[tool.ruff]\nline-length = 20\n", "pyproject.toml"),
        ("line-length = 20\n", "ruff.toml"),
        ("line-length = 20\n", ".ruff.toml"),
    ],
)
def test_line_length_comes_from_ruff_config(tmp_path, config, name):
    (tmp_path / name).write_text(config)
    (tmp_path / "pkg").mkdir()
    path = tmp_path / "pkg" / "m.py"
    path.write_text("#: A comment of twenty-odd.\nX = 1\n")
    assert main(["--fix", str(path)]) == 1
    assert path.read_text() == 'X = 1\n"""A comment of\ntwenty-odd.\n"""\n'


def test_pyproject_without_ruff_table_is_passed_over(tmp_path):
    (tmp_path / "ruff.toml").write_text("line-length = 20\n")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    path = tmp_path / "pkg" / "m.py"
    path.write_text("#: A comment of twenty-odd.\nX = 1\n")
    main(["--fix", str(path)])
    assert path.read_text() == 'X = 1\n"""A comment of\ntwenty-odd.\n"""\n'


def test_line_length_flag_overrides_config(tmp_path):
    (tmp_path / "ruff.toml").write_text("line-length = 20\n")
    path = tmp_path / "m.py"
    path.write_text("#: A comment of twenty-odd.\nX = 1\n")
    main(["--fix", "--line-length", "88", str(path)])
    assert path.read_text() == 'X = 1\n"""A comment of twenty-odd."""\n'
