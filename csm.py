#!/usr/bin/env python3
"""C-Simple (csm): linguagem científica simples, para rodar no terminal.

Um único arquivo, só biblioteca padrão do Python 3.8+.
Funciona igual em Windows, macOS e Linux.

    python csm.py                 abre o REPL
    python csm.py arquivo.csm     executa um programa
    python csm.py -e 'print(1+2)' executa uma linha
"""
import sys, re, math, os, csv, glob, time, random, subprocess, shutil, platform
import json, hashlib, zipfile, tempfile, urllib.request, urllib.parse, urllib.error

VERSION = "0.3.0"
SRC = []          # linhas do código atual (para mostrar erros)
ARGS = []         # argumentos passados ao script
MODULES = {"stats", "linalg", "io", "plot", "fs", "sh", "math", "text"}


# ───────────────────────── erros e controle de fluxo ─────────────────────────
class CsmError(Exception):
    def __init__(self, msg, line=None):
        super().__init__(msg)
        self.msg, self.line = msg, line

class Return(Exception):
    def __init__(self, v): self.v = v
class Break(Exception): pass
class Continue(Exception): pass


# ───────────────────────────────── valores ──────────────────────────────────
class Vec(list):
    """Vetor (e, aninhado, matriz). Operações são elemento a elemento."""

class Table:
    """Tabela com colunas nomeadas (estilo dataframe)."""
    def __init__(self, cols): self.cols = cols
    def nrows(self): return len(next(iter(self.cols.values()))) if self.cols else 0
    def filter(self, mask):
        if not isinstance(mask, list) or len(mask) != self.nrows():
            raise CsmError("where: a condição deve gerar um vec de verdadeiro/falso, um por linha")
        idx = [i for i, m in enumerate(mask) if m]
        return Table({k: Vec(c[i] for i in idx) for k, c in self.cols.items()})
    def row(self, i): return Vec(c[i] for c in self.cols.values())
    def show(self, n=10):
        rows = [[fmt(c[i]) for c in self.cols.values()] for i in range(min(n, self.nrows()))]
        s = _grid(list(self.cols), rows)
        more = f"... " if self.nrows() > n else ""
        return f"{s}\n{more}[{self.nrows()} linhas x {len(self.cols)} colunas]"

class Func:
    def __init__(self, name, params, body, env, expr=False):
        self.name, self.params, self.body, self.env, self.expr = name, params, body, env, expr
    def __call__(self, *a, **k): return _interp.call(self, list(a), k)

def is_mat(x): return isinstance(x, list) and len(x) > 0 and isinstance(x[0], list)

def tname(v):
    if isinstance(v, bool): return "bool"
    if isinstance(v, int): return "int"
    if isinstance(v, float): return "float"
    if isinstance(v, str): return "str"
    if isinstance(v, list): return "mat" if is_mat(v) else "vec"
    if isinstance(v, Table): return "table"
    if callable(v): return "fn"
    return "null" if v is None else type(v).__name__

def _grid(header, rows):
    w = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h) for i, h in enumerate(header)]
    line = lambda r: "  ".join(c.rjust(w[i]) for i, c in enumerate(r))
    return "\n".join([line(header), "  ".join("-" * x for x in w)] + [line(r) for r in rows])

def fmt(v, q=False):
    if isinstance(v, bool): return "true" if v else "false"
    if v is None: return "null"
    if isinstance(v, float): return "%.10g" % v
    if isinstance(v, int): return str(v)
    if isinstance(v, str): return '"%s"' % v if q else v
    if isinstance(v, Table): return v.show()
    if isinstance(v, list):
        if is_mat(v): return "[" + "\n ".join(fmt(r, True) for r in v) + "]"
        items, tail = [fmt(x, True) for x in v], ""
        if len(items) > 12:
            items, tail = items[:6] + ["..."] + items[-3:], f"  ({len(v)} elementos)"
        return "[" + ", ".join(items) + "]" + tail
    if isinstance(v, Func): return f"<fn {v.name}>"
    if callable(v): return f"<builtin {getattr(v, '__name__', '?')}>"
    return str(v)


# ───────────────────────────────── lexer ────────────────────────────────────
TOKEN_RE = re.compile(r'''
 (?P<ws>[ \t\r]+)
|(?P<comment>//[^\n]*|\#[^\n]*)
|(?P<nl>\n)
|(?P<num>\d+\.\d+(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+|\d+)
|(?P<str>"(?:\\.|[^"\\\n])*")
|(?P<id>[A-Za-z_][A-Za-z_0-9]*)
|(?P<op>\|>|=>|->|\.\.|\+=|-=|\*=|/=|==|!=|<=|>=|&&|\|\||[-+*/%^@<>=!(){}\[\],:.])
''', re.X)
ESC = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
CONT = {"|>", "+", "-", "*", "/", "%", "^", "@", "=", "==", "!=", "<", ">", "<=", ">=",
        ",", "..", "=>", "+=", "-=", "*=", "/=", "and", "or", "not"}

def tokenize(src):
    toks, pos, line, depth = [], 0, 1, 0
    while pos < len(src):
        m = TOKEN_RE.match(src, pos)
        if not m:
            msg = "texto sem aspas de fechamento" if src[pos] == '"' else f"caractere inesperado: {src[pos]!r}"
            raise CsmError(msg, line)
        k, v, pos = m.lastgroup, m.group(), m.end()
        if k in ("ws", "comment"): continue
        if k == "nl":
            if depth == 0: toks.append(("nl", "\n", line))
            line += 1
            continue
        if k == "num": toks.append(("num", float(v) if re.search(r"[.eE]", v) else int(v), line))
        elif k == "str": toks.append(("str", re.sub(r"\\(.)", lambda m: ESC.get(m.group(1), m.group(1)), v[1:-1]), line))
        elif k == "id": toks.append(("id", v, line))
        else:
            if v in "([": depth += 1
            elif v in ")]": depth = max(0, depth - 1)
            v = {"&&": "and", "||": "or", "!": "not"}.get(v, v)
            toks.append(("id" if v in ("and", "or", "not") else "op", v, line))
    # junta linhas: operador no fim da linha ou |> no começo da próxima continuam a expressão
    out = []
    for i, t in enumerate(toks):
        if t[0] == "nl":
            prev = out[-1] if out else None
            j = i + 1
            while j < len(toks) and toks[j][0] == "nl": j += 1
            nxt = toks[j] if j < len(toks) else None
            if prev is None or prev[0] == "nl": continue
            if prev[0] in ("op", "id") and prev[1] in CONT: continue
            if nxt and nxt[0] == "op" and nxt[1] == "|>": continue
        out.append(t)
    out.append(("eof", "", line))
    return out


# ───────────────────────────────── parser ───────────────────────────────────
class Parser:
    def __init__(self, toks): self.t, self.i = toks, 0
    def peek(self, k=0): return self.t[min(self.i + k, len(self.t) - 1)]
    def at(self, val, k=0):
        t = self.peek(k); return t[0] in ("op", "id") and t[1] == val
    def next(self): t = self.peek(); self.i += 1; return t
    def accept(self, val):
        if self.at(val): self.i += 1; return True
        return False
    def desc(self, t):
        return {"nl": "fim da linha", "eof": "fim do arquivo"}.get(t[0]) or repr(t[1])
    def expect(self, val):
        t = self.peek()
        if not self.at(val): raise CsmError(f"esperava '{val}', encontrei {self.desc(t)}", t[2])
        self.i += 1; return t
    def ident(self):
        t = self.peek()
        if t[0] != "id": raise CsmError(f"esperava um nome, encontrei {self.desc(t)}", t[2])
        self.i += 1; return t[1]
    def skip_nl(self):
        while self.peek()[0] == "nl": self.i += 1
    def end_stmt(self):
        t = self.peek()
        if t[0] in ("nl", "eof") or self.at("}"): return
        raise CsmError(f"esperava fim da linha, encontrei {self.desc(t)}", t[2])

    def program(self):
        out = []; self.skip_nl()
        while self.peek()[0] != "eof":
            out.append(self.stmt()); self.end_stmt(); self.skip_nl()
        return out

    def block(self):
        ln = self.expect("{")[2]; self.skip_nl(); out = []
        while not self.at("}"):
            if self.peek()[0] == "eof": raise CsmError("bloco '{' sem '}' de fechamento", ln)
            out.append(self.stmt()); self.end_stmt(); self.skip_nl()
        self.expect("}"); return out

    def params(self):
        self.expect("("); ps = []
        while not self.at(")"):
            ps.append(self.ident())
            if self.accept(":"): self.ident()          # tipo opcional (documentação)
            if not self.accept(","): break
        self.expect(")"); return ps

    def if_stmt(self):
        ln = self.next()[2]; cond = self.expr(); body = self.block(); other = None
        save = self.i; self.skip_nl()
        if self.accept("else"):
            other = [self.if_stmt()] if self.at("if") else self.block()
        else: self.i = save
        return ("if", ln, cond, body, other)

    def stmt(self):
        t = self.peek(); ln = t[2]
        if t[0] == "id":
            v = t[1]
            if v == "use":
                self.next(); names = [self.ident()]
                while self.accept(","): names.append(self.ident())
                return ("use", ln, names)
            if v == "fn" and self.peek(1)[0] == "id":
                self.next(); name = self.ident(); ps = self.params()
                if self.accept("->"): self.ident()
                return ("fn", ln, name, ps, self.block())
            if v == "if": return self.if_stmt()
            if v == "for":
                self.next(); var = self.ident(); self.expect("in"); it = self.expr()
                return ("for", ln, var, it, self.block())
            if v == "while":
                self.next(); c = self.expr(); return ("while", ln, c, self.block())
            if v == "return":
                self.next()
                if self.peek()[0] in ("nl", "eof") or self.at("}"): return ("return", ln, None)
                return ("return", ln, self.expr())
            if v in ("break", "continue"): self.next(); return (v, ln)
        e = self.expr()
        for op in ("=", "+=", "-=", "*=", "/="):
            if self.at(op):
                if e[0] not in ("id", "index", "attr"): raise CsmError("não dá para atribuir a isso", ln)
                self.next(); return ("assign", ln, e, op, self.expr())
        return ("expr", ln, e)

    # expressões, da menor para a maior precedência
    def expr(self):
        left = self.or_()
        while self.at("|>"):
            ln = self.next()[2]; left = ("pipe", ln, left, self.postfix())
        return left
    def or_(self):
        l = self.and_()
        while self.at("or"): ln = self.next()[2]; l = ("bin", ln, "or", l, self.and_())
        return l
    def and_(self):
        l = self.not_()
        while self.at("and"): ln = self.next()[2]; l = ("bin", ln, "and", l, self.not_())
        return l
    def not_(self):
        if self.at("not"): ln = self.next()[2]; return ("un", ln, "not", self.not_())
        return self.cmp()
    def cmp(self):
        l = self.range_()
        while self.peek()[0] == "op" and self.peek()[1] in ("==", "!=", "<", ">", "<=", ">="):
            t = self.next(); l = ("bin", t[2], t[1], l, self.range_())
        return l
    def range_(self):
        a = self.add()
        if self.at(".."): ln = self.next()[2]; return ("range", ln, a, self.add())
        return a
    def add(self):
        l = self.mul()
        while self.peek()[0] == "op" and self.peek()[1] in ("+", "-"):
            t = self.next(); l = ("bin", t[2], t[1], l, self.mul())
        return l
    def mul(self):
        l = self.unary()
        while self.peek()[0] == "op" and self.peek()[1] in ("*", "/", "%", "@"):
            t = self.next(); l = ("bin", t[2], t[1], l, self.unary())
        return l
    def unary(self):
        if self.at("-"): ln = self.next()[2]; return ("un", ln, "-", self.unary())
        return self.pow()
    def pow(self):
        b = self.postfix()
        if self.at("^"): ln = self.next()[2]; return ("bin", ln, "^", b, self.unary())
        return b
    def postfix(self):
        e = self.primary()
        while True:
            if self.at("("):
                ln = self.peek()[2]; a, kw = self.args(); e = ("call", ln, e, a, kw)
            elif self.at("["):
                ln = self.next()[2]; i = self.expr(); self.expect("]"); e = ("index", ln, e, i)
            elif self.at(".") and self.peek(1)[0] == "id":
                ln = self.next()[2]; e = ("attr", ln, e, self.ident())
            else: return e
    def args(self):
        self.expect("("); a, kw = [], {}
        while not self.at(")"):
            if self.peek()[0] == "id" and self.at(":", 1):
                k = self.next()[1]; self.next(); kw[k] = self.expr()
            else: a.append(self.expr())
            if not self.accept(","): break
        self.expect(")"); return a, kw
    def paren_lambda(self):
        d, j = 0, self.i
        while j < len(self.t):
            tk = self.t[j]
            if tk[0] == "op" and tk[1] == "(": d += 1
            elif tk[0] == "op" and tk[1] == ")":
                d -= 1
                if d == 0: break
            j += 1
        nx = self.t[j + 1] if j + 1 < len(self.t) else None
        return bool(nx and nx[0] == "op" and nx[1] == "=>")
    def primary(self):
        t = self.peek(); ln = t[2]
        if t[0] in ("num", "str"): self.next(); return (t[0], ln, t[1])
        if t[0] == "id":
            if t[1] in ("true", "false"): self.next(); return ("bool", ln, t[1] == "true")
            if self.at("=>", 1):
                self.next(); self.next(); return ("lambda", ln, [t[1]], self.expr())
            self.next(); return ("id", ln, t[1])
        if self.at("("):
            if self.paren_lambda():
                ps = self.params(); self.expect("=>"); return ("lambda", ln, ps, self.expr())
            self.next(); e = self.expr(); self.expect(")"); return e
        if self.at("["):
            self.next(); items = []
            while not self.at("]"):
                items.append(self.expr())
                if not self.accept(","): break
            self.expect("]"); return ("vec", ln, items)
        raise CsmError(f"expressão inesperada: {self.desc(t)}", ln)


# ─────────────────────────────── operações ──────────────────────────────────
def elementwise(f):
    def g(x):
        return Vec(g(i) for i in x) if isinstance(x, list) else f(x)
    return g

def matmul(a, b):
    if is_mat(a) and is_mat(b):
        if len(a[0]) != len(b): raise CsmError(f"dimensões incompatíveis em @: {len(a)}x{len(a[0])} e {len(b)}x{len(b[0])}")
        bt = list(zip(*b))
        return Vec(Vec(sum(x * y for x, y in zip(r, c)) for c in bt) for r in a)
    if is_mat(a):
        if len(a[0]) != len(b): raise CsmError("dimensões incompatíveis em @")
        return Vec(sum(x * y for x, y in zip(r, b)) for r in a)
    if is_mat(b): return matmul(Vec([a]), b)[0]
    if len(a) != len(b): raise CsmError(f"vetores de tamanhos diferentes em @: {len(a)} e {len(b)}")
    return sum(x * y for x, y in zip(a, b))

def binop(op, a, b):
    if isinstance(a, list) or isinstance(b, list):
        if op == "@":
            if not (isinstance(a, list) and isinstance(b, list)): raise CsmError("@ exige vec/mat dos dois lados")
            return matmul(a, b)
        if isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b): raise CsmError(f"tamanhos diferentes: {len(a)} e {len(b)}")
            return Vec(binop(op, x, y) for x, y in zip(a, b))
        if isinstance(a, list): return Vec(binop(op, x, b) for x in a)
        return Vec(binop(op, a, y) for y in b)
    try:
        if op == "+": return fmt(a) + fmt(b) if isinstance(a, str) or isinstance(b, str) else a + b
        if op == "-": return a - b
        if op == "*": return a * b
        if op == "/": return a / b
        if op == "%": return a % b
        if op == "^":
            r = a ** b
            if isinstance(r, complex): raise CsmError("resultado complexo em ^ (base negativa com expoente fracionário)")
            return r
        if op == "==": return a == b
        if op == "!=": return a != b
        if op == "<": return a < b
        if op == ">": return a > b
        if op == "<=": return a <= b
        if op == ">=": return a >= b
        if op == "and": return a and b
        if op == "or": return a or b
        if op == "@": raise CsmError("@ exige vec/mat")
    except ZeroDivisionError: raise CsmError("divisão por zero")
    except OverflowError: raise CsmError("número grande demais")
    except TypeError: raise CsmError(f"operação '{op}' inválida entre {tname(a)} e {tname(b)}")
    raise CsmError(f"operador desconhecido: {op}")


# ─────────────────────────────── interpretador ──────────────────────────────
class Env:
    def __init__(self, parent=None): self.v, self.p = {}, parent

B = {}   # funções embutidas
def bi(name=None):
    def d(f): B[name or f.__name__] = f; return f
    return d

class Interp:
    def __init__(self): self.globals = Env()

    def run(self, stmts, env, echo=False):
        for s in stmts:
            try:
                if echo and s[0] == "expr":
                    v = self.eval(s[2], env)
                    if v is not None: print(fmt(v, True))
                else: self.exec(s, env)
            except CsmError as e:
                if e.line is None: e.line = s[1]
                raise

    def exec(self, s, env):
        k = s[0]
        if k == "expr": self.eval(s[2], env)
        elif k == "assign": self.assign(s, env)
        elif k == "if":
            if self.truthy(self.eval(s[2], env)): self.run(s[3], env)
            elif s[4]: self.run(s[4], env)
        elif k == "for":
            it = self.eval(s[3], env)
            if isinstance(it, Table): it = [it.row(i) for i in range(it.nrows())]
            elif not isinstance(it, (list, str)): raise CsmError(f"não dá para percorrer um valor do tipo {tname(it)}", s[1])
            for x in list(it):
                env.v[s[2]] = x
                try: self.run(s[4], env)
                except Continue: continue
                except Break: break
        elif k == "while":
            while self.truthy(self.eval(s[2], env)):
                try: self.run(s[3], env)
                except Continue: continue
                except Break: break
        elif k == "fn": env.v[s[2]] = Func(s[2], s[3], s[4], env)
        elif k == "return": raise Return(self.eval(s[2], env) if s[2] is not None else None)
        elif k == "break": raise Break()
        elif k == "continue": raise Continue()
        elif k == "use":
            for m in s[2]:
                if m not in MODULES: raise CsmError(f"módulo desconhecido: '{m}' (disponíveis: {', '.join(sorted(MODULES))})", s[1])

    def truthy(self, v):
        if isinstance(v, list): raise CsmError("condição com vec: use any(...) ou all(...)")
        return bool(v)

    def lookup(self, name, env, line):
        e = env
        while e:
            if name in e.v: return e.v[name]
            e = e.p
        if name in B: return B[name]
        raise CsmError(f"nome não definido: '{name}'", line)

    def assign(self, s, env):
        target, op, val = s[2], s[3], self.eval(s[4], env)
        if target[0] == "id":
            if op != "=": val = binop(op[0], self.lookup(target[2], env, s[1]), val)
            env.v[target[2]] = val
        elif target[0] == "index":
            obj, i = self.eval(target[2], env), self.eval(target[3], env)
            if op != "=": val = binop(op[0], self.index(obj, i), val)
            if isinstance(obj, Table):
                if isinstance(val, list) and len(val) != obj.nrows(): raise CsmError("a coluna nova tem tamanho diferente da tabela")
                obj.cols[i] = val if isinstance(val, list) else Vec([val] * obj.nrows())
            elif isinstance(obj, list):
                if not isinstance(i, int) or isinstance(i, bool) or not -len(obj) <= i < len(obj):
                    raise CsmError(f"índice inválido: {fmt(i)} (tamanho {len(obj)})")
                obj[i] = val
            else: raise CsmError(f"{tname(obj)} não aceita atribuição por índice")
        else: raise CsmError("atribuição inválida")

    def index(self, obj, i):
        if isinstance(obj, Table):
            if isinstance(i, str):
                if i not in obj.cols: raise CsmError(f"coluna inexistente: '{i}' (colunas: {', '.join(obj.cols)})")
                return obj.cols[i]
            return obj.row(i)
        if isinstance(obj, (list, str)):
            if isinstance(i, list):
                if len(i) == len(obj) and i and all(isinstance(x, bool) for x in i):
                    sel = [x for x, m in zip(obj, i) if m]
                else: sel = [self.index(obj, j) for j in i]
                return Vec(sel) if isinstance(obj, list) else "".join(sel)
            if isinstance(i, float) and i == int(i): i = int(i)
            if not isinstance(i, int) or isinstance(i, bool): raise CsmError(f"índice deve ser inteiro, recebi {tname(i)}")
            if not -len(obj) <= i < len(obj): raise CsmError(f"índice fora do limite: {i} (tamanho {len(obj)})")
            return obj[i]
        raise CsmError(f"{tname(obj)} não aceita índice")

    def call(self, f, args, kw=None, line=None):
        kw = kw or {}
        if isinstance(f, Func):
            if len(args) > len(f.params):
                raise CsmError(f"'{f.name}' espera {len(f.params)} argumento(s), recebeu {len(args)}", line)
            env = Env(f.env)
            for p, a in zip(f.params, args): env.v[p] = a
            for k, v in kw.items():
                if k not in f.params: raise CsmError(f"'{f.name}' não tem o parâmetro '{k}'", line)
                env.v[k] = v
            falta = [p for p in f.params if p not in env.v]
            if falta: raise CsmError(f"'{f.name}': faltou o argumento '{falta[0]}'", line)
            if f.expr: return self.eval(f.body, env)
            try: self.run(f.body, env)
            except Return as r: return r.v
            return None
        if callable(f):
            try: return f(*args, **kw)
            except (CsmError, Return, Break, Continue, SystemExit): raise
            except TypeError as e: raise CsmError(f"{getattr(f, '__name__', 'função')}: argumentos inválidos ({e})", line)
            except (ValueError, ZeroDivisionError, OverflowError, KeyError, IndexError) as e:
                raise CsmError(f"{getattr(f, '__name__', 'função')}: {e}", line)
        raise CsmError(f"{tname(f)} não é uma função", line)

    def eval(self, n, env):
        k = n[0]
        if k in ("num", "str", "bool"): return n[2]
        if k == "id": return self.lookup(n[2], env, n[1])
        if k == "vec": return Vec(self.eval(x, env) for x in n[2])
        if k == "bin":
            op, a = n[2], self.eval(n[3], env)
            if op in ("and", "or") and not isinstance(a, list):
                if op == "and" and not a: return a
                if op == "or" and a: return a
                return self.eval(n[4], env)
            return binop(op, a, self.eval(n[4], env))
        if k == "un":
            v = self.eval(n[3], env)
            return elementwise(lambda x: not x)(v) if n[2] == "not" else binop("-", 0, v)
        if k == "range":
            a, b = self.eval(n[2], env), self.eval(n[3], env)
            if not (isinstance(a, int) and isinstance(b, int)): raise CsmError("a..b só aceita inteiros (para decimais use linspace)", n[1])
            return Vec(range(a, b))
        if k == "index": return self.index(self.eval(n[2], env), self.eval(n[3], env))
        if k == "attr":
            o = self.eval(n[2], env)
            if isinstance(o, Table): return self.index(o, n[3])
            raise CsmError(f"{tname(o)} não tem o campo '{n[3]}'", n[1])
        if k == "lambda": return Func("λ", n[2], n[3], env, expr=True)
        if k == "call":
            f = self.eval(n[2], env)
            a = [self.eval(x, env) for x in n[3]]
            kw = {key: self.eval(v, env) for key, v in n[4].items()}
            return self.call(f, a, kw, n[1])
        if k == "pipe":
            lv, r = self.eval(n[2], env), n[3]
            if r[0] == "call":
                if r[2][0] == "id" and r[2][2] == "where" and isinstance(lv, Table):
                    cenv = Env(env); cenv.v.update(lv.cols)      # colunas viram variáveis
                    return lv.filter(self.eval(r[3][0], cenv))
                f = self.eval(r[2], env)
                a = [lv] + [self.eval(x, env) for x in r[3]]
                kw = {key: self.eval(v, env) for key, v in r[4].items()}
                return self.call(f, a, kw, n[1])
            return self.call(self.eval(r, env), [lv], None, n[1])
        raise CsmError(f"nó desconhecido: {k}", n[1])

_interp = Interp()


# ─────────────────────────── biblioteca embutida ────────────────────────────
def _vec(v, name="função"):
    if not isinstance(v, list): raise CsmError(f"{name}: esperava um vec, recebeu {tname(v)}")
    if not v: raise CsmError(f"{name}: vec vazio")
    return v

# básicos
@bi("print")
def _print(*a, sep=" "): print(sep.join(fmt(x) for x in a))
@bi("len")
def _len(x): return x.nrows() if isinstance(x, Table) else len(x)
@bi("type")
def _type(x): return tname(x)
@bi("int")
def _int(x): return elementwise(lambda v: int(float(v)) if isinstance(v, str) else int(v))(x)
@bi("float")
def _float(x): return elementwise(float)(x)
@bi("str")
def _str(x): return fmt(x)
@bi("map")
def _map(a, b):
    v, f = (b, a) if callable(a) else (a, b)
    return Vec(f(x) for x in v)
@bi("filter")
def _filter(a, b):
    v, f = (b, a) if callable(a) else (a, b)
    return Vec(x for x in v if f(x))
@bi("any")
def _any(v): return any(v)
@bi("all")
def _all(v): return all(v)
@bi("exit")
def _exit(code=0): raise SystemExit(code)

# matemática elemento a elemento
for _n, _f in {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "exp": math.exp,
               "log": math.log, "log10": math.log10, "floor": math.floor, "ceil": math.ceil,
               "abs": abs, "asin": math.asin, "acos": math.acos, "atan": math.atan}.items():
    B[_n] = elementwise(_f); B[_n].__name__ = _n
B["pi"], B["e"], B["inf"], B["nan"] = math.pi, math.e, math.inf, math.nan
@bi("round")
def _round(x, n=0): return elementwise(lambda v: round(v, n))(x)

# estatística
@bi("sum")
def _sum(v): return sum(_vec(v, "sum"))
@bi("mean")
def _mean(v): v = _vec(v, "mean"); return sum(v) / len(v)
@bi("var")
def _var(v):
    v = _vec(v, "var")
    if len(v) < 2: return math.nan
    m = sum(v) / len(v); return sum((x - m) ** 2 for x in v) / (len(v) - 1)
@bi("std")
def _std(v): return math.sqrt(_var(v))
@bi("median")
def _median(v): return percentile(v, 50)
@bi("percentile")
def percentile(v, p):
    s = sorted(_vec(v, "percentile")); k = (len(s) - 1) * p / 100
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)
@bi("min")
def _min(*a): return min(_vec(a[0], "min")) if len(a) == 1 else min(a)
@bi("max")
def _max(*a): return max(_vec(a[0], "max")) if len(a) == 1 else max(a)
@bi("corr")
def _corr(a, b):
    ma, mb = _mean(a), _mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    return num / math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
@bi("linreg")
def _linreg(x, y):
    mx, my = _mean(x), _mean(y)
    sxx = sum((a - mx) ** 2 for a in x)
    if sxx == 0: raise CsmError("linreg: x não varia")
    s = sum((a - mx) * (b - my) for a, b in zip(x, y)) / sxx
    return Vec([s, my - s * mx])
@bi("cumsum")
def _cumsum(v):
    out, t = Vec(), 0
    for x in v: t += x; out.append(t)
    return out
@bi("sort")
def _sort(v, desc=False): return Vec(sorted(v, reverse=desc))
@bi("reverse")
def _reverse(v): return Vec(reversed(v))
@bi("rand")
def _rand(n=None): return random.random() if n is None else Vec(random.random() for _ in range(n))
@bi("randn")
def _randn(n=None): return random.gauss(0, 1) if n is None else Vec(random.gauss(0, 1) for _ in range(n))
@bi("seed")
def _seed(s): random.seed(s)

# álgebra linear e numérica
@bi("linspace")
def _linspace(a, b, n):
    if n < 2: return Vec([a])
    return Vec(a + (b - a) * i / (n - 1) for i in range(n))
@bi("zeros")
def _zeros(r, c=None): return Vec([0] * r) if c is None else Vec(Vec([0] * c) for _ in range(r))
@bi("ones")
def _ones(r, c=None): return Vec([1] * r) if c is None else Vec(Vec([1] * c) for _ in range(r))
@bi("eye")
def _eye(n): return Vec(Vec(1 if i == j else 0 for j in range(n)) for i in range(n))
@bi("transpose")
def _transpose(m): return Vec(Vec(c) for c in zip(*m))
@bi("dot")
def _dot(a, b): return matmul(a, b)
@bi("norm")
def _norm(v): return math.sqrt(sum(x * x for x in v))
@bi("solve")
def _solve(A, b):
    n = len(A)
    if not is_mat(A) or len(A[0]) != n or len(b) != n: raise CsmError("solve: A deve ser quadrada e b ter o mesmo tamanho")
    M = [list(map(float, A[i])) + [float(b[i])] for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-12: raise CsmError("solve: sistema sem solução única (matriz singular)")
        M[c], M[p] = M[p], M[c]
        for r in range(c + 1, n):
            f = M[r][c] / M[c][c]
            M[r] = [x - f * y for x, y in zip(M[r], M[c])]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (M[i][n] - sum(M[i][j] * x[j] for j in range(i + 1, n))) / M[i][i]
    return Vec(x)
@bi("integrate")
def _integrate(f, a, b, n=1000):
    n += n % 2; h = (b - a) / n
    s = f(a) + f(b) + sum((4 if i % 2 else 2) * f(a + i * h) for i in range(1, n))
    return s * h / 3

# texto
@bi("upper")
def _upper(s): return s.upper()
@bi("lower")
def _lower(s): return s.lower()
@bi("trim")
def _trim(s): return s.strip()
@bi("split")
def _split(s, sep=None): return Vec(s.split(sep))
@bi("join")
def _join(v, sep=""): return sep.join(fmt(x) for x in v)

# tabelas
def _conv(col):
    out = []
    try:
        for s in col:
            s = s.strip()
            if s == "": out.append(math.nan)
            else: out.append(int(s) if re.fullmatch(r"[+-]?\d+", s) else float(s))
        return Vec(out)
    except ValueError: return Vec(col)
@bi("read_csv")
def _read_csv(path, sep=","):
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh: rows = list(csv.reader(fh, delimiter=sep))
    except FileNotFoundError: raise CsmError(f"arquivo não encontrado: {path}")
    if not rows: raise CsmError(f"arquivo vazio: {path}")
    head = [h.strip() for h in rows[0]]
    return Table({h: _conv([r[i] if i < len(r) else "" for r in rows[1:]]) for i, h in enumerate(head)})
@bi("save")
def _save(x, path):
    t = x if isinstance(x, Table) else Table({"valor": x}) if isinstance(x, list) else None
    if t is None: raise CsmError("save: só salva table ou vec")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(t.cols)
        for i in range(t.nrows()): w.writerow([c[i] for c in t.cols.values()])
    return path
@bi("where")
def _where(t, mask): return t.filter(mask)
@bi("head")
def _head(t, n=5):
    if isinstance(t, Table): return Table({k: Vec(c[:n]) for k, c in t.cols.items()})
    return Vec(t[:n])
@bi("columns")
def _columns(t): return Vec(t.cols)
@bi("select")
def _select(t, *names): return Table({n: t.cols[n] for n in names})
@bi("sort_by")
def _sort_by(t, col, desc=False):
    idx = sorted(range(t.nrows()), key=lambda i: t.cols[col][i], reverse=desc)
    return Table({k: Vec(c[i] for i in idx) for k, c in t.cols.items()})
@bi("describe")
def _describe(t):
    rows = []
    for k, c in t.cols.items():
        ok = [x for x in c if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x]
        if ok: rows.append([k] + [fmt(f(ok)) for f in (len, _mean, _std, min, _median, max)])
    print(_grid(["coluna", "n", "média", "desvio", "mín", "mediana", "máx"], rows))

# gráficos no terminal
def term_size(): return shutil.get_terminal_size((80, 24))

@bi("plot")
def _plot(y, x=None, title="", width=None, height=None):
    y = [float(v) for v in _vec(y, "plot")]
    x = [float(v) for v in x] if x is not None else [float(i) for i in range(len(y))]
    ts = term_size()
    height = height or min(14, max(6, ts.lines - 8))
    x0, x1, y0, y1 = min(x), max(x), min(y), max(y)
    x1 = x1 if x1 != x0 else x0 + 1; y1 = y1 if y1 != y0 else y0 + 1
    lab = [fmt(y1), *[""] * (height - 2), fmt(y0)]
    pad = max(len(s) for s in lab)
    width = width or max(10, min(60, ts.columns - pad - 3))   # cabe em telas de celular
    g = [[" "] * width for _ in range(height)]
    for a, b in zip(x, y):
        g[height - 1 - int((b - y0) / (y1 - y0) * (height - 1))][int((a - x0) / (x1 - x0) * (width - 1))] = "*"
    if title: print(title[:pad + width + 2].center(pad + width + 2).rstrip())
    for r, l in zip(g, lab): print(l.rjust(pad) + " |" + "".join(r))
    print(" " * pad + " +" + "-" * width)
    print(" " * (pad + 2) + fmt(x0) + fmt(x1).rjust(max(1, width - len(fmt(x0)))))
@bi("hist")
def _hist(v, bins=10, title="", width=None):
    width = width or max(8, min(40, term_size().columns - 20))
    v = [float(a) for a in _vec(v, "hist")]; lo, hi = min(v), max(v)
    hi = hi if hi != lo else lo + 1; cnt = [0] * bins
    for a in v: cnt[min(bins - 1, int((a - lo) / (hi - lo) * bins))] += 1
    if title: print(title)
    m = max(cnt)
    for i, c in enumerate(cnt):
        print(f"{fmt(lo + (hi - lo) * i / bins):>10} | {'#' * round(c / m * width)} {c}")

# arquivos e automação
@bi("files")
def _files(pattern): return Vec(sorted(glob.glob(pattern)))
@bi("exists")
def _exists(p): return os.path.exists(p)
@bi("read")
def _read(p):
    try:
        with open(p, encoding="utf-8") as fh: return fh.read()
    except FileNotFoundError: raise CsmError(f"arquivo não encontrado: {p}")
@bi("write")
def _write(p, text):
    with open(p, "w", encoding="utf-8") as fh: fh.write(fmt(text))
    return p
@bi("basename")
def _basename(p): return os.path.basename(p)
@bi("env")
def _env(name, default=None): return os.environ.get(name, default)
@bi("args")
def _args(): return Vec(ARGS)
@bi("sh")
def _sh(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0: raise CsmError(f"comando falhou ({r.returncode}): {cmd}\n{r.stderr.strip()}")
    return r.stdout.strip()
@bi("ask")
def _ask(prompt=""): return input(prompt)
@bi("now")
def _now(): return time.time()
@bi("sleep")
def _sleep(s): time.sleep(s)


# ───────────────────────────── atualização ──────────────────────────────────
DEFAULT_UPDATE_URL = ""     # o build.py pode embutir aqui: python build.py --url https://.../latest.json
CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"), "c-simple")
URL_FILE = os.path.join(CONFIG_DIR, "update_url")

def update_url():
    if os.environ.get("CSM_UPDATE_URL"): return os.environ["CSM_UPDATE_URL"]
    if os.path.exists(URL_FILE):
        with open(URL_FILE, encoding="utf-8") as fh: return fh.read().strip()
    return DEFAULT_UPDATE_URL

def vtuple(v): return tuple(int(x) for x in re.findall(r"\d+", v)[:3])

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": f"csm/{VERSION}"})
    with urllib.request.urlopen(req, timeout=20) as r: return r.read()

def update(args):
    """csm update [--verificar] [--forcar] [--voltar] [--url ENDEREÇO]"""
    if "--url" in args:
        i = args.index("--url")
        if i + 1 >= len(args): print("uso: csm update --url https://.../latest.json"); return 2
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(URL_FILE, "w", encoding="utf-8") as fh: fh.write(args[i + 1] + "\n")
        print("endereço de atualização salvo.")
        args = args[:i] + args[i + 2:]
        if not args: args = []
    target = os.path.abspath(sys.argv[0])
    if not target.endswith(".pyz"):
        print("a atualização só vale para a versão instalada (csm.pyz). Você está rodando o código-fonte:\n"
              f"  {target}\nsubstitua o arquivo manualmente ou reinstale com csm-install.sh.")
        return 1
    bak = target + ".bak"
    if "--voltar" in args:
        if not os.path.exists(bak): print("não há versão anterior guardada."); return 1
        os.replace(bak, target); print("versão anterior restaurada. Confira com: csm --version"); return 0
    url = update_url()
    if not url:
        print("nenhum endereço de atualização configurado. Configure uma vez com:\n"
              "  csm update --url https://SEU-SITE/latest.json")
        return 1
    try:
        m = json.loads(fetch(url).decode("utf-8"))
        novo, file_url, sha = str(m["version"]), urllib.parse.urljoin(url, m["url"]), str(m.get("sha256", "")).lower()
    except urllib.error.HTTPError as e: print(f"o servidor respondeu {e.code} para {url}"); return 1
    except (urllib.error.URLError, OSError) as e: print(f"sem conexão ou endereço inválido: {getattr(e, 'reason', e)}"); return 1
    except (ValueError, KeyError): print("o latest.json do servidor está inválido (precisa de 'version' e 'url')."); return 1
    print(f"instalada: {VERSION}   disponível: {novo}")
    if vtuple(novo) <= vtuple(VERSION) and "--forcar" not in args:
        print("você já está na versão mais recente."); return 0
    if "--verificar" in args: print("há versão nova. Para instalar: csm update"); return 0
    if not sha: print("recusado: o latest.json não traz 'sha256' (verificação de integridade)."); return 1
    try: dados = fetch(file_url)
    except (urllib.error.URLError, OSError) as e: print(f"falha ao baixar {file_url}: {getattr(e, 'reason', e)}"); return 1
    if hashlib.sha256(dados).hexdigest() != sha:
        print("recusado: o arquivo baixado não confere com o sha256 do latest.json (nada foi alterado)."); return 1
    tmp = target + ".novo"
    try:
        with open(tmp, "wb") as fh: fh.write(dados)
        if not zipfile.is_zipfile(tmp): raise ValueError("o arquivo baixado não é um .pyz válido")
        r = subprocess.run([sys.executable, tmp, "--version"], capture_output=True, text=True, timeout=30)
        if novo not in r.stdout: raise ValueError(f"o arquivo novo não se identifica como {novo}")
        if os.name != "nt": os.chmod(tmp, 0o755)
        shutil.copy2(target, bak)
        os.replace(tmp, target)
    except PermissionError:
        print(f"sem permissão para trocar o arquivo em uso. A versão nova ficou em:\n  {tmp}\n"
              f"feche o csm e renomeie esse arquivo para {os.path.basename(target)}."); return 1
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        if os.path.exists(tmp): os.remove(tmp)
        print(f"recusado: {e} (nada foi alterado)."); return 1
    print(f"atualizado: {VERSION} -> {novo}. Para desfazer: csm update --voltar")
    return 0


# ──────────────────────────────── execução ──────────────────────────────────
def report(e, name):
    where = f", linha {e.line}" if e.line else ""
    print(f"erro em {name}{where}: {e.msg}", file=sys.stderr)
    if e.line and 1 <= e.line <= len(SRC): print(f"  {e.line} | {SRC[e.line - 1].strip()}", file=sys.stderr)

def run_source(src, name, echo=False):
    global SRC
    SRC = src.split("\n")
    try:
        _interp.run(Parser(tokenize(src)).program(), _interp.globals, echo)
        return 0
    except CsmError as e: report(e, name)
    except (Return, Break, Continue): print(f"erro em {name}: return/break/continue fora de lugar", file=sys.stderr)
    except RecursionError: print(f"erro em {name}: recursão profunda demais", file=sys.stderr)
    return 1

def depth(buf):
    s = re.sub(r'"(?:\\.|[^"\\\n])*"', "", buf)
    s = re.sub(r"(//|#)[^\n]*", "", s)
    return sum(s.count(c) for c in "{([") - sum(s.count(c) for c in "})]")

def run_prog(prog):
    if not prog: print("programa vazio (digite linhas ou use :prog)"); return
    old = _interp.globals; _interp.globals = Env()      # cada execução começa do zero
    try: run_source("\n".join(prog) + "\n", "programa")
    finally: _interp.globals = old

def repl():
    try: import readline  # noqa: F401  (histórico e setas no Linux/macOS)
    except ImportError: pass
    print(f"C-Simple {VERSION}  ·  :ajuda para ajuda · :prog para escrever um programa · :sair")
    buf, prog, mode = "", [], False
    while True:
        prompt = f"{len(prog) + 1:>3}| " if mode else ("...> " if buf else "csm> ")
        try: line = input(prompt)
        except EOFError: print(); return 0
        except KeyboardInterrupt: print(); buf = ""; continue
        cmd = line.strip()
        if not buf and cmd in ("exit", "quit"): return 0
        if not buf and cmd.startswith(":"):
            c, _, arg = cmd.partition(" ")
            if c in (":sair", ":q"): return 0
            elif c in (":ajuda", ":help"): print(HELP + REPL_HELP)
            elif c == ":prog":
                mode, prog = True, []
                print("modo programa: digite várias linhas; nada roda até você digitar :rodar")
            elif c == ":rodar": run_prog(prog)
            elif c == ":ver":
                for i, l in enumerate(prog, 1): print(f"{i:>3}| {l}")
            elif c == ":apagar":
                if prog: print("apagada:", prog.pop())
            elif c == ":salvar":
                if not arg.strip(): print("uso: :salvar nome.csm")
                elif not prog: print("nada para salvar (use :prog primeiro)")
                else:
                    f = arg.strip() if "." in arg else arg.strip() + ".csm"
                    with open(f, "w", encoding="utf-8") as fh: fh.write("\n".join(prog) + "\n")
                    print("salvo em", f)
            elif c == ":fim": mode = False; print("de volta ao modo interativo (o programa continua na memória)")
            elif c == ":cancelar": mode, prog = False, []; print("programa descartado")
            else: print("comando desconhecido; digite :ajuda")
            continue
        if mode: prog.append(line); continue
        buf += line + "\n"
        if depth(buf) > 0: continue
        if buf.strip(): run_source(buf, "<repl>", echo=True)
        buf = ""

REPL_HELP = """
comandos do modo interativo:
  :prog           começa a escrever um programa (várias linhas, nada roda ainda)
  :rodar          executa o programa
  :ver            mostra o programa com número de linha
  :apagar         apaga a última linha
  :salvar nome    salva em nome.csm (depois: csm nome.csm)
  :fim            volta ao modo de uma linha por vez
  :cancelar       descarta o programa
  :sair           sai
"""

HELP = """C-Simple (csm) - linguagem científica simples

uso:
  csm                    abre o REPL interativo
  csm arquivo.csm [...]  executa um programa (argumentos via args())
  csm -e 'codigo'        executa uma linha
  csm --version | --info   versão / diagnóstico do ambiente
  csm update             busca e instala versão nova (--verificar, --voltar, --url ENDEREÇO)

resumo da linguagem:
  x = 3.5                variáveis sem declarar tipo (int, float, str, bool)
  v = [1, 2, 3]          vec: contas elemento a elemento (v * 2, v + v, v ^ 2)
  m = [[1, 2], [3, 4]]   mat: m @ v, m @ m
  0..10                  intervalo 0,1,...,9
  fn f(x) { return x }   funções;  g = x => x * 2  (lambda)
  if / else / for x in v / while
  dados |> map(f) |> sum   pipe
  t = read_csv("a.csv"); t |> where(valor > 0); t["col"]

funções: mean std var median percentile min max sum corr linreg cumsum sort
  sqrt sin cos exp log abs round linspace zeros ones eye transpose dot solve
  integrate rand randn seed read_csv save head describe select sort_by
  plot hist files exists read write sh env args ask sleep print len type
"""

def info():
    ts = term_size()
    termux = "com.termux" in os.environ.get("PREFIX", "")
    print(f"C-Simple {VERSION}")
    print(f"sistema:   {platform.system()} {platform.machine()}" + ("  (Termux)" if termux else ""))
    print(f"python:    {platform.python_version()}  ({sys.executable})")
    print(f"terminal:  {ts.columns}x{ts.lines}")
    print(f"updates:   {update_url() or '(não configurado: csm update --url ...)'}")
    print(f"arquivo:   {os.path.abspath(__file__) if not __file__.endswith('.pyz') else __file__}")

def main(argv=None):
    global ARGS
    argv = sys.argv[1:] if argv is None else argv
    for s in (sys.stdout, sys.stderr):
        try: s.reconfigure(encoding="utf-8", errors="replace")
        except Exception: pass
    sys.setrecursionlimit(5000)
    try:
        if not argv or argv[0] == "repl": return repl()
        a = argv[0]
        if a in ("-h", "--help", "help"): print(HELP); return 0
        if a in ("-v", "--version", "version"): print(f"C-Simple {VERSION}"); return 0
        if a in ("--info", "info"): info(); return 0
        if a in ("update", "--update", "atualizar", "--atualizar"): return update(argv[1:])
        if a in ("-e", "--eval"):
            if len(argv) < 2: print("uso: csm -e 'codigo'", file=sys.stderr); return 2
            return run_source(argv[1], "<-e>")
        path, ARGS = (argv[1], argv[2:]) if a == "run" and len(argv) > 1 else (a, argv[1:])
        try:
            with open(path, encoding="utf-8-sig") as fh: src = fh.read()
        except FileNotFoundError: print(f"arquivo não encontrado: {path}", file=sys.stderr); return 2
        return run_source(src, os.path.basename(path))
    except KeyboardInterrupt: print(); return 130
    except BrokenPipeError:                      # ex.: csm x.csm | head
        try: sys.stdout = open(os.devnull, "w")
        except Exception: pass
        return 0
    except SystemExit as e: return e.code if isinstance(e.code, int) else 0

if __name__ == "__main__":
    sys.exit(main())
