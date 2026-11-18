import os
from pathlib import Path

import pytest

from idom import ExecutionError, compile_source
from idom.api import compile_to_dict

TESTS_DIR = Path(__file__).parent
PROGRAMS_DIR = TESTS_DIR / "programs"
EXPECTED_DIR = TESTS_DIR / "expected"
UPDATE = os.environ.get("UPDATE_SNAPSHOTS") == "1"

PROGRAMS = sorted(PROGRAMS_DIR.glob("*.smpl"))

INPUT_SETS = [(), (0, 0, 0), (3, 5, 2), (-4, 7, 1), (10, 10, 10), (1, 2, 3, 4, 5, 6)]
MAX_STEPS = 200_000


def read(path):
    with open(path, newline="") as f:
        return f.read()


def check_snapshot(path, actual):
    if UPDATE:
        EXPECTED_DIR.mkdir(exist_ok=True)
        path.write_text(actual)
        return
    if not path.exists():
        pytest.fail(f"no saved output {path.name}; run: UPDATE_SNAPSHOTS=1 pytest")
    assert actual == path.read_text(), f"output differs from {path.name}"


def test_programs_were_found():
    assert PROGRAMS, f"no .smpl files in {PROGRAMS_DIR}"


@pytest.mark.parametrize("path", PROGRAMS, ids=lambda p: p.stem)
def test_compiles_without_errors(path):
    result = compile_to_dict(read(path))
    assert result["errors"] == []
    assert result["ir"] and result["dot"]


@pytest.mark.parametrize("path", PROGRAMS, ids=lambda p: p.stem)
def test_saved_output(path):
    source = read(path)
    optimized = compile_source(source)
    unoptimized = compile_source(source, optimize_ir=False)
    check_snapshot(EXPECTED_DIR / f"{path.stem}.ir", optimized.ir_text())
    check_snapshot(EXPECTED_DIR / f"{path.stem}.dot", optimized.dot())
    check_snapshot(EXPECTED_DIR / f"{path.stem}.noopt.ir", unoptimized.ir_text())


@pytest.mark.parametrize("path", PROGRAMS, ids=lambda p: p.stem)
def test_compiling_twice_gives_identical_output(path):
    source = read(path)
    assert compile_to_dict(source) == compile_to_dict(source)


def run(compilation, inputs):
    try:
        return ("ok", compilation.run(inputs, max_steps=MAX_STEPS))
    except ExecutionError as e:
        return ("error", e.kind)


@pytest.mark.parametrize("path", PROGRAMS, ids=lambda p: p.stem)
def test_optimization_preserves_behavior(path):
    source = read(path)
    optimized = compile_source(source)
    unoptimized = compile_source(source, optimize_ir=False)
    for inputs in INPUT_SETS:
        a, b = run(optimized, inputs), run(unoptimized, inputs)
        if ("error", "steps") in (a, b):
            continue
        assert a == b, f"inputs {inputs}: optimized {a}, unoptimized {b}"