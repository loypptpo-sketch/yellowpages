"""exchanging things for dollars, and once a day rewards."""
import datetime
import random

from itemdata import items
from specials import bonus, db, give, label, listing, owned, show, take

# item -> (how many you hand in, dollars you get)
# banknotes use european central bank rates from 29 december 2026
EXCHANGE = {
    "yen": (1, 6),             # a 1,000 yen note
    "euro": (1, 5),            # a 5 euro note
    "pound": (1, 6),           # a 5 pound note
    "coin": (2, 1),
    "flying money": (1, 20),
    "money bag": (1, 100),
    "treasure chest": (1, 250),
    "gemstone": (1, 200),
    "bouquet": (1, 40),
}
# item -> (dollars, random items) once a day. the calendars share one claim
DAILY = {
    "credit card": (50, 0),
    "purse": (20, 0),
    "calendar": (25, 2),
    "tear-off calendar": (25, 2),
    "spiral calendar": (25, 2),
}

with db:
    db.execute("CREATE TABLE IF NOT EXISTS daily "
               "(user_id INTEGER, claim TEXT, day TEXT, streak INTEGER, "
               "PRIMARY KEY (user_id, claim))")


def add_dollars(user_id: int, amount: int):
    db.execute("INSERT INTO log VALUES (?, 'dollar', ?)", (user_id, amount))
    db.execute(
        "INSERT INTO inventory VALUES (?, 'dollar', ?) "
        "ON CONFLICT(user_id, item) DO UPDATE SET amount = amount + ?",
        (user_id, amount, amount))


def text_for(name: str) -> str:
    if name in EXCHANGE:
        cost, dollars = EXCHANGE[name]
        return f"trade {cost} for {dollars} dollars."
    dollars, extra = DAILY[name]
    also = f" and {extra} random items" if extra else ""
    return f"claim {dollars} dollars{also} once a day."


async def exchange(interaction, view):
    user_id, name = interaction.user.id, view.name
    cost, dollars = EXCHANGE[name]
    if owned(user_id, name) < cost:
        await interaction.response.send_message(
            f"you need {cost} of {label(name)}", ephemeral=True)
        return
    with db:
        take(user_id, name, cost)
        add_dollars(user_id, dollars)
    await show(interaction, view,
               f"you exchanged {cost} {label(name)} for "
               f"{label('dollar')} x{dollars}")


async def claim(interaction, view):
    user_id, name = interaction.user.id, view.name
    dollars, extra = DAILY[name]
    key = "calendar" if "calendar" in name else name
    today = datetime.date.today()
    row = db.execute(
        "SELECT day, streak FROM daily WHERE user_id = ? AND claim = ?",
        (user_id, key)).fetchone()
    if row and row[0] == today.isoformat():
        tomorrow = datetime.datetime.combine(
            today + datetime.timedelta(days=1), datetime.time())
        await interaction.response.send_message(
            f"already claimed. come back <t:{int(tomorrow.timestamp())}:R>",
            ephemeral=True)
        return

    yesterday = (today - datetime.timedelta(days=1)).isoformat()
    streak = row[1] + 1 if row and row[0] == yesterday else 1
    found = random.choices(list(items), k=extra)
    with db:
        db.execute("INSERT OR REPLACE INTO daily VALUES (?, ?, ?, ?)",
                   (user_id, key, today.isoformat(), streak))
        add_dollars(user_id, dollars)
        for item in found:
            give(user_id, item)
    body = f"you got {label('dollar')} x{dollars}"
    if extra:
        body += (f"\n{listing(found)}{bonus(user_id)}"
                 f"\n\nstreak: {streak} day{'s' if streak > 1 else ''}")
    await show(interaction, view, body)


# slot machine: rigged for the house, about 74% comes back
SPIN_COST = 10
REELS = ["🍒", "🍋", "🔔", "⭐", "💎", "7️⃣", "✖️"]
WEIGHTS = [8, 7, 5, 3, 2, 1, 3]  # the last is a dud
TRIPLES = [8, 6, 12, 40, 100, 500, 0]  # times the spin cost
TWO_CHERRIES = 2


async def spin(interaction, view):
    user_id = interaction.user.id
    if owned(user_id, "dollar") < SPIN_COST:
        await interaction.response.send_message(
            f"a spin costs {SPIN_COST} {label('dollar')}", ephemeral=True)
        return
    reels = random.choices(REELS, WEIGHTS, k=3)
    times = 0
    if len(set(reels)) == 1:
        times = TRIPLES[REELS.index(reels[0])]
    elif reels.count("🍒") == 2:
        times = TWO_CHERRIES
    won = times * SPIN_COST
    with db:
        take(user_id, "dollar", SPIN_COST)
        if won:
            add_dollars(user_id, won)
    result = f"**you won {won} dollars!**" if won else "no win."
    await show(interaction, view,
               f"## {' | '.join(reels)}\n{result}\n"
               f"you have {owned(user_id, 'dollar')} {label('dollar')}\n"
               "-# the house has the edge.")