import argparse
import json
import sys

from . import CompileError, ExecutionError, compile_source
from .api import compile_to_dict


def main(argv=None):
    ap = argparse.ArgumentParser(prog="idom", description="Compile an smpl program to SSA IR.")
    ap.add_argument("source", help="smpl source file")
    ap.add_argument("--dot", metavar="FILE", help="write the IR graph in Graphviz Dot format "
                                                 "('-' for stdout)")
    ap.add_argument("--ir", action="store_true", help="print the IR as text (default if no "
                                                      "other output is chosen)")
    ap.add_argument("--run", action="store_true", help="execute the IR")
    ap.add_argument("--input", metavar="N,N,...", default=None,
                    help="numbers for InputNum when running (default: read from stdin)")
    ap.add_argument("--no-opt", action="store_true", help="skip common subexpression "
                                                          "elimination")
    ap.add_argument("--dom", action="store_true", help="show dominators: 'dom' edges in the Dot graph")
    ap.add_argument("--json", action="store_true", help="print tokens, errors, warnings, IR and Dot as JSON")
    args = ap.parse_args(argv)

    sys.setrecursionlimit(10_000)
    with open(args.source) as f:
        source = f.read()
    if args.json:
        result = compile_to_dict(source, optimize=not args.no_opt, dominators=args.dom)
        print(json.dumps(result, indent=2))
        return 1 if result["errors"] else 0
    try:
        result = compile_source(source, optimize_ir=not args.no_opt,
                                warn=lambda m: print(m, file=sys.stderr))
    except CompileError as e:
        print(f"{args.source}:{e}", file=sys.stderr)
        return 1

    if args.ir or not (args.dot or args.run):
        print(result.ir_text(show_dominators=args.dom))
    if args.dot:
        text = result.dot(show_dominators=args.dom)
        if args.dot == "-":
            sys.stdout.write(text)
        else:
            with open(args.dot, "w") as f:
                f.write(text)
    if args.run:
        if args.input is not None:
            inputs = [int(x) for x in args.input.replace(",", " ").split()]
        else:
            inputs = [int(x) for x in sys.stdin.read().split()]
        try:
            output = result.run(inputs)
        except ExecutionError as e:
            print(f"runtime error: {e}", file=sys.stderr)
            return 2
        sys.stdout.write(format_output(output))
    return 0


def format_output(output):
    lines, line = [], []
    for item in output:
        if item == "\n":
            lines.append(" ".join(line))
            line = []
        else:
            line.append(str(item))
    if line:
        lines.append(" ".join(line))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
