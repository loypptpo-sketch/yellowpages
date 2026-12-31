"""what happens when you press "use" on a special item."""
import asyncio
import random
import re
import sqlite3
import time
from decimal import Decimal
from pathlib import Path

import discord
from discord import ui

from facts import BOOKS
import sparkles  # also adds ✨ to the bot's messages
from itemdata import items

DB_PATH = Path(__file__).parent / "yellowpages.db"
MAGNET_COOLDOWN = 4 * 60 * 60  # 4 hours
PRINTER_COOLDOWN = 4 * 60 * 60
SEARCH_COOLDOWN = 60 * 60  # keep the same as COOLDOWN in cogs/search.py

PAPER = [
    "page", "curled page", "newspaper", "rolled newspaper", "receipt",
    "memo", "envelope", "scroll",
]
COLORS = ["red", "orange", "yellow", "green", "blue", "purple",
          "black", "grey", "white"]

METAL = [
    "paperclip", "linked paperclips", "key", "old key", "coin", "safety pin",
    "pushpin", "nut and bolt", "gear", "hook", "link", "chains",
    "broken chain", "bell", "hammer", "axe", "pickaxe", "wrench",
    "screwdriver", "saw", "clamp", "shovel", "scissors", "razor", "dagger",
]

ANSWERS = [
    "it is certain", "it is decidedly so", "without a doubt",
    "yes, definitely", "you may rely on it", "as i see it, yes",
    "most likely", "outlook good", "yes", "signs point to yes",
    "reply hazy, try again", "ask again later", "better not tell you now",
    "cannot predict now", "concentrate and ask again",
    "don't count on it", "my reply is no", "my sources say no",
    "outlook not so good", "very doubtful",
]

db = sqlite3.connect(DB_PATH)
with db:
    db.execute(
        "CREATE TABLE IF NOT EXISTS inventory "
        "(user_id INTEGER, item TEXT, amount INTEGER, "
        "PRIMARY KEY (user_id, item))")
    db.execute(
        "CREATE TABLE IF NOT EXISTS magnet "
        "(user_id INTEGER PRIMARY KEY, last_use INTEGER)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS printer "
        "(user_id INTEGER PRIMARY KEY, last_use INTEGER)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS searches "
        "(user_id INTEGER PRIMARY KEY, last_search INTEGER)")


def owned(user_id: int, name: str) -> int:
    row = db.execute(
        "SELECT amount FROM inventory WHERE user_id = ? AND item = ?",
        (user_id, name)).fetchone()
    return row[0] if row else 0


def give(user_id: int, name: str):
    db.execute(
        "INSERT INTO inventory VALUES (?, ?, 1) "
        "ON CONFLICT(user_id, item) DO UPDATE SET amount = amount + 1",
        (user_id, name))


def take(user_id: int, name: str, amount: int):
    db.execute(
        "UPDATE inventory SET amount = amount - ? "
        "WHERE user_id = ? AND item = ?", (amount, user_id, name))
    db.execute("DELETE FROM inventory WHERE amount <= 0")


def label(name: str) -> str:
    return f"***{items[name]['emoji']} {name}***"


async def show(interaction: discord.Interaction, view, body: str):
    """update the card. the button is disabled once you have none left."""
    view.build(body)
    await interaction.response.edit_message(
        view=view, allowed_mentions=discord.AllowedMentions.none())


# eight ball

class EightBallModal(ui.Modal, title="what do you want to ask the magic eight ball?"):
    question = ui.Label(text="your question",
                        component=ui.TextInput(max_length=300))

    def __init__(self, view):
        super().__init__()
        self.view = view

    async def on_submit(self, interaction: discord.Interaction):
        # keep it on one line and stop it breaking the formatting
        asked = " ".join(self.question.component.value.split())
        asked = discord.utils.escape_markdown(asked) or "..."
        emoji = items["eight ball"]["emoji"]
        await show(interaction, self.view,
                   f"*{asked}*\n\n{emoji}: {random.choice(ANSWERS)}")


async def use_eight_ball(interaction, view):
    await interaction.response.send_modal(EightBallModal(view))


# wastebasket

def parse_trash(user_id: int, text: str):
    """turn lines like "socks 3" into {name: amount}, or return an error."""
    lookup = {k: n for n, d in items.items() for k in [n, *d["aliases"]]}
    trash = {}
    for line in text.lower().splitlines():
        line = line.strip()
        if not line:
            continue
        first, _, last = line.rpartition(" ")
        if first and (last == "all" or last.isdecimal()):
            typed, amount = first.strip(), last
        else:
            typed, amount = line, "1"

        name = lookup.get(typed)
        if name is None:
            return None, "i couldn't find one of those items"
        have = owned(user_id, name)
        count = have if amount == "all" else int(amount)
        total = trash.get(name, 0) + count
        if count < 1 or total > have:
            return None, f"you have {have} of {label(name)}"
        trash[name] = total
    if not trash:
        return None, "you didn't list any items"
    return trash, None


class TrashModal(ui.Modal, title="wastebasket"):
    lines = ui.Label(
        text="what do you want to get rid of?",
        description="one item per line, then how many (or all)",
        component=ui.TextInput(style=discord.TextStyle.paragraph,
                               placeholder="socks 3\nmagnet all",
                               max_length=500))

    def __init__(self, view):
        super().__init__()
        self.view = view

    async def on_submit(self, interaction: discord.Interaction):
        user_id = interaction.user.id
        if owned(user_id, "wastebasket") < 1:
            await interaction.response.send_message(
                f"you do not own a {label('wastebasket')}", ephemeral=True)
            return
        trash, error = parse_trash(user_id, self.lines.component.value)
        if error:  # nothing is thrown away if any line is wrong
            await interaction.response.send_message(error, ephemeral=True)
            return
        with db:
            for name, amount in trash.items():
                take(user_id, name, amount)
        thrown = "\n".join(f"{label(n)} x{a}" for n, a in trash.items())
        await show(interaction, self.view, f"you threw away:\n{thrown}")


async def use_wastebasket(interaction, view):
    await interaction.response.send_modal(TrashModal(view))


# magnet

async def use_magnet(interaction, view):
    user_id = interaction.user.id
    now = int(time.time())
    row = db.execute("SELECT last_use FROM magnet WHERE user_id = ?",
                     (user_id,)).fetchone()
    if row and now < row[0] + MAGNET_COOLDOWN:
        await interaction.response.send_message(
            f"your magnet is ready <t:{row[0] + MAGNET_COOLDOWN}:R>",
            ephemeral=True)
        return

    found = random.choices(METAL, k=random.randint(1, 3))
    with db:
        db.execute("INSERT OR REPLACE INTO magnet VALUES (?, ?)", (user_id, now))
        for name in found:
            give(user_id, name)
    await show(interaction, view,
               "your magnet picked up:\n" + "\n".join(map(label, found)))


# package

async def use_package(interaction, view):
    user_id = interaction.user.id
    found = random.choices(list(items), k=random.randint(2, 4))
    with db:
        take(user_id, "package", 1)
        for name in found:
            give(user_id, name)
    await show(interaction, view,
               "you opened the package and found:\n"
               + "\n".join(map(label, found)))


# coin

async def use_coin(interaction, view):
    result = random.choice(["heads", "tails"])
    await show(interaction, view,
               f"you flip the coin\n\n{items['coin']['emoji']}: {result}")


# mirror

class MirrorModal(ui.Modal, title="mirror"):
    def __init__(self, view, choices: list):
        super().__init__()
        self.view = view
        # a dropdown only holds 25, so bigger inventories type the name
        if len(choices) <= 25:
            self.pick = ui.Select(
                options=[discord.SelectOption(label=n) for n in choices])
        else:
            self.pick = ui.TextInput(placeholder="item name", max_length=50)
        self.add_item(ui.Label(text="what do you want to copy?",
                               component=self.pick))

    async def on_submit(self, interaction: discord.Interaction):
        user_id = interaction.user.id
        if owned(user_id, "mirror") < 1:
            await interaction.response.send_message(
                f"you do not own a {label('mirror')}", ephemeral=True)
            return
        if isinstance(self.pick, ui.Select):
            typed = self.pick.values[0]
        else:
            typed = self.pick.value.strip().lower()
        name = next((n for n, d in items.items()
                     if typed == n or typed in d["aliases"]), None)
        if name is None or name == "mirror" or owned(user_id, name) < 1:
            await interaction.response.send_message(
                "you can't copy that. pick an item you own", ephemeral=True)
            return
        with db:
            take(user_id, "mirror", 1)
            give(user_id, name)
        await show(interaction, self.view,
                   f"the mirror copied a {label(name)}, then broke")


async def use_mirror(interaction, view):
    rows = db.execute(
        "SELECT item FROM inventory "
        "WHERE user_id = ? AND amount > 0 AND item != 'mirror'",
        (interaction.user.id,)).fetchall()
    choices = sorted(name for (name,) in rows if name in items)
    if not choices:
        await interaction.response.send_message(
            "you have nothing to copy", ephemeral=True)
        return
    await interaction.response.send_modal(MirrorModal(view, choices))


# printer

async def use_printer(interaction, view):
    user_id = interaction.user.id
    now = int(time.time())
    row = db.execute("SELECT last_use FROM printer WHERE user_id = ?",
                     (user_id,)).fetchone()
    if row and now < row[0] + PRINTER_COOLDOWN:
        await interaction.response.send_message(
            f"your printer is ready <t:{row[0] + PRINTER_COOLDOWN}:R>",
            ephemeral=True)
        return

    printed = random.choices(PAPER, k=random.randint(1, 3))
    with db:
        db.execute("INSERT OR REPLACE INTO printer VALUES (?, ?)",
                   (user_id, now))
        for name in printed:
            give(user_id, name)
    await show(interaction, view,
               "your printer printed:\n" + "\n".join(map(label, printed)))


# magnifying glasses: a /search limited to one color

def search_wait(user_id: int):
    """return (has searched before, when they can search again or None)."""
    row = db.execute("SELECT last_search FROM searches WHERE user_id = ?",
                     (user_id,)).fetchone()
    if row is None:
        return False, None
    ready = row[0] + SEARCH_COOLDOWN
    return True, ready if time.time() < ready else None


class ColorModal(ui.Modal, title="magnifying glass"):
    color = ui.Label(
        text="what color are you looking for?",
        component=ui.Select(
            options=[discord.SelectOption(label=c) for c in COLORS]))

    def __init__(self, view):
        super().__init__()
        self.view = view

    async def on_submit(self, interaction: discord.Interaction):
        user_id = interaction.user.id
        if owned(user_id, self.view.name) < 1:
            await interaction.response.send_message(
                f"you do not own a {label(self.view.name)}", ephemeral=True)
            return
        searched, ready = search_wait(user_id)
        if ready:
            await interaction.response.send_message(
                f"you can search again <t:{ready}:R>", ephemeral=True)
            return

        color = self.color.component.values[0]
        name = random.choice(
            [n for n, d in items.items() if d["color"] == color])
        with db:
            db.execute("INSERT OR REPLACE INTO searches VALUES (?, ?)",
                       (user_id, int(time.time())))
            give(user_id, name)
        body = f"you searched for {color} and found a {label(name)}"
        if not searched:
            body += "\n-# use /item to find out more information"
        await show(interaction, self.view, body)


async def use_magnifying_glass(interaction, view):
    _, ready = search_wait(interaction.user.id)
    if ready:  # say so before making them pick a color
        await interaction.response.send_message(
            f"you can search again <t:{ready}:R>", ephemeral=True)
        return
    await interaction.response.send_modal(ColorModal(view))


# tables for the newer specials
with db:
    db.execute("CREATE TABLE IF NOT EXISTS palette (user_id INTEGER PRIMARY KEY)")
    db.execute("CREATE TABLE IF NOT EXISTS notes "
               "(user_id INTEGER PRIMARY KEY, note TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS alarms "
               "(user_id INTEGER, item TEXT, at INTEGER, "
               "PRIMARY KEY (user_id, item))")
    db.execute("CREATE TABLE IF NOT EXISTS stopwatch "
               "(user_id INTEGER PRIMARY KEY, started REAL)")


async def still_owns(interaction, view) -> bool:
    """popups can be submitted late, so check again."""
    if owned(interaction.user.id, view.name) > 0:
        return True
    await interaction.response.send_message(
        f"you do not own a {label(view.name)}", ephemeral=True)
    return False


async def use_die(interaction, view):
    await show(interaction, view,
               f"you roll the die\n\n🎲: {random.randint(1, 6)}")


async def use_palette(interaction, view):
    with db:
        db.execute("INSERT OR IGNORE INTO palette VALUES (?)",
                   (interaction.user.id,))
    await show(interaction, view, "you can now see item colors in /item")


# abacus

class AbacusModal(ui.Modal, title="abacus"):
    sum = ui.Label(text="what do you want to add?",
                   component=ui.TextInput(placeholder="4 + 7 + 10",
                                          max_length=100))

    def __init__(self, view):
        super().__init__()
        self.view = view

    async def on_submit(self, interaction):
        if not await still_owns(interaction, self.view):
            return
        parts = [p.strip() for p in self.sum.component.value.split("+")]
        if not all(re.fullmatch(r"-?\d+(\.\d+)?", p) for p in parts):
            await interaction.response.send_message(
                "use numbers joined by +, like 4 + 7", ephemeral=True)
            return
        total = sum(map(Decimal, parts))
        await show(interaction, self.view, f"{' + '.join(parts)} = **{total}**")


async def use_abacus(interaction, view):
    await interaction.response.send_modal(AbacusModal(view))


# notebooks: each one keeps its own note

NOTE_ITEMS = ["spiral notepad", "decorated notebook", "notebook", "open book"]

with db:
    db.execute("CREATE TABLE IF NOT EXISTS item_notes "
               "(user_id INTEGER, item TEXT, note TEXT, "
               "PRIMARY KEY (user_id, item))")
    # carry over spiral notepad notes written before this update
    db.execute("INSERT OR IGNORE INTO item_notes "
               "SELECT user_id, 'spiral notepad', note FROM notes")
    db.execute("DELETE FROM notes")


def get_note(user_id: int, name: str) -> str:
    row = db.execute(
        "SELECT note FROM item_notes WHERE user_id = ? AND item = ?",
        (user_id, name)).fetchone()
    return row[0] if row else ""


class NoteModal(ui.Modal):
    def __init__(self, view, old: str):
        super().__init__(title=view.name)
        self.view = view
        self.note = ui.TextInput(style=discord.TextStyle.paragraph,
                                 default=old, max_length=500, required=False)
        self.add_item(ui.Label(text="write a note", component=self.note))

    async def on_submit(self, interaction):
        if not await still_owns(interaction, self.view):
            return
        with db:
            db.execute("INSERT OR REPLACE INTO item_notes VALUES (?, ?, ?)",
                       (interaction.user.id, self.view.name,
                        self.note.value.strip()))
        self.view.build(f"*{items[self.view.name]['description']}*",
                        footer=True)
        await interaction.response.edit_message(
            view=self.view, allowed_mentions=discord.AllowedMentions.none())


async def use_notebook(interaction, view):
    await interaction.response.send_modal(
        NoteModal(view, get_note(interaction.user.id, view.name)))


# fact books

async def use_fact_book(interaction, view):
    await show(interaction, view, random.choice(BOOKS[view.name]))


# gear

class GearModal(ui.Modal, title="gear"):
    def __init__(self, view, choices: list):
        super().__init__()
        self.view = view
        self.pick = ui.Select(
            options=[discord.SelectOption(label=n) for n in choices])
        self.add_item(ui.Label(text="what do you want to process?",
                               component=self.pick))

    async def on_submit(self, interaction):
        if not await still_owns(interaction, self.view):
            return
        user_id = interaction.user.id
        old = self.pick.values[0]
        if owned(user_id, old) < (2 if old == "gear" else 1):
            await interaction.response.send_message(
                f"you don't have a spare {label(old)}", ephemeral=True)
            return
        new = random.choice([n for n in METAL if n != old])
        with db:
            take(user_id, old, 1)
            give(user_id, new)
        await show(interaction, self.view,
                   f"you processed a {label(old)} into a {label(new)}")


async def use_gear(interaction, view):
    user_id = interaction.user.id
    # your last gear is the tool, so it can't be processed
    choices = [n for n in METAL
               if owned(user_id, n) >= (2 if n == "gear" else 1)]
    if not choices:
        await interaction.response.send_message(
            "you have no metal items to process", ephemeral=True)
        return
    await interaction.response.send_modal(GearModal(view, choices[:25]))


# clocks

async def use_watch(interaction, view):
    await show(interaction, view, f"the time is <t:{int(time.time())}:t>")


async def set_alarm(interaction, view, minutes: int):
    at = int(time.time()) + minutes * 60
    with db:
        db.execute("INSERT OR REPLACE INTO alarms VALUES (?, ?, ?)",
                   (interaction.user.id, view.name, at))
    await show(interaction, view, f"alarm set. i'll dm you <t:{at}:R>")


class AlarmModal(ui.Modal, title="set an alarm"):
    minutes = ui.Label(text="how many minutes from now?",
                       component=ui.TextInput(max_length=5))

    def __init__(self, view):
        super().__init__()
        self.view = view

    async def on_submit(self, interaction):
        if not await still_owns(interaction, self.view):
            return
        text = self.minutes.component.value.strip()
        if not text.isdecimal() or not 1 <= int(text) <= 10080:
            await interaction.response.send_message(
                "enter a number from 1 to 10080", ephemeral=True)
            return
        await set_alarm(interaction, self.view, int(text))


async def use_alarm(interaction, view):
    await interaction.response.send_modal(AlarmModal(view))


async def use_hourglass(interaction, view):
    await set_alarm(interaction, view, 15)


async def use_stopwatch(interaction, view):
    user_id = interaction.user.id
    row = db.execute("SELECT started FROM stopwatch WHERE user_id = ?",
                     (user_id,)).fetchone()
    with db:
        if row:
            db.execute("DELETE FROM stopwatch WHERE user_id = ?", (user_id,))
        else:
            db.execute("INSERT INTO stopwatch VALUES (?, ?)",
                       (user_id, time.time()))
    if row:
        minutes, seconds = divmod(time.time() - row[0], 60)
        body = f"stopped at **{int(minutes)}m {seconds:.1f}s**"
    else:
        body = "stopwatch started. press use again to stop"
    await show(interaction, view, body)


async def use_mantel_clock(interaction, view):
    lines = []
    for thing, table, column, wait in [
            ("search", "searches", "last_search", SEARCH_COOLDOWN),
            ("magnet", "magnet", "last_use", MAGNET_COOLDOWN),
            ("printer", "printer", "last_use", PRINTER_COOLDOWN)]:
        if thing != "search" and owned(interaction.user.id, thing) < 1:
            continue
        row = db.execute(f"SELECT {column} FROM {table} WHERE user_id = ?",
                         (interaction.user.id,)).fetchone()
        ready = row[0] + wait if row else 0
        lines.append(f"{thing}: " + (f"<t:{ready}:R>"
                                     if ready > time.time() else "ready"))
    await show(interaction, view, "\n".join(lines))


# soccer: endless shootout, the run ends when a goalie saves your shot

SIDES = ["left", "middle", "right"]
GOALIE_SPEED = 1.2  # seconds between moves. much lower gets rate limited
IDLE_LIMIT = 60     # seconds without a shot before the run ends
SECOND_GOALIE = 15  # goals scored before a second goalie joins

with db:
    db.execute("CREATE TABLE IF NOT EXISTS soccer "
               "(user_id INTEGER PRIMARY KEY, high_score INTEGER)")


def get_high_score(user_id: int) -> int:
    row = db.execute("SELECT high_score FROM soccer WHERE user_id = ?",
                     (user_id,)).fetchone()
    return row[0] if row else 0


def save_high_score(user_id: int, score: int):
    with db:
        db.execute(
            "INSERT INTO soccer VALUES (?, ?) ON CONFLICT(user_id) "
            "DO UPDATE SET high_score = MAX(high_score, excluded.high_score)",
            (user_id, score))


async def use_soccer(interaction, view):
    user_id = interaction.user.id
    goals = score = 0
    keepers = {random.randrange(3)}
    message = "shoot at an empty goal!"
    over = False
    latest = interaction  # newest click, so we can keep editing past 15 minutes
    last_shot = time.monotonic()
    lock = asyncio.Lock()  # one edit at a time
    buttons = [ui.Button(label=side, style=discord.ButtonStyle.secondary)
               for side in SIDES]

    def move():
        nonlocal keepers
        if goals < SECOND_GOALIE:
            current = next(iter(keepers))
            keepers = {random.choice([g for g in range(3) if g != current])}
        else:  # two goalies: move the one empty goal somewhere else
            gap = random.choice([g for g in range(3) if g in keepers]
                                if len(keepers) == 2 else [0, 1, 2])
            keepers = {0, 1, 2} - {gap}

    def draw():
        best = get_high_score(user_id)
        if over:
            body = (f"{message}\ngoals: {goals}. score: **{score}**\n\n"
                    f"`high score: {best}`")
        else:
            net = "　".join("🧤" if g in keepers else "🥅" for g in range(3))
            body = (f"## {net}\n{message}\n\n"
                    f"goals: {goals}. score: **{score}**\n`high score: {best}`")
        view.build(body, buttons=None if over else buttons)

    async def shoot(click, shot):
        nonlocal goals, score, message, over, latest, last_shot
        seen = set(keepers)  # where they were when you clicked
        async with lock:
            if over:
                await click.response.defer()
                return
            latest, last_shot = click, time.monotonic()
            if shot in seen:
                over, message = True, f"you shot {SIDES[shot]}. **saved!**"
            else:
                goals += 1
                points = 10 if goals <= SECOND_GOALIE else 25
                score += points
                save_high_score(user_id, score)
                message = f"**goal!** +{points}"
                if goals == SECOND_GOALIE:
                    message += "\na second goalie joins!"
                    move()
            draw()
            await click.response.edit_message(view=view)

    for number, button in enumerate(buttons):
        button.callback = lambda click, n=number: shoot(click, n)

    async def keep_moving():
        nonlocal message, over
        while not over:
            await asyncio.sleep(GOALIE_SPEED)
            async with lock:
                if over:
                    break
                if time.monotonic() - last_shot > IDLE_LIMIT:
                    over, message = True, "full time!"
                move()
                draw()
                try:
                    await latest.edit_original_response(view=view)
                except discord.HTTPException:
                    break  # the message was deleted

    draw()
    await interaction.response.edit_message(view=view)
    task = asyncio.create_task(keep_moving())
    running.add(task)  # keeps the task alive until it finishes
    task.add_done_callback(running.discard)


running = set()


# sparkles

async def use_sparkles(interaction, view):
    state = "on" if sparkles.toggle(interaction.user.id) else "off"
    await show(interaction, view, f"sparkles are now {state}")


# baseball and softball

with db:
    db.execute("CREATE TABLE IF NOT EXISTS highscores "
               "(user_id INTEGER, game TEXT, score INTEGER, "
               "PRIMARY KEY (user_id, game))")


def best_score(user_id: int, game: str) -> int:
    row = db.execute(
        "SELECT score FROM highscores WHERE user_id = ? AND game = ?",
        (user_id, game)).fetchone()
    return row[0] if row else 0


def save_score(user_id: int, game: str, score: int):
    with db:
        db.execute(
            "INSERT INTO highscores VALUES (?, ?, ?) "
            "ON CONFLICT(user_id, game) "
            "DO UPDATE SET score = MAX(score, excluded.score)",
            (user_id, game, score))


async def play(interaction, view, game, labels: list):
    """run a moving game: game has screen(), tick(), snap(), press(), over."""
    latest, last_press = interaction, time.monotonic()
    lock = asyncio.Lock()
    buttons = [ui.Button(label=text, style=discord.ButtonStyle.secondary)
               for text in labels]

    def draw():
        best = best_score(interaction.user.id, view.name)
        body = (f"{game.screen()}\n\nscore: **{game.score}**\n"
                f"`high score: {best}`")
        view.build(body, buttons=None if game.over else buttons)

    async def press(click, number):
        nonlocal latest, last_press
        seen = game.snap()  # what was on screen when you clicked
        async with lock:
            if game.over:
                await click.response.defer()
                return
            latest, last_press = click, time.monotonic()
            game.press(number, seen)
            save_score(interaction.user.id, view.name, game.score)
            draw()
            await click.response.edit_message(view=view)

    for number, button in enumerate(buttons):
        button.callback = lambda click, n=number: press(click, n)

    async def loop():
        while not game.over:
            await asyncio.sleep(GOALIE_SPEED)
            async with lock:
                if game.over:
                    break
                if time.monotonic() - last_press > IDLE_LIMIT:
                    game.over, game.message = True, "game over!"
                else:
                    game.tick()
                draw()
                try:
                    await latest.edit_original_response(view=view)
                except discord.HTTPException:
                    break

    draw()
    await interaction.response.edit_message(view=view)
    task = asyncio.create_task(loop())
    running.add(task)
    task.add_done_callback(running.discard)


class Baseball:
    """swing as the ball gets close. three strikes and you're out."""

    def __init__(self):
        self.score = self.strikes = 0
        self.over = False
        self.message = "here comes the pitch!"
        self.new_pitch()

    def new_pitch(self):
        self.pos = 0
        self.kind = random.choice(["normal", "normal", "fast", "slow", "wild"])

    def screen(self):
        track = ["▫️"] * 5
        track[self.pos] = "⚾"
        warning = "\n⚠️ wild pitch, don't swing!" if self.kind == "wild" and not self.over else ""
        field = "" if self.over else f"## {''.join(track)}🏏\n"
        return f"{field}{self.message}{warning}\nstrikes: {self.strikes}/3"

    def snap(self):
        return self.pos, self.kind

    def strike(self, why):
        self.strikes += 1
        self.over = self.strikes >= 3
        self.message = f"{why} strike!" + (" you're out." if self.over else "")
        self.new_pitch()

    def press(self, number, seen):
        pos, kind = seen
        if kind == "wild":
            self.strike("you swung at a wild one.")
        elif pos < 2:
            self.strike("too early.")
        else:
            name, points = {2: ("single", 1), 3: ("double", 2),
                            4: ("home run", 4)}[pos]
            self.score += points
            self.message = f"**{name}!** +{points}"
            self.new_pitch()

    def tick(self):
        if self.kind == "slow" and random.random() < 0.4:
            return  # hangs in the air
        step = 2 if self.kind == "fast" else 1
        if self.pos < 4:
            self.pos = min(4, self.pos + step)
        elif self.kind == "wild":
            self.message = "good eye, you let it go."
            self.new_pitch()
        else:
            self.strike("it went past you.")


class Softball:
    """release the pitch at the bottom of the windmill."""

    ARM = ["🕛", "🕒", "🕕", "🕘"]
    PITCHES = ["fast", "rise", "drop"]

    def __init__(self):
        self.score = self.strikes = self.balls = self.pos = 0
        self.thrown = []
        self.over = False
        self.message = "release at 🕕. mix up your pitches!"

    def screen(self):
        arm = "" if self.over else f"# {self.ARM[self.pos]} 🥎\n"
        return (f"{arm}{self.message}\n"
                f"strikes: {self.strikes}/3  balls: {self.balls}/4")

    def snap(self):
        return self.pos

    def press(self, number, pos):
        pitch = self.PITCHES[number]
        repeated = self.thrown[-2:] == [pitch, pitch]
        self.thrown.append(pitch)
        if pos == 0:
            self.over, self.message = True, "way off. **home run!** game over."
        elif pos == 2 and repeated:
            self.over = True
            self.message = f"the batter expected another {pitch}. game over."
        elif pos == 2:
            self.strikes += 1
            self.message = f"{pitch}ball... **strike!**"
            if self.strikes == 3:
                self.score += 1
                self.strikes = self.balls = 0
                self.message = "**strikeout!** next batter."
        else:
            self.balls += 1
            self.message = "ball."
            if self.balls == 4:
                self.over, self.message = True, "you walked them. game over."
        self.pos = 0

    def tick(self):
        self.pos = (self.pos + 1) % 4


async def use_baseball(interaction, view):
    await play(interaction, view, Baseball(), ["swing"])


async def use_softball(interaction, view):
    await play(interaction, view, Softball(), Softball.PITCHES)


class Basketball:
    """press the hoop the ball is on. one miss ends the run."""

    def __init__(self):
        self.score = 0
        self.pos = random.randrange(3)
        self.over = False
        self.message = "shoot when you're ready!"

    def screen(self):
        hoops = "　".join("🏀" if n == self.pos else "⭕" for n in range(3))
        court = "" if self.over else f"## {hoops}\n"
        return f"{court}{self.message}"

    def snap(self):
        return self.pos

    def press(self, number, pos):
        if number == pos:
            self.score += 10
            self.message = "**swish!** +10"
            self.tick()
        else:
            self.over, self.message = True, "**miss!** game over."

    def tick(self):
        self.pos = random.choice([n for n in range(3) if n != self.pos])


async def use_basketball(interaction, view):
    await play(interaction, view, Basketball(), SIDES)


# the "on use" line shown on each card
GLASS_TEXT = "search for items with colors. uses up the search cooldown."
ALARM_TEXT = "set an alarm. i'll dm you when it goes off."
HOURGLASS_TEXT = "start 15 minutes. i'll dm you when it's up."
USE_TEXT = {
    "basketball": "shoot the hoop the ball is on.",
    "baseball": "bat until you get three strikes.",
    "softball": "pitch and rack up strikeouts.",
    "sparkles": "turn sparkles on or off for your messages.",
    "soccer ball": "score in an empty goal until you get saved.",
    "die": "roll it for a number from 1 to 6.",
    "palette": "reveal item colors in /item.",
    "abacus": "add numbers together.",
    **dict.fromkeys(NOTE_ITEMS, "write a note."),
    "red book": "read a random history fact.",
    "green book": "read a random nature fact.",
    "blue book": "read a random space or ocean fact.",
    "orange book": "read a strange law or world record.",
    "books": "read a random fact from any of the fact books.",
    "gear": "turn a metal item into another one.",
    "watch": "read the time.",
    "alarm clock": ALARM_TEXT,
    "timer": ALARM_TEXT,
    "stopwatch": "press to start, press again to stop.",
    "hourglass": HOURGLASS_TEXT,
    "flowing hourglass": HOURGLASS_TEXT,
    "mantel clock": "check all your cooldowns.",
    "eight ball": "ask a question and get an answer.",
    "wastebasket": "throw away items you choose.",
    "magnet": "pick up 1 to 3 metal items. 4 hour cooldown.",
    "package": "open it for 2 to 4 random items. uses up the package.",
    "coin": "flip it for heads or tails.",
    "mirror": "copy an item you choose. breaks the mirror.",
    "printer": "print 1 to 3 paper items. 4 hour cooldown.",
    "left magnifying glass": GLASS_TEXT,
    "right magnifying glass": GLASS_TEXT,
}

# item name -> what its "use" button does
USES = {
    "basketball": use_basketball,
    "baseball": use_baseball,
    "softball": use_softball,
    "sparkles": use_sparkles,
    "soccer ball": use_soccer,
    "die": use_die,
    "palette": use_palette,
    "abacus": use_abacus,
    **dict.fromkeys(NOTE_ITEMS, use_notebook),
    **dict.fromkeys(BOOKS, use_fact_book),
    "gear": use_gear,
    "watch": use_watch,
    "alarm clock": use_alarm,
    "timer": use_alarm,
    "stopwatch": use_stopwatch,
    "hourglass": use_hourglass,
    "flowing hourglass": use_hourglass,
    "mantel clock": use_mantel_clock,
    "eight ball": use_eight_ball,
    "wastebasket": use_wastebasket,
    "magnet": use_magnet,
    "package": use_package,
    "coin": use_coin,
    "mirror": use_mirror,
    "printer": use_printer,
    "left magnifying glass": use_magnifying_glass,
    "right magnifying glass": use_magnifying_glass,
}