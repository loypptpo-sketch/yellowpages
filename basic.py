"""a tiny BASIC for the desktop computer. it never runs real code."""
import random
import re

import discord
from discord import ui

from extras import button, say
from specials import db, owned, show

MAX_STEPS, MAX_LINES, MAX_TEXT, MAX_NUMBER = 1000, 20, 200, 10 ** 12

with db:
    db.execute("CREATE TABLE IF NOT EXISTS programs "
               "(user_id INTEGER PRIMARY KEY, code TEXT)")


class BasicError(Exception):
    pass


TOKEN = re.compile(r'\s*(?:("[^"]*")|(\d+\.?\d*)|([A-Za-z]+\d?\$?)|'
                   r'(<=|>=|<>|[-+*/=<>()]))')


def tokens(text):
    out, at = [], 0
    text = text.rstrip()
    while at < len(text):
        match = TOKEN.match(text, at)
        if not match:
            raise BasicError("syntax error")
        string, number, word, symbol = match.groups()
        if string is not None:
            out.append(("str", string[1:-1]))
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
    elif abs(value) > MAX_NUMBER:
        raise BasicError("overflow")
    return value


def show_value(value):
    if isinstance(value, str):
        return value
    return str(int(value)) if value == int(value) else f"{value:g}"


def evaluate(parts, variables):
    """work out an expression, one level of precedence at a time."""
    at, depth = 0, 0

    def peek():
        return parts[at] if at < len(parts) else (None, None)

    def take():
        nonlocal at
        token = peek()
        at += 1
        return token

    def atom():
        nonlocal depth
        kind, value = take()
        if kind in ("num", "str"):
            return value
        if (kind, value) == ("op", "-"):
            depth += 1
            if depth > 20:
                raise BasicError("formula too complex")
            result = -number(atom())
            depth -= 1
            return result
        if (kind, value) == ("op", "("):
            depth += 1
            if depth > 20:
                raise BasicError("formula too complex")
            result = comparison()
            if take() != ("op", ")"):
                raise BasicError("missing )")
            depth -= 1
            return result
        if kind == "word":
            if value in ("RND", "INT"):
                inside = number(atom())
                if value == "INT":
                    return float(int(inside // 1))
                return float(random.randint(1, max(1, int(inside))))
            return variables.get(value, "" if value.endswith("$") else 0.0)
        raise BasicError("syntax error")

    def number(value):
        if isinstance(value, str):
            raise BasicError("type mismatch")
        return value

    def term():
        value = atom()
        while peek() in (("op", "*"), ("op", "/")):
            op = take()[1]
            other = number(atom())
            if op == "/" and other == 0:
                raise BasicError("division by zero")
            value = check(number(value) * other if op == "*"
                          else value / other)
        return value

    def total():
        value = term()
        while peek() in (("op", "+"), ("op", "-")):
            op = take()[1]
            other = term()
            if isinstance(value, str) != isinstance(other, str):
                raise BasicError("type mismatch")
            if op == "-":
                value = number(value) - number(other)
            else:
                value = value + other
            value = check(value)
        return value

    def comparison():
        value = total()
        tests = {"=": "__eq__", "<>": "__ne__", "<": "__lt__",
                 ">": "__gt__", "<=": "__le__", ">=": "__ge__"}
        if peek()[0] == "op" and peek()[1] in tests:
            op = take()[1]
            other = total()
            if isinstance(value, str) != isinstance(other, str):
                raise BasicError("type mismatch")
            return float(getattr(value, tests[op])(other))
        return value

    result = comparison()
    if at != len(parts):
        raise BasicError("syntax error")
    return result


def load(code):
    program = {}
    for line in code.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"\s*(\d{1,5})\s+(.*)", line)
        if not match:
            raise BasicError("every line needs a number")
        program[int(match[1])] = match[2].strip()
    return program


def execute(code):
    """a generator: yields a prompt at INPUT, then returns the output."""
    output, variables, loops = [], {}, []
    line = None

    def emit(text):
        if len(output) >= MAX_LINES:
            raise BasicError("too much output")
        output.append(text[:MAX_TEXT])

    try:
        program = load(code)
        order = sorted(program)
        at = steps = 0

        def jump(target):
            if target not in program:
                raise BasicError("undefined line")
            return order.index(target)

        while at < len(order):
            line = order[at]
            statement = program[line]
            at += 1
            while statement:
                steps += 1
                if steps > MAX_STEPS:
                    raise BasicError("too many steps")
                word, _, rest = statement.partition(" ")
                word, statement = word.upper(), ""
                if word == "REM":
                    pass
                elif word == "END":
                    at = len(order)
                elif word == "GOTO":
                    at = jump(int(rest))
                elif word == "PRINT":
                    pieces = [p for p in re.split(r'[;,](?=(?:[^"]*"[^"]*")*[^"]*$)',
                                                  rest) if p.strip()]
                    emit(" ".join(show_value(evaluate(tokens(p), variables))
                                  for p in pieces))
                elif word == "INPUT":
                    name = rest.strip().upper()
                    if not re.fullmatch(r"[A-Z]+\d?\$?", name):
                        raise BasicError("syntax error")
                    answer = yield list(output), name
                    if name.endswith("$"):
                        variables[name] = check(answer)
                    else:
                        try:
                            variables[name] = check(float(answer))
                        except ValueError:
                            raise BasicError("that's not a number")
                    emit(f"? {answer}")
                elif word == "IF":
                    match = re.fullmatch(r"(.+?)\s+THEN\s+(.+)", rest, re.I)
                    if not match:
                        raise BasicError("IF needs THEN")
                    if evaluate(tokens(match[1]), variables):
                        if match[2].strip().isdecimal():
                            at = jump(int(match[2]))
                        else:
                            statement = match[2].strip()
                elif word == "FOR":
                    match = re.fullmatch(r"([A-Za-z]+\d?)\s*=\s*(.+?)\s+TO\s+(.+)",
                                         rest, re.I)
                    if not match:
                        raise BasicError("FOR needs TO")
                    name = match[1].upper()
                    variables[name] = evaluate(tokens(match[2]), variables)
                    last = evaluate(tokens(match[3]), variables)
                    loops = [lp for lp in loops if lp[0] != name]
                    loops.append((name, last, at))
                elif word == "NEXT":
                    if not loops:
                        raise BasicError("NEXT without FOR")
                    name, last, start = loops[-1]
                    variables[name] = check(variables[name] + 1)
                    if variables[name] <= last:
                        at = start
                    else:
                        loops.pop()
                else:
                    if word == "LET":
                        word, rest = "", rest
                    assignment = f"{word} {rest}".strip()
                    match = re.fullmatch(r"([A-Za-z]+\d?\$?)\s*=\s*(.+)",
                                         assignment)
                    if not match:
                        raise BasicError("syntax error")
                    name = match[1].upper()
                    value = evaluate(tokens(match[2]), variables)
                    if name.endswith("$") != isinstance(value, str):
                        raise BasicError("type mismatch")
                    variables[name] = value
                    if len(variables) > 50:
                        raise BasicError("out of memory")
        output.append("READY.")
    except (BasicError, ValueError, TypeError, OverflowError,
            RecursionError) as error:
        what = str(error) if isinstance(error, BasicError) else "syntax error"
        output.append(f"?{what}" + (f" in {line}" if line is not None else ""))
    return output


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