# idom

An optimizing compiler front end for **smpl**, a small teaching language. idom parses smpl
programs into static single assignment (SSA) form, optimizes them, and draws the result as a
control-flow graph with Graphviz.

![Control-flow graph produced by idom](docs/example.svg)

*The graph for the example program below, with dominator edges turned on (`--dom`).*

## Features

- **Complete smpl front end:** variables, multi-dimensional arrays, `if`/`while`, functions
  (including recursion), and built-in I/O, with errors reported by line and column.
- **SSA construction** using the algorithm of Braun et al., with copy propagation built in.
- **Common subexpression elimination** over the dominator tree, including redundant array
  loads, while making sure a store in between is never skipped.
- **Functions as separate graphs**, with each call instruction linked to the function it calls.
- **Graphviz output:** basic blocks, fall-through and branch edges, an arrow from every call
  to its function, and optional dominator edges.
- **An IR interpreter** that runs compiled programs, so you can check that the optimized code
  gives the same results.
- **Self-checking:** every compile runs a verifier on the SSA form, and possibly uninitialized
  variables produce a warning.
- **No dependencies** beyond Python 3.10 or later. Graphviz is only needed to render images.

## Setup

```sh
git clone https://github.com/summerday0n/idom-compiler.git
cd idom-compiler
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -e .
```

This installs the `idom` command into the virtual environment. `-e` (editable) means changes to
the source take effect without reinstalling. Activate the environment again in each new
terminal before using `idom`.

To turn graphs into images, install [Graphviz](https://graphviz.org/download/), which provides
the `dot` command.

## Usage

```sh
idom tests/3max.smpl                        # print the optimized IR
idom tests/3max.smpl --run --input 3,9,4    # compile and run it (prints 9)
idom tests/3max.smpl --dot 3max.gv          # write the control-flow graph
dot -Tpng 3max.gv -o 3max.png               # render it with Graphviz
```

| Option | Effect |
|---|---|
| `--ir` | Print the IR as text (the default when no other output is chosen) |
| `--dot FILE` | Write the graph in Graphviz Dot format (`-` for standard output) |
| `--run` | Run the compiled program |
| `--input N,N,...` | Numbers for `InputNum` when running (otherwise read from standard input) |
| `--dom` | Show dominators: `dom` edges in the graph, `idom` notes in the text IR |
| `--no-opt` | Skip common subexpression elimination, to compare before and after |

`python -m idom` works the same as `idom`. You can also use the compiler from Python:

```python
from idom import compile_source

result = compile_source(open("tests/3max.smpl").read())
print(result.ir_text())
result.dot(show_dominators=True)    # Dot text
result.run([3, 9, 4])               # [9]
result.warnings                     # e.g. possibly uninitialized variables
```

## Example

Here's an example program (`tests/spec_example.smpl`):

```
main
var a, b, c, d, e; {
   let a <- call InputNum();
   let b <- a;
   let c <- b;
   let d <- b + c;
   let e <- a + b;
   if a < 0 then let d <- d + e; let a <- d else let d <- e fi;
   call OutputNum(a)
}.
```

`idom tests/spec_example.smpl` compiles it to:

```
main
  BB0:
    1: const #0
    -> BB1
  BB1:    ; preds BB0
    2: read
    3: add (2) (2)
    4: cmp (2) (1)
    5: bge (4) (8)
    -> BB2
  BB2:    ; preds BB1
    6: add (3) (3)
    7: bra (9)
  BB3:    ; preds BB1
    8: <empty>
    -> BB4
  BB4:    ; preds BB2, BB3
    9: phi (6) (2)
    10: write (9)
    11: end
```

Each value is written as `(n)`, the number of the instruction that computes it. Some things to
notice:

- **Copy propagation:** `let b <- a` and `let c <- b` produce no instructions. Uses of `b` and `c`
  refer directly to the `read`, instruction `(2)`.
- **Common subexpression elimination:** `b + c` and `a + b` are the same computation, so both
  become the single `3: add (2) (2)`.
- **Branches:** `5: bge (4) (8)` jumps to instruction 8, the start of the else part, when
  `a < 0` is false. An empty block gets an `<empty>` placeholder, so a branch always has an
  instruction to jump to.
- **Phi:** BB4 is where the two paths meet. `9: phi (6) (2)` takes `a`'s value from whichever
  path ran: `d + e` from the then part, or the original input from the else part. No phi is made
  for `d`, because `d` is never read after the `if`.

## The smpl language

smpl was designed so that it can be parsed with a single token of lookahead, which is why
assignments start with `let` and calls with `call`.

```
main
var n;
function fact(k);
{
    if k <= 1 then return 1 fi;
    return k * call fact(k - 1)
};
{
    let n <- call InputNum();
    call OutputNum(call fact(n));
    call OutputNewLine
}.
```

- **Program:** `main`, then declarations, then function declarations, then `{ statements }.`
- **Declarations:** `var a, b;` for integers and `array[3][4] m;` for arrays.
- **Statements**, separated by `;`:
  - `let x <- expr` and `let m[i][j] <- expr`
  - `if cond then ... else ... fi` (`else` is optional)
  - `while cond do ... od`
  - `call f(args)`
  - `return expr`
- **Expressions:** integers with `+ - * /` and parentheses. Comparisons are `== != < <= > >=`.
- **Functions:** `function f(x, y); var t; { ... };`. Mark a function `void` if it returns
  nothing. Global variables are only visible in `main`.
- **Built-in functions:** `InputNum()` reads a number, `OutputNum(x)` prints one, and
  `OutputNewLine()` ends the line. A call with no arguments can leave out the parentheses.

Variables that may be read before they are assigned produce a warning and start at 0.

## How it works

**Intermediate representation.** Every value, constants included, is an instruction. Constants
live in each function's first block, `BB0`. A block lists its predecessors, and phi operand *k*
comes from predecessor *k*. A conditional branch is taken when its condition is false, so
`if a < b` compiles to `cmp` followed by `bge` to the else part. Arrays are stored row by row,
4 bytes per element.

**SSA construction** (`ssa.py`) follows Braun et al., *Simple and Efficient Construction of
Static Single Assignment Form* (CC 2013). An assignment only records which value a variable
holds at the end of the current block, which is why copies cost nothing. Reading a variable
looks back through earlier blocks, and a phi is added only where paths merge. A loop header
stays *unsealed* while its body is compiled: reads there create placeholder phis, which are
completed once the jump back to the header exists. Phis that merge a single value are removed
right away.

**Common subexpression elimination** (`optimize.py`) walks the dominator tree after
construction. An instruction is replaced by an identical one in a block that always runs before
it. `add` and `mul` are recognised in either operand order. Loads follow one extra rule: a load
reuses an earlier load of the same address only if no store to that array can happen in
between, whether in the same block, in the other branch of an `if`, or in a loop's body.

**Functions** each get their own graph. Parameters become `param` instructions. A
`call f (args…)` instruction is linked to `f`'s graph, and the Dot output draws an arrow from
each call to the function it calls.

**Verification.** Every compile ends by checking the SSA form: every value is defined before
each place it is used, phis have one operand per predecessor, and each block ends with its
branch. Breaking one of these rules raises an error instead of producing a wrong graph.

## Background

idom started as the main project of Advanced Compiler Construction, taught by
Prof. Michael Franz. The smpl language and the project's goals come from that
course's handout. idom is an extension, done as a personal project.

The algorithms come from:

- Braun, Buchwald, Hack, Leißa, Mallon and Zwinkau, *Simple and Efficient Construction of
  Static Single Assignment Form*, Compiler Construction 2013. Used for SSA construction.
- Cooper, Harvey and Kennedy, *A Simple, Fast Dominance Algorithm*, 2001. Used for dominators.