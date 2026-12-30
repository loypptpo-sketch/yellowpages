import os
import sqlite3
from pathlib import Path

import discord
from discord.ext import commands
from dotenv import load_dotenv

from itemdata import items

load_dotenv()

HERE = Path(__file__).parent
OWNER_ID = 642519682733047810


class Yellowpages(commands.Bot):
    async def setup_hook(self):
        for file in (HERE / "cogs").glob("*.py"):
            await self.load_extension(f"cogs.{file.stem}")
            print(f"Loaded cog: {file.stem}")
        synced = await self.tree.sync()
        print(f"Loaded {len(items)} items, synced {len(synced)} commands")


intents = discord.Intents.default()
intents.message_content = True  # needed to read ?add
bot = Yellowpages(command_prefix="?", intents=intents, help_command=None)


@bot.command()
async def add(ctx: commands.Context, *, item: str = ""):
    if ctx.author.id != OWNER_ID:
        return

    typed = item.strip().lower()
    name = next(
        (n for n, d in items.items() if typed == n or typed in d["aliases"]),
        None)
    if name is None:
        await ctx.send("i couldn't find that item")
        return

    db = sqlite3.connect(HERE / "yellowpages.db")
    with db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS inventory "
            "(user_id INTEGER, item TEXT, amount INTEGER, "
            "PRIMARY KEY (user_id, item))")
        db.execute(
            "INSERT INTO inventory VALUES (?, ?, 1) "
            "ON CONFLICT(user_id, item) DO UPDATE SET amount = amount + 1",
            (ctx.author.id, name))
    db.close()

    await ctx.send(f"added ***{items[name]['emoji']} {name}*** to your inventory")

@bot.command()
async def resetcooldown(ctx: commands.Context):
    if ctx.author.id != OWNER_ID:
        return

    from specials import db
    with db:
        db.execute("UPDATE searches SET last_search = 0 WHERE user_id = ?", (ctx.author.id,))
        db.execute("DELETE FROM magnet WHERE user_id = ?", (ctx.author.id,))
        db.execute("DELETE FROM printer WHERE user_id = ?", (ctx.author.id,))

    await ctx.send("cooldowns reset")

bot.run(os.environ["DISCORD_TOKEN"])