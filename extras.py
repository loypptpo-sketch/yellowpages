"""battery, lock, soap, receipt, door, shop, pinata, joker and teddy bear."""
import datetime
import random
import time

import discord
from discord import ui

import food
import outfit
from itemdata import items
from money import add_dollars
from specials import (bonus, db, get_worn, give, label, listing, owned, show,
                      take)

with db:
    db.execute("CREATE TABLE IF NOT EXISTS timers (user_id INTEGER, "
               "name TEXT, at INTEGER, PRIMARY KEY (user_id, name))")
    db.execute("CREATE TABLE IF NOT EXISTS shop "
               "(user_id INTEGER, day TEXT, slot INTEGER, "
               "PRIMARY KEY (user_id, day, slot))")
    db.execute("CREATE TABLE IF NOT EXISTS teddy_name "
               "(user_id INTEGER PRIMARY KEY, name TEXT)")


def button(text, action, **kwargs):
    b = ui.Button(label=text, style=discord.ButtonStyle.secondary, **kwargs)
    b.callback = action
    return b


async def say(interaction, message):
    await interaction.response.send_message(message, ephemeral=True)


async def cooling(interaction, name, seconds) -> bool:
    """start the cooldown, or say how long is left and return True."""
    user_id, now = interaction.user.id, int(time.time())
    row = db.execute("SELECT at FROM timers WHERE user_id = ? AND name = ?",
                     (user_id, name)).fetchone()
    if row and now < row[0] + seconds:
        await say(interaction, f"ready <t:{row[0] + seconds}:R>")
        return True
    with db:
        db.execute("INSERT OR REPLACE INTO timers VALUES (?, ?, ?)",
                   (user_id, name, now))
    return False


async def battery(interaction, view):
    if await cooling(interaction, "battery", 24 * 3600):
        return
    with db:
        db.execute("UPDATE searches SET last_search = 0 WHERE user_id = ?",
                   (interaction.user.id,))
    await show(interaction, view, "zap. your search cooldown is reset.")


async def lock(interaction, view):
    user_id = interaction.user.id
    for key, count, dollars in [("key", 5, 25), ("old key", 3, 10)]:
        if owned(user_id, key):
            break
    else:
        return await say(interaction, "you need a key or an old key")
    found = random.choices(list(items), k=count)
    with db:
        take(user_id, key, 1)
        for name in found:
            give(user_id, name)
        add_dollars(user_id, dollars)
    await show(interaction, view,
               f"your {label(key)} opened it:\n{listing(found)}\n"
               f"{label('dollar')} x{dollars}{bonus(user_id)}")


async def soap(interaction, view):
    with db:
        gone = db.execute(
            "DELETE FROM effects WHERE user_id = ? AND kind = 'food'",
            (interaction.user.id,)).rowcount
    await show(interaction, view, "your food effect washed away." if gone
               else "you're already squeaky clean.")


async def receipt(interaction, view):
    rows = db.execute(
        "SELECT item, amount FROM log WHERE user_id = ? "
        "ORDER BY rowid DESC LIMIT 5", (interaction.user.id,)).fetchall()
    lines = [f"{label(n)} x{a}" for n, a in rows if n in items]
    await show(interaction, view,
               "\n".join(lines) or "nothing on the receipt yet.")


# door: (description, dollars, random items, restart search cooldown)
DOORS = [("50 dollars", 50, 0, False), ("150 dollars", 150, 0, False),
         ("3 random items", 0, 3, False), ("1 random item", 0, 1, False),
         ("lose 20 dollars", -20, 0, False), ("lose an item", 0, -1, False),
         ("search cooldown restarts", 0, 0, True)]


async def door(interaction, view):
    user_id = interaction.user.id
    if await cooling(interaction, "door", 6 * 3600):
        return
    behind = random.sample(DOORS, 3)
    chosen = False

    def pick(number):
        async def action(click):
            nonlocal chosen
            if chosen:
                return await click.response.defer()
            chosen = True
            text, dollars, count, restart = behind[number]
            extra = ""
            with db:
                if dollars > 0:
                    add_dollars(user_id, dollars)
                elif dollars < 0:
                    take(user_id, "dollar", min(-dollars,
                                                owned(user_id, "dollar")))
                if count > 0:
                    found = random.choices(list(items), k=count)
                    for name in found:
                        give(user_id, name)
                    extra = "\n" + listing(found)
                elif count < 0:
                    rows = db.execute(
                        "SELECT item FROM inventory WHERE user_id = ? "
                        "AND item NOT IN ('door', 'dollar')",
                        (user_id,)).fetchall()
                    if rows:
                        lost = random.choice(rows)[0]
                        take(user_id, lost, 1)
                        extra = f"\nyou lost a {label(lost)}"
                if restart:
                    db.execute(
                        "INSERT OR REPLACE INTO searches VALUES (?, ?)",
                        (user_id, int(time.time())))
            if count > 0:
                extra += bonus(user_id)
            doors = "\n".join(
                f"🚪 {n + 1}: {d[0]}" + (" ⬅️" if n == number else "")
                for n, d in enumerate(behind))
            await show(click, view, f"{doors}{extra}")
        return action

    view.build("pick a door.",
               buttons=[button(f"🚪 {n + 1}", pick(n)) for n in range(3)])
    await interaction.response.edit_message(view=view)


def stock():
    """today's five items and prices, the same for everyone."""
    rng = random.Random("shop " + datetime.date.today().isoformat())
    names = rng.sample([n for n in items if n != "dollar"], 5)
    return [(n, rng.randint(5, 25)) for n in names]


async def shop(interaction, view):
    user_id = interaction.user.id

    def draw(note=""):
        day = datetime.date.today().isoformat()
        sold = {r[0] for r in db.execute(
            "SELECT slot FROM shop WHERE user_id = ? AND day = ?",
            (user_id, day))}
        lines = [f"{n + 1}. {label(name)}: "
                 + ("sold" if n in sold else f"{price} dollars")
                 for n, (name, price) in enumerate(stock())]
        view.build(
            "\n".join(lines) + f"\n\nyou have {owned(user_id, 'dollar')} "
            f"{label('dollar')}\n{note}",
            buttons=[button(f"buy {n + 1}", buy(n, day), disabled=n in sold)
                     for n in range(5)])

    def buy(slot, day):
        async def action(click):
            name, price = stock()[slot]
            if day != datetime.date.today().isoformat():
                note = "the shop restocked."
            elif owned(user_id, "dollar") < price:
                note = "you can't afford that."
            else:
                with db:
                    new = db.execute(
                        "INSERT OR IGNORE INTO shop VALUES (?, ?, ?)",
                        (user_id, day, slot)).rowcount
                    if new:
                        take(user_id, "dollar", price)
                        give(user_id, name)
                note = f"you bought {label(name)}" if new else "sold out."
            draw(note)
            await click.response.edit_message(view=view)
        return action

    draw()
    await interaction.response.edit_message(view=view)


async def pinata(interaction, view):
    user_id = interaction.user.id
    found = random.choices(list(food.FOODS), k=4)
    with db:
        take(user_id, view.name, 1)
        for name in found:
            give(user_id, name)
    await show(interaction, view,
               f"it burst open:\n{listing(found)}{bonus(user_id)}")


class JokerModal(ui.Modal, title="joker"):
    def __init__(self, view, choices):
        super().__init__()
        self.view = view
        if len(choices) <= 25:
            self.pick = ui.Select(
                options=[discord.SelectOption(label=n) for n in choices])
        else:
            self.pick = ui.TextInput(placeholder="item name", max_length=50)
        self.add_item(ui.Label(text="triple it, or lose it. which item?",
                               component=self.pick))

    async def on_submit(self, interaction):
        user_id = interaction.user.id
        if isinstance(self.pick, ui.Select):
            typed = self.pick.values[0]
        else:
            typed = self.pick.value.strip().lower()
        name = next((n for n, d in items.items()
                     if typed == n or typed in d["aliases"]), None)
        if (name in (None, "joker") or not owned(user_id, name)
                or not owned(user_id, "joker")):
            return await say(interaction, "pick an item you own")
        if await cooling(interaction, "joker", 5 * 3600):
            return
        win = random.random() < 0.5
        with db:
            if win:
                give(user_id, name)
                give(user_id, name)
            else:
                take(user_id, name, 1)
        await show(interaction, self.view,
                   f"**tripled!** you got 2 more {label(name)}{bonus(user_id)}"
                   if win else f"the joker ran off with your {label(name)}")


async def joker(interaction, view):
    rows = db.execute("SELECT item FROM inventory WHERE user_id = ? "
                      "AND item != 'joker'", (interaction.user.id,)).fetchall()
    choices = sorted(n for (n,) in rows if n in items)
    if not choices:
        return await say(interaction, "you have nothing to gamble")
    await interaction.response.send_modal(JokerModal(view, choices))


# teddy bear

def teddy_title(user_id):
    row = db.execute("SELECT name FROM teddy_name WHERE user_id = ?",
                     (user_id,)).fetchone()
    return row[0] if row else "your teddy bear"


def teddy_text(user_id, note=""):
    worn = get_worn(user_id)
    lines = [f"**{discord.utils.escape_markdown(teddy_title(user_id))}**"]
    for slot in ("head", "torso"):
        name = worn.get(f"teddy_{slot}")
        lines.append(f"{label(name) if name else 'nothing'} ∙ {slot}")
    return "\n".join(lines) + f"\n{note}"


class NameModal(ui.Modal, title="name your teddy bear"):
    entry = ui.Label(text="name", component=ui.TextInput(max_length=30))

    def __init__(self, view, redraw):
        super().__init__()
        self.view, self.redraw = view, redraw

    async def on_submit(self, interaction):
        with db:
            db.execute("INSERT OR REPLACE INTO teddy_name VALUES (?, ?)",
                       (interaction.user.id,
                        " ".join(self.entry.component.value.split())))
        self.redraw()
        await interaction.response.edit_message(
            view=self.view, allowed_mentions=discord.AllowedMentions.none())


class DressModal(ui.Modal, title="dress your teddy bear"):
    def __init__(self, view, redraw, choices):
        super().__init__()
        self.view, self.redraw = view, redraw
        self.pick = ui.Select(
            options=[discord.SelectOption(label=n) for n in choices[:25]])
        self.add_item(ui.Label(text="what should it wear?",
                               component=self.pick))

    async def on_submit(self, interaction):
        user_id, name = interaction.user.id, self.pick.values[0]
        if not spare(user_id, name):
            return await say(interaction, "you need a spare one")
        with db:
            db.execute("INSERT OR REPLACE INTO outfit VALUES (?, ?, ?)",
                       (user_id, f"teddy_{outfit.CLOTHES[name][0]}", name))
        self.redraw()
        await interaction.response.edit_message(view=self.view)


def spare(user_id, name) -> bool:
    """you and the bear can't share one copy."""
    worn = get_worn(user_id)
    mine = any(worn.get(slot) == name for slot in outfit.SLOTS)
    return owned(user_id, name) > mine


async def teddy(interaction, view):
    user_id = interaction.user.id

    def redraw(note=""):
        view.build(teddy_text(user_id, note), buttons=[
            button("name", name_it), button("dress", dress),
            button("undress", undress)])

    async def name_it(click):
        await click.response.send_modal(NameModal(view, redraw))

    async def dress(click):
        choices = [n for slot in ("head", "torso")
                   for n in outfit.WEARABLE[slot] if spare(user_id, n)]
        if not choices:
            return await say(click, "you have no spare hats or tops")
        await click.response.send_modal(DressModal(view, redraw, choices))

    async def undress(click):
        with db:
            db.execute("DELETE FROM outfit WHERE user_id = ? "
                       "AND slot LIKE 'teddy%'", (user_id,))
        redraw()
        await click.response.edit_message(view=view)

    redraw()
    await interaction.response.edit_message(view=view)


SPECIALS = {
    "battery": (battery, "reset your search cooldown, once a day."),
    "lock": (lock, "open it with a key or old key for prizes."),
    "soap": (soap, "wash off your food effect."),
    "receipt": (receipt, "see the last 5 items you got."),
    "door": (door, "pick 1 of 3 doors. 6 hour cooldown."),
    "shopping cart": (shop, "visit today's shop."),
    "piñata": (pinata, "break it for 4 random foods."),
    "joker": (joker, "50/50 to triple an item or lose it. 5 hour cooldown."),
    "teddy bear": (teddy, "name and dress your bear. its boosts are yours."),
}