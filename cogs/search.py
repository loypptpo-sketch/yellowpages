import random
import sqlite3
import time
from pathlib import Path

import discord
from discord import app_commands, ui
from discord.ext import commands

from itemdata import items

DB_PATH = Path(__file__).parent.parent / "yellowpages.db"
COOLDOWN = 60 * 60  # 1 hour


def text(message: str) -> ui.LayoutView:
    view = ui.LayoutView()
    view.add_item(ui.TextDisplay(message))
    return view


class Search(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = sqlite3.connect(DB_PATH)
        with self.db:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS searches "
                "(user_id INTEGER PRIMARY KEY, last_search INTEGER)")
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS inventory "
                "(user_id INTEGER, item TEXT, amount INTEGER, "
                "PRIMARY KEY (user_id, item))")

    def cog_unload(self):
        self.db.close()

    @app_commands.command(description="search for an item")
    async def search(self, interaction: discord.Interaction):
        now = int(time.time())
        row = self.db.execute(
            "SELECT last_search FROM searches WHERE user_id = ?",
            (interaction.user.id,)).fetchone()

        if row and now < row[0] + COOLDOWN:
            await interaction.response.send_message(
                view=text(f"you can search again <t:{row[0] + COOLDOWN}:R>"),
                ephemeral=True)
            return

        name, item = random.choice(list(items.items()))
        message = f"you found a ***{item['emoji']} {name}***"
        if row is None:
            message += "\n-# use /item to find out more information"

        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO searches VALUES (?, ?)",
                (interaction.user.id, now))
            self.db.execute(
                "INSERT INTO inventory VALUES (?, ?, 1) "
                "ON CONFLICT(user_id, item) DO UPDATE SET amount = amount + 1",
                (interaction.user.id, name))

        await interaction.response.send_message(view=text(message))


async def setup(bot):
    await bot.add_cog(Search(bot))