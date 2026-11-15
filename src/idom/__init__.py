from dataclasses import dataclass, field

from idom.dot import to_dot
from idom.errors import CompileError
from idom.interp import ExecutionError, run
from idom.ir import Program, format_program
from idom.optimize import optimize, prepare_unoptimized, verify
from idom.parser import parse

__all__ = ["compile_source", "CompileError", "ExecutionError", "Compilation"]


@dataclass
class Compilation:
    program: Program
    warnings: list = field(default_factory=list)

    def ir_text(self, show_dominators=False):
        return format_program(self.program, show_dominators)

    def dot(self, **options):
        return to_dot(self.program, **options)

    def run(self, inputs=(), **limits):
        return run(self.program, inputs, **limits)


def compile_source(source, optimize_ir=True, check=True, warn=None):
    program, warnings = parse(source, warn)
    if optimize_ir:
        optimize(program)
    else:
        prepare_unoptimized(program)
    if check:
        verify(program)
    return Compilation(program, warnings)
