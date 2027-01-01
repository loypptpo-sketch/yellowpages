import sqlite3
from pathlib import Path

import discord
from discord import app_commands, ui
from discord.ext import commands

from itemdata import items
from outfit import BOOSTS, SLOTS, fully_clothed
from specials import get_worn

DB_PATH = Path(__file__).parent.parent / "yellowpages.db"
YELLOW = 0xFFCC00
PER_PAGE = 6


class InventoryView(ui.LayoutView):
    def __init__(self, owner: discord.abc.User, viewer: discord.abc.User, owned: list):
        super().__init__(timeout=180)
        self.owner = owner
        self.viewer = viewer  # who ran the command, and can turn pages
        self.owned = owned  # [(name, amount), ...] already sorted
        self.page = 0
        self.worn = get_worn(owner.id)
        self.first = 1 if self.worn else 0  # pages before the item list
        self.pages = max(1, self.first
                         + (len(owned) + PER_PAGE - 1) // PER_PAGE)
        self.message = None

        self.previous = ui.Button(emoji="⬅️", style=discord.ButtonStyle.secondary)
        self.next = ui.Button(emoji="➡️", style=discord.ButtonStyle.secondary)
        self.previous.callback = self.go_previous
        self.next.callback = self.go_next
        self.build()

    def build(self):
        self.clear_items()
        start = (self.page - self.first) * PER_PAGE
        start = max(0, start)
        entries = [
            f"{items[name]['emoji']} {name} - {amount}\n*{items[name]['description']}*"
            for name, amount in self.owned[start:start + PER_PAGE]
        ]
        empty = ("nothing here yet. try /search" if self.owner.id == self.viewer.id
                 else "nothing here yet")
        body = "\n\n".join(entries) or empty
        if self.page < self.first:
            body = self.outfit_text()
        username = discord.utils.escape_markdown(self.owner.display_name)

        self.previous.disabled = self.page == 0
        self.next.disabled = self.page >= self.pages - 1

        self.add_item(ui.Container(
            ui.TextDisplay(f"**{username}'s inventory**"),
            ui.Separator(),
            ui.TextDisplay(body),
            ui.Separator(),
            ui.TextDisplay(f"page {self.page + 1}/{self.pages}"),
            ui.Separator(),
            ui.ActionRow(self.previous, self.next),
            accent_colour=YELLOW,
        ))

    def outfit_text(self) -> str:
        lines = ["**outfit**"]
        for slot in SLOTS:
            name = self.worn.get(slot)
            what = f"{items[name]['emoji']} {name}" if name else "nothing"
            lines.append(f"{what} ∙ {slot}")
        if fully_clothed(self.worn):
            lines.append("-# fully clothed, +1 item found during search")
        for name in dict.fromkeys(self.worn.values()):
            if name in BOOSTS:
                lines.append(f"-# {name}, {BOOSTS[name].rstrip('.')}")
        return "\n".join(lines)

    async def turn(self, interaction: discord.Interaction, step: int):
        self.page = max(0, min(self.page + step, self.pages - 1))
        self.build()
        await interaction.response.edit_message(view=self)

    async def go_previous(self, interaction: discord.Interaction):
        await self.turn(interaction, -1)

    async def go_next(self, interaction: discord.Interaction):
        await self.turn(interaction, 1)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.viewer.id:
            return True
        await interaction.response.send_message(
            "run /inventory to use these buttons", ephemeral=True)
        return False

    async def on_timeout(self):
        self.previous.disabled = True
        self.next.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class Inventory(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = sqlite3.connect(DB_PATH)
        with self.db:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS inventory "
                "(user_id INTEGER, item TEXT, amount INTEGER, "
                "PRIMARY KEY (user_id, item))")

    def cog_unload(self):
        self.db.close()

    @app_commands.command(description="look through your items")
    @app_commands.describe(user="whose inventory to look at")
    async def inventory(self, interaction: discord.Interaction,
                        user: discord.User | None = None):
        owner = user or interaction.user
        rows = self.db.execute(
            "SELECT item, amount FROM inventory WHERE user_id = ?",
            (owner.id,)).fetchall()
        owned = sorted(row for row in rows if row[0] in items)

        view = InventoryView(owner, interaction.user, owned)
        await interaction.response.send_message(view=view)
        view.message = await interaction.original_response()


async def setup(bot):
    await bot.add_cog(Inventory(bot))