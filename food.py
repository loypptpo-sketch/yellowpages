"""eating, drinking, food effects and sharing."""
import random

import discord
from discord import ui

from itemdata import items
from outfit import strength
from specials import (FORTUNES, YELLOW_CARD, bonus, db, get_worn, give,
                      label, owned, show, take)

# name | article | how it was
EATEN = """
grapes|some|were juicy and sweet
melon|a|was soft and refreshing
watermelon|a|was crisp and full of water
tangerine|a|was tangy and sweet
lemon|a|was very sour
lime|a|was sharp and sour
banana|a|was soft and sweet
pineapple|a|was sweet with a sharp bite
mango|a|was rich and juicy
red apple|a|tasted sweet and tart
green apple|a|tasted crisp and sour
pear|a|was sweet and grainy
peach|a|was juicy and fragrant
cherries|some|were sweet and dark
strawberry|a|was sweet and bright
blueberries|some|were small and tangy
kiwi fruit|a|was tart and refreshing
tomato|a|was juicy and mild
olive|an|was salty and rich
coconut|a|was nutty and mild
avocado|an|was smooth and buttery
eggplant|an|was soft and earthy
potato|a|was plain and starchy
carrot|a|was crunchy and sweet
corn|some|was sweet and buttery
hot pepper|a|burned fiercely
bell pepper|a|was crisp and mild
cucumber|a|was cool and watery
leafy green|a|was fresh and slightly bitter
broccoli|some|was firm and earthy
garlic|some|was strong and sharp
onion|an|made your eyes water
peanuts|some|were salty and crunchy
beans|some|were soft and hearty
chestnut|a|was warm and nutty
ginger root|some|was spicy and warming
pea pod|a|was sweet and snappy
brown mushroom|a|was earthy, and a little strange
root vegetable|a|was earthy and sweet
bread|some|was soft and warm
croissant|a|was flaky and buttery
baguette|a|was crusty and chewy
flatbread|a|was thin and toasty
pretzel|a|was salty and chewy
bagel|a|was dense and chewy
pancakes|some|were fluffy and sweet
waffle|a|was crisp and golden
cheese wedge|a|was sharp and creamy
meat on bone|some|was hearty and savoury
poultry leg|a|was juicy and savoury
cut of meat|a|was rich and tender
bacon|some|was crispy and salty
hamburger|a|was juicy and filling
french fries|some|were hot and salty
pizza|a|was cheesy and hot
hot dog|a|was savoury and simple
sandwich|a|was fresh and filling
taco|a|was crunchy and well seasoned
burrito|a|was warm and very filling
tamale|a|was soft and savoury
stuffed flatbread|a|was packed with flavour
falafel|some|was crisp and herby
egg|an|was simple and filling
frying pan|a|served a hot fried egg
pan of food|a|was fragrant and hearty
pot of food|a|was warm and comforting
fondue|some|was gooey and rich
bowl with spoon|a|was simple and comforting
green salad|a|was crisp and light
popcorn|some|was light and crunchy
butter|some|was very rich on its own
canned food|some|tasted a little metallic
bento box|a|was neat and varied
rice cracker|a|was crunchy and savoury
rice ball|a|was soft and lightly salted
cooked rice|some|was plain and fluffy
curry rice|some|was warm and spiced
steaming bowl|a|was hot and savoury
spaghetti|some|was tender and saucy
sweet potato|a|was sweet and soft
oden|some|was warm and mild
sushi|some|was fresh and delicate
fried shrimp|a|was crisp and sweet
fish cake|a|was springy and mild
moon cake|a|was dense and sweet
dango|some|was chewy and sweet
dumpling|a|was juicy and savoury
fortune cookie|a|was crisp, with a message inside
takeout box|a|held a tasty surprise
soft ice cream|a|was cold and smooth
shaved ice|a|was icy and sweet
ice cream|some|was cold and creamy
doughnut|a|was soft and sugary
cookie|a|was sweet and crumbly
birthday cake|a|was sweet and festive
shortcake|a|was light and creamy
cupcake|a|was small and sweet
pie|a|was warm with a flaky crust
chocolate bar|a|was smooth and rich
candy|a|was very sweet
lollipop|a|was sweet and long lasting
custard|a|was silky and sweet
honey pot|some|was thick and golden
ice|some|was very cold and crunchy
"""

DRUNK = """
baby bottle|a|was warm and plain
glass of milk|a|was cold and creamy
hot beverage|a|was hot and bitter
teacup|a|was light and grassy
sake|some|was smooth and dry
champagne|some|was crisp and bubbly
wine glass|a|was dry and fruity
cocktail glass|a|was sharp and strong
tropical drink|a|was sweet and fruity
beer mug|a|was cold and bitter
clinking beer mugs|some|were cold and frothy
clinking glasses|some|were bright and fizzy
tumbler glass|a|was warm and smoky
pouring liquid|a|mostly missed your mouth
cup with straw|a|was fizzy and sweet
bubble tea|a|was sweet and chewy
beverage box|a|was sweet and simple
mate|some|was earthy and bitter
"""


def parse(text):
    return {n: (a, t) for n, a, t in
            (line.split("|") for line in text.strip().splitlines())}


FOODS, DRINKS = parse(EATEN), parse(DRUNK)
EVERYTHING = [*FOODS, *DRINKS]

# search effects: name -> (what is searched, extra items, how many searches)
COLOR_FOODS = {"hot pepper": ("red", 4), "carrot": ("orange", 2),
               "banana": ("yellow", 2), "broccoli": ("green", 2),
               "grapes": ("purple", 2), "blueberries": ("blue", 2),
               "egg": ("white", 2), "olive": ("grey", 5),
               "rice ball": ("black", 5)}
SEARCH_EFFECTS = {name: 1 for name in COLOR_FOODS}
SEARCH_EFFECTS.update({
    "honey pot": 1, "pizza": 8, "taco": 2, "sushi": 3, "dumpling": 1,
    "brown mushroom": 1, "bubble tea": 1,
    "watermelon": 1, "coconut": 1, "onion": 1, "peanuts": 1, "bacon": 1,
    "cut of meat": 1, "pancakes": 5,
})

TEXT = {name: f"your next search finds only {color} items, plus {extra} extra."
        for name, (color, extra) in COLOR_FOODS.items()}
TEXT.update({
    "honey pot": "your next search is doubled.",
    "pizza": "your next 8 searches each give 1 extra item.",
    "taco": "your next 2 searches only find food and drink.",
    "sushi": "your next 3 searches only find items you don't own.",
    "dumpling": "your next search has a 50% chance to triple.",
    "brown mushroom": "your next search gets 5 extra items, or nothing.",
    "bubble tea": "4 extra items on your next search.",
    "lemon": "cuts your search cooldown by 10 minutes.",
    "lime": "cuts your search cooldown by 10 minutes.",
    "watermelon": "your next search finds 2 extra fruits.",
    "coconut": "your next search finds 2 extra fruits.",
    "onion": "your next search rerolls items you already own.",
    "peanuts": "next search: 40% chance to get them back, plus a food.",
    "bacon": "your next search finds 2 extra items.",
    "cut of meat": "your next search finds 2 extra items.",
    "pancakes": "next 5 searches: 40% chance of 3 extras.",
    "birthday cake": "resets your search cooldown.",
    "hot beverage": "resets your search cooldown.",
    "steaming bowl": "resets your magnet and printer cooldowns.",
    "chocolate bar": "resets your magnet, and it picks up 5 extra next time.",
    "fortune cookie": "get a random fortune.",
    "champagne": "get 10 bubbles.",
    "beer mug": "share it: you both lose every cooldown.",
    "wine glass": "share it: you both lose every cooldown.",
    "clinking glasses": "share a toast: 3 extra items on your next searches.",
    "clinking beer mugs": "share with up to 3: everyone's search resets.",
})
SHARES = {"beer mug": 1, "wine glass": 1, "clinking glasses": 1,
          "clinking beer mugs": 3}  # how many people can join

with db:
    # one food effect, one drink effect and one magnet effect at a time
    db.execute("CREATE TABLE IF NOT EXISTS effects "
               "(user_id INTEGER, kind TEXT, name TEXT, uses INTEGER, "
               "PRIMARY KEY (user_id, kind))")


def set_effect(user_id, kind, name, uses):
    if kind == "food":  # a scarf or some herbs stretch it out
        uses += strength(get_worn(user_id), "scarf")
        uses += db.execute(
            "DELETE FROM effects WHERE user_id = ? AND kind = 'herb'",
            (user_id,)).rowcount
    db.execute("INSERT OR REPLACE INTO effects VALUES (?, ?, ?, ?)",
               (user_id, kind, name, uses))


def active(user_id) -> dict:
    rows = db.execute("SELECT kind, name FROM effects WHERE user_id = ?",
                      (user_id,)).fetchall()
    return dict(rows)


def use_up(user_id, kind):
    db.execute("UPDATE effects SET uses = uses - 1 "
               "WHERE user_id = ? AND kind = ?", (user_id, kind))
    db.execute("DELETE FROM effects WHERE uses <= 0")


def search_pool(user_id, effects) -> list:
    """which items this search can find."""
    food = effects.get("food")
    pool = list(items)
    if food in COLOR_FOODS:
        pool = [n for n in items if items[n]["color"] == COLOR_FOODS[food][0]]
    elif food == "taco":
        pool = EVERYTHING
    elif food == "sushi":
        pool = [n for n in items if not owned(user_id, n)] or pool
    return pool


FRUITS = ["grapes", "melon", "watermelon", "tangerine", "lemon", "lime",
          "banana", "pineapple", "mango", "red apple", "green apple", "pear",
          "peach", "cherries", "strawberry", "blueberries", "kiwi fruit"]


def apply_effects(effects, found: list, pool: list, user_id: int) -> list:
    food, drink = effects.get("food"), effects.get("drink")
    extra = COLOR_FOODS.get(food, (None, 0))[1] + (food == "pizza")
    extra += {"bubble tea": 4, "clinking glasses": 3}.get(drink, 0)
    extra += 2 * (food in ("bacon", "cut of meat"))
    if food == "pancakes" and random.random() < 0.4:
        extra += 3
    found = found + random.choices(pool, k=extra)
    if food in ("watermelon", "coconut"):
        found += random.choices(FRUITS, k=2)
    if food == "onion":
        found = [random.choice(pool) if owned(user_id, n) else n
                 for n in found]
    if food == "peanuts" and random.random() < 0.4:
        found += ["peanuts", random.choice(list(FOODS))]
    if food == "brown mushroom":
        if random.random() < 0.5:
            return []
        found += random.choices(pool, k=5)
    if food == "honey pot":
        found *= 2
    if food == "dumpling" and random.random() < 0.5:
        found *= 3
    return found


def clear_cooldowns(user_id, search=False, others=False):
    if search:
        db.execute("UPDATE searches SET last_search = 0 WHERE user_id = ?",
                   (user_id,))
    if others:
        db.execute("DELETE FROM magnet WHERE user_id = ?", (user_id,))
        db.execute("DELETE FROM printer WHERE user_id = ?", (user_id,))


async def consume(interaction, view):
    user_id, name = interaction.user.id, view.name
    drink = name in DRINKS
    article, how = (DRINKS if drink else FOODS)[name]
    text = (f"you {'drank' if drink else 'ate'} {article} {label(name)}, "
            f"it {how}.")
    if article == "some":
        text = text.replace("it were", "they were")
    with db:
        take(user_id, name, 1)
        if name in SEARCH_EFFECTS:
            set_effect(user_id, "drink" if drink else "food", name,
                       SEARCH_EFFECTS[name])
        elif name in ("lemon", "lime"):
            db.execute("UPDATE searches SET last_search = last_search - 600 "
                       "WHERE user_id = ?", (user_id,))
        elif name in ("birthday cake", "hot beverage"):
            clear_cooldowns(user_id, search=True)
        elif name == "steaming bowl":
            clear_cooldowns(user_id, others=True)
        elif name == "chocolate bar":
            db.execute("DELETE FROM magnet WHERE user_id = ?", (user_id,))
            set_effect(user_id, "magnet", name, 1)
        elif name == "champagne":
            for _ in range(10):
                give(user_id, "bubbles")
    if name == "champagne":
        text += f"\n\nyou got {label('bubbles')} x10{bonus(user_id)}"
    elif name == "fortune cookie":
        text += f"\n\n🥠: {random.choice(FORTUNES)}"
    elif name in TEXT and name not in SHARES:
        text += f"\n\n{TEXT[name]}"
    await show(interaction, view, text)


class ShareView(ui.LayoutView):
    def __init__(self, host, name):
        super().__init__(timeout=300)
        self.host, self.name = host, name
        self.joined, self.message = [], None
        self.button = ui.Button(label="join", style=discord.ButtonStyle.secondary)
        self.button.callback = self.join
        self.draw()

    def draw(self):
        self.clear_items()
        text = (f"{self.host.mention} wants to share {label(self.name)}\n"
                f"-# {TEXT[self.name]}")
        if self.joined:
            text += "\njoined: " + ", ".join(f"<@{u}>" for u in self.joined)
        self.add_item(ui.Container(
            ui.TextDisplay(text), ui.Separator(), ui.ActionRow(self.button),
            accent_colour=YELLOW_CARD))

    def reward(self, user_id):
        if self.name == "clinking glasses":
            set_effect(user_id, "drink", self.name, 1)
        elif self.name == "clinking beer mugs":
            clear_cooldowns(user_id, search=True)
        else:
            clear_cooldowns(user_id, search=True, others=True)

    async def join(self, interaction):
        user = interaction.user
        error = None
        if user.id == self.host.id or user.id in self.joined:
            error = "you're already in."
        elif len(self.joined) >= SHARES[self.name]:
            error = "there's none left."
        elif not self.joined and owned(self.host.id, self.name) < 1:
            error = "that drink is gone."
        if error:
            await interaction.response.send_message(error, ephemeral=True)
            return
        with db:
            if not self.joined:  # the first guest uses up the drink
                take(self.host.id, self.name, 1)
                self.reward(self.host.id)
            self.reward(user.id)
        self.joined.append(user.id)
        self.button.disabled = len(self.joined) >= SHARES[self.name]
        self.draw()
        await interaction.response.edit_message(
            view=self, allowed_mentions=discord.AllowedMentions.none())

    async def on_timeout(self):
        self.button.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


async def share(interaction, view):
    sharing = ShareView(interaction.user, view.name)
    await interaction.response.send_message(
        view=sharing, allowed_mentions=discord.AllowedMentions.none())
    sharing.message = await interaction.original_response()