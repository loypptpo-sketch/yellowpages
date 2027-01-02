"""seedling, shamrock, four leaf clover and red mushroom."""
import datetime
import random
import time

import discord

import outfit
import sparkles
from specials import (bonus, db, get_worn, give, label, listing, owned, show,
                      take)

FLOWERS = ["bouquet", "cherry blossom", "white flower", "lotus", "rosette",
           "rose", "hibiscus", "sunflower", "blossom", "tulip", "hyacinth"]
GROW_TIME = 30 * 60

with db:
    db.execute("CREATE TABLE IF NOT EXISTS plantings "
               "(user_id INTEGER, ready INTEGER)")


async def plant(interaction, view):
    ready = int(time.time()) + GROW_TIME
    with db:
        take(interaction.user.id, "seedling", 1)
        db.execute("INSERT INTO plantings VALUES (?, ?)",
                   (interaction.user.id, ready))
    await show(interaction, view,
               f"you planted it. it'll be grown <t:{ready}:R>")


async def grow(bot):
    """hand out anything that's ready. called by the alarms cog."""
    due = db.execute("SELECT rowid, user_id FROM plantings WHERE ready <= ?",
                     (int(time.time()),)).fetchall()
    for row, user_id in due:
        extra = 15 * outfit.strength(get_worn(user_id), "kimono")
        flowers = random.choices(FLOWERS, k=random.randint(3, 5) + extra)
        with db:
            db.execute("DELETE FROM plantings WHERE rowid = ?", (row,))
            for name in flowers:
                give(user_id, name)
        message = f"your seedling grew into:\n{listing(flowers)}{bonus(user_id)}"
        try:
            user = await bot.fetch_user(user_id)
            await user.send(message)
        except discord.HTTPException:
            pass  # dms closed: the flowers are in their inventory anyway


async def shamrock(interaction, view):
    user_id, now = interaction.user.id, int(time.time())
    row = db.execute("SELECT at FROM timers WHERE user_id = ? AND name = ?",
                     (user_id, "shamrock")).fetchone()
    if row and now < row[0] + 4 * 3600:
        await interaction.response.send_message(
            f"ready <t:{row[0] + 4 * 3600}:R>", ephemeral=True)
        return
    lucky = random.random() < 0.2
    with db:
        db.execute("INSERT OR REPLACE INTO timers VALUES (?, ?, ?)",
                   (user_id, "shamrock", now))
        if lucky:
            give(user_id, "four leaf clover")
    await show(interaction, view,
               f"you found a {label('four leaf clover')}{bonus(user_id)}"
               if lucky else "just three leaves this time.")


async def clover(interaction, view):
    user_id = interaction.user.id
    yesterday = (datetime.date.today()
                 - datetime.timedelta(days=1)).isoformat()
    with db:
        take(user_id, "four leaf clover", 1)
        db.execute("UPDATE searches SET last_search = 0 WHERE user_id = ?",
                   (user_id,))
        for table in ("magnet", "printer", "timers"):
            db.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
        # daily rewards can be claimed again without touching the streak
        db.execute("UPDATE daily SET day = ?, streak = streak - 1 "
                   "WHERE user_id = ? AND day = ?",
                   (yesterday, user_id, datetime.date.today().isoformat()))
    await show(interaction, view, "all your cooldowns are reset.")


async def red_mushroom(interaction, view):
    user_id = interaction.user.id
    if owned(user_id, "red mushroom") < 1:
        return
    with db:
        take(user_id, "red mushroom", 1)
    await show(interaction, view,
               f"you ate a {label('red mushroom')}, it tasted strange.")
    sparkles.scramble_next(user_id, 3)  # set after, so this one reads fine


SPECIALS = {
    "seedling": (plant, "plant it and wait 30 minutes for flowers."),
    "shamrock": (shamrock, "1 in 5 chance of a four leaf clover. 4 hour cooldown."),
    "four leaf clover": (clover, "reset every cooldown. uses up the clover."),
    "red mushroom": (red_mushroom, "enjoy it. uses it up."),
}