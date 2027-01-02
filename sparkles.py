"""if you turn sparkles on, the bot's messages to you get ✨ at both ends."""
import functools
import random
import re
import sqlite3
from pathlib import Path

import discord
from discord import ui

db = sqlite3.connect(Path(__file__).parent / "yellowpages.db")
with db:
    db.execute("CREATE TABLE IF NOT EXISTS sparkle_users "
               "(user_id INTEGER PRIMARY KEY)")


def is_on(user_id: int) -> bool:
    return db.execute("SELECT 1 FROM sparkle_users WHERE user_id = ?",
                      (user_id,)).fetchone() is not None


def toggle(user_id: int) -> bool:
    turn_on = not is_on(user_id)
    with db:
        if turn_on:
            db.execute("INSERT INTO sparkle_users VALUES (?)", (user_id,))
        else:
            db.execute("DELETE FROM sparkle_users WHERE user_id = ?",
                       (user_id,))
    return turn_on


with db:
    db.execute("CREATE TABLE IF NOT EXISTS scramble "
               "(user_id INTEGER PRIMARY KEY, left INTEGER)")


def scramble_next(user_id: int, messages: int):
    with db:
        db.execute("INSERT OR REPLACE INTO scramble VALUES (?, ?)",
                   (user_id, messages))


def jumble(text: str) -> str:
    """shuffle the middle of each word, leaving mentions and times alone."""
    def mix(match):
        word = match.group()
        if word.startswith("<"):
            return word
        middle = list(word[1:-1])
        random.shuffle(middle)
        return word[0] + "".join(middle) + word[-1]
    return re.sub(r"<[^>]*>|[A-Za-z]{4,}", mix, text)


def maybe_scramble(user_id: int, content, view):
    """use up one scrambled message, if any are left."""
    row = db.execute("SELECT left FROM scramble WHERE user_id = ?",
                     (user_id,)).fetchone()
    if not row:
        return content
    with db:
        if row[0] <= 1:
            db.execute("DELETE FROM scramble WHERE user_id = ?", (user_id,))
        else:
            db.execute("UPDATE scramble SET left = left - 1 WHERE user_id = ?",
                       (user_id,))
    if isinstance(view, ui.LayoutView):
        for child in view.walk_children():
            if isinstance(child, ui.TextDisplay):
                child.content = jumble(child.content)
    return jumble(content) if content else content


def recipient(target) -> int:
    """who a message is for: a slash command, a ?command or a dm."""
    if isinstance(target, discord.InteractionResponse):
        return target._parent.user.id
    if isinstance(target, discord.Interaction):
        return target.user.id
    author = getattr(target, "author", None)  # ?commands
    return author.id if author else target.id


# the added ones carry an invisible tag, so real ✨ emojis are left alone
ADDED = "✨\u200b"


def strip(text: str) -> str:
    return text.replace(f"{ADDED} ", "").replace(f" {ADDED}", "")


def add_start(text: str) -> str:
    # go after "# " so headings stay headings
    mark = re.match(r"(#{1,3} |-# )?", text).group()
    return f"{mark}{ADDED} {text[len(mark):]}"


def decorate(content, view, user_id):
    on = is_on(user_id)
    if content and on:
        content = f"{add_start(strip(content))} {ADDED}"
    if isinstance(view, ui.LayoutView):
        texts = [c for c in view.walk_children() if isinstance(c, ui.TextDisplay)]
        for text in texts:
            text.content = strip(text.content)
        if texts and on:
            texts[0].content = add_start(texts[0].content)
            texts[-1].content += f" {ADDED}"
    return content


def patch(cls, method: str):
    original = getattr(cls, method)

    @functools.wraps(original)
    async def wrapper(self, *args, **kwargs):
        if args:  # message text passed without content=
            args = (decorate(args[0], kwargs.get("view"), recipient(self)),
                    *args[1:])
        else:
            content = decorate(kwargs.get("content"), kwargs.get("view"),
                               recipient(self))
            if content is not None:
                kwargs["content"] = content
        if method in ("send_message", "send"):  # new messages, not edits
            text = args[0] if args else kwargs.get("content")
            text = maybe_scramble(recipient(self), text, kwargs.get("view"))
            if args:
                args = (text, *args[1:])
            elif text is not None:
                kwargs["content"] = text
        return await original(self, *args, **kwargs)

    setattr(cls, method, wrapper)


patch(discord.InteractionResponse, "send_message")
patch(discord.InteractionResponse, "edit_message")
patch(discord.Interaction, "edit_original_response")
patch(discord.abc.Messageable, "send")  # ?add replies and alarm dms