"""finding, social, plant and food item specials."""
import datetime
import random
import time

import discord
from discord import ui

from extras import button, cooling, say
from itemdata import items
from money import add_dollars
from specials import bonus, db, give, label, listing, owned, show, take

FLOWERS = ["cherry blossom", "white flower", "lotus", "rosette", "rose",
           "hibiscus", "sunflower", "blossom", "tulip", "hyacinth"]
FRUIT = ["grapes", "melon", "watermelon", "tangerine", "lemon", "lime",
         "banana", "pineapple", "mango", "red apple", "green apple", "pear",
         "peach", "cherries", "strawberry", "blueberries", "kiwi fruit"]
FOOD_SPOTS = ["pizza", "hamburger", "french fries", "taco", "sushi", "pie",
              "doughnut", "cookie", "pancakes", "dumpling", "ice cream"]

with db:
    db.execute("CREATE TABLE IF NOT EXISTS tulips "
               "(user_id INTEGER PRIMARY KEY, ready INTEGER)")


def gain(user_id, names):
    with db:
        for name in names:
            give(user_id, name)


async def found(interaction, view, names, head, used=None):
    """hand out items, using up `used` if given."""
    user_id = interaction.user.id
    if used:
        with db:
            take(user_id, used, 1)
    gain(user_id, names)
    await show(interaction, view,
               f"{head}\n{listing(names)}{bonus(user_id)}")


def timed(key, hours, head, choose):
    """an item that hands something out on a cooldown."""
    async def action(interaction, view):
        if await cooling(interaction, key, hours * 3600):
            return
        await found(interaction, view, choose(interaction.user.id), head)
    return action


def unowned(user_id):
    return [random.choice([n for n in items if not owned(user_id, n)]
                          or list(items))]


def top_hat(user_id):
    return [random.choice(list(items))] if random.random() < 0.8 else []


def opened(name, head, choose):
    """an item that is used up when opened."""
    async def action(interaction, view):
        await found(interaction, view, choose(), head, used=name)
    return action


async def envelope(interaction, view):
    amount = random.randint(25, 100)
    with db:
        take(interaction.user.id, "red envelope", 1)
        add_dollars(interaction.user.id, amount)
    await show(interaction, view,
               f"inside: {label('dollar')} x{amount}")


class ItemModal(ui.Modal):
    """pick one of your items, then run done(interaction, name)."""

    def __init__(self, title, choices, done):
        super().__init__(title=title)
        self.done = done
        if len(choices) <= 25:
            self.pick = ui.Select(
                options=[discord.SelectOption(label=n) for n in choices])
        else:
            self.pick = ui.TextInput(placeholder="item name", max_length=50)
        self.add_item(ui.Label(text="which item?", component=self.pick))

    async def on_submit(self, interaction):
        if isinstance(self.pick, ui.Select):
            typed = self.pick.values[0]
        else:
            typed = self.pick.value.strip().lower()
        name = next((n for n, d in items.items()
                     if typed == n or typed in d["aliases"]), None)
        if name is None or not owned(interaction.user.id, name):
            return await say(interaction, "pick an item you own")
        await self.done(interaction, name)


def mine(user_id, skip):
    rows = db.execute("SELECT item FROM inventory WHERE user_id = ?",
                      (user_id,)).fetchall()
    return sorted(n for (n,) in rows if n in items and n != skip)


def same_color(name):
    color = items[name]["color"]
    return [n for n, d in items.items() if d["color"] == color and n != name]


def changer(tool, count, seconds, used_up):
    """wand and moai: trade an item for others of its color."""
    async def action(interaction, view):
        choices = mine(interaction.user.id, tool)
        if not choices:
            return await say(interaction, "you have nothing to use")

        async def done(click, name):
            user_id = click.user.id
            if not owned(user_id, tool):
                return await say(click, f"you do not own a {label(tool)}")
            if seconds and await cooling(click, tool, seconds):
                return
            new = random.choices(same_color(name), k=count)
            with db:
                take(user_id, name, 1)
                if used_up:
                    take(user_id, tool, 1)
            await found(click, view, new, f"{label(name)} became:")
        await interaction.response.send_modal(ItemModal(tool, choices, done))
    return action


def pick_person(view, prompt, done):
    """show a member picker on the card."""
    picker = ui.UserSelect(placeholder="choose someone")

    async def chosen(click):
        other = picker.values[0]
        if other.bot or other.id == click.user.id:
            return await say(click, "pick another person")
        await done(click, other)
    picker.callback = chosen
    view.build(prompt, rows=[ui.ActionRow(picker)])


def name_of(user):
    return f"**{discord.utils.escape_markdown(user.display_name)}**"


async def ring(interaction, view):
    async def done(click, other):
        view.guests = {other.id}
        answered = False

        def answer(text):
            async def action(reply):
                nonlocal answered
                if reply.user.id != other.id or answered:
                    return await say(reply, "this isn't your proposal")
                answered, view.guests = True, set()
                await show(reply, view, f"{name_of(other)} {text}")
            return action
        view.build(f"{name_of(click.user)} gets down on one knee.\n"
                   f"{name_of(other)}, will you marry me? 💍", buttons=[
                       button("yes", answer("said **yes**! 🎉")),
                       button("no", answer("said no. awkward."))])
        await click.response.edit_message(view=view)

    pick_person(view, "who do you want to propose to?", done)
    await interaction.response.edit_message(view=view)


async def rose(interaction, view):
    async def done(click, other):
        class Note(ui.Modal, title="a message with your rose"):
            entry = ui.Label(text="message",
                             component=ui.TextInput(max_length=200))

            async def on_submit(self, sent):
                user_id = sent.user.id
                if not owned(user_id, "rose"):
                    return await say(sent, "you have no rose left")
                with db:
                    take(user_id, "rose", 1)
                    give(other.id, "rose")
                note = discord.utils.escape_markdown(
                    " ".join(self.entry.component.value.split()))
                await show(sent, view, f"{name_of(sent.user)} gave "
                           f"{name_of(other)} a rose.\n> {note}")
        await click.response.send_modal(Note())

    pick_person(view, "who is the rose for?", done)
    await interaction.response.edit_message(view=view)


async def blossom(interaction, view):
    async def done(click, other):
        petals = random.randint(5, 9)
        words = ["loves me", "loves me not"]
        lines = "\n".join(f"🌼 {words[n % 2]}..." for n in range(petals))
        result = words[(petals - 1) % 2]
        await show(click, view,
                   f"{lines}\n\n{name_of(other)} **{result}**.")

    pick_person(view, "who are you thinking about?", done)
    await interaction.response.edit_message(view=view)


RATHER = [
    ("have a pet dragon the size of a cat", "a cat the size of a dragon"),
    ("only whisper", "only shout"),
    ("be able to fly slowly", "teleport only three feet"),
    ("have free pizza forever", "free coffee forever"),
    ("live in a treehouse", "live on a boat"),
    ("talk to animals", "speak every language"),
    ("always be ten minutes early", "never have to wait in a queue"),
    ("find a dollar every day", "find a random item every day"),
    ("fight one horse sized duck", "a hundred duck sized horses"),
    ("have no phone for a month", "no snacks for a month"),
]


async def ballot(interaction, view):
    first, second = random.choice(RATHER)
    votes = {}

    def draw():
        counts = [list(votes.values()).count(n) for n in (0, 1)]
        view.build(f"**would you rather**\n🅰️ {first}\n🅱️ {second}",
                   buttons=[button(f"🅰️ {counts[0]}", vote(0)),
                            button(f"🅱️ {counts[1]}", vote(1))])

    def vote(number):
        async def action(click):
            votes[click.user.id] = number
            draw()
            await click.response.edit_message(view=view)
        return action

    view.open = True  # anyone can vote
    draw()
    await interaction.response.edit_message(view=view)


async def bundle(interaction, view):
    """any five flowers make a bouquet."""
    user_id = interaction.user.id
    if sum(owned(user_id, n) for n in FLOWERS) < 5:
        return await say(interaction, "you need 5 flowers")
    left = 5
    with db:
        for name in [view.name, *FLOWERS]:
            used = min(left, owned(user_id, name))
            if used:
                take(user_id, name, used)
                left -= used
        give(user_id, "bouquet")
    await show(interaction, view, f"you tied 5 flowers into a {label('bouquet')}")


async def tulip(interaction, view):
    user_id, now = interaction.user.id, int(time.time())
    row = db.execute("SELECT ready FROM tulips WHERE user_id = ?",
                     (user_id,)).fetchone()
    if row and now < row[0]:
        return await say(interaction, f"already planted. ready <t:{row[0]}:R>")
    if await cooling(interaction, "tulip", 24 * 3600):
        return
    tomorrow = datetime.date.today() + datetime.timedelta(days=1)
    ready = int(datetime.datetime.combine(tomorrow, datetime.time()).timestamp())
    with db:
        db.execute("INSERT OR REPLACE INTO tulips VALUES (?, ?)",
                   (user_id, ready))
    await show(interaction, view,
               f"you planted it. a new tulip arrives <t:{ready}:R>")


def grow_tulips():
    """called by the alarms cog."""
    with db:
        for (user_id,) in db.execute(
                "SELECT user_id FROM tulips WHERE ready <= ?",
                (int(time.time()),)).fetchall():
            give(user_id, "tulip")
            db.execute("DELETE FROM tulips WHERE user_id = ?", (user_id,))


async def brew(interaction, view):
    await found(interaction, view, ["teacup"], "you brewed:", used="hibiscus")


async def herb(interaction, view):
    with db:
        take(interaction.user.id, "herb", 1)
        db.execute("INSERT OR REPLACE INTO effects VALUES (?, 'herb', 'herb', 1)",
                   (interaction.user.id,))
    await show(interaction, view,
               "seasoned. your next food effect lasts one extra search.")


SPECIALS = {
    "telescope": (timed("telescope", 24, "you spotted:", unowned),
                  "find an item you don't own. 24 hour cooldown."),
    "microscope": (timed("microscope", 24, "you discovered:", unowned),
                   "find an item you don't own. 24 hour cooldown."),
    "amphora": (opened("amphora", "inside the ancient jar:", lambda:
                random.choices(["scroll", "old key", "coin", "gemstone",
                                "ring", "moai", "crown", "dagger"], k=3)),
                "break it open for old loot."),
    "takeout box": (opened("takeout box", "dinner is served:", lambda:
                    random.choices(FOOD_SPOTS, k=4)),
                    "open it for 4 random foods."),
    "top hat": (timed("top hat", 3, "you reached in and found:", top_hat),
                "80% chance to pull out an item. 3 hour cooldown."),
    "jack-o-lantern": (timed("jack", 3, "trick or treat!", lambda u:
                       random.choices(["candy", "lollipop", "chocolate bar"],
                                      k=random.randint(1, 3))),
                       "trick or treat for candy. 3 hour cooldown."),
    "red envelope": (envelope, "open it for 25 to 100 dollars."),
    "magic wand": (changer("magic wand", 1, 300, False),
                   "change an item into another of its color. 5 minute cooldown."),
    "moai": (changer("moai", 7, 0, True),
             "sacrifice an item for 7 of its color. the moai vanishes."),
    "ring": (ring, "propose to someone, just for laughs."),
    "ballot box": (ballot, "ask the channel a would you rather."),
    "rose": (rose, "give it to someone with a message."),
    "blossom": (blossom, "play loves me, loves me not."),
    "tulip": (tulip, "plant it to get another one tomorrow."),
    "hibiscus": (brew, "brew it into a teacup."),
    "herb": (herb, "your next food effect lasts one extra search."),
    "deciduous tree": (timed("tree", 4, "you shook the tree:", lambda u:
                       random.choices(FRUIT, k=random.randint(1, 3))),
                       "shake it for fruit every 4 hours."),
    "sunflower": (timed("sunflower", 24, "a snack for you:", lambda u:
                  random.choices(FOOD_SPOTS, k=1)),
                  "claim a random food once a day."),
    "potted plant": (timed("potted plant", 24, "the plant dropped:", lambda u:
                     ["seedling"] * random.randint(1, 2)),
                     "1 or 2 seedlings once a day."),
}