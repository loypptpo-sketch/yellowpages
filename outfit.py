"""clothing slots and what each boost does. no database code in here."""
import random

from itemdata import items

SLOTS = ["head", "torso", "legs", "feet"]
WEARABLE = {
    "head": ["glasses", "sunglasses", "goggles", "diving mask", "crown",
             "sun hat", "top hat", "graduation cap", "cap", "military helmet",
             "rescue helmet"],
    "torso": ["t-shirt", "blouse", "coat", "lab coat", "safety vest",
              "necktie", "scarf", "running shirt", "martial arts uniform"],
    "legs": ["jeans", "shorts", "briefs"],
    "feet": ["socks", "sandals", "dress shoe", "running shoe", "hiking boot",
             "flat shoe", "high heel", "heeled sandal", "ballet shoes", "boot",
             "ice skate"],
}
FULL_BODY = ["dress", "kimono", "sari", "one-piece swimsuit", "bikini"]

# item -> the slots it fills
CLOTHES = {name: [slot] for slot, names in WEARABLE.items() for name in names}
CLOTHES.update({name: ["torso", "legs"] for name in FULL_BODY})

BOOSTS = {
    "sunglasses": "red, orange and yellow finds are doubled.",
    "crown": "searches have a 50% chance of an extra item.",
    "sun hat": "red, orange and yellow finds cut 10 minutes off your search cooldown.",
    "cap": "all cooldowns except search are 30 minutes shorter.",
    "running shirt": "your leg and feet boosts are doubled.",
    "lab coat": "your head boost is doubled.",
    "safety vest": "your magnet recharges 30 minutes sooner.",
    "jeans": "your search cooldown is 20% shorter.",
    "briefs": "each item you search up has a 25% chance to be doubled.",
    "socks": "each item you search up has a 25% chance to be doubled.",
    "sandals": "your search cooldown is 10 minutes shorter.",
    "hiking boot": "searches have a 10% chance of 3 extra items.",
    "t-shirt": "green finds have a 25% chance to double.",
    "blouse": "green and purple finds have a 25% chance to double.",
    "scarf": "food effects last one extra search.",
    "running shoe": "your search cooldown is 15 minutes shorter.",
    "kimono": "your seedlings grow 15 extra flowers.",
    "high heel": "get 2 extra items whenever you gain items without searching.",
}
WARM = ("red", "orange", "yellow")


def strength(worn: dict, name: str) -> int:
    """how strong a boost is: yours plus the teddy bear's."""
    total = 0
    for slot, item in worn.items():
        if item != name or (slot in ("torso", "teddy_torso")
                            and worn.get(slot.replace("torso", "legs")) == name):
            continue  # a full body item only counts once
        prefix = "teddy_" if slot.startswith("teddy_") else ""
        place = slot.removeprefix("teddy_")
        coat = worn.get(prefix + "torso")
        doubled = (place == "head" and coat == "lab coat") or (
            place in ("legs", "feet") and coat == "running shirt")
        total += 2 if doubled else 1
    return total


def fully_clothed(worn: dict) -> bool:
    return all(slot in worn for slot in SLOTS)


def roll_search(worn: dict, first: str, seconds: int, pool: list = None):
    """return (every item found, seconds to take off the search cooldown)."""
    pool = pool or list(items)
    found = [first]
    if fully_clothed(worn):
        found.append(random.choice(pool))
    if random.random() < 0.5 * strength(worn, "crown"):
        found.append(random.choice(pool))
    if random.random() < 0.1 * strength(worn, "hiking boot"):
        found += random.choices(pool, k=3)

    copies = []
    for name in found:
        if items[name]["color"] in WARM:
            copies += [name] * strength(worn, "sunglasses")
        for clothing, colors in [("t-shirt", ("green",)),
                                 ("blouse", ("green", "purple"))]:
            if (items[name]["color"] in colors
                    and random.random() < 0.25 * strength(worn, clothing)):
                copies.append(name)
        for clothing in ("briefs", "socks"):
            if random.random() < 0.25 * strength(worn, clothing):
                copies.append(name)

    cut = int(seconds * 0.2 * strength(worn, "jeans"))
    cut += 600 * strength(worn, "sandals")
    cut += 900 * strength(worn, "running shoe")
    if any(items[name]["color"] in WARM for name in found):
        cut += 600 * strength(worn, "sun hat")
    return found + copies, min(cut, seconds)


def cooldown_cut(worn: dict, special: str) -> int:
    """seconds off the magnet or printer cooldown."""
    cut = 1800 * strength(worn, "cap")
    if special == "magnet":
        cut += 1800 * strength(worn, "safety vest")
    return cut


def extra_items(worn: dict) -> list:
    """high heel bonus for items gained without searching."""
    return random.choices(list(items), k=2 * strength(worn, "high heel"))