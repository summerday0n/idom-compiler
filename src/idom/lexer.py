from dataclasses import dataclass

from idom.errors import CompileError

KEYWORDS = {
    "let", "call", "if", "then", "else", "fi", "while", "do", "od",
    "return", "var", "array", "void", "function", "main",
}

SYMBOLS = ["<-", "==", "!=", "<=", ">=", "<", ">",
           "+", "-", "*", "/", "(", ")", "[", "]", "{", "}", ";", ",", "."]

RELATIONAL_OPS = {"==", "!=", "<", "<=", ">", ">="}

IDENT = "ident"
NUMBER = "number"
EOF = "eof"
INVALID = "invalid"


@dataclass(frozen=True)
class Token:
    kind: str     # IDENT, NUMBER, EOF, INVALID, keyword, symbol
    text: str
    line: int
    col: int

    @property
    def value(self):
        return int(self.text)

    def __str__(self):
        return "end of file" if self.kind == EOF else repr(self.text)


def tokenize(source, tolerant=False):
    tokens = []
    i, line, line_start = 0, 1, 0
    n = len(source)
    while True:
        while i < n and source[i] in " \t\r\n":
            if source[i] == "\n":
                line += 1
                line_start = i + 1
            i += 1
        col = i - line_start + 1
        if i >= n:
            tokens.append(Token(EOF, "", line, col))
            return tokens
        c = source[i]
        if c.isalpha():
            j = i + 1
            while j < n and source[j].isalnum():
                j += 1
            word = source[i:j]
            tokens.append(Token(word if word in KEYWORDS else IDENT, word, line, col))
            i = j
        elif c.isdigit():
            j = i + 1
            while j < n and source[j].isdigit():
                j += 1
            tokens.append(Token(NUMBER, source[i:j], line, col))
            i = j
        else:
            for sym in SYMBOLS:
                if source.startswith(sym, i):
                    tokens.append(Token(sym, sym, line, col))
                    i += len(sym)
                    break
            else:
                if not tolerant:
                    raise CompileError(f"unexpected character {c!r}", line, col)
                tokens.append(Token(INVALID, c, line, col))
                i += 1


class Lexer:
    def __init__(self, source):
        self.tokens = tokenize(source)
        self.pos = 0

    @property
    def peek(self):
        return self.tokens[self.pos]

    def at(self, *kinds):
        return self.peek.kind in kinds

    def next(self):
        tok = self.tokens[self.pos]
        if tok.kind != EOF:
            self.pos += 1
        return tok

    def accept(self, kind):
        if self.peek.kind == kind:
            return self.next()
        return None

    def expect(self, kind, what=None):
        tok = self.peek
        if tok.kind != kind:
            raise CompileError(f"expected {what or repr(kind)}, found {tok}", tok.line, tok.col)
        return self.next()
