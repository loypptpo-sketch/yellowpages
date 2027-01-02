"""what happens when you press "use" on a special item."""
import asyncio
import datetime
import random
import re
import sqlite3
import time
from decimal import Decimal
from pathlib import Path

import discord
from discord import ui

from facts import BOOKS
import outfit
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


with db:
    db.execute("CREATE TABLE IF NOT EXISTS log "
               "(user_id INTEGER, item TEXT, amount INTEGER)")


def give(user_id: int, name: str):
    db.execute("INSERT INTO log VALUES (?, ?, 1)", (user_id, name))
    db.execute(
        "INSERT INTO inventory VALUES (?, ?, 1) "
        "ON CONFLICT(user_id, item) DO UPDATE SET amount = amount + 1",
        (user_id, name))


def take(user_id: int, name: str, amount: int):
    db.execute(
        "UPDATE inventory SET amount = amount - ? "
        "WHERE user_id = ? AND item = ?", (amount, user_id, name))
    db.execute("DELETE FROM inventory WHERE amount <= 0")
    if owned(user_id, name) < 1:
        db.execute("DELETE FROM outfit WHERE user_id = ? AND item = ?",
                   (user_id, name))


with db:
    db.execute("CREATE TABLE IF NOT EXISTS outfit "
               "(user_id INTEGER, slot TEXT, item TEXT, "
               "PRIMARY KEY (user_id, slot))")


def get_worn(user_id: int) -> dict:
    rows = db.execute("SELECT slot, item FROM outfit WHERE user_id = ?",
                      (user_id,)).fetchall()
    worn = {slot: name for slot, name in rows if name in items}
    if not owned(user_id, "teddy bear"):  # no bear, no bear boosts
        worn = {s: n for s, n in worn.items() if not s.startswith("teddy")}
    return worn


def listing(names: list) -> str:
    """one line per item, with x2 and so on for repeats."""
    return "\n".join(
        label(n) + (f" x{names.count(n)}" if names.count(n) > 1 else "")
        for n in dict.fromkeys(names))


def do_search(user_id: int, first: str, seconds: int) -> list:
    """a search with outfit boosts: saves the items and the cooldown."""
    effects = food.active(user_id)
    pool = food.search_pool(user_id, effects)
    if first not in pool:
        first = random.choice(pool)
    found, cut = outfit.roll_search(get_worn(user_id), first, seconds, pool)
    found = food.apply_effects(effects, found, pool, user_id)
    with db:
        for kind in ("food", "drink"):
            if kind in effects:
                food.use_up(user_id, kind)
        # an earlier "last search" time is what makes the wait shorter
        db.execute("INSERT OR REPLACE INTO searches VALUES (?, ?)",
                   (user_id, int(time.time()) - cut))
        for name in found:
            give(user_id, name)
    return found


def bonus(user_id: int) -> str:
    """give the high heel extras and describe them."""
    extra = outfit.extra_items(get_worn(user_id))
    if not extra:
        return ""
    with db:
        for name in extra:
            give(user_id, name)
    return f"\n\nyour high heel also found:\n{listing(extra)}"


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

    extra = 5 if "magnet" in food.active(user_id) else 0
    found = random.choices(METAL, k=random.randint(1, 3) + extra)
    with db:
        if extra:
            food.use_up(user_id, "magnet")
        cut = outfit.cooldown_cut(get_worn(user_id), "magnet")
        db.execute("INSERT OR REPLACE INTO magnet VALUES (?, ?)",
                   (user_id, now - cut))
        for name in found:
            give(user_id, name)
    await show(interaction, view,
               "your magnet picked up:\n" + "\n".join(map(label, found))
               + bonus(user_id))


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
               + "\n".join(map(label, found)) + bonus(user_id))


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
                   f"the mirror copied a {label(name)}, then broke{bonus(user_id)}")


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
        cut = outfit.cooldown_cut(get_worn(user_id), "printer")
        db.execute("INSERT OR REPLACE INTO printer VALUES (?, ?)",
                   (user_id, now - cut))
        for name in printed:
            give(user_id, name)
    await show(interaction, view,
               "your printer printed:\n" + "\n".join(map(label, printed))
               + bonus(user_id))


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
        found = do_search(user_id, name, SEARCH_COOLDOWN)
        body = f"you searched for {color} and found:\n{listing(found) or 'nothing'}"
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


# the layout every sport shares
SUBTITLES = {
    "soccer ball": "penalty shootout", "baseball": "batting",
    "softball": "pitching", "basketball": "hot hand",
    "volleyball": "rally", "rugby football": "try run",
    "american football": "field goal", "tennis ball": "tennis",
    "flying disc": "disc golf",
}


def sport_card(view, field, score, best, buttons, over, new_best=False):
    head = f"-# {SUBTITLES.get(view.name, view.name)}"
    status = f"{score} ∙ {best}"
    if over:
        if new_best:
            status += " ∙ 🎉 new best!"
        again = ui.Button(label="play again",
                          style=discord.ButtonStyle.secondary)
        again.callback = view.use
        buttons = [again]
        head += "\n### game over"
    view.build(f"{head}\n{field}", buttons=buttons, status=status)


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

    start = get_high_score(user_id)

    def draw():
        best = get_high_score(user_id)
        if over:
            field = f"{message}\ngoals **{goals}**"
        else:
            net = "　".join("🧤" if g in keepers else "🥅" for g in range(3))
            field = f"## {net}\n{message}"
        sport_card(view, field, f"score **{score}**", f"best **{best}**",
                   buttons, over, best > start)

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

    start = best_score(interaction.user.id, view.name)

    def draw():
        best = best_score(interaction.user.id, view.name)
        sport_card(view, game.screen(), f"score **{game.score}**",
                   f"best **{best}**", buttons, game.over, best > start)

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
                    save_score(interaction.user.id, view.name, game.score)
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
        warning = ("\n⚠️ wild pitch, don't swing!"
                   if self.kind == "wild" and not self.over else "")
        field = "" if self.over else f"## {''.join(track)}🏏\n"
        dots = "🔴" * self.strikes + "⚪" * (3 - self.strikes)
        return f"{field}{self.message}{warning}\nstrikes {dots}"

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
        strikes = "🔴" * self.strikes + "⚪" * (3 - self.strikes)
        balls = "🟢" * self.balls + "⚪" * (4 - self.balls)
        return f"{arm}{self.message}\nstrikes {strikes}  balls {balls}"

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


class Volleyball:
    """bump, set, spike, hitting the ball when it's just above your hands."""

    TOUCHES = ["bump", "set", "spike"]

    def __init__(self):
        self.score = self.touch = self.pos = 0
        self.over = False
        self.message = "here it comes!"

    def screen(self):
        if self.over:
            return self.message
        sky = ["▫️"] * 4
        sky[self.pos] = "🏐"
        order = " → ".join(f"**{t}**" if n == self.touch else t
                           for n, t in enumerate(self.TOUCHES))
        court = "\n".join(sky)
        return f"{court}\n🙌\n{order}\n{self.message}"

    def snap(self):
        return self.pos

    def end(self, why):
        self.over, self.message = True, f"{why} game over."

    def press(self, number, pos):
        if pos != 3:
            self.end("too early.")
        elif number != self.touch:
            self.end("wrong move.")
        else:
            self.message = f"nice {self.TOUCHES[number]}!"
            self.touch = (self.touch + 1) % 3
            self.pos = 0
            if number == 2:
                self.score += 1
                self.message = "**point!** they're sending it back."
                if self.score >= 3:  # harder: it can come back lower
                    self.pos = random.randrange(3)

    def tick(self):
        if self.pos < 3:
            self.pos += 1
        else:
            self.end("it hit the floor.")


async def use_volleyball(interaction, view):
    await play(interaction, view, Volleyball(), Volleyball.TOUCHES)


class Rugby:
    """switch lanes to dodge tacklers. every 5 lines of them is a try."""

    def __init__(self):
        self.score = self.passed = 0
        self.lane = 1
        self.rows = [set(), set(), set(), set()]  # top row first
        self.over = False
        self.message = "dodge the 🧍!"

    def screen(self):
        field = ""
        if not self.over:
            lines = []
            for number, row in enumerate(self.rows):
                cells = ["🧍" if n in row else "▫️" for n in range(3)]
                if number == 3:
                    cells[self.lane] = "🏉"
                lines.append("".join(cells))
            field = "\n".join(lines) + "\n"
        return f"{field}{self.message}"

    def snap(self):
        return None

    def check(self):
        if self.lane in self.rows[3]:
            self.over, self.message = True, "**tackled!** game over."

    def press(self, number, seen):
        self.lane = number
        self.check()

    def tick(self):
        if self.rows[3]:  # a line of tacklers got past you
            self.passed += 1
            if self.passed % 5 == 0:
                self.score += 5
                self.message = "**try!** +5"
        wave = set()
        if not self.rows[0]:  # leave a gap between lines
            # two at once gets more common the longer you last
            count = 2 if random.random() < min(0.8, 0.2 + self.passed / 30) else 1
            wave = set(random.sample(range(3), count))
        self.rows = [wave] + self.rows[:3]
        self.check()


async def use_rugby(interaction, view):
    await play(interaction, view, Rugby(), SIDES)


class FieldGoal:
    """aim against the wind. from 45 yards, time the power meter too."""

    AIMS = ["far left", "left", "middle", "right", "far right"]

    def __init__(self):
        self.score = 0
        self.yards = 20
        self.power, self.step = 0, 1
        self.over = False
        self.message = "aim against the wind!"
        self.new_wind()

    def new_wind(self):
        limit = 1 if self.yards < 30 else 2  # stronger wind further out
        self.wind = random.randint(-limit, limit)

    def screen(self):
        if self.over:
            return self.message
        wind = ["⬅️⬅️", "⬅️", "calm", "➡️", "➡️➡️"][self.wind + 2]
        text = f"{self.yards} yard kick\n## ⬛🥅⬛\n💨 {wind}\n## ⬛🏈⬛"
        if self.yards >= 45:
            meter = ["⬛"] * 5
            meter[2] = "🟩"
            meter[self.power] = "🔶"
            text += f"\npower {''.join(meter)}  kick near the middle!"
        return f"{text}\n{self.message}"

    def snap(self):
        return self.power

    def press(self, number, power):
        if self.yards >= 45 and power not in (1, 2, 3):
            self.over, self.message = True, "**short!** game over."
        elif (number - 2) + self.wind != 0:
            self.over, self.message = True, "**wide!** game over."
        else:
            self.score += 3
            self.yards += 5
            self.message = "**it's good!** +3"
            self.new_wind()

    def tick(self):
        if self.yards >= 45:  # the meter bounces back and forth
            if not 0 <= self.power + self.step <= 4:
                self.step = -self.step
            self.power += self.step


async def use_field_goal(interaction, view):
    await play(interaction, view, FieldGoal(), FieldGoal.AIMS)


class Tennis:
    """get under the ball, then aim away from your opponent."""

    CALLS = ["0", "15", "30", "40"]

    def __init__(self):
        self.score = 0  # games won in a row
        self.you = self.bot = 0  # points in this game
        self.lane = self.opponent = 1
        self.over = False
        self.message = "get under the ball!"
        self.serve()

    def serve(self):
        self.row, self.ball = 0, self.opponent  # rows 0 to 2, top to bottom
        self.target, self.down = random.randrange(3), True

    def points(self):
        if self.you >= 3 and self.bot >= 3:
            if self.you == self.bot:
                return "deuce"
            return "your advantage" if self.you > self.bot else "their advantage"
        return f"you **{self.CALLS[self.you]}** ∙ **{self.CALLS[self.bot]}** them"

    def screen(self):
        if self.over:
            return self.message
        court = [["▫️"] * 3 for _ in range(5)]
        court[0][self.opponent] = court[4][self.lane] = "🏸"
        court[self.row + 1][self.ball] = "🎾"
        lines = "\n".join("".join(row) for row in court)
        return f"{lines}\n{self.message}\n{self.points()}"

    def snap(self):
        return self.down and self.row == 2, self.ball

    def hit(self, target):
        self.target, self.down = target, False
        self.message = "nice return!"

    def press(self, number, seen):
        at_bottom, ball = seen
        # already under the ball: the button aims. otherwise it moves you
        if at_bottom and self.lane == ball and self.down and self.row == 2:
            self.hit(number)
        else:
            self.lane = number

    def point(self, yours: bool):
        if yours:
            self.you += 1
        else:
            self.bot += 1
        self.message = "your point!" if yours else "their point."
        if max(self.you, self.bot) >= 4 and abs(self.you - self.bot) >= 2:
            if self.you > self.bot:
                self.score += 1
                self.message = "**game, you!**"
                self.you = self.bot = 0
            else:
                self.over, self.message = True, "**game, them.** match over."
        self.serve()

    def toward(self, start, goal):
        return start + (goal > start) - (goal < start)

    def tick(self):
        if not self.down and random.random() < 0.5:  # they react late
            self.opponent = self.toward(self.opponent, self.target)

        if self.down and self.row == 2:
            if self.lane != self.ball:
                return self.point(False)
            self.hit(self.ball)  # no aim chosen, so it goes straight back
        elif not self.down and self.row == 0:
            if self.opponent != self.ball:
                return self.point(True)
            self.target, self.down = random.randrange(3), True

        self.row += 1 if self.down else -1
        self.ball = self.toward(self.ball, self.target)


async def use_tennis(interaction, view):
    await play(interaction, view, Tennis(), SIDES)


# "tennis" was renamed to "tennis ball": keep what people already had
with db:
    for table, column in [("inventory", "item"), ("highscores", "game")]:
        db.execute(f"UPDATE OR IGNORE {table} SET {column} = 'tennis ball' "
                   f"WHERE {column} = 'tennis'")


# disc golf: turn based, and everyone gets the same course each day

with db:
    db.execute("CREATE TABLE IF NOT EXISTS golf "
               "(user_id INTEGER PRIMARY KEY, best INTEGER)")

DISCS = {"driver": 70, "midrange": 45, "putter": 20}  # metres
CURVES = [("curve left", -1), ("straight", 0), ("curve right", 1)]


def golf_best(user_id: int):
    row = db.execute("SELECT best FROM golf WHERE user_id = ?",
                     (user_id,)).fetchone()
    return row[0] if row else "none yet"


def daily_course() -> list:
    """9 holes of (length, wind, tree for each throw)."""
    rng = random.Random(datetime.date.today().isoformat())
    return [(rng.randrange(40, 155, 5), rng.choice([-1, 0, 1]),
             [rng.choice([-1, 0, 1, None]) for _ in range(20)])
            for _ in range(9)]


async def use_disc_golf(interaction, view):
    user_id = interaction.user.id
    course = daily_course()
    hole = shots = total = 0
    left = course[0][0]
    disc = None
    message = "pick a disc."
    over = False

    def tree():
        return course[hole][2][min(shots, 19)]

    def button(text, action):
        b = ui.Button(label=text, style=discord.ButtonStyle.secondary)
        b.callback = action
        return b

    def draw():
        best = f"best **{golf_best(user_id)}**"
        if over:
            sport_card(view, message, f"throws **{total}**", best, None, True)
            return
        length, wind, _ = course[hole]
        done = min(5, max(0, (length - left) * 6 // length))
        track = "▫️" * done + "🥏" + "▫️" * (5 - done) + "🕳️"
        winds = {-1: "⬅️", 0: "calm", 1: "➡️"}
        trees = {-1: "on the left", 0: "straight ahead",
                 1: "on the right", None: "none"}
        if disc is None:
            buttons = [button(f"{d} {m}m", pick(d)) for d, m in DISCS.items()]
        else:
            buttons = [button(text, throw(curve)) for text, curve in CURVES]
        holes = "🟩" * hole + "⬛" * (9 - hole)
        sport_card(
            view,
            f"{holes}\nhole {hole + 1}/9\n{track}\n**{left} m** to go ∙ "
            f"💨 {winds[wind]}\n🌳 tree: {trees[tree()]}\n\n{message}",
            f"throws **{total}**", best, buttons, False)

    def pick(name):
        async def action(click):
            nonlocal disc, message
            disc, message = name, f"{name}. now pick a curve."
            draw()
            await click.response.edit_message(view=view)
        return action

    def throw(curve):
        async def action(click):
            nonlocal hole, shots, total, left, disc, message, over
            if over or disc is None:
                await click.response.defer()
                return
            wind = course[hole][1]
            distance = DISCS[disc]
            if curve == tree():
                distance, message = 10, "you hit the tree! only 10 m."
            elif disc != "putter" and curve != -wind:
                distance = distance // 2 if disc == "driver" else 35
                message = f"the wind caught it. {distance} m."
            else:
                message = "clean throw!"
            shots += 1
            total += 1
            # a putter drops short of the basket, others can fly past it
            if disc == "putter":
                left = max(0, left - distance)
            else:
                left = abs(left - distance)
            disc = None

            if left <= 5:
                message = f"**in the basket** in {shots}!"
                hole += 1
                shots = 0
                if hole == 9:
                    over = True
                    with db:
                        db.execute(
                            "INSERT INTO golf VALUES (?, ?) "
                            "ON CONFLICT(user_id) DO UPDATE "
                            "SET best = MIN(best, excluded.best)",
                            (user_id, total))
                else:
                    left = course[hole][0]
            draw()
            await click.response.edit_message(view=view)
        return action

    draw()
    await interaction.response.edit_message(view=view)


# crystal ball

FORTUNES = [
    "a small surprise is heading your way.",
    "someone will agree with you today.",
    "you will find something you thought was lost.",
    "good news arrives when you stop checking for it.",
    "a snack is in your near future.",
    "an old friend is thinking about you.",
    "patience will pay off, but not quickly.",
    "your next idea is better than your last one.",
    "beware of a task that says it takes five minutes.",
    "luck favours you this week.",
    "a choice you're avoiding is easier than it looks.",
    "the answer is closer than you think.",
]


class CrystalModal(ui.Modal, title="what do you want to ask the crystal ball?"):
    question = ui.Label(text="your question",
                        component=ui.TextInput(max_length=300))

    def __init__(self, view):
        super().__init__()
        self.view = view

    async def on_submit(self, interaction):
        if not await still_owns(interaction, self.view):
            return
        asked = " ".join(self.question.component.value.split())
        asked = discord.utils.escape_markdown(asked) or "..."
        await show(interaction, self.view,
                   f"*{asked}*\n\n🔮: {random.choice(FORTUNES)}")


async def use_crystal_ball(interaction, view):
    await interaction.response.send_modal(CrystalModal(view))


# wrapped gift

async def use_gift(interaction, view):
    user_id = interaction.user.id
    name = random.choice(list(items))
    with db:
        take(user_id, "wrapped gift", 1)
        give(user_id, name)
    await show(interaction, view, f"you unwrapped a {label(name)}{bonus(user_id)}")


# the "on use" line shown on each card
GLASS_TEXT = "search for items with colors. uses up the search cooldown."
ALARM_TEXT = "set an alarm. i'll dm you when it goes off."
HOURGLASS_TEXT = "start 15 minutes. i'll dm you when it's up."
USE_TEXT = {
    "crystal ball": "ask a question and get your fortune.",
    "wrapped gift": "unwrap one random item. uses up the gift.",
    "flying disc": "play today's 9 hole disc golf course.",
    "tennis ball": "play tennis until you lose a game.",
    "american football": "kick field goals against the wind.",
    "rugby football": "dodge tacklers and score tries.",
    "volleyball": "bump, set and spike to keep the rally going.",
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
    "crystal ball": use_crystal_ball,
    "wrapped gift": use_gift,
    "flying disc": use_disc_golf,
    "tennis ball": use_tennis,
    "american football": use_field_goal,
    "rugby football": use_rugby,
    "volleyball": use_volleyball,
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


# clothing: "use" puts it on or takes it off

async def use_wear(interaction, view):
    user_id, name = interaction.user.id, view.name
    worn_now = get_worn(user_id)
    wearing = any(worn_now.get(slot) == name for slot in outfit.SLOTS)
    with db:
        if wearing:
            db.execute("DELETE FROM outfit WHERE user_id = ? AND item = ? "
                       "AND slot NOT LIKE 'teddy%'", (user_id, name))
        else:
            # remove whatever overlaps, including both halves of a dress
            worn = get_worn(user_id)
            for slot in outfit.CLOTHES[name]:
                if slot in worn:
                    db.execute(
                        "DELETE FROM outfit WHERE user_id = ? AND item = ? "
                        "AND slot NOT LIKE 'teddy%'", (user_id, worn[slot]))
            for slot in outfit.CLOTHES[name]:
                db.execute("INSERT OR REPLACE INTO outfit VALUES (?, ?, ?)",
                           (user_id, slot, name))
    verb = "took off" if wearing else "put on"
    await show(interaction, view, f"you {verb} the {label(name)}")


for _name in outfit.CLOTHES:
    if _name not in USES:  # the ice skate keeps its game and gets "wear" too
        USES[_name] = use_wear
        USE_TEXT[_name] = "wear it or take it off."


# food and drink, in food.py
YELLOW_CARD = 0xFFCC00


def verb(name: str) -> str:
    if USES.get(name) is use_wear:
        return "wear"
    if name in ("seedling", "red mushroom"):
        return "plant" if name == "seedling" else "eat"
    if name in things.FLOWERS and USES.get(name) is things.bundle:
        return "bundle"
    if name == "cigarette":
        return "puff"
    if name in money.EXCHANGE and name != "coin":
        return "exchange"
    if name in food.FOODS:
        return "eat"
    return "drink" if name in food.DRINKS else "use"


import food  # noqa: E402

for _name in food.EVERYTHING:
    USES[_name] = food.consume
    USE_TEXT[_name] = food.TEXT.get(_name, "enjoy it. uses it up.")


# money, in money.py
import money  # noqa: E402

for _name in money.DAILY:
    USES[_name] = money.claim
    USE_TEXT[_name] = money.text_for(_name)
for _name in money.EXCHANGE:
    if _name == "coin":  # keeps its flip and gets "exchange" as well
        USE_TEXT[_name] += " exchange: " + money.text_for(_name)
    else:
        USES[_name] = money.exchange
        USE_TEXT[_name] = money.text_for(_name)


USES["slot machine"] = money.spin
USE_TEXT["slot machine"] = "spin the reels for 10 dollars."


# extras.py and cards.py
import cards  # noqa: E402
import extras  # noqa: E402

for _name, (_action, _about) in extras.SPECIALS.items():
    USES[_name], USE_TEXT[_name] = _action, _about
for _name, _game in cards.GAMES.items():
    USES[_name] = cards.use_game
    USE_TEXT[_name] = f"play {_game.title} with the bot or a friend."


USES["framed picture"] = cards.play_memory
USE_TEXT["framed picture"] = "play solo memory match."


# cigarette: only counts puffs
with db:
    db.execute("CREATE TABLE IF NOT EXISTS puffs "
               "(user_id INTEGER PRIMARY KEY, times INTEGER)")


def puffs(user_id: int) -> int:
    row = db.execute("SELECT times FROM puffs WHERE user_id = ?",
                     (user_id,)).fetchone()
    return row[0] if row else 0


async def use_cigarette(interaction, view):
    with db:
        db.execute("INSERT INTO puffs VALUES (?, 1) ON CONFLICT(user_id) "
                   "DO UPDATE SET times = times + 1", (interaction.user.id,))
    await show(interaction, view, "you take a puff. *cough.*\n\n"
               f"`times smoked: {puffs(interaction.user.id)}`")


USES["cigarette"] = use_cigarette
USE_TEXT["cigarette"] = "take a puff."


# plants, in garden.py
import garden  # noqa: E402

for _name, (_action, _about) in garden.SPECIALS.items():
    USES[_name], USE_TEXT[_name] = _action, _about


# things.py and adventures.py
import adventures  # noqa: E402
import things  # noqa: E402

EXTRA = {}  # second buttons: item -> [(label, action)]
for _name, (_action, _about) in {**things.SPECIALS,
                                 **adventures.SPECIALS}.items():
    if _name == "cookie":  # food already: keeps "eat" and gets the game
        EXTRA[_name] = [("play", _action)]
        USE_TEXT[_name] += " play: cookie clicker."
    else:
        USES[_name], USE_TEXT[_name] = _action, _about
for _name in things.FLOWERS:
    if _name in USES:
        EXTRA[_name] = [("bundle", things.bundle)]
    else:
        USES[_name] = things.bundle
        USE_TEXT[_name] = "bundle any 5 flowers into a bouquet."


# the computer, in basic.py
import basic  # noqa: E402

USES["desktop computer"] = basic.computer
USE_TEXT["desktop computer"] = "write and run your own BASIC programs."


# the games in minigames.py. imported last because they use the code above
from minigames import GAMES, play_game, record  # noqa: E402

for _name, _game in GAMES.items():
    USES[_name] = play_game
    USE_TEXT[_name] = _game.about