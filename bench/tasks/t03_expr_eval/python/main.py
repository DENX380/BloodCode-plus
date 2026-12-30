import sys

class Parser:
    def __init__(self, s: str, env: dict):
        self.s = s
        self.n = len(s)
        self.pos = 0
        self.env = env

    def skip_ws(self):
        while self.pos < self.n and self.s[self.pos] in " \t\r":
            self.pos += 1

    def parse_expr(self) -> int:
        acc = self.parse_term()
        while True:
            self.skip_ws()
            if self.pos < self.n and self.s[self.pos] == "+":
                self.pos += 1
                acc += self.parse_term()
            elif self.pos < self.n and self.s[self.pos] == "-":
                self.pos += 1
                acc -= self.parse_term()
            else:
                break
        return acc

    def parse_term(self) -> int:
        acc = self.parse_unary()
        while True:
            self.skip_ws()
            if self.pos < self.n and self.s[self.pos] == "*":
                self.pos += 1
                acc *= self.parse_unary()
            elif self.pos < self.n and self.s[self.pos] == "/":
                self.pos += 1
                rhs = self.parse_unary()
                if rhs == 0:
                    raise ValueError("div0")
                acc = int(acc / rhs)
            else:
                break
        return acc

    def parse_unary(self) -> int:
        self.skip_ws()
        if self.pos < self.n and self.s[self.pos] == "-":
            self.pos += 1
            return -self.parse_unary()
        return self.parse_primary()

    def parse_primary(self) -> int:
        self.skip_ws()
        if self.pos >= self.n:
            raise ValueError("eof")
        c = self.s[self.pos]
        if c == "(":
            self.pos += 1
            v = self.parse_expr()
            self.skip_ws()
            if self.pos >= self.n or self.s[self.pos] != ")":
                raise ValueError("paren")
            self.pos += 1
            return v
        if c.isdigit():
            st = self.pos
            while self.pos < self.n and self.s[self.pos].isdigit():
                self.pos += 1
            return int(self.s[st:self.pos])
        if c.isalpha() or c == "_":
            st = self.pos
            while self.pos < self.n and (self.s[self.pos].isalnum() or self.s[self.pos] == "_"):
                self.pos += 1
            name = self.s[st:self.pos]
            if name not in self.env:
                raise ValueError("undef")
            return self.env[name]
        raise ValueError("bad")

out = []
try:
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        p = Parser(line, {})
        while True:
            p.skip_ws()
            if line.startswith("let", p.pos) and p.pos + 3 < p.n and not (line[p.pos+3].isalnum() or line[p.pos+3] == "_"):
                p.pos += 3
                p.skip_ws()
                st = p.pos
                while p.pos < p.n and (line[p.pos].isalnum() or line[p.pos] == "_"):
                    p.pos += 1
                var = line[st:p.pos]
                p.skip_ws()
                if p.pos >= p.n or line[p.pos] != "=":
                    raise ValueError("eq")
                p.pos += 1
                val = p.parse_expr()
                p.skip_ws()
                if p.pos >= p.n or line[p.pos] != ";":
                    raise ValueError("semi")
                p.pos += 1
                p.env[var] = val
            else:
                break
        res = p.parse_expr()
        p.skip_ws()
        if p.pos != p.n:
            raise ValueError("trail")
        out.append(str(res))
except Exception:
    sys.exit(1)
sys.stdout.write("\n".join(out) + ("\n" if out else ""))
