from idom.ir import format_instruction

_RECORD_SPECIAL = str.maketrans({c: "\\" + c for c in '{}|<>"'})


def _escape(text):
    return text.translate(_RECORD_SPECIAL)


def _port(instr):
    return f"i{instr.id}"


def _cell(instr):
    text = _escape(format_instruction(instr)) + "\\l"
    if instr.op == "call":
        text = f"<{_port(instr)}> {text}"
    return text


def _node(fn, block):
    return f"bb{block.index}" if fn.is_main else f"{fn.name}_bb{block.index}"


def to_dot(program, show_dominators=False, show_calls=True):
    lines = [
        "digraph G {",
        "  graph [fontname=\"Courier\"];",
        "  node [fontname=\"Courier\", style=rounded, shape=record];",
        "  edge [fontname=\"Courier\"];"]
    calls = []
    for fn in program.all_functions:
        indent = "  "
        if not fn.is_main:
            params = ", ".join(fn.params)
            lines.append(f"  subgraph cluster_{fn.name} {{")
            lines.append(f"    label=\"function {fn.name}({params})\";")
            lines.append("    bgcolor=lightgrey;")
            lines.append("    node [shape=record, style=\"rounded, filled\",fillcolor=white];")
            indent = "    "
        for b in fn.blocks:
            body = [_cell(i) for i in b.all_instructions()]
            if not body:
                body = ["\\<empty\\>"]
            title = f"join\\n{b.name}" if len(b.preds) > 1 else b.name
            if not fn.is_main and b is fn.entry:
                title = f"{fn.name}\\n{b.name}"
            lines.append(f"{indent}{_node(fn, b)} [label=\"<b>{title} | "
                         f"{{{'|'.join(body)}}}\"];")
            calls += [(fn, b, i) for i in b.instrs if i.op == "call"]
        for b in fn.blocks:
            target = b.branch_target
            if b.fallthrough is not None:
                lines.append(f"{indent}{_node(fn, b)}:s -> {_node(fn, b.fallthrough)}:n "
                             f"[label=\"fall-through\"];")
            if target is not None:
                lines.append(f"{indent}{_node(fn, b)}:s -> {_node(fn, target)}:n "
                             f"[label=\"branch\"];")
        if show_dominators:
            for b in fn.blocks:
                if b.idom is not None:
                    lines.append(f"{indent}{_node(fn, b.idom)}:b -> {_node(fn, b)}:b "
                                 f"[color=blue, style=dotted, label=\"dom\"];")
        if not fn.is_main:
            lines.append("  }")
    if show_calls:
        for fn, b, call in calls:
            callee = call.callee
            lines.append(f"  {_node(fn, b)}:{_port(call)}:e -> {_node(callee, callee.entry)}:b:w"
                         f"[color=red, style=dashed];")
    lines.append("}")
    return "\n".join(lines) + "\n"
