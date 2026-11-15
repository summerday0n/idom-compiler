PURE_OPS = {"add", "sub", "mul", "div", "cmp", "adda"}
COMMUTATIVE_OPS = {"add", "mul"}
BRANCH_OPS = {"bne", "beq", "blt", "ble", "bgt", "bge"}
TERMINATOR_OPS = BRANCH_OPS | {"bra", "ret", "end"}

NEGATED_BRANCH = {"==": "bne", "!=": "beq", "<": "bge", "<=": "bgt", ">": "ble", ">=": "blt"}

WORD_SIZE = 4


class Array:
    def __init__(self, name, dims):
        self.name = name
        self.dims = list(dims)
        self.length = 1
        for d in self.dims:
            self.length *= d

    def __repr__(self):
        return f"Array({self.name}{''.join(f'[{d}]' for d in self.dims)})"


class Instruction:
    def __init__(self, op, operands=(), *, value=None, array=None, callee=None,
                 target=None, var=None):
        self.id = None
        self.op = op
        self.operands = []
        self.users = []
        self.block = None
        self.value = value
        self.array = array
        self.callee = callee
        self.target = target
        self.var = var
        self.replaced_by = None
        for v in operands:
            self.add_operand(v)

    def add_operand(self, v):
        self.operands.append(v)
        v.users.append(self)

    def remove_operand(self, index):
        v = self.operands.pop(index)
        v.users.remove(self)

    def drop_operands(self):
        for v in self.operands:
            v.users.remove(self)
        self.operands = []

    def replace_all_uses_with(self, new):
        for user in list(dict.fromkeys(self.users)):
            for i, v in enumerate(user.operands):
                if v is self:
                    user.operands[i] = new
                    new.users.append(user)
        self.users = []
        self.replaced_by = new

    def resolve(self):
        v = self
        while v.replaced_by is not None:
            v = v.replaced_by
        return v

    @property
    def is_terminator(self):
        return self.op in TERMINATOR_OPS

    @property
    def target_instruction(self):
        return self.target.first_instruction if self.target is not None else None

    def key(self):
        if self.op not in PURE_OPS:
            return None
        ops = self.operands
        if self.op in COMMUTATIVE_OPS:
            ops = sorted(ops, key=id)
        return (self.op, *ops)

    def __repr__(self):
        return f"<{format_instruction(self)}>"


class Block:
    def __init__(self, function, sealed=True, unreachable=False):
        self.function = function
        self.index = None
        self.phis = []
        self.instrs = []
        self.preds = []
        self.fallthrough = None
        self.sealed = sealed
        self.unreachable = unreachable
        self.idom = None
        self.dom_children = []

    @property
    def terminator(self):
        if self.instrs and self.instrs[-1].is_terminator:
            return self.instrs[-1]
        return None

    @property
    def branch_target(self):
        t = self.terminator
        return t.target if t is not None else None

    @property
    def succs(self):
        return [b for b in (self.fallthrough, self.branch_target) if b is not None]

    def all_instructions(self):
        return self.phis + self.instrs

    @property
    def first_instruction(self):
        if self.phis:
            return self.phis[0]
        return self.instrs[0] if self.instrs else None

    def ensure_not_empty(self):
        if not self.phis and not self.instrs:
            placeholder = Instruction("empty")
            placeholder.block = self
            self.instrs.append(placeholder)

    @property
    def name(self):
        return f"BB{self.index}"

    def __repr__(self):
        return f"<{self.function.name}:{self.name}>"


class Function:
    def __init__(self, name, is_void=False, is_main=False):
        self.name = name
        self.is_void = is_void
        self.is_main = is_main
        self.params = []
        self.arrays = []
        self.blocks = []
        self.entry = None
        self.defined = is_main

    def renumber_blocks(self):
        for i, b in enumerate(self.blocks):
            b.index = i

    def instructions(self):
        for b in self.blocks:
            yield from b.all_instructions()


class Program:
    def __init__(self, main, functions):
        self.main = main
        self.functions = functions

    @property
    def all_functions(self):
        return [self.main] + self.functions

    def renumber(self):
        n = 1
        for fn in self.all_functions:
            fn.renumber_blocks()
            for instr in fn.instructions():
                instr.id = n
                n += 1


def _ref(v):
    return f"({v.id})"


def _target_ref(branch):
    first = branch.target_instruction
    if first is None or first.id is None:
        return branch.target.name
    return _ref(first)


def format_instruction(instr):
    op, ops = instr.op, instr.operands
    if op == "const":
        body = f"const #{instr.value}"
    elif op == "addr":
        body = f"addr {instr.array.name}"
    elif op == "param":
        body = f"param #{instr.value} {instr.var}"
    elif op == "call":
        body = " ".join([f"call {instr.callee.name}"] + [_ref(v) for v in ops])
    elif op in BRANCH_OPS:
        body = f"{op} {_ref(ops[0])} {_target_ref(instr)}"
    elif op == "bra":
        body = f"bra {_target_ref(instr)}"
    elif op == "empty":
        body = "<empty>"
    else:
        body = " ".join([op] + [_ref(v) for v in ops])
    return f"{instr.id}: {body}"


def format_program(program, show_dominators=False):
    lines = []
    for fn in program.all_functions:
        if fn.is_main:
            lines.append("main")
        else:
            kind = "void function" if fn.is_void else "function"
            lines.append(f"{kind} {fn.name}({', '.join(fn.params)})")
        for b in fn.blocks:
            preds = ", ".join(p.name for p in b.preds)
            extra = []
            if preds:
                extra.append(f"preds {preds}")
            if show_dominators and b.idom is not None:
                extra.append(f"idom {b.idom.name}")
            lines.append(f"  {b.name}:" + (f"    ; {'; '.join(extra)}" if extra else ""))
            for instr in b.all_instructions():
                lines.append(f"    {format_instruction(instr)}")
            if b.fallthrough is not None:
                lines.append(f"    -> {b.fallthrough.name}")
        lines.append("")
    return "\n".join(lines)
