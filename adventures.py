"""pickaxe, shovel, axe, bomb, cookie, candle and globe."""
import asyncio
import random
from pathlib import Path

import discord
from discord import ui

from extras import button, cooling, say
from itemdata import items
from specials import (best_score, bonus, db, give, label, listing, owned,
                      running, save_score, show)

MAPS = Path(__file__).parent / "maps"


def keep(user_id, names):
    with db:
        for name in names:
            give(user_id, name)


def loot(table, weights):
    """table is (common, uncommon, rare) lists."""
    return random.choice(random.choices(table, weights)[0])


CAVE = (["coin", "nut and bolt", "chains", "link", "lock"],
        ["gear", "old key", "candle"],
        ["gemstone", "ring", "treasure chest"])
DIG = (["potato", "carrot", "sweet potato", "root vegetable", "peanuts"],
       ["key", "coin", "ginger root", "onion"],
       ["money bag", "amphora", "moai"])
CHOP = (["herb", "fallen leaf", "fluttering leaves", "chestnut"],
        ["red apple", "pear", "peach", "brown mushroom"],
        ["honey pot", "four leaf clover", "violin"])


async def pickaxe(interaction, view):
    if await cooling(interaction, "pickaxe", 3 * 3600):
        return
    user_id = interaction.user.id
    depth, bag, done = 0, [], False

    def draw(note, over=False):
        risk = min(70, depth * 12)
        icons = " ".join(items[n]["emoji"] for n in bag) or "empty"
        view.build(f"-# depth {depth} ∙ next cave-in risk {risk}%\n"
                   f"{icons}\n{note}", buttons=None if over else [
                       button("go deeper", deeper), button("take loot", leave)])

    async def deeper(click):
        nonlocal depth, done
        if done:
            return await click.response.defer()
        if random.random() < min(0.7, depth * 0.12):
            done = True
            draw("**cave-in!** you lost everything.", True)
        else:
            depth += 1
            new = [loot(CAVE, [70, 20 + depth * 3, 4 + depth * 4])
                   for _ in range(random.randint(1, 2))]
            bag.extend(new)
            draw("you found " + ", ".join(map(label, new)))
        await click.response.edit_message(view=view)

    async def leave(click):
        nonlocal done
        if done:
            return await click.response.defer()
        done = True
        keep(user_id, bag)
        draw(f"you kept:\n{listing(bag) or 'nothing'}"
             f"{bonus(user_id) if bag else ''}", True)
        await click.response.edit_message(view=view)

    draw("the cave is dark.")
    await interaction.response.edit_message(view=view)


async def shovel(interaction, view):
    if await cooling(interaction, "shovel", 2 * 3600):
        return
    user_id = interaction.user.id
    tiles = [loot(DIG, [70, 24, 6]) for _ in range(9)]
    dug = []

    def draw(note=""):
        done = len(dug) == 3
        rows = [ui.ActionRow(*[
            button(None, lambda i, n=n: dig(i, n), disabled=done or n in dug,
                   emoji=items[tiles[n]]["emoji"] if done or n in dug else "🟫")
            for n in range(start, start + 3)]) for start in (0, 3, 6)]
        view.build(f"-# digs left: {3 - len(dug)}\n{note}", rows=rows)

    async def dig(click, n):
        if n in dug or len(dug) == 3:
            return await click.response.defer()
        dug.append(n)
        keep(user_id, [tiles[n]])
        note = f"you dug up {label(tiles[n])}"
        if len(dug) == 3:
            note = "you dug up:\n" + listing([tiles[d] for d in dug])
            note += bonus(user_id)
        draw(note)
        await click.response.edit_message(view=view)

    draw("pick a spot.")
    await interaction.response.edit_message(view=view)


async def axe(interaction, view):
    if await cooling(interaction, "axe", 2 * 3600):
        return
    user_id = interaction.user.id
    state, done = "🔴 too early", False
    lock = asyncio.Lock()

    def draw(note=""):
        view.build(f"-# chop when it says perfect\n## 🌳 🪓\n"
                   f"**{state}**\n{note}",
                   buttons=None if done else [button("chop", chop)])

    async def chop(click):
        nonlocal done
        seen = state
        async with lock:
            if done:
                return await click.response.defer()
            done = True
            if "perfect" in seen:
                new = [loot(CHOP, [70, 24, 6])
                       for _ in range(random.randint(1, 3))]
                keep(user_id, new)
                draw(f"timber!\n{listing(new)}{bonus(user_id)}")
            else:
                draw("you missed your chance.")
            await click.response.edit_message(view=view)

    async def swing():
        nonlocal state
        for wait, text in [(random.uniform(2, 5), "🟢 perfect!"),
                           (1.5, "🔴 too late")]:
            await asyncio.sleep(wait)
            async with lock:
                if done:
                    return
                state = text
                draw()
                try:
                    await interaction.edit_original_response(view=view)
                except discord.HTTPException:
                    return

    draw()
    await interaction.response.edit_message(view=view)
    task = asyncio.create_task(swing())
    running.add(task)
    task.add_done_callback(running.discard)


async def bomb(interaction, view):
    size, count = 4, 3
    bombs, opened, flags = set(), set(), set()
    flagging, over = False, None
    numbers = ["⬜", "1️⃣", "2️⃣", "3️⃣"]

    def around(n):
        r, c = divmod(n, size)
        return [a * size + b for a in (r - 1, r, r + 1)
                for b in (c - 1, c, c + 1)
                if 0 <= a < size and 0 <= b < size and a * size + b != n]

    def face(n):
        if n in opened:
            return numbers[min(3, len(bombs & set(around(n))))]
        if over and n in bombs:
            return "💥"
        return "🚩" if n in flags else "⬛"

    def reveal(n):
        if n in opened or n in flags:
            return
        opened.add(n)
        if not bombs & set(around(n)):
            for other in around(n):
                reveal(other)

    def draw():
        rows = [ui.ActionRow(*[
            button(None, lambda i, n=n: tap(i, n), emoji=face(n),
                   disabled=bool(over) or n in opened)
            for n in range(start, start + size)])
            for start in range(0, size * size, size)]
        rows.append(ui.ActionRow(
            button("play again", lambda i: bomb(i, view)) if over else
            button("🚩 flagging" if flagging else "⛏️ digging", toggle)))
        view.build(f"-# minesweeper ∙ bombs left: {count - len(flags)}\n"
                   f"{over or 'find every safe square.'}", rows=rows)

    async def toggle(click):
        nonlocal flagging
        flagging = not flagging
        draw()
        await click.response.edit_message(view=view)

    async def tap(click, n):
        nonlocal over
        if over or n in opened:
            return await click.response.defer()
        if flagging:
            flags.symmetric_difference_update({n})
        elif n not in flags:
            if not bombs:  # the first dig is always safe
                bombs.update(random.sample(
                    [s for s in range(size * size) if s != n], count))
            if n in bombs:
                over = "**boom!**"
            else:
                reveal(n)
                if len(opened) == size * size - count:
                    over = "**you cleared it!**"
        draw()
        await click.response.edit_message(view=view)

    draw()
    await interaction.response.edit_message(view=view)


with db:
    db.execute("CREATE TABLE IF NOT EXISTS cookies "
               "(user_id INTEGER PRIMARY KEY, total INTEGER, power INTEGER)")


async def cookie(interaction, view):
    user_id = interaction.user.id
    with db:
        db.execute("INSERT OR IGNORE INTO cookies VALUES (?, 0, 1)", (user_id,))

    def read():
        return db.execute("SELECT total, power FROM cookies WHERE user_id = ?",
                          (user_id,)).fetchone()

    def draw():
        total, power = read()
        cost = 50 * power * power
        view.build(f"-# cookie clicker\ncookies **{total:,}** ∙ "
                   f"+{power} per click", buttons=[
                       button("🍪 click", click_it),
                       button(f"upgrade: {cost:,}", upgrade,
                              disabled=total < cost)])

    async def click_it(click):
        with db:
            db.execute("UPDATE cookies SET total = total + power "
                       "WHERE user_id = ?", (user_id,))
        draw()
        await click.response.edit_message(view=view)

    async def upgrade(click):
        total, power = read()
        if total >= 50 * power * power:
            with db:
                db.execute("UPDATE cookies SET total = total - ?, "
                           "power = power + 1 WHERE user_id = ?",
                           (50 * power * power, user_id))
        draw()
        await click.response.edit_message(view=view)

    draw()
    await interaction.response.edit_message(view=view)


async def candle(interaction, view):
    user_id = interaction.user.id
    start = best_score(user_id, "candle")
    most = 10 + min(5, start // 5)  # good runs buy a longer wick
    light, floor = most, 1
    rooms = {"🦇 a bat blocks the hall": "monster",
             "👻 a ghost drifts closer": "monster",
             "🧰 an old chest sits in the dust": "chest",
             "🕯️ spare wax drips from a shelf": "wax",
             "🕳️ the floor looks unsafe": "trap"}
    room = random.choice(list(rooms))

    def draw(note):
        lit = max(0, light)
        over = light <= 0
        if over:
            save_score(user_id, "candle", floor - 1)
        view.build(
            f"-# floor {floor}\nlight {'🟨' * lit}{'⬛' * (most - lit)}\n"
            + ("" if over else f"{room}\n") + note
            + f"\nbest floor **{best_score(user_id, 'candle')}**",
            buttons=[button("play again", lambda i: candle(i, view))] if over
            else [button("fight", act("fight")), button("sneak", act("sneak")),
                  button("search", act("search"))])

    def act(choice):
        async def action(click):
            nonlocal light, floor, room
            if light <= 0:
                return await click.response.defer()
            kind = rooms[room]
            cost, note = 1, "you move on."
            if kind == "monster":
                if choice == "fight":
                    cost, note = random.randint(1, 3), "you drove it off."
                elif choice == "sneak" and random.random() < 0.5:
                    note = "you slipped past."
                else:
                    cost, note = 3, "it caught you."
            elif kind == "trap":
                if choice != "sneak":
                    cost, note = 3, "the floor gave way."
            elif choice == "search":
                gain = random.randint(2, 4) if kind == "wax" else \
                    random.choice([-2, 3, 5])
                cost = 1 - gain
                note = (f"you gained {gain} light." if gain > 0
                        else "a trap in the chest!")
            light = min(most, light - cost)
            if light > 0:
                floor += 1
                room = random.choice(list(rooms))
            else:
                note += " **your candle went out.**"
            draw(note)
            await click.response.edit_message(view=view)
        return action

    draw("keep your flame alive.")
    await interaction.response.edit_message(view=view)


def countries():
    return sorted(p.stem for p in MAPS.glob("*.png"))


async def globe(interaction, view):
    host = interaction.user.id
    if len(countries()) < 5:
        return await say(interaction, "unzip maps.zip next to bot.py first")

    def start(party):
        async def action(click):
            if click.user.id != host:
                return await say(click, "only the host can start")
            await play(click, party)
        return action

    async def play(first, party):
        answers = random.sample(countries(), 10)
        number, scores, guessed = 0, {}, set()
        options = []

        def new_round():
            nonlocal options
            others = random.sample(
                [c for c in countries() if c != answers[number]], 4)
            options = random.sample([answers[number], *others], 5)
            guessed.clear()

        def board():
            return "\n".join(f"<@{u}> **{s}**" for u, s in scores.items())

        def draw(note):
            if number == 10:
                view.guests, view.open = set(), False
                if not party:
                    save_score(host, "globe", scores.get(host, 0))
                text = (board() or "nobody scored.") if party else (
                    f"score **{scores.get(host, 0)}** ∙ best "
                    f"**{best_score(host, 'globe')}**")
                view.build(f"-# game over\n{note}\n{text}", buttons=[
                    button("play again", lambda i: globe(i, view))])
                return
            buttons = [button(c.replace("_", " "), guess(c, number))
                       for c in options]
            extra = [ui.ActionRow(button("skip", skip))] if party else []
            view.build(f"-# round {number + 1} of 10\n{note}\n"
                       + (board() if party else
                          f"score **{scores.get(host, 0)}**"),
                       rows=[ui.ActionRow(*buttons), *extra],
                       image="map.png")

        async def send(click):
            files = [] if number == 10 else [
                discord.File(MAPS / f"{answers[number]}.png", "map.png")]
            await click.response.edit_message(
                view=view, attachments=files,
                allowed_mentions=discord.AllowedMentions.none())

        def guess(country, asked):
            async def action(click):
                nonlocal number
                user_id = click.user.id
                if asked != number or user_id in guessed:
                    return await say(click, "you've had your guess")
                guessed.add(user_id)
                right = country == answers[number]
                if right:
                    scores[user_id] = scores.get(user_id, 0) + 1
                elif party:
                    return await say(click, "not that one")
                name = answers[number].replace("_", " ")
                note = (f"**correct!** it was {name}." if right
                        else f"no, that was **{name}**.")
                number += 1
                if number < 10:
                    new_round()
                draw(note)
                await send(click)
            return action

        async def skip(click):
            nonlocal number
            if click.user.id != host:
                return await say(click, "only the host can skip")
            name = answers[number].replace("_", " ")
            number += 1
            if number < 10:
                new_round()
            draw(f"that was **{name}**.")
            await send(click)

        view.open = party
        new_round()
        draw("which country is this?")
        await send(first)

    view.guests, view.open = set(), False
    view.build("-# guess the country from its shape", buttons=[
        button("solo", start(False)), button("with others", start(True))])
    await interaction.response.edit_message(view=view, attachments=[])


SPECIALS = {
    "pickaxe": (pickaxe, "mine a cave. 3 hour cooldown."),
    "shovel": (shovel, "dig 3 spots for buried loot. 2 hour cooldown."),
    "axe": (axe, "time your chop. 2 hour cooldown."),
    "bomb": (bomb, "play minesweeper."),
    "cookie": (cookie, "play cookie clicker."),
    "candle": (candle, "explore the dark before your candle burns out."),
    "globe": (globe, "guess countries by their shape."),
}