from idom.ir import PURE_OPS, Instruction
from idom.ssa import MULTIPLE, trivial_phi_value


def reachable_blocks(fn):
    seen, stack = set(), [fn.entry]
    while stack:
        b = stack.pop()
        if b not in seen:
            seen.add(b)
            stack.extend(b.succs)
    return seen


def remove_unreachable_blocks(fn):
    live = reachable_blocks(fn)
    for b in fn.blocks:
        if b not in live:
            for instr in b.all_instructions():
                instr.drop_operands()
    for b in fn.blocks:
        if b in live:
            for k in reversed(range(len(b.preds))):
                if b.preds[k] not in live:
                    b.preds.pop(k)
                    for phi in b.phis:
                        phi.remove_operand(k)
    fn.blocks = [b for b in fn.blocks if b in live]


def constant_zero(fn):
    for instr in fn.entry.instrs:
        if instr.op == "const" and instr.value == 0:
            return instr
    instr = Instruction("const", value=0)
    instr.block = fn.entry
    fn.entry.instrs.insert(0, instr)
    return instr


def remove_trivial_phis(fn):
    changed = True
    while changed:
        changed = False
        for b in fn.blocks:
            for phi in list(b.phis):
                same = trivial_phi_value(phi)
                if same is MULTIPLE:
                    continue
                if same is None:
                    same = constant_zero(fn)
                phi.drop_operands()
                phi.replace_all_uses_with(same)
                b.phis.remove(phi)
                changed = True


def reverse_postorder(fn):
    order, seen = [], {fn.entry}
    stack = [(fn.entry, iter(fn.entry.succs))]
    while stack:
        block, it = stack[-1]
        for s in it:
            if s not in seen:
                seen.add(s)
                stack.append((s, iter(s.succs)))
                break
        else:
            stack.pop()
            order.append(block)
    order.reverse()
    return order


def compute_dominators(fn):
    order = reverse_postorder(fn)
    rank = {b: i for i, b in enumerate(order)}
    idom = {fn.entry: fn.entry}

    def intersect(a, b):
        while a is not b:
            while rank[a] > rank[b]:
                a = idom[a]
            while rank[b] > rank[a]:
                b = idom[b]
        return a

    changed = True
    while changed:
        changed = False
        for b in order[1:]:
            preds = [p for p in b.preds if p in idom]
            new = preds[0]
            for p in preds[1:]:
                new = intersect(p, new)
            if idom.get(b) is not new:
                idom[b] = new
                changed = True

    for b in fn.blocks:
        b.dom_children = []
        b.idom = None
    for b in order[1:]:
        b.idom = idom[b]
        idom[b].dom_children.append(b)
    return order


def dominates(a, b):
    while b is not None:
        if b is a:
            return True
        b = b.idom
    return False


def arrays_stored_between(idom, block, stores):
    killed, seen = set(), set()
    stack = list(block.preds)
    while stack:
        b = stack.pop()
        if b is idom or b in seen:
            continue
        seen.add(b)
        killed |= stores[b]
        stack.extend(b.preds)
    return killed


class _Scope:
    def __init__(self, killed):
        self.table = {}
        self.killed = set(killed)


def eliminate_common_subexpressions(fn):
    compute_dominators(fn)
    stores = {b: {i.array for i in b.instrs if i.op == "store"} for b in fn.blocks}
    scopes = []
    removed = 0

    def lookup(key, array=None):
        for scope in reversed(scopes):
            if key in scope.table:
                return scope.table[key]
            if array is not None and array in scope.killed:
                return None
        return None

    def visit(block):
        nonlocal removed
        killed = arrays_stored_between(block.idom, block, stores) if block.idom else ()
        scope = _Scope(killed)
        scopes.append(scope)
        for instr in list(block.instrs):
            if instr.op in PURE_OPS:
                key, array = instr.key(), None
            elif instr.op == "load":
                key, array = ("load", instr.operands[0]), instr.array
            elif instr.op == "store":
                scope.table = {k: v for k, v in scope.table.items()
                               if not (k[0] == "load" and v.array is instr.array)}
                scope.killed.add(instr.array)
                continue
            else:
                continue
            found = lookup(key, array)
            if found is None:
                scope.table[key] = instr
            else:
                instr.replace_all_uses_with(found)
                instr.drop_operands()
                block.instrs.remove(instr)
                removed += 1
        for child in block.dom_children:
            visit(child)
        scopes.pop()

    visit(fn.entry)
    return removed


def optimize(program):
    for fn in program.all_functions:
        remove_unreachable_blocks(fn)
        remove_trivial_phis(fn)
        eliminate_common_subexpressions(fn)
        remove_trivial_phis(fn)
    finish(program)


def prepare_unoptimized(program):
    for fn in program.all_functions:
        remove_unreachable_blocks(fn)
        remove_trivial_phis(fn)
    finish(program)


def finish(program):
    for fn in program.all_functions:
        for b in fn.blocks:
            b.ensure_not_empty()
        compute_dominators(fn)
    program.renumber()


class VerifyError(AssertionError):
    pass


def verify(program):
    for fn in program.all_functions:
        compute_dominators(fn)
        live = set(fn.blocks)
        defined_in = {}
        for b in fn.blocks:
            for i in b.all_instructions():
                if i.block is not b:
                    raise VerifyError(f"{fn.name}: {i} has wrong block")
                defined_in[i] = b
        position = {}
        for b in fn.blocks:
            for pos, i in enumerate(b.all_instructions()):
                position[i] = pos
            for i in b.instrs[:-1]:
                if i.is_terminator:
                    raise VerifyError(f"{fn.name}: terminator {i} not at end of {b.name}")
            for s in b.succs:
                if s not in live:
                    raise VerifyError(f"{fn.name}: {b.name} jumps to a removed block")
                if b not in s.preds:
                    raise VerifyError(f"{fn.name}: {b.name} missing from preds of {s.name}")
            for p in b.preds:
                if b not in p.succs:
                    raise VerifyError(f"{fn.name}: {p.name} listed as pred of {b.name}")
            if len(set(map(id, b.preds))) != len(b.preds):
                raise VerifyError(f"{fn.name}: duplicate predecessor in {b.name}")
            for phi in b.phis:
                if len(phi.operands) != len(b.preds):
                    raise VerifyError(f"{fn.name}: {phi} has {len(phi.operands)} operands, "
                                      f"{b.name} has {len(b.preds)} preds")
        for b in fn.blocks:
            for i in b.all_instructions():
                for k, v in enumerate(i.operands):
                    if v not in defined_in:
                        raise VerifyError(f"{fn.name}: {i} uses a deleted value {v!r}")
                    if v is i and i.op != "phi":
                        raise VerifyError(f"{fn.name}: {i} uses itself")
                    if v.users.count(i) != i.operands.count(v):
                        raise VerifyError(f"{fn.name}: use list of {v} out of sync with {i}")
                    d = defined_in[v]
                    if i.op == "phi":
                        if not dominates(d, b.preds[k]):
                            raise VerifyError(f"{fn.name}: phi operand {v} does not dominate "
                                              f"{b.preds[k].name}")
                    elif d is b:
                        if position[v] >= position[i]:
                            raise VerifyError(f"{fn.name}: {v} used before definition in {i}")
                    elif not dominates(d, b):
                        raise VerifyError(f"{fn.name}: {v} does not dominate its use {i}")
                for u in i.users:
                    if u not in defined_in:
                        raise VerifyError(f"{fn.name}: {i} has a deleted user {u!r}")
