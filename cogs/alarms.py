import time

import discord
from discord.ext import commands, tasks

from garden import grow
from specials import db, label
from things import grow_tulips


class Alarms(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.check.start()

    def cog_unload(self):
        self.check.cancel()

    @tasks.loop(seconds=10)
    async def check(self):
        await grow(self.bot)
        grow_tulips()
        due = db.execute("SELECT user_id, item, at FROM alarms WHERE at <= ?",
                         (int(time.time()),)).fetchall()
        for user_id, item, at in due:
            try:
                user = await self.bot.fetch_user(user_id)
                await user.send(f"your {label(item)} is going off!")
            except (discord.Forbidden, discord.NotFound):
                pass  # dms closed, so drop it
            except discord.HTTPException:
                continue  # try again next time
            with db:
                db.execute("DELETE FROM alarms WHERE user_id = ? "
                           "AND item = ? AND at = ?", (user_id, item, at))

    @check.before_loop
    async def before_check(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Alarms(bot))