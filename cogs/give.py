import discord
from discord import app_commands
from discord.ext import commands

from itemdata import items
from specials import db, give, label, owned, take

LOOKUP = {k: n for n, d in items.items() for k in [n, *d["aliases"]]}


class Give(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="give", description="give someone one of your items")
    @app_commands.describe(user="who gets it", item="what to give")
    async def give_item(self, interaction: discord.Interaction,
                        user: discord.User, item: str):
        giver = interaction.user.id
        name = LOOKUP.get(item.strip().lower())

        error = None
        if name is None:
            error = "i couldn't find that item"
        elif user.id == giver:
            error = "you can't give items to yourself"
        elif user.bot:
            error = "bots can't hold items"
        elif owned(giver, name) < 1:
            error = f"you do not own a {label(name)}"
        if error:
            await interaction.response.send_message(error, ephemeral=True)
            return

        with db:
            take(giver, name, 1)
            give(user.id, name)
        await interaction.response.send_message(
            f"you gave {user.mention} a {label(name)}")

    @give_item.autocomplete("item")
    async def item_autocomplete(self, interaction: discord.Interaction, current: str):
        current = current.strip().lower()
        rows = db.execute(
            "SELECT item FROM inventory WHERE user_id = ? AND amount > 0",
            (interaction.user.id,)).fetchall()
        matches = sorted(
            n for (n,) in rows
            if n in items and any(current in k for k in [n, *items[n]["aliases"]]))
        return [app_commands.Choice(name=f"{items[n]['emoji']} {n}", value=n)
                for n in matches[:25]]


async def setup(bot):
    await bot.add_cog(Give(bot))