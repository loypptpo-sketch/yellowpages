"""thirteen minigames. each has screen(), buttons(), press() and maybe tick()."""
import asyncio
import random
import time

import discord
from discord import ui

from specials import (IDLE_LIMIT, SUBTITLES, best_score, running, save_score,
                      sport_card)

LANES = ["left", "middle", "right"]
E = "▫️"

SUBTITLES.update({
    "mirror ball": "dance",
    "bowling": "ten frames", "flag in hole": "golf",
    "curling stone": "curling", "cricket game": "batting",
    "field hockey": "attack", "ice hockey": "goalkeeping",
    "goal net": "goalkeeping", "lacrosse": "passing", "ping pong": "rally",
    "badminton": "match", "boxing glove": "boxing", "ice skate": "routine",
    "bullseye": "darts", "skis": "slalom", "sled": "downhill",
    "slot machine": "slots", "joystick": "snake", "video game": "runner",
    "puzzle piece": "sliding puzzle",
})


def hearts(lost: int) -> str:
    return "❤️" * (3 - lost) + "🖤" * lost


def row(mark: str, pos: int, size: int = 3, base: str = E) -> str:
    return "".join(mark if n == pos else base for n in range(size))


class Game:
    about = ""
    speed = 1.2      # seconds per tick
    ticks = False    # does anything move on its own?
    lower = False    # is a lower score better?
    label = "score"

    def __init__(self):
        self.score = 0
        self.over = self.finished = False
        self.message = ""

    def buttons(self):
        return LANES

    def snap(self):
        """what was on screen when the player clicked."""
        return None

    def tick(self):
        pass

    def end(self, why: str, finished: bool = True):
        self.over, self.finished, self.message = True, finished, why


class Bowling(Game):
    about = "bowl ten frames."
    ticks = True
    PINS = [(0, 0), (0, 2), (0, 4), (0, 6), (1, 1), (1, 3), (1, 5),
            (2, 2), (2, 4), (3, 3)]  # (row, across)

    def __init__(self):
        super().__init__()
        self.rolls, self.frame, self.balls = [], 1, []
        self.pos, self.step, self.locked = 0, 1, None
        self.up = set(self.PINS)
        self.message = "stop the ball, then pick a curve."

    def marks(self):
        """the score sheet, like X  7/  9-"""
        frames, i = [], 0
        while i < len(self.rolls):
            if len(frames) == 9:  # the last frame holds up to three balls
                frames.append("".join(
                    "X" if n == 10 else "-" if n == 0 else str(n)
                    for n in self.rolls[i:]))
                break
            if self.rolls[i] == 10:
                frames.append("X")
                i += 1
                continue
            pair = self.rolls[i:i + 2]
            first = str(pair[0] or "-")
            second = ""
            if len(pair) == 2:
                second = "/" if sum(pair) == 10 else str(pair[1] or "-")
            frames.append(first + second)
            i += 2
        return " ".join(f"`{f}`" for f in frames) or "`·`"

    def screen(self):
        lines = ["".join("🎳" if (r, x) in self.up else E for x in range(7))
                 for r in range(4)]
        pos = self.pos if self.locked is None else self.locked
        lines.append(E + row("🟤", pos, 5) + E)
        lane = "\n".join(lines)
        return (f"frame {min(self.frame, 10)} of 10\n{lane}\n"
                f"{self.message}\n{self.marks()}")

    def buttons(self):
        if self.locked is None:
            return ["bowl"]
        return ["hook left", "straight", "hook right"]

    def snap(self):
        return self.pos

    def tick(self):
        if self.locked is None:
            if not 0 <= self.pos + self.step <= 4:
                self.step = -self.step
            self.pos += self.step

    def total(self):
        total = i = 0
        for _ in range(10):
            frame = self.rolls[i:i + 2]
            if not frame:
                break
            if frame[0] == 10:
                total += sum(self.rolls[i:i + 3])
                i += 1
            else:
                bonus = sum(frame) == 10
                total += sum(self.rolls[i:i + (3 if bonus else 2)])
                i += 2
        return total

    def press(self, number, seen):
        if self.locked is None:
            self.locked = seen
            return
        hook = number - 1
        hit = self.locked + 1 + hook
        self.locked = None
        down = set()
        if 0 <= hit <= 6:
            pocket = (hit, hook) in [(2, 1), (4, -1)]
            for pin in self.up:
                gap = abs(pin[1] - hit)
                chance = 0.9 if gap <= 1 else 0.35 if gap == 2 else 0.05
                if random.random() < chance:
                    down.add(pin)
            if pocket and random.random() < 0.5:
                down = set(self.up)
        self.up -= down
        self.roll(len(down))

    def roll(self, n):
        self.rolls.append(n)
        self.balls.append(n)
        self.score = self.total()
        self.message = f"{n} down."
        if not self.up:
            self.message = "**strike!**" if n == 10 else "**spare!**"
        if self.frame < 10:
            if not self.up or len(self.balls) == 2:
                self.frame, self.balls = self.frame + 1, []
                self.up = set(self.PINS)
            return
        bonus = self.balls[0] == 10 or sum(self.balls[:2]) == 10
        if len(self.balls) == 3 or (len(self.balls) == 2 and not bonus):
            self.end(f"game over. you bowled {self.score}.")
        elif not self.up:
            self.up = set(self.PINS)


class Cricket(Game):
    about = "bat until your wicket falls."
    ticks = True
    label = "runs"

    def __init__(self):
        super().__init__()
        self.pos = 0
        self.message = "block is safe, a six is risky."

    def screen(self):
        return f"{row('🔴', self.pos, 4)}🏏\n{self.message}"

    def buttons(self):
        return ["block", "drive", "six"]

    def snap(self):
        return self.pos

    def press(self, number, pos):
        if pos < 2:
            return self.end("swung too early. **out!**")
        if number == 0:
            runs = 1
        elif pos == 2:
            runs = 1 if number == 1 else 0
            if number == 2:
                return self.end("mistimed it. **caught!**")
        elif number == 1:
            runs = random.choice([2, 2, 4])
        else:
            if random.random() < 0.35:
                return self.end("**caught** on the boundary!")
            runs = 6
        self.score += runs
        self.message = f"**{runs}** run{'s' if runs > 1 else ''}!"
        self.pos = 0

    def tick(self):
        if self.pos == 3:
            self.end("**bowled!** it hit the stumps.")
        else:
            self.pos += 1


class FieldHockey(Game):
    about = "dribble past defenders, then shoot."
    ticks = True
    label = "goals"

    def __init__(self):
        super().__init__()
        self.lane, self.keeper = 1, 1
        self.message = "get past the defenders!"
        self.restart()

    def restart(self):
        self.rows, self.passed = [None, None, None], 0

    def screen(self):
        if self.passed >= 3:
            return f"## {row('🧤', self.keeper, 3, '🥅')}\n**shoot!**"
        lines = [row("🧍", d) for d in self.rows]
        lines.append(row("🏑", self.lane))
        return "\n".join(lines) + f"\n{self.message}"

    def press(self, number, seen):
        if self.passed >= 3:
            if number == seen:
                return self.end("**saved!**")
            self.score += 1
            self.message = "**goal!**"
            return self.restart()
        self.lane = number
        if self.rows[2] == self.lane:
            self.end("**tackled!**")

    def snap(self):
        return self.keeper

    def tick(self):
        if self.passed >= 3:
            self.keeper = random.choice(
                [n for n in range(3) if n != self.keeper])
            return
        if self.rows[2] is not None:
            self.passed += 1
        new = random.randrange(3) if self.rows[0] is None else None
        self.rows = [new] + self.rows[:2]
        if self.rows[2] == self.lane:
            self.end("**tackled!**")


class IceHockey(Game):
    about = "guard the net. three goals and you're done."
    ticks = True
    label = "saves"
    puck, keeper = "⚫", "🥅"

    def __init__(self):
        super().__init__()
        self.lane, self.missed = 1, 0
        self.message = "slide in front of the puck!"
        self.shoot()

    def shoot(self):
        self.row, self.shot = 0, random.randrange(3)

    def screen(self):
        lines = [row(self.puck, self.shot) if r == self.row else E * 3
                 for r in range(3)]
        lines.append(row(self.keeper, self.lane))
        return ("\n".join(lines)
                + f"\n{self.message}\n{hearts(self.missed)}")

    def press(self, number, seen):
        self.lane = number

    def resolve(self):
        if self.lane == self.shot:
            self.score += 1
            self.message = "**save!**"
        else:
            self.missed += 1
            self.message = "**goal.**"
            if self.missed == 3:
                return self.end("third goal let in. game over.")
        self.shoot()

    def tick(self):
        if self.row == 2:
            return self.resolve()
        self.row += 1
        if self.score >= 5 and self.row == 1 and random.random() < 0.3:
            self.shot = random.randrange(3)  # deflection


class GoalNet(IceHockey):
    about = "one dive per shot. keep the ball out."
    puck, keeper = "⚽", "🧤"

    def __init__(self):
        super().__init__()
        self.message = "you only get one dive per shot!"

    def shoot(self):
        super().shoot()
        self.lane, self.dived = 1, False

    def press(self, number, seen):
        if not self.dived:
            self.lane, self.dived = number, True
            self.message = f"you dove {LANES[number]}!"


class Lacrosse(Game):
    about = "pass to an open teammate, then shoot."
    ticks = True
    speed = 1.5
    label = "goals"

    def __init__(self):
        super().__init__()
        self.message = "pass at least once, then shoot when open."
        self.restart()

    def restart(self):
        self.holder, self.clock, self.passes = 1, 10, 0
        self.marked = set(random.sample(range(3), 2))

    def screen(self):
        players = "".join("🥍" if n == self.holder else "🧍" for n in range(3))
        guards = "".join("🛡️" if n in self.marked else E for n in range(3))
        return f"{guards}\n{players}\nshot clock: {self.clock}\n{self.message}"

    def buttons(self):
        return ["pass left", "pass middle", "pass right", "shoot"]

    def snap(self):
        return set(self.marked)

    def press(self, number, marked):
        if number == 3:
            if not self.passes:
                self.message = "pass at least once first."
            elif self.holder in marked:
                self.end("**blocked!**")
            else:
                self.score += 1
                self.message = "**goal!**"
                self.restart()
        elif number != self.holder:
            if number in marked:
                return self.end("**intercepted!**")
            self.holder, self.passes = number, self.passes + 1
            self.message = "good pass."

    def tick(self):
        self.clock -= 1
        if self.clock <= 0:
            return self.end("shot clock expired.")
        self.marked = set(random.sample(range(3), 2))


class PingPong(Game):
    about = "return the ball from each side."
    ticks = True
    speed = 1.4
    label = "rally"

    def __init__(self):
        super().__init__()
        self.pos, self.step = 1, 1
        self.message = "press the side the ball reaches."

    def screen(self):
        return f"🏓{row('⚪', self.pos, 4)}🏓\n{self.message}"

    def buttons(self):
        return ["left", "right"]

    def snap(self):
        return self.pos

    def press(self, number, pos):
        side = 0 if number == 0 else 3
        towards = -1 if number == 0 else 1
        if pos != side or self.step != towards:
            return self.end("you missed it.")
        self.score += 1
        self.step = -towards
        self.speed = max(1.0, 1.4 - self.score * 0.03)
        self.message = "nice!"

    def tick(self):
        if not 0 <= self.pos + self.step <= 3:
            return self.end("it flew past you.")
        self.pos += self.step


class Badminton(Game):
    about = "pick shots your opponent can't reach."
    label = "points"

    def __init__(self):
        super().__init__()
        self.lost = 0
        self.message = "clear beats net, drop beats back, smash beats middle."
        self.new_shot()

    def new_shot(self):
        self.where = random.choice(["at the net", "in the middle",
                                    "at the back"])
        self.high = random.random() < 0.5

    def screen(self):
        height = "high ⬆️" if self.high else "low ⬇️"
        return (f"🏸 the shuttle is **{height}**\nopponent: **{self.where}**\n"
                f"{self.message}\ntheir points: {self.lost}/5")

    def buttons(self):
        return ["smash", "drop", "clear"]

    def press(self, number, seen):
        shot = self.buttons()[number]
        if (shot == "smash" and not self.high) or (shot == "clear" and self.high):
            self.lose("you can't do that from there.")
        elif self.where == {"smash": "in the middle", "drop": "at the back",
                            "clear": "at the net"}[shot]:
            self.score += 1
            self.message = "**winner!**"
        elif random.random() < 0.4:
            self.lose("they hit it back past you.")
        else:
            self.message = "they returned it. rally on."
        if not self.over:
            self.new_shot()

    def lose(self, why):
        self.lost += 1
        self.message = why
        if self.lost == 5:
            self.end(f"{why} match over.")


class Boxing(Game):
    about = "read the move, then react."
    ticks = True
    speed = 2.0
    label = "punches landed"
    TELLS = [("🤛 swinging from your left", 2), ("🤜 swinging from your right", 0),
             ("💥 uppercut coming", 1), ("😮 wide open", 3)]

    def __init__(self):
        super().__init__()
        self.hits = 0
        self.tell = None
        self.message = "get ready!"

    def screen(self):
        tell = self.TELLS[self.tell][0] if self.tell is not None else "🥊 ..."
        return f"## {tell}\n{self.message}\n{hearts(self.hits)}"

    def buttons(self):
        return ["dodge left", "block", "dodge right", "punch"]

    def snap(self):
        return self.tell

    def hurt(self):
        self.hits += 1
        self.message = "**oof!** you got hit."
        if self.hits == 3:
            self.end("**knockout.** you're down.")

    def press(self, number, tell):
        if tell is None or self.tell is None:
            return
        if number == self.TELLS[tell][1]:
            self.score += number == 3
            self.message = "**pow!**" if number == 3 else "avoided it."
        else:
            self.hurt()
        self.tell = None

    def tick(self):
        if self.tell is None:
            self.tell = random.randrange(4)
            return
        if self.tell != 3:  # an attack you ignored
            self.hurt()
        self.tell = None


class Golf(Game):
    about = "play nine holes of golf."
    ticks = True
    lower = True
    label = "strokes"
    CLUBS = [("driver", 200), ("iron", 120), ("putter", 30)]

    def __init__(self):
        super().__init__()
        self.hole, self.power, self.step = 1, 1, 1
        self.message = "pick a club when the power looks right."
        self.tee()

    def tee(self):
        self.left = random.randrange(100, 400, 10)
        self.length, self.strokes = self.left, 0
        self.wind = random.choice([-10, 0, 10])

    def screen(self):
        meter = "🟩" * self.power + "⬛" * (5 - self.power)
        wind = {-10: "headwind", 0: "calm", 10: "tailwind"}[self.wind]
        par = 3 if self.length <= 200 else 4 if self.length <= 300 else 5
        done = min(5, max(0, (self.length - self.left) * 6 // self.length))
        course = "▫️" * done + "🏌️" + "▫️" * (5 - done) + "⛳"
        holes = "🟩" * (self.hole - 1) + "⬛" * (10 - self.hole)
        return (f"{holes}\nhole {min(self.hole, 9)} of 9 ∙ par {par}\n{course}\n"
                f"**{self.left} m** to go ∙ 💨 {wind}\npower {meter}\n"
                f"{self.message}")

    def buttons(self):
        return [f"{name} {most}m" for name, most in self.CLUBS]

    def snap(self):
        return self.power

    def tick(self):
        if not 1 <= self.power + self.step <= 5:
            self.step = -self.step
        self.power += self.step

    def press(self, number, power):
        name, most = self.CLUBS[number]
        distance = most * power // 5
        if name != "putter":
            distance += self.wind
        self.score += 1
        after = abs(self.left - distance)
        hazard = random.choice(["💧 water", "🏖️ sand"])
        if name != "putter" and after > 5 and random.random() < 0.12:
            self.score += 1
            self.message = f"into the {hazard}! one penalty stroke."
        else:
            self.message = f"{distance} m."
        self.left = after
        if self.left <= 5:
            self.message = "**in the hole!**"
            self.hole += 1
            if self.hole > 9:
                self.end(f"round over in {self.score} strokes.")
            else:
                self.tee()


class Skating(Game):
    about = "memorise routines and land them."
    ticks = True
    speed = 3.0
    MOVES = ["spin", "jump", "glide"]

    def __init__(self):
        super().__init__()
        self.routine, self.show, self.done, self.left = [], False, 0, 5
        self.message = "pick a routine."

    def screen(self):
        shown = " → ".join(self.routine) if self.show else "❔ " * len(self.routine)
        return f"⛸️ {shown}\n{self.message}\nroutines left: {self.left}"

    def buttons(self):
        if not self.routine:
            return ["easy (3 pts)", "hard (8 pts)"]
        return [] if self.show else self.MOVES

    def tick(self):
        if self.show:
            self.show, self.message = False, "now skate it."

    def press(self, number, seen):
        if not self.routine:
            length = 3 if number == 0 else 6
            self.routine = [random.choice(self.MOVES) for _ in range(length)]
            self.show, self.done = True, 0
            self.message = "remember this!"
        elif not self.show:
            if self.MOVES[number] != self.routine[self.done]:
                return self.finish("**you fell!**")
            self.done += 1
            self.message = f"{self.done}/{len(self.routine)}"
            if self.done == len(self.routine):
                self.score += 3 if self.done == 3 else 8
                self.finish("**landed it!**")

    def finish(self, why):
        self.left -= 1
        self.routine, self.message = [], why
        if not self.left:
            self.end(f"{why} show over.")


class Darts(Game):
    about = "get from 300 to exactly zero."
    ticks = True
    lower = True
    label = "darts"
    POINTS = [50, 25, 15, 10, 5]  # by distance from the bullseye

    def __init__(self):
        super().__init__()
        self.total, self.pos, self.step, self.x = 300, 0, 1, None
        self.message = "stop the marker across, then down."

    def screen(self):
        x = self.pos if self.x is None else self.x
        y = 2 if self.x is None else self.pos
        board = "\n".join("".join(
            "📍" if (a, b) == (x, y) else "🎯" if (a, b) == (2, 2) else E
            for a in range(5)) for b in range(5))
        return f"{board}\n**{self.total}** left\n{self.message}"

    def buttons(self):
        return ["lock across"] if self.x is None else ["throw"]

    def snap(self):
        return self.pos

    def tick(self):
        if not 0 <= self.pos + self.step <= 4:
            self.step = -self.step
        self.pos += self.step

    def press(self, number, pos):
        if self.x is None:
            self.x = pos
            return
        points = self.POINTS[abs(self.x - 2) + abs(pos - 2)]
        self.x = None
        self.score += 1
        if points > self.total:
            self.message = f"{points}. **bust!** you need {self.total} or less."
            return
        self.total -= points
        self.message = f"**{points}!**"
        if not self.total:
            self.end(f"finished in {self.score} darts!")


class Puzzle(Game):
    about = "slide the tiles back into order."
    label = "moves"
    lower = True
    SOLVED = ["🍎", "🍊", "🍋", "🍏", "🫐", "🍇", "🍓", "🍒", "⬛"]
    MOVES = [("⬆️ up", 3), ("⬇️ down", -3), ("⬅️ left", 1), ("➡️ right", -1)]

    def __init__(self):
        super().__init__()
        self.tiles = self.SOLVED[:]
        while self.tiles == self.SOLVED:
            for _ in range(40):
                self.slide(random.randrange(4))
        self.message = "slide tiles into the empty square."

    def grid(self, tiles):
        return "\n".join("".join(tiles[n:n + 3]) for n in (0, 3, 6))

    def screen(self):
        return (f"{self.grid(self.tiles)}\n\ngoal:\n{self.grid(self.SOLVED)}\n"
                f"{self.message}")

    def buttons(self):
        return [text for text, _ in self.MOVES]

    def slide(self, number) -> bool:
        blank = self.tiles.index("⬛")
        step = self.MOVES[number][1]
        other = blank + step
        if not 0 <= other < 9 or (abs(step) == 1 and other // 3 != blank // 3):
            return False
        self.tiles[blank], self.tiles[other] = self.tiles[other], "⬛"
        return True

    def press(self, number, seen):
        if self.slide(number):
            self.score += 1
        if self.tiles == self.SOLVED:
            self.end(f"**solved** in {self.score} moves!")


class Skiing(Game):
    about = "ski through the gap in every gate."
    ticks = True
    label = "gates"

    def __init__(self):
        super().__init__()
        self.lane, self.rows = 1, [None, None, None]  # gap in each gate
        self.message = "get through the gaps!"

    def screen(self):
        lines = [E * 3 if gap is None else row(E, gap, 3, "🚩")
                 for gap in self.rows]
        lines.append(row("🎿", self.lane))
        return "\n".join(lines) + f"\n{self.message}"

    def press(self, number, seen):
        self.lane = number

    def tick(self):
        gap = self.rows[2]  # the gate about to reach you
        if gap is not None:
            if gap != self.lane:
                return self.end("**missed the gate!**")
            self.score += 1
            self.speed = max(1.0, 1.4 - self.score * 0.02)
        new = random.randrange(3) if self.rows[0] is None else None
        self.rows = [new] + self.rows[:2]


class Sled(Game):
    about = "lean into the bends without flying off."
    ticks = True
    speed = 2.5
    label = "points"
    BENDS = ["↰ left bend", "↱ right bend"]

    def __init__(self):
        super().__init__()
        self.pace, self.bumps, self.choice = 1, 0, None
        self.bend = random.randrange(2)
        self.message = "lean for speed, brake to play safe."

    def screen(self):
        return (f"## {self.BENDS[self.bend]}\n🛷{'💨' * (self.pace - 1)}\n"
                f"{self.message}\nbumps: {self.bumps}/3")

    def buttons(self):
        return ["lean left", "lean right", "brake"]

    def snap(self):
        return self.bend

    def press(self, number, bend):
        if bend == self.bend:  # ignore clicks meant for the last bend
            self.choice = number
            self.message = f"{self.buttons()[number]}..."

    def tick(self):
        if self.choice == self.bend:
            self.score += self.pace
            self.message = f"**clean!** +{self.pace}"
            self.pace = min(5, self.pace + 1)
        elif self.choice == 2:
            self.score += 1
            self.pace, self.message = 1, "safe and slow. +1"
        else:
            if self.pace >= 3:
                return self.end("**you flew off the track!**")
            self.bumps += 1
            self.pace, self.message = 1, "**bump!**"
            if self.bumps == 3:
                return self.end("the sled gave out.")
        self.bend, self.choice = random.randrange(2), None
        self.speed = 2.7 - self.pace * 0.3


class Curling(Game):
    about = "curl against the bot over five ends."
    ticks = True
    label = "score"

    def __init__(self):
        super().__init__()
        self.end_number, self.bot_score = 1, 0
        self.message = "set your power. the middle notch reaches the 🎯."
        self.new_end()

    def new_end(self):
        self.stones, self.thrown = {}, 0  # (across, down) -> owner
        self.power, self.pos, self.step = None, 0, 1

    def screen(self):
        def ice(x, y):
            ring = max(abs(x - 2), abs(y - 2))
            if (x, y) == (2, 2):
                return "🎯"
            if ring == 1:
                return "⬜"
            return "⬛" if abs(x - 2) == 2 and abs(y - 2) == 2 else "🟦"
        sheet = "\n".join("".join(
            self.stones.get((x, y)) or ice(x, y) for x in range(5))
            for y in range(5))
        if self.power is None:
            meter = "power " + "".join(
                "🟩" if n <= self.pos else "⬛" for n in range(5))
        else:
            meter = "aim " + row("🔺", self.pos, 5, "⬛")
        left = 4 - self.thrown
        return (f"end {self.end_number} of 5\n{sheet}\n{meter}\n{self.message}\n\n"
                f"**you** {self.score} ∙ {'🔴' * left}{'⚪' * self.thrown}\n"
                f"**bot** {self.bot_score} ∙ {'🟡' * left}{'⚪' * self.thrown}")

    def buttons(self):
        return ["set power"] if self.power is None else ["throw"]

    def snap(self):
        return self.pos

    def tick(self):
        if not 0 <= self.pos + self.step <= 4:
            self.step = -self.step
        self.pos += self.step

    def slide(self, x, y, owner):
        """put a stone down, knocking any stone there further up the sheet."""
        x = min(4, max(0, x))
        if (x, y) in self.stones:
            hit = self.stones.pop((x, y))
            if y > 0:
                self.slide(x, y - 1, hit)
        self.stones[(x, y)] = owner

    def press(self, number, pos):
        if self.power is None:
            self.power, self.pos, self.step = pos, 0, 1
            self.message = "now aim."
            return
        drift = random.choice([0, 0, 0, 0, -1, 1])
        self.slide(pos + drift, 4 - self.power, "🔴")  # more power, further up
        self.power, self.pos = None, 0
        self.thrown += 1
        yours = [s for s, who in self.stones.items() if who == "🔴"]
        target = (2, 2)
        if yours and random.random() < 0.4:  # try to knock you out
            target = min(yours, key=self.distance)
        x = target[0] + random.choice([0, 0, -1, 1])
        y = min(4, max(0, target[1] + random.choice([0, 0, -1, 1])))
        self.slide(x, y, "🟡")
        self.message = "the bot threw 🟡."
        if self.thrown == 4:
            self.score_end()

    def distance(self, spot):
        return (spot[0] - 2) ** 2 + (spot[1] - 2) ** 2

    def score_end(self):
        best = {who: min((self.distance(s) for s, w in self.stones.items()
                          if w == who), default=99) for who in "🔴🟡"}
        result = "nobody scored."
        if best["🔴"] != best["🟡"]:
            winner = min(best, key=best.get)
            loser = "🟡" if winner == "🔴" else "🔴"
            points = sum(w == winner and self.distance(s) < best[loser]
                         for s, w in self.stones.items())
            if winner == "🔴":
                self.score += points
                result = f"**you scored {points}!**"
            else:
                self.bot_score += points
                result = f"the bot scored {points}."
        if self.end_number == 5:
            outcome = ("you win!" if self.score > self.bot_score else
                       "you lose." if self.score < self.bot_score else "a tie.")
            return self.end(f"{outcome} {self.score} to {self.bot_score}")
        self.end_number += 1
        self.new_end()
        self.message = result


class Snake(Game):
    about = "play snake."
    ticks = True
    label = "apples"
    SIZE = 6
    WAYS = [("⬅️", (-1, 0)), ("⬆️", (0, -1)), ("⬇️", (0, 1)), ("➡️", (1, 0))]

    def __init__(self):
        super().__init__()
        self.body = [(2, 3), (1, 3)]  # head first
        self.way = self.next_way = (1, 0)
        self.message = "eat the 🍎."
        self.drop_apple()

    def drop_apple(self):
        free = [(x, y) for x in range(self.SIZE) for y in range(self.SIZE)
                if (x, y) not in self.body]
        self.apple = random.choice(free) if free else None

    def screen(self):
        def cell(spot):
            if spot == self.body[0]:
                return "🟢"
            if spot in self.body:
                return "🟩"
            return "🍎" if spot == self.apple else "⬛"
        grid = "\n".join("".join(cell((x, y)) for x in range(self.SIZE))
                         for y in range(self.SIZE))
        return f"{grid}\n{self.message}"

    def buttons(self):
        return [arrow for arrow, _ in self.WAYS]

    def press(self, number, seen):
        x, y = self.WAYS[number][1]
        if (x, y) != (-self.way[0], -self.way[1]):  # no turning back
            self.next_way = (x, y)

    def tick(self):
        self.way = self.next_way
        head = (self.body[0][0] + self.way[0], self.body[0][1] + self.way[1])
        eating = head == self.apple
        body = self.body if eating else self.body[:-1]
        if head in body or not all(0 <= n < self.SIZE for n in head):
            return self.end("**crash!**")
        self.body = [head] + body
        if eating:
            self.score += 1
            self.drop_apple()
            if self.apple is None:
                self.end("**you filled the board!**")


class Runner(Game):
    about = "jump over the cacti."
    ticks = True
    label = "distance"

    def __init__(self):
        super().__init__()
        self.cacti, self.air = [], 0
        self.message = "jump just before a 🌵 reaches you."

    def screen(self):
        ground = [E] * 8
        for spot in self.cacti:
            ground[spot] = "🌵"
        sky = [E] * 8
        (sky if self.air else ground)[1] = "🏃"
        return f"{''.join(sky)}\n{''.join(ground)}\n{self.message}"

    def buttons(self):
        return ["jump"]

    def press(self, number, seen):
        if not self.air:
            self.air = 2  # stays up for two steps

    def tick(self):
        self.cacti = [spot - 1 for spot in self.cacti if spot > 0]
        if not self.cacti or self.cacti[-1] < 4:
            if random.random() < 0.4:
                self.cacti.append(7)
        if 1 in self.cacti and not self.air:
            return self.end("**ouch!** you hit a cactus.")
        self.air = max(0, self.air - 1)
        self.score += 1
        self.speed = max(1.0, 1.4 - self.score * 0.005)


class Dance(Game):
    about = "hit the arrows on the beat."
    ticks = True
    speed = 1.6
    label = "score"
    ARROWS = ["⬅️", "⬇️", "⬆️", "➡️"]

    def __init__(self):
        super().__init__()
        self.arrow = random.randrange(4)
        self.combo = self.missed = 0
        self.message = "tap the arrow you see."

    def screen(self):
        lane = "".join(a if n == self.arrow else E
                       for n, a in enumerate(self.ARROWS))
        if self.arrow is None:
            lane = E * 4
        return (f"## {lane}\ncombo x{self.combo}\n{self.message}\n"
                f"{hearts(self.missed)}")

    def buttons(self):
        return self.ARROWS

    def snap(self):
        return self.arrow

    def miss(self):
        self.combo, self.message = 0, "miss!"
        self.missed += 1
        if self.missed == 3:
            self.end("the music stopped.")

    def press(self, number, arrow):
        if arrow is None or self.arrow is None:
            return
        if number == arrow:
            self.combo += 1
            self.score += 1 + self.combo // 5
            self.message = "nice!"
        else:
            self.miss()
        self.arrow = None

    def tick(self):
        if self.arrow is not None:
            self.miss()
        self.arrow = random.randrange(4)
        self.speed = max(1.1, 1.6 - self.score * 0.01)


GAMES = {
    "mirror ball": Dance,
    "joystick": Snake, "video game": Runner,
    "skis": Skiing, "sled": Sled, "curling stone": Curling,
    "bowling": Bowling, "cricket game": Cricket, "field hockey": FieldHockey,
    "ice hockey": IceHockey, "lacrosse": Lacrosse, "ping pong": PingPong,
    "badminton": Badminton, "boxing glove": Boxing, "goal net": GoalNet,
    "flag in hole": Golf, "ice skate": Skating, "bullseye": Darts,
    "puzzle piece": Puzzle,
}


def record(user_id: int, name: str) -> str:
    """the saved best, ready to show."""
    best = best_score(user_id, name)
    if GAMES[name].lower:  # stored as a negative so the highest is the best
        return f"`best score: {-best if best else 'none yet'}`"
    return f"`high score: {best}`"


async def play_game(interaction, view):
    name, user_id = view.name, interaction.user.id
    game = GAMES[name]()
    latest, last_press = interaction, time.monotonic()
    lock = asyncio.Lock()
    buttons = [ui.Button(style=discord.ButtonStyle.secondary) for _ in range(5)]

    start = best_score(user_id, name)

    def draw():
        if not game.lower:
            save_score(user_id, name, game.score)
        elif game.finished:
            save_score(user_id, name, -game.score)
        best = best_score(user_id, name)
        shown_best = (-best if best else "none yet") if game.lower else best
        shown = None
        if not game.over:
            labels = game.buttons()
            for button, text in zip(buttons, labels):
                button.label = text
            shown = buttons[:len(labels)]
        # a first finish counts as a new best when lower is better
        new = best != start if game.lower else best > start
        sport_card(view, game.message if game.over else game.screen(),
                   f"{game.label} **{game.score}**",
                   f"best **{shown_best}**", shown, game.over, new)

    async def press(click, number):
        nonlocal latest, last_press
        seen = game.snap()
        async with lock:
            if game.over or number >= len(game.buttons()):
                await click.response.defer()
                return
            latest, last_press = click, time.monotonic()
            game.press(number, seen)
            draw()
            await click.response.edit_message(view=view)

    for number, button in enumerate(buttons):
        button.callback = lambda click, n=number: press(click, n)

    async def loop():
        while not game.over:
            await asyncio.sleep(game.speed)
            async with lock:
                if game.over:
                    break
                if time.monotonic() - last_press > IDLE_LIMIT:
                    game.end("game over, you were away.", finished=False)
                else:
                    game.tick()
                draw()
                try:
                    await latest.edit_original_response(view=view)
                except discord.HTTPException:
                    break

    draw()
    await interaction.response.edit_message(view=view)
    if game.ticks:
        task = asyncio.create_task(loop())
        running.add(task)
        task.add_done_callback(running.discard)