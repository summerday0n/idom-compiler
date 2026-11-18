import json
import sys

import pytest

from idom import CompileError
from idom.__main__ import main
from idom.api import compile_to_dict, compile_to_json
from idom.lexer import tokenize


def simple(tokens):
    return [(t["category"], t["text"], t["line"], t["col"]) for t in tokens]


def test_token_categories_and_positions():
    source = "main var x;\n{ let x <- call InputNum; call OutputNum(x + 10) }."
    assert simple(compile_to_dict(source)["tokens"]) == [
        ("keyword", "main", 1, 1), ("keyword", "var", 1, 6),
        ("identifier", "x", 1, 10), ("punctuation", ";", 1, 11),
        ("punctuation", "{", 2, 1), ("keyword", "let", 2, 3),
        ("identifier", "x", 2, 7), ("operator", "<-", 2, 9),
        ("keyword", "call", 2, 12), ("builtin", "InputNum", 2, 17),
        ("punctuation", ";", 2, 25), ("keyword", "call", 2, 27),
        ("builtin", "OutputNum", 2, 32), ("punctuation", "(", 2, 41),
        ("identifier", "x", 2, 42), ("operator", "+", 2, 44),
        ("number", "10", 2, 46), ("punctuation", ")", 2, 48),
        ("punctuation", "}", 2, 50), ("punctuation", ".", 2, 51),
    ]


def test_token_length():
    tokens = compile_to_dict("main var count; { let count <- 100 }.")["tokens"]
    assert {t["text"]: t["length"] for t in tokens}["count"] == 5
    assert {t["text"]: t["length"] for t in tokens}["100"] == 3
    assert {t["text"]: t["length"] for t in tokens}["<-"] == 2


def test_windows_line_endings_give_same_positions():
    unix = "main var a;\n{\n  let a <- 3\n}."
    windows = unix.replace("\n", "\r\n")
    assert compile_to_dict(windows)["tokens"] == compile_to_dict(unix)["tokens"]


def test_bad_character_keeps_other_tokens():
    result = compile_to_dict("main var x; { let x <- 1 $ }.")
    categories = [t["category"] for t in result["tokens"]]
    assert categories.count("invalid") == 1
    assert len(result["tokens"]) == 12
    assert result["errors"] == [{"kind": "compile", "message": "unexpected character '$'",
                                 "line": 1, "col": 26}]
    assert result["ir"] is None and result["dot"] is None


def test_strict_tokenize_still_raises():
    with pytest.raises(CompileError):
        tokenize("main $")


@pytest.mark.parametrize("source, line, col, message", [
    ("var x; { let x <- 1 }.", 1, 1, "expected 'main', found 'var'"),
    ("main var x; { let y <- 1 }.", 1, 19, "undeclared variable 'y'"),
    ("main var x; { let x <- 1 let x <- 2 }.", 1, 26, "expected '}', found 'let'"),
    ("main var x; { if x > 0 then let x <- 1 }.", 1, 40, "expected 'fi', found '}'"),
    ("main var x; { let x <- 1 }", 1, 27, "expected '.', found end of file"),
    ("main var x; { let x <- ", 1, 24, "expected an expression, found end of file"),
    ("main var x; { let x[0] <- 1 }.", 1, 20, "'x' is not an array"),
    ("main array[2][2] a; { let a[0] <- 1 }.", 1, 27,
     "array 'a' needs 2 subscript(s), got 1"),
    ("main var x; void function f(); { }; { let x <- call f() }.", 1, 53,
     "void function 'f' used in an expression"),
    ("main var x; function f(a); { return a }; { let x <- call f(1, 2) }.", 1, 58,
     "function 'f' takes 1 argument(s), 2 given"),
    ("main\nvar x;\n{\n  let x <- 1;\n  let x <- @\n}.", 5, 12,
     "unexpected character '@'"),
    ("", 1, 1, "expected 'main', found end of file"),
])
def test_error_positions(source, line, col, message):
    errors = compile_to_dict(source)["errors"]
    assert errors == [{"kind": "compile", "message": message, "line": line, "col": col}]


def test_too_deep_is_an_error_not_a_crash():
    source = "main var x; { let x <- " + "(" * 20_000 + "1" + ")" * 20_000 + " }."
    result = compile_to_dict(source)
    assert [e["kind"] for e in result["errors"]] == ["too_deep"]
    assert result["tokens"]


def test_uninitialized_variable_warns():
    result = compile_to_dict("main var x, y; { let x <- y + 1 }.")
    assert result["errors"] == []
    assert len(result["warnings"]) == 1
    assert "'y'" in result["warnings"][0]["message"]


def test_options_change_output():
    source = "main var a, b; { let a <- call InputNum; let b <- a * 2 + a * 2 }."
    optimized = compile_to_dict(source)
    unoptimized = compile_to_dict(source, optimize=False)
    assert optimized["ir"].count("mul") < unoptimized["ir"].count("mul")
    with_dominators = compile_to_dict(source, dominators=True)
    assert "dom" in with_dominators["dot"] and "dom" not in optimized["dot"]


def test_json_matches_dict():
    source = "main var x; { let x <- 1 }."
    assert json.loads(compile_to_json(source)) == compile_to_dict(source)


@pytest.fixture
def restore_recursion_limit():
    limit = sys.getrecursionlimit()
    yield
    sys.setrecursionlimit(limit)


def test_cli_json_success(tmp_path, capsys, restore_recursion_limit):
    program = tmp_path / "ok.smpl"
    program.write_text("main var x; { let x <- 1 }.")
    assert main([str(program), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["errors"] == []


def test_cli_json_error_exit_code(tmp_path, capsys, restore_recursion_limit):
    program = tmp_path / "bad.smpl"
    program.write_text("main var x; { let x <- 1 $ }.")
    assert main([str(program), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["errors"][0]["line"] == 1