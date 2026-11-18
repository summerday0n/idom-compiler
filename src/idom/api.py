import json

from idom import compile_source
from idom.errors import CompileError
from idom.lexer import EOF, IDENT, INVALID, KEYWORDS, NUMBER, tokenize
from idom.optimize import VerifyError
from idom.parser import BUILTINS

OPERATORS = {"<-", "==", "!=", "<=", ">=", "<", ">", "+", "-", "*", "/"}

def token_category(tok):
    if tok.kind in KEYWORDS:
        return "keyword"
    if tok.kind == IDENT:
        return "builtin" if tok.text in BUILTINS else "identifier"
    if tok.kind == NUMBER:
        return "number"
    if tok.kind in OPERATORS:
        return "operator"
    if tok.kind == INVALID:
        return "invalid"
    return "punctuation"

def token_to_dict(tok):
    return {
        "category": token_category(tok),
        "text": tok.text,
        "line": tok.line,
        "col": tok.col,
        "length": len(tok.text),
    }

def error_to_dict(kind, message, line=None, col=None):
    return {"kind": kind, "message": message, "line": line, "col": col}

def compile_to_dict(source, optimize=True, dominators=False):
    tokens = [token_to_dict(tok) for tok in tokenize(source, tolerant=True) if tok.kind != EOF]
    warnings = []
    errors = []
    ir = dot = None
    try:
        compilation = compile_source(source, optimize_ir=optimize, check=True, warn=warnings.append)
        ir = compilation.ir_text(show_dominators=dominators)
        dot = compilation.dot(show_dominators=dominators)
    except CompileError as e:
        errors.append(error_to_dict("compile", e.message, e.line, e.col))
    except RecursionError:
        errors.append(error_to_dict("too_deep", "recursion limit exceeded"))
    except VerifyError as e:
        errors.append(error_to_dict("internal", f"internal compiler error: {e}"))
    except Exception as e:
        errors.append(error_to_dict("internal", f"internal compiler error: {type(e).__name__}: {e}"))

    return {
        "tokens": tokens,
        "errors": errors,
        "warnings": [{"message": w} for w in warnings],
        "ir": ir,
        "dot": dot,
    }

def compile_to_json(source, optimize=True, dominators=False):
    return json.dumps(compile_to_dict(source, optimize, dominators))
