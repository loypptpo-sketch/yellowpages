import discord
from discord import app_commands, ui
from discord.ext import commands

from cogs.item import emoji_url
from itemdata import items
from outfit import BOOSTS, CLOTHES
from specials import USE_TEXT, db, owned

YELLOW = 0xFFCC00
NAMES = sorted(items)


class PagesView(ui.LayoutView):
    def __init__(self, user_id: int, page: int):
        super().__init__(timeout=None)
        self.user_id = user_id
        self.page = max(0, min(page, len(NAMES) - 1))
        self.previous = ui.Button(emoji="⬅️", style=discord.ButtonStyle.secondary)
        self.next = ui.Button(emoji="➡️", style=discord.ButtonStyle.secondary)
        self.previous.callback = self.go_previous
        self.next.callback = self.go_next
        self.build()

    def build(self):
        self.clear_items()
        name = NAMES[self.page]
        data = items[name]
        amount = owned(self.user_id, name)

        if amount > 0:
            emoji = data["emoji"]
            text = (f"# {emoji} {name}\n*{data['description']}*\n\n"
                    f"-# you own {amount} of this")
            if db.execute("SELECT 1 FROM palette WHERE user_id = ?",
                          (self.user_id,)).fetchone():
                text += f"\n-# color: {data['color']}"
            if name in USE_TEXT:
                verb = "wear" if name in CLOTHES and name != "ice skate" else "use"
                text += f"\n-# on {verb}, {USE_TEXT[name]}"
            if name in BOOSTS:
                text += f"\n-# when worn, {BOOSTS[name]}"
        else:
            emoji = "❓"
            text = "# ❓ ???\n*???*"

        rows = db.execute(
            "SELECT item FROM inventory WHERE user_id = ? AND amount > 0",
            (self.user_id,)).fetchall()
        have = sum(item in items for (item,) in rows)

        self.previous.disabled = self.page == 0
        self.next.disabled = self.page == len(NAMES) - 1

        self.add_item(ui.Container(
            ui.Section(ui.TextDisplay(text),
                       accessory=ui.Thumbnail(emoji_url(emoji))),
            ui.Separator(),
            ui.TextDisplay(
                f"page {self.page + 1}/{len(NAMES)} - owned {have}/{len(NAMES)}"),
            ui.Separator(),
            ui.ActionRow(self.previous, self.next),
            accent_colour=YELLOW,
        ))

    async def turn(self, interaction: discord.Interaction, step: int):
        self.page = max(0, min(self.page + step, len(NAMES) - 1))
        self.build()
        await interaction.response.edit_message(view=self)

    async def go_previous(self, interaction: discord.Interaction):
        await self.turn(interaction, -1)

    async def go_next(self, interaction: discord.Interaction):
        await self.turn(interaction, 1)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.user_id:
            return True
        await interaction.response.send_message(
            "run /pages to use these buttons", ephemeral=True)
        return False


class Pages(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(description="flip through every item")
    @app_commands.describe(page="page to jump to")
    async def pages(self, interaction: discord.Interaction, page: int = 1):
        await interaction.response.send_message(
            view=PagesView(interaction.user.id, page - 1))


async def setup(bot):
    await bot.add_cog(Pages(bot))