"""a tiny BASIC for the desktop computer. it never runs real code."""
import math
import random
import re

import discord
from discord import ui

from extras import button, say
from specials import db, owned, show

MAX_STEPS, MAX_LINES, MAX_TEXT, MAX_NUMBER = 5000, 20, 200, 10 ** 12
WIDTH = 28  # screen columns, narrow enough for a phone

with db:
    db.execute("CREATE TABLE IF NOT EXISTS programs "
               "(user_id INTEGER PRIMARY KEY, code TEXT)")


class BasicError(Exception):
    pass


TOKEN = re.compile(r'\s*(?:("[^"]*"?)|(\d+\.?\d*|\.\d+)|([A-Za-z]+\d?\$?)|'
                   r'(<=|>=|<>|[-+*/^=<>(),;]))')


def tokens(text):
    out, at = [], 0
    text = text.rstrip()
    while at < len(text):
        match = TOKEN.match(text, at)
        if not match:
            raise BasicError("syntax error")
        string, number, word, symbol = match.groups()
        if string is not None:
            out.append(("str", string[1:].removesuffix('"')))
        elif number:
            out.append(("num", float(number)))
        elif word:
            out.append(("word", word.upper()))
        else:
            out.append(("op", symbol))
        at = match.end()
    return out


def check(value):
    if isinstance(value, str):
        if len(value) > MAX_TEXT:
            raise BasicError("string too long")
    elif isinstance(value, complex):
        raise BasicError("illegal quantity")
    elif not math.isfinite(value) or abs(value) > MAX_NUMBER:
        raise BasicError("overflow")
    return value


def show_value(value):
    if isinstance(value, str):
        return value
    return str(int(value)) if value == int(value) else f"{value:g}"


def number(value):
    if isinstance(value, str):
        raise BasicError("type mismatch")
    return value


def string(value):
    if not isinstance(value, str):
        raise BasicError("type mismatch")
    return value


def count(value):
    value = int(number(value))
    if value < 0:
        raise BasicError("illegal quantity")
    return value


def chr_(value):
    code = int(number(value))
    if code in (205, 206):  # the commodore 64 diagonals
        return "╲" if code == 205 else "╱"
    if not 32 <= code <= 126:
        raise BasicError("illegal quantity")
    return chr(code)


def rnd(value):
    if number(value) <= 1:  # like the c64: a fraction from 0 to 1
        return random.random()
    return float(random.randint(1, int(value)))


def val(value):
    match = re.match(r"\s*-?(\d+\.?\d*|\.\d+)", string(value))
    return float(match[0]) if match else 0.0


def asc(value):
    if not string(value):
        raise BasicError("illegal quantity")
    return float(ord(value[0]))


def mid(text, start, length=MAX_TEXT):
    if count(start) < 1:
        raise BasicError("illegal quantity")
    return string(text)[count(start) - 1:][:count(length)]


FUNCTIONS = {
    "ABS": lambda x: abs(number(x)),
    "SGN": lambda x: float((number(x) > 0) - (x < 0)),
    "SQR": lambda x: math.sqrt(count_ok(x)),
    "INT": lambda x: float(math.floor(number(x))),
    "RND": rnd,
    "CHR$": chr_,
    "STR$": lambda x: show_value(number(x)),
    "VAL": val,
    "ASC": asc,
    "LEN": lambda s: float(len(string(s))),
    "LEFT$": lambda s, n: string(s)[:count(n)],
    "RIGHT$": lambda s, n: string(s)[max(0, len(string(s)) - count(n)):],
    "MID$": mid,
}


def count_ok(value):
    if number(value) < 0:
        raise BasicError("illegal quantity")
    return value


class Parser:
    """reads expressions, one level of precedence at a time."""

    TESTS = {"=": "__eq__", "<>": "__ne__", "<": "__lt__",
             ">": "__gt__", "<=": "__le__", ">=": "__ge__"}

    def __init__(self, text, variables):
        self.parts, self.variables = tokens(text), variables
        self.at = self.depth = 0

    def peek(self):
        return self.parts[self.at] if self.at < len(self.parts) else (None, None)

    def take(self):
        token = self.peek()
        self.at += 1
        return token

    def accept(self, kind, value):
        if self.peek() == (kind, value):
            self.at += 1
            return True
        return False

    def expect(self, symbol):
        if not self.accept("op", symbol):
            raise BasicError(f"missing {symbol}")

    def nested(self, level):
        self.depth += 1
        if self.depth > 20:
            raise BasicError("formula too complex")
        result = level()
        self.depth -= 1
        return result

    def expression(self):  # OR
        value = self.conjunction()
        while self.accept("word", "OR"):
            other = number(self.conjunction())
            value = float(bool(number(value)) or bool(other))
        return value

    def conjunction(self):  # AND
        value = self.negation()
        while self.accept("word", "AND"):
            other = number(self.negation())
            value = float(bool(number(value)) and bool(other))
        return value

    def negation(self):  # NOT
        if self.accept("word", "NOT"):
            return float(not number(self.nested(self.negation)))
        return self.comparison()

    def comparison(self):
        value = self.total()
        while self.peek()[0] == "op" and self.peek()[1] in self.TESTS:
            op = self.take()[1]
            other = self.total()
            if isinstance(value, str) != isinstance(other, str):
                raise BasicError("type mismatch")
            value = float(getattr(value, self.TESTS[op])(other))
        return value

    def total(self):
        value = self.term()
        while self.peek() in (("op", "+"), ("op", "-")):
            op = self.take()[1]
            other = self.term()
            if isinstance(value, str) != isinstance(other, str):
                raise BasicError("type mismatch")
            if op == "-":
                value = number(value) - number(other)
            else:
                value = value + other
            value = check(value)
        return value

    def term(self):
        value = self.signed()
        while self.peek() in (("op", "*"), ("op", "/")):
            op = self.take()[1]
            other = number(self.signed())
            if op == "/" and other == 0:
                raise BasicError("division by zero")
            value = check(number(value) * other if op == "*"
                          else number(value) / other)
        return value

    def signed(self):  # minus binds looser than ^
        if self.accept("op", "-"):
            return -number(self.nested(self.signed))
        return self.power()

    def power(self):
        value = self.atom()
        while self.accept("op", "^"):
            sign = -1 if self.accept("op", "-") else 1
            value = check(number(value) ** (sign * number(self.atom())))
        return value

    def atom(self):
        kind, value = self.take()
        if kind in ("num", "str"):
            return value
        if (kind, value) == ("op", "("):
            result = self.nested(self.expression)
            self.expect(")")
            return result
        if kind != "word":
            raise BasicError("syntax error")
        if value in FUNCTIONS:
            self.expect("(")
            args = [self.nested(self.expression)]
            while self.accept("op", ","):
                args.append(self.nested(self.expression))
            self.expect(")")
            return check(FUNCTIONS[value](*args))
        if self.peek() == ("op", "("):
            raise BasicError(f"{value}( is not supported")
        return self.variables.get(value, "" if value.endswith("$") else 0.0)


def evaluate(text, variables):
    parser = Parser(text, variables)
    result = parser.expression()
    if parser.at != len(parser.parts):
        raise BasicError("syntax error")
    return result


def load(code):
    program = {}
    for line in code.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"\s*(\d{1,5})\s*(.*)", line)
        if not match:
            raise BasicError("every line needs a number")
        program[int(match[1])] = match[2].strip()
    return program


def split(text, mark):
    """split on this character, but never inside quotes."""
    parts, current, quoted = [], "", False
    for char in text:
        quoted ^= char == '"'
        if char == mark and not quoted:
            parts.append(current)
            current = ""
        else:
            current += char
    return parts + [current]


KEYWORD = re.compile(r"(PRINT|\?|GOTO|GOSUB|RETURN|INPUT|IF|FOR|NEXT|LET|"
                     r"REM|END|STOP)\s*(.*)", re.I)
VARIABLE = r"[A-Za-z]+\d?\$?"


def execute(code):
    """a generator: yields a prompt at INPUT, then returns the output."""
    output, variables, loops, calls = [], {}, [], []
    current, line = "", None

    def newline():
        nonlocal current
        output.append(current.rstrip())
        del output[:-MAX_LINES]  # scroll the oldest line off
        current = ""

    def write(text):
        nonlocal current
        for char in text[:MAX_TEXT]:
            current += char
            if len(current) >= WIDTH:
                newline()

    def store(name, value):
        if name.endswith("$") != isinstance(value, str):
            raise BasicError("type mismatch")
        variables[name] = check(value)
        if len(variables) > 50:
            raise BasicError("out of memory")

    try:
        program = load(code)
        order = sorted(program)
        at = part = steps = 0

        def jump(target):
            if not target.strip().isdecimal() or int(target) not in program:
                raise BasicError("undefined line")
            return order.index(int(target))

        while at < len(order):
            line = order[at]
            statements = split(program[line], ":")
            if part >= len(statements):
                at, part = at + 1, 0
                continue
            statement = statements[part].strip()
            part += 1
            while statement:
                steps += 1
                if steps > MAX_STEPS:
                    raise BasicError("too many steps")
                match = KEYWORD.fullmatch(statement)
                word, rest = ((match[1].upper(), match[2]) if match
                              else ("LET", statement))
                statement = ""
                if word == "REM":
                    at, part = at + 1, 0
                elif word in ("END", "STOP"):
                    at, part = len(order), 0
                elif word == "GOTO":
                    at, part = jump(rest), 0
                elif word == "GOSUB":
                    if len(calls) >= 50:
                        raise BasicError("out of memory")
                    calls.append((at, part))
                    at, part = jump(rest), 0
                elif word == "RETURN":
                    if not calls:
                        raise BasicError("RETURN without GOSUB")
                    at, part = calls.pop()
                elif word in ("PRINT", "?"):
                    parser = Parser(rest, variables)
                    ended = False  # did it finish with ; or , ?
                    while parser.at < len(parser.parts):
                        if parser.accept("op", ";"):
                            ended = True
                        elif parser.accept("op", ","):
                            write(" ")
                            ended = True
                        else:
                            value = parser.expression()
                            text = show_value(value)
                            if not isinstance(value, str):
                                text = (" " if value >= 0 else "") + text + " "
                            write(text)
                            ended = False
                    if not ended:
                        newline()
                elif word == "INPUT":
                    match = re.fullmatch(
                        rf'(?:"([^"]*)"\s*;)?\s*({VARIABLE}'
                        rf'(?:\s*,\s*{VARIABLE})*)', rest.strip())
                    if not match:
                        raise BasicError("syntax error")
                    write(match[1] or "")
                    for name in match[2].upper().split(","):
                        name = name.strip()
                        pending = [current] if current else []
                        answer = yield output + pending, name
                        if name.endswith("$"):
                            store(name, answer)
                        else:
                            try:
                                value = float(answer)
                            except ValueError:
                                raise BasicError("that's not a number")
                            store(name, value)
                        write(f"? {answer}")
                        newline()
                elif word == "IF":
                    match = re.fullmatch(
                        r"(.+?)\s*(?:THEN|(?=GOTO))\s*(.+)", rest, re.I)
                    if not match:
                        raise BasicError("IF needs THEN")
                    if not evaluate(match[1], variables):
                        at, part = at + 1, 0  # skip the rest of the line
                    elif match[2].strip().isdecimal():
                        at, part = jump(match[2]), 0
                    else:
                        statement = match[2].strip()
                elif word == "FOR":
                    match = re.fullmatch(
                        r"([A-Za-z]+\d?)\s*=\s*(.+?)\s*TO\s*(.+?)"
                        r"(?:\s*STEP\s*(.+))?", rest, re.I)
                    if not match:
                        raise BasicError("FOR needs TO")
                    name = match[1].upper()
                    store(name, evaluate(match[2], variables))
                    last = number(evaluate(match[3], variables))
                    step = number(evaluate(match[4] or "1", variables))
                    names = [lp[0] for lp in loops]
                    if name in names:  # restarting drops the inner loops too
                        del loops[names.index(name):]
                    loops.append((name, last, step, at, part))
                elif word == "NEXT":
                    for wanted in rest.upper().split(","):
                        wanted = wanted.strip()
                        while wanted and loops and loops[-1][0] != wanted:
                            loops.pop()
                        if not loops:
                            raise BasicError("NEXT without FOR")
                        name, last, step, back, back_part = loops[-1]
                        variables[name] = check(variables[name] + step)
                        value = variables[name]
                        if value <= last if step >= 0 else value >= last:
                            at, part = back, back_part
                            break
                        loops.pop()
                else:
                    match = re.fullmatch(rf"({VARIABLE})\s*=\s*(.+)", rest)
                    if not match:
                        raise BasicError("syntax error")
                    store(match[1].upper(), evaluate(match[2], variables))
        if current:
            newline()
        output.append("READY.")
    except (BasicError, ArithmeticError, ValueError, TypeError,
            RecursionError) as error:
        if isinstance(error, BasicError):
            what = str(error)
        elif isinstance(error, ZeroDivisionError):
            what = "division by zero"
        elif isinstance(error, OverflowError):
            what = "overflow"
        else:
            what = "syntax error"
        if current:
            output.append(current)
        output.append(f"?{what}" + (f" in {line}" if line is not None else ""))
    return output[-MAX_LINES:]  # the last lines can push it over


def screen(code, output=None):
    def block(text):
        return "```\n" + text.replace("```", "'''")[:1500] + "\n```"
    text = block(code) if code else "-# no program yet. press write."
    if output is not None:
        text += "\n**run**\n" + block("\n".join(output) or " ")
    return text


async def computer(interaction, view):
    user_id = interaction.user.id

    def saved():
        row = db.execute("SELECT code FROM programs WHERE user_id = ?",
                         (user_id,)).fetchone()
        return row[0] if row else ""

    def keep(code):
        with db:
            db.execute("INSERT OR REPLACE INTO programs VALUES (?, ?)",
                       (user_id, code))

    def draw(output=None, waiting=None):
        buttons = [button("write", write), button("run", run),
                   button("clear", clear)]
        if waiting:
            buttons.insert(0, button("answer", waiting))
        view.build("-# BASIC\n" + screen(saved(), output), buttons=buttons)

    async def update(click):
        await click.response.edit_message(
            view=view, allowed_mentions=discord.AllowedMentions.none())

    class Editor(ui.Modal, title="your program"):
        def __init__(self):
            super().__init__()
            self.code = ui.TextInput(
                style=discord.TextStyle.paragraph, default=saved(),
                placeholder='10 PRINT "HELLO"\n20 GOTO 10',
                max_length=1500, required=False)
            self.add_item(ui.Label(text="numbered lines", component=self.code))

        async def on_submit(self, sent):
            if not owned(user_id, "desktop computer"):
                return await say(sent, "you don't have the computer any more")
            keep(self.code.value)
            draw()
            await update(sent)

    async def advance(click, program, answer=None):
        try:
            output, name = program.send(answer)
        except StopIteration as done:
            draw(done.value)
            return await update(click)

        answered = False

        async def ask(pressed):
            class Reply(ui.Modal, title="INPUT"):
                entry = ui.Label(text=name[:45],
                                 component=ui.TextInput(max_length=100))

                async def on_submit(self, sent):
                    nonlocal answered
                    if answered:
                        return await sent.response.defer()
                    answered = True
                    await advance(sent, program, self.entry.component.value)
            await pressed.response.send_modal(Reply())

        draw(output + [f"? {name}"], waiting=ask)
        await update(click)

    async def write(click):
        await click.response.send_modal(Editor())

    async def run(click):
        await advance(click, execute(saved()))

    async def clear(click):
        keep("")
        draw()
        await update(click)

    draw()
    await update(interaction)