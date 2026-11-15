from idom.errors import CompileError
from idom.ir import NEGATED_BRANCH, WORD_SIZE, Array, Function, Program
from idom.lexer import EOF, IDENT, NUMBER, RELATIONAL_OPS, Lexer
from idom.ssa import FunctionBuilder

BUILTINS = {
    "InputNum": (0, True),
    "OutputNum": (1, False),
    "OutputNewLine": (0, False),
}

STATEMENT_START = {"let", "call", "if", "while", "return"}
EXPRESSION_START = {IDENT, NUMBER, "(", "call"}


class Scope:
    def __init__(self):
        self.scalars = set()
        self.arrays = {}

    def declared(self, name):
        return name in self.scalars or name in self.arrays


class Parser:
    def __init__(self, source, warn=None):
        self.lex = Lexer(source)
        self.warnings = []
        self._warn_sink = warn
        self.functions = {}         # name -> Function, declaration order
        self.calls = []         # (call instruction, nargs, needs value, token)
        self.b = None           # FunctionBuilder of the function being parsed
        self.scope = None

    def warn(self, message):
        self.warnings.append(message)
        if self._warn_sink:
            self._warn_sink(message)

    def error(self, message, tok=None):
        tok = tok or self.lex.peek
        raise CompileError(message, tok.line, tok.col)

    def parse(self):
        self.lex.expect("main")
        main = Function("main", is_main=True)
        main_scope = Scope()
        self.scope = main_scope
        while self.lex.at("var", "array"):
            self.var_decl(main)
        while self.lex.at("void", "function"):
            self.func_decl()
        self.scope = main_scope
        self.b = FunctionBuilder(main, self.warn)
        self.lex.expect("{")
        self.stat_sequence()
        self.lex.expect("}")
        self.lex.expect(".")
        self.lex.expect(EOF, "end of program after '.'")
        self.b.emit("end")
        self.check_calls()
        return Program(main, list(self.functions.values()))

    def var_decl(self, fn):
        tok = self.lex.next()
        dims = None
        if tok.kind == "array":
            dims = []
            while self.lex.accept("["):
                size = self.lex.expect(NUMBER, "array size")
                if size.value <= 0:
                    self.error("array dimension must be positive", size)
                dims.append(size.value)
                self.lex.expect("]")
            if not dims:
                self.error("expected '[' after 'array'")
        while True:
            name_tok = self.lex.expect(IDENT, "variable name")
            name = name_tok.text
            if self.scope.declared(name):
                self.error(f"'{name}' is already declared", name_tok)
            if dims is None:
                self.scope.scalars.add(name)
            else:
                array = Array(name, dims)
                self.scope.arrays[name] = array
                fn.arrays.append(array)
            if not self.lex.accept(","):
                break
        self.lex.expect(";")

    def func_decl(self):
        is_void = bool(self.lex.accept("void"))
        self.lex.expect("function")
        name_tok = self.lex.expect(IDENT, "function name")
        name = name_tok.text
        if name in BUILTINS:
            self.error(f"cannot redefine built-in function '{name}'", name_tok)
        fn = self.functions.get(name)
        if fn is not None and fn.defined:
            self.error(f"function '{name}' is already defined", name_tok)
        if fn is None:
            fn = self.functions[name] = Function(name)
        fn.is_void = is_void
        fn.defined = True

        self.scope = Scope()
        self.lex.expect("(")
        if not self.lex.at(")"):
            while True:
                p = self.lex.expect(IDENT, "parameter name")
                if p.text in self.scope.scalars:
                    self.error(f"duplicate parameter '{p.text}'", p)
                fn.params.append(p.text)
                self.scope.scalars.add(p.text)
                if not self.lex.accept(","):
                    break
        self.lex.expect(")")
        self.lex.expect(";")
        while self.lex.at("var", "array"):
            self.var_decl(fn)

        self.b = FunctionBuilder(fn, self.warn)
        for i, pname in enumerate(fn.params):
            self.b.write(pname, self.b.emit("param", value=i, var=pname))
        self.lex.expect("{")
        if not self.lex.at("}"):
            self.stat_sequence()
        self.lex.expect("}")
        self.lex.expect(";")
        self.emit_return(None)

    def check_calls(self):
        for name, fn in self.functions.items():
            if not fn.defined:
                tok = next(t for c, _, _, t in self.calls if c.callee is fn)
                self.error(f"call to undefined function '{name}'", tok)
        for call, nargs, needs_value, tok in self.calls:
            fn = call.callee
            if nargs != len(fn.params):
                self.error(f"function '{fn.name}' takes {len(fn.params)} argument(s), "
                           f"{nargs} given", tok)
            if needs_value and fn.is_void:
                self.error(f"void function '{fn.name}' used in an expression", tok)

    def stat_sequence(self):
        self.statement()
        while self.lex.accept(";"):
            if not self.lex.at(*STATEMENT_START):
                break
            self.statement()

    def statement(self):
        tok = self.lex.peek
        if tok.kind == "let":
            self.assignment()
        elif tok.kind == "call":
            self.func_call(needs_value=False)
        elif tok.kind == "if":
            self.if_statement()
        elif tok.kind == "while":
            self.while_statement()
        elif tok.kind == "return":
            self.return_statement()
        else:
            self.error(f"expected a statement, found {tok}")

    def assignment(self):
        self.lex.expect("let")
        name_tok = self.lex.expect(IDENT, "variable name")
        name = name_tok.text
        if name in self.scope.arrays:
            address, array = self.element_address(name_tok)
            self.lex.expect("<-")
            value = self.expression()
            self.b.emit("store", address, value, array=array)
        elif name in self.scope.scalars:
            if self.lex.at("["):
                self.error(f"'{name}' is not an array")
            self.lex.expect("<-")
            self.b.write(name, self.expression())
        else:
            self.error(f"undeclared variable '{name}'", name_tok)

    def if_statement(self):
        b = self.b
        self.lex.expect("if")
        to_else = self.relation()
        self.lex.expect("then")
        then_block = b.new_block()
        b.fall_through(b.current, then_block)
        b.current = then_block
        self.stat_sequence()
        then_end = b.current

        if self.lex.accept("else"):
            else_block = b.new_block()
            b.set_target(to_else, else_block)
            b.current = else_block
            self.stat_sequence()
            else_end = b.current
            join = b.new_block()
            b.current = then_end
            b.branch("bra", None, join)
            b.fall_through(else_end, join)
        else:
            join = b.new_block()
            b.current = then_end
            b.branch("bra", None, join)
            b.set_target(to_else, join)
        self.lex.expect("fi")
        b.current = join

    def while_statement(self):
        b = self.b
        self.lex.expect("while")
        header = b.new_block(sealed=False)
        b.fall_through(b.current, header)
        b.current = header
        to_exit = self.relation()
        self.lex.expect("do")
        body = b.new_block()
        b.fall_through(header, body)
        b.current = body
        self.stat_sequence()
        self.lex.expect("od")
        b.branch("bra", None, header)
        b.seal(header)
        exit_block = b.new_block()
        b.set_target(to_exit, exit_block)
        b.current = exit_block

    def return_statement(self):
        tok = self.lex.expect("return")
        value = None
        if self.lex.at(*EXPRESSION_START):
            value = self.expression()
            if self.b.fn.is_main or self.b.fn.is_void:
                self.error("cannot return a value from main or a void function", tok)
        self.emit_return(value)
        self.b.start_unreachable_block()

    def emit_return(self, value):
        if self.b.fn.is_main:
            self.b.emit("end")
        elif value is None:
            self.b.emit("ret")
        else:
            self.b.emit("ret", value)

    def relation(self):
        left = self.expression()
        op = self.lex.peek
        if op.kind not in RELATIONAL_OPS:
            self.error(f"expected a relational operator, found {op}")
        self.lex.next()
        right = self.expression()
        cmp = self.b.emit("cmp", left, right)
        return self.b.branch(NEGATED_BRANCH[op.kind], cmp)

    def expression(self):
        value = self.term()
        while self.lex.at("+", "-"):
            op = "add" if self.lex.next().kind == "+" else "sub"
            value = self.b.emit(op, value, self.term())
        return value

    def term(self):
        value = self.factor()
        while self.lex.at("*", "/"):
            op = "mul" if self.lex.next().kind == "*" else "div"
            value = self.b.emit(op, value, self.factor())
        return value

    def factor(self):
        tok = self.lex.peek
        if tok.kind == NUMBER:
            self.lex.next()
            return self.b.const(tok.value)
        if tok.kind == "(":
            self.lex.next()
            value = self.expression()
            self.lex.expect(")")
            return value
        if tok.kind == "call":
            return self.func_call(needs_value=True)
        if tok.kind == IDENT:
            self.lex.next()
            name = tok.text
            if name in self.scope.arrays:
                address, array = self.element_address(tok)
                return self.b.emit("load", address, array=array)
            if name in self.scope.scalars:
                if self.lex.at("["):
                    self.error(f"'{name}' is not an array")
                return self.b.read(name)
            self.error(f"undeclared variable '{name}'", tok)
        self.error(f"expected an expression, found {tok}")

    def element_address(self, name_tok):
        array = self.scope.arrays[name_tok.text]
        indices = []
        while self.lex.accept("["):
            indices.append(self.expression())
            self.lex.expect("]")
        if len(indices) != len(array.dims):
            self.error(f"array '{array.name}' needs {len(array.dims)} subscript(s), "
                       f"got {len(indices)}", name_tok)
        b = self.b
        index = indices[0]
        for dim, sub in zip(array.dims[1:], indices[1:]):
            index = b.emit("add", b.emit("mul", index, b.const(dim)), sub)
        offset = b.emit("mul", index, b.const(WORD_SIZE))
        return b.emit("adda", offset, b.array_base(array), array=array), array

    def func_call(self, needs_value):
        self.lex.expect("call")
        name_tok = self.lex.expect(IDENT, "function name")
        name = name_tok.text
        args = []
        if self.lex.accept("("):
            if not self.lex.at(")"):
                args.append(self.expression())
                while self.lex.accept(","):
                    args.append(self.expression())
            self.lex.expect(")")

        if name in BUILTINS:
            nargs, returns = BUILTINS[name]
            if len(args) != nargs:
                self.error(f"'{name}' takes {nargs} argument(s), {len(args)} given", name_tok)
            if needs_value and not returns:
                self.error(f"'{name}' does not return a value", name_tok)
            if name == "InputNum":
                return self.b.emit("read")
            if name == "OutputNum":
                return self.b.emit("write", args[0])
            return self.b.emit("writeNL")

        fn = self.functions.get(name)
        if fn is None:
            fn = self.functions[name] = Function(name)
        call = self.b.emit("call", *args, callee=fn)
        self.calls.append((call, len(args), needs_value, name_tok))
        return call


def parse(source, warn=None):
    parser = Parser(source, warn)
    return parser.parse(), parser.warnings
