from idom.ir import BRANCH_OPS, WORD_SIZE


class ExecutionError(Exception):
    def __init__(self, kind, message):
        self.kind = kind
        super().__init__(message)


def divide(a, b):
    if b == 0:
        raise ExecutionError("div0", "division by zero")
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


_BRANCH_TAKEN = {
    "bne": lambda c: c != 0, "beq": lambda c: c == 0, "blt": lambda c: c < 0,
    "ble": lambda c: c <= 0, "bgt": lambda c: c > 0, "bge": lambda c: c >= 0,
}

_ARITH = {
    "add": lambda a, b: a + b,
    "sub": lambda a, b: a - b,
    "mul": lambda a, b: a * b,
    "div": divide,
    "cmp": lambda a, b: a - b,
}


class Machine:
    def __init__(self, program, inputs=(), max_steps=1_000_000, max_depth=200):
        self.program = program
        self.inputs = list(inputs)
        self.output = []
        self.steps = 0
        self.max_steps = max_steps
        self.max_depth = max_depth
        self.depth = 0

    def run(self):
        self.call(self.program.main, [])
        return self.output

    def call(self, fn, args):
        self.depth += 1
        if self.depth > self.max_depth:
            raise ExecutionError("depth", "call depth limit exceeded")
        values = {}
        arrays = {a: [0] * a.length for a in fn.arrays}
        prev, block = None, fn.entry
        try:
            while True:
                if block.phis:
                    k = block.preds.index(prev)
                    incoming = [values[phi.operands[k]] for phi in block.phis]
                    for phi, v in zip(block.phis, incoming):
                        values[phi] = v
                nxt = block.fallthrough
                for ins in block.instrs:
                    self.steps += 1
                    if self.steps > self.max_steps:
                        raise ExecutionError("steps", "step limit exceeded")
                    op = ins.op
                    ops = [values[v] for v in ins.operands]
                    if op in _ARITH:
                        values[ins] = _ARITH[op](*ops)
                    elif op == "empty":
                        pass
                    elif op == "const":
                        values[ins] = ins.value
                    elif op == "addr":
                        values[ins] = arrays[ins.array]
                    elif op == "adda":
                        values[ins] = (ops[1], ops[0])      # (storage, byte offset)
                    elif op == "load":
                        storage, index = self._element(ops[0], ins)
                        values[ins] = storage[index]
                    elif op == "store":
                        storage, index = self._element(ops[0], ins)
                        storage[index] = ops[1]
                    elif op == "param":
                        values[ins] = args[ins.value]
                    elif op == "read":
                        if not self.inputs:
                            raise ExecutionError("input", "InputNum: no more input")
                        values[ins] = self.inputs.pop(0)
                    elif op == "write":
                        self.output.append(ops[0])
                    elif op == "writeNL":
                        self.output.append("\n")
                    elif op == "call":
                        values[ins] = self.call(ins.callee, ops)
                    elif op == "bra":
                        nxt = ins.target
                        break
                    elif op in BRANCH_OPS:
                        if _BRANCH_TAKEN[op](ops[0]):
                            nxt = ins.target
                        break
                    elif op == "ret":
                        return ops[0] if ops else 0
                    elif op == "end":
                        return 0
                    else:
                        raise RuntimeError(f"cannot execute {ins!r}")
                if nxt is None:
                    raise RuntimeError(f"{fn.name}: fell off the end of {block.name}")
                prev, block = block, nxt
        finally:
            self.depth -= 1

    @staticmethod
    def _element(address, ins):
        storage, offset = address
        index = offset // WORD_SIZE
        if offset % WORD_SIZE or not 0 <= index < len(storage):
            raise ExecutionError("bounds", f"array {ins.array.name}: index {index} out of "
                                           f"bounds")
        return storage, index


def run(program, inputs=(), **limits):
    return Machine(program, inputs, **limits).run()
