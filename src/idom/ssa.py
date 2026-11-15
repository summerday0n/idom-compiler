from collections import defaultdict

from idom.ir import Block, Instruction


MULTIPLE = object()


def trivial_phi_value(phi):
    same = None
    for v in phi.operands:
        if v is phi or v is same:
            continue
        if same is not None:
            return MULTIPLE
        same = v
    return same


def try_remove_trivial_phi(phi, undefined):
    if phi.replaced_by is not None:
        return phi.resolve()
    if not phi.block.sealed:
        return phi
    same = trivial_phi_value(phi)
    if same is MULTIPLE:
        return phi
    if same is None:
        same = undefined()
    phi_users = [u for u in dict.fromkeys(phi.users) if u is not phi and u.op == "phi"]
    phi.drop_operands()
    phi.replace_all_uses_with(same)
    phi.block.phis.remove(phi)
    for user in phi_users:
        try_remove_trivial_phi(user, undefined)
    return same.resolve()


class FunctionBuilder:
    def __init__(self, function, warn):
        self.fn = function
        self.warn = warn
        self.defs = defaultdict(dict)
        self.incomplete = defaultdict(dict)
        self.consts = {}
        self.addrs = {}
        self.warned = set()
        self.fn.entry = self.new_block()
        self.current = self.new_block()
        self.fall_through(self.fn.entry, self.current)

    def new_block(self, sealed=True, unreachable=False):
        b = Block(self.fn, sealed=sealed, unreachable=unreachable)
        self.fn.blocks.append(b)
        return b

    @staticmethod
    def fall_through(src, dst):
        src.fallthrough = dst
        dst.preds.append(src)

    def branch(self, op, cond, target=None):
        operands = [cond] if cond is not None else []
        instr = self.emit(op, *operands, target=target)
        if target is not None:
            target.preds.append(self.current)
        return instr

    @staticmethod
    def set_target(branch_instr, target):
        branch_instr.target = target
        target.preds.append(branch_instr.block)

    def start_unreachable_block(self):
        self.current = self.new_block(unreachable=True)

    def emit(self, op, *operands, **attrs):
        instr = Instruction(op, operands, **attrs)
        instr.block = self.current
        self.current.instrs.append(instr)
        return instr

    def const(self, n):
        if n not in self.consts:
            instr = Instruction("const", value=n)
            instr.block = self.fn.entry
            self.fn.entry.instrs.append(instr)
            self.consts[n] = instr
        return self.consts[n]

    def array_base(self, array):
        if array not in self.addrs:
            instr = Instruction("addr", array=array)
            instr.block = self.fn.entry
            self.fn.entry.instrs.append(instr)
            self.addrs[array] = instr
        return self.addrs[array]

    def new_phi(self, block, var):
        phi = Instruction("phi", var=var)
        phi.block = block
        block.phis.append(phi)
        return phi

    def write(self, var, value, block=None):
        self.defs[var][block or self.current] = value

    def read(self, var, block=None):
        block = block or self.current
        if block in self.defs[var]:
            value = self.defs[var][block].resolve()
            self.defs[var][block] = value
            return value
        return self._read_recursive(var, block)

    def _read_recursive(self, var, block):
        if not block.sealed:
            value = self.new_phi(block, var)
            self.incomplete[block][var] = value
        elif not block.preds:
            if not block.unreachable and var not in self.warned:
                self.warned.add(var)
                where = "" if self.fn.is_main else f" in function {self.fn.name}"
                self.warn(f"warning: variable '{var}'{where} may be used uninitialized; "
                          f"assuming 0")
            value = self.const(0)
        elif len(block.preds) == 1:
            value = self.read(var, block.preds[0])
        else:
            phi = self.new_phi(block, var)
            self.write(var, phi, block)
            value = self._complete_phi(var, phi)
        self.write(var, value, block)
        return value

    def _complete_phi(self, var, phi):
        for pred in phi.block.preds:
            phi.add_operand(self.read(var, pred))
        return try_remove_trivial_phi(phi, lambda: self.const(0))

    def seal(self, block):
        block.sealed = True
        for var, phi in self.incomplete.pop(block, {}).items():
            self._complete_phi(var, phi)
