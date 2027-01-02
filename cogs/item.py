import sqlite3
from pathlib import Path

import discord
from discord import app_commands, ui
from discord.ext import commands

from itemdata import items
from specials import NOTE_ITEMS, USES, USE_TEXT, best_score, db, golf_best, get_high_score, get_note, owned
from minigames import GAMES, record
from outfit import BOOSTS, CLOTHES
from specials import use_wear, verb
from food import SHARES, share
from money import exchange
from cards import memory_best
from specials import puffs, EXTRA

DB_PATH = Path(__file__).parent.parent / "yellowpages.db"
YELLOW = 0xFFCC00
TWEMOJI = "https://cdn.jsdelivr.net/gh/jdecked/twemoji@17.0.3/assets/72x72/"

# every name and alias points to the item's real name
LOOKUP = {
    key: name
    for name, item in items.items()
    for key in [name, *item["aliases"]]
}


def emoji_url(emoji: str) -> str:
    if "\u200d" not in emoji:
        emoji = emoji.replace("\ufe0f", "")
    return TWEMOJI + "-".join(f"{ord(c):x}" for c in emoji) + ".png"


class ItemView(ui.LayoutView):
    def __init__(self, owner_id: int, name: str, amount: int):
        super().__init__(timeout=None)
        self.owner_id = owner_id
        self.guests, self.open = set(), False  # who else may press buttons
        self.name = name
        self.build(f"*{items[name]['description']}*", footer=True)

    def build(self, body: str, footer: bool = False, buttons: list = None, rows: list = None, status: str = None,
              image: str = None):
        """draw the card. the title, thumbnail and button stay, only body changes."""
        self.clear_items()
        data = items[self.name]
        amount = owned(self.owner_id, self.name)
        if footer and self.name in NOTE_ITEMS:
            note = get_note(self.owner_id, self.name)
            # one line, and no backticks, so it stays inside the code style
            note = " ".join(note.split()).replace("`", "'")
            if note:
                body += f"\n\n`note: {note}`"

        if footer and self.name == "soccer ball":
            body += f"\n\n`high score: {get_high_score(self.owner_id)}`"

        if footer and self.name in ("baseball", "softball", "basketball", "volleyball",
                                   "rugby football",
                                   "american football", "tennis ball"):
            best = best_score(self.owner_id, self.name)
            body += f"\n\n`high score: {best}`"

        if footer and self.name == "flying disc":
            body += f"\n\n`best score: {golf_best(self.owner_id)}`"

        if footer and self.name in GAMES:
            body += f"\n\n{record(self.owner_id, self.name)}"

        if footer and self.name == "framed picture":
            body += f"\n\n{memory_best(self.owner_id)}"
        if footer and self.name == "cigarette":
            body += f"\n\n`times smoked: {puffs(self.owner_id)}`"

        if footer:  # only on the card before it's used
            body += f"\n\n-# you own {amount} of this"
            if db.execute("SELECT 1 FROM palette WHERE user_id = ?",
                          (self.owner_id,)).fetchone():
                body += f"\n-# color: {data['color']}"
            if self.name in USE_TEXT:
                body += f"\n-# on {verb(self.name)}, {USE_TEXT[self.name]}"
            if self.name in BOOSTS:
                body += f"\n-# when worn, {BOOSTS[self.name]}"

        parts = [ui.Section(
            ui.TextDisplay(f"# {data['emoji']} {self.name}\n{body}"),
            accessory=ui.Thumbnail(emoji_url(data["emoji"])),
        )]
        if status:
            parts += [ui.Separator(), ui.TextDisplay(status)]
        if image:  # an attached file, sent along with the edit
            parts.append(ui.MediaGallery(
                discord.MediaGalleryItem(f"attachment://{image}")))

        if rows:  # a game's own rows, in place of "use"
            parts.append(ui.Separator())
            parts += rows
        elif buttons:  # a minigame's own buttons, in place of "use"
            parts.append(ui.Separator())
            parts.append(ui.ActionRow(*buttons))
        elif self.name in USES:
            button = ui.Button(label=verb(self.name),
                               style=discord.ButtonStyle.secondary,
                               disabled=amount < 1)
            button.callback = self.use
            parts.append(ui.Separator())
            row = [button]
            if self.name in CLOTHES and USES[self.name] is not use_wear:
                wear = ui.Button(label="wear", disabled=amount < 1,
                                 style=discord.ButtonStyle.secondary)
                wear.callback = self.wear
                row.append(wear)
            if self.name in SHARES:
                extra = ui.Button(label="share", disabled=amount < 1,
                                  style=discord.ButtonStyle.secondary)
                extra.callback = self.share
                row.append(extra)
            if self.name == "coin":
                trade = ui.Button(label="exchange", disabled=amount < 2,
                                  style=discord.ButtonStyle.secondary)
                trade.callback = self.exchange
                row.append(trade)
            for text, action in EXTRA.get(self.name, []):
                more = ui.Button(label=text, disabled=amount < 1,
                                 style=discord.ButtonStyle.secondary)
                more.callback = self.extra(action)
                row.append(more)
            parts.append(ui.ActionRow(*row))

        self.add_item(ui.Container(*parts, accent_colour=YELLOW))

    async def exchange(self, interaction: discord.Interaction):
        await exchange(interaction, self)

    def extra(self, action):
        async def run(interaction: discord.Interaction):
            if owned(interaction.user.id, self.name) < 1:
                await interaction.response.send_message(
                    "you do not own this any more", ephemeral=True)
                return
            await action(interaction, self)
        return run

    async def share(self, interaction: discord.Interaction):
        if owned(interaction.user.id, self.name) < 1:
            await interaction.response.send_message(
                "you do not own this any more", ephemeral=True)
            return
        await share(interaction, self)

    async def wear(self, interaction: discord.Interaction):
        if owned(interaction.user.id, self.name) < 1:
            await interaction.response.send_message(
                "you do not own this any more", ephemeral=True)
            return
        await use_wear(interaction, self)

    async def use(self, interaction: discord.Interaction):
        if owned(interaction.user.id, self.name) < 1:
            await interaction.response.send_message(
                f"you do not own a ***{items[self.name]['emoji']} {self.name}***",
                ephemeral=True)
            return
        await USES[self.name](interaction, self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if (interaction.user.id == self.owner_id or self.open
                or interaction.user.id in self.guests):
            return True
        await interaction.response.send_message(
            "this isn't your item", ephemeral=True)
        return False


class Item(commands.Cog):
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

    @app_commands.command(description="find out more about an item")
    @app_commands.describe(item="the item to look up")
    async def item(self, interaction: discord.Interaction, item: str):
        name = LOOKUP.get(item.strip().lower())
        if name is None:
            await interaction.response.send_message(
                "i couldn't find that item", ephemeral=True)
            return

        data = items[name]
        row = self.db.execute(
            "SELECT amount FROM inventory WHERE user_id = ? AND item = ?",
            (interaction.user.id, name)).fetchone()
        amount = row[0] if row else 0
        if amount < 1:
            await interaction.response.send_message(
                f"you do not own a ***{data['emoji']} {name}***", ephemeral=True)
            return

        view = ItemView(interaction.user.id, name, amount)
        await interaction.response.send_message(view=view)

    @item.autocomplete("item")
    async def item_autocomplete(self, interaction: discord.Interaction, current: str):
        current = current.strip().lower()
        rows = self.db.execute(
            "SELECT item FROM inventory WHERE user_id = ? AND amount > 0",
            (interaction.user.id,)).fetchall()
        matches = sorted(
            name for (name,) in rows
            if name in items
            and any(current in key for key in [name, *items[name]["aliases"]]))
        # names that start with what was typed come first
        matches.sort(key=lambda name: not name.startswith(current))
        return [
            app_commands.Choice(name=f"{items[n]['emoji']} {n}", value=n)
            for n in matches[:25]
        ]


async def setup(bot):
    await bot.add_cog(Item(bot))