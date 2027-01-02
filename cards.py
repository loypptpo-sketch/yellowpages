"""two player games, against the bot or another person."""
import random

import discord
from discord import ui

from specials import best_score, save_score

try:
    import chess
except ImportError:  # pip install chess
    chess = None

RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
SUITS = ["♠", "♥", "♦", "♣"]


def deck():
    cards = [(r, s) for r in RANKS for s in SUITS]
    random.shuffle(cards)
    return cards


def show_cards(cards):
    return " ".join(f"`{r}{s}`" for r, s in cards) or "no cards"


class Base:
    hidden = False  # does each player have a private hand?
    multi = False   # can several actions be picked at once?
    columns = 0     # buttons in a grid this wide

    def __init__(self, names):
        self.names, self.turn, self.over = names, 0, None

    def can_act(self, p):
        return self.over is None and self.turn == p

    def hand(self, p):
        return ""

    def tag(self, p):
        """a player's name, marked if it's their turn."""
        mark = "  ◀" if self.over is None and self.turn == p else ""
        return f"**{self.names[p]}**{mark}"

    def bot_move(self, p):
        self.act(p, random.choice(self.actions(p))[1])

    def win(self, p):
        self.over = "it's a tie." if p is None else f"**{self.names[p]} wins!**"


class Rps(Base):
    title, hidden = "rock paper scissors", True
    CHOICES = ["✊ rock", "✋ paper", "✌️ scissors"]

    def __init__(self, names):
        super().__init__(names)
        self.picks = [None, None]

    def can_act(self, p):
        return self.over is None and self.picks[p] is None

    def actions(self, p):
        return [(c, str(n)) for n, c in enumerate(self.CHOICES)]

    def act(self, p, key):
        self.picks[p] = int(key)
        if None not in self.picks:
            a, b = self.picks
            self.win(None if a == b else 0 if (a - b) % 3 == 1 else 1)

    def public(self):
        if not self.over:
            return f"**{self.names[0]}** vs **{self.names[1]}**\n-# make your choice"
        return "\n".join(f"{n}: {self.CHOICES[c]}"
                         for n, c in zip(self.names, self.picks))


class Blackjack(Base):
    title = "blackjack"

    def __init__(self, names):
        super().__init__(names)
        self.deck = deck()
        self.hands = [[self.deck.pop(), self.deck.pop()] for _ in range(2)]
        self.bot = None

    @staticmethod
    def value(cards):
        total = sum(1 if r == "A" else 10 if r in "JQK" else int(r)
                    for r, _ in cards)
        if any(r == "A" for r, _ in cards) and total <= 11:
            total += 10
        return total

    def actions(self, p):
        return [("hit", "hit"), ("stand", "stand")]

    def act(self, p, key):
        if key == "hit":
            self.hands[p].append(self.deck.pop())
            if self.value(self.hands[p]) < 21:
                return
        if p == 0 and self.value(self.hands[0]) <= 21:
            self.turn = 1
            return
        a, b = (v if v <= 21 else 0 for v in map(self.value, self.hands))
        self.win(None if a == b else 0 if a > b else 1)

    def bot_move(self, p):
        self.act(p, "hit" if self.value(self.hands[p]) < 17 else "stand")

    def public(self):
        lines = []
        for p in (1, 0):  # the opponent sits at the top
            cards = self.hands[p]
            if p == self.bot and self.turn == 0 and not self.over:
                lines.append(f"{self.tag(p)}\n{show_cards(cards[:1])} `??`")
            else:
                lines.append(f"{self.tag(p)} ∙ {self.value(cards)}\n"
                             f"{show_cards(cards)}")
        return "\n\n".join(lines)


class GoFish(Base):
    title, hidden = "go fish", True

    def __init__(self, names):
        super().__init__(names)
        self.deck = deck()
        self.hands = [[self.deck.pop() for _ in range(7)] for _ in range(2)]
        self.books, self.last = [0, 0], "ask for a rank you hold."
        self.tidy()

    def tidy(self):
        for p, hand in enumerate(self.hands):
            for rank in RANKS:
                if sum(r == rank for r, _ in hand) == 4:
                    hand[:] = [c for c in hand if c[0] != rank]
                    self.books[p] += 1
            if not hand and self.deck:
                hand.append(self.deck.pop())
        if sum(self.books) == 13:
            a, b = self.books
            self.win(0 if a > b else 1)
        elif not self.hands[self.turn]:
            self.turn = 1 - self.turn

    def hand(self, p):
        return show_cards(sorted(self.hands[p],
                                 key=lambda c: RANKS.index(c[0])))

    def actions(self, p):
        ranks = {r for r, _ in self.hands[p]}
        return [(f"ask for {r}", r) for r in RANKS if r in ranks]

    def act(self, p, rank):
        other = 1 - p
        got = [c for c in self.hands[other] if c[0] == rank]
        if got:
            self.hands[other] = [c for c in self.hands[other] if c[0] != rank]
            self.hands[p] += got
            self.last = f"{self.names[p]} took {len(got)} x {rank}."
        else:
            card = self.deck.pop() if self.deck else None
            if card:
                self.hands[p].append(card)
            self.last = f"{self.names[p]} asked for {rank}. go fish!"
            if not card or card[0] != rank:
                self.turn = other
        self.tidy()

    def public(self):
        scores = "\n".join(
            f"{self.tag(p)} ∙ {self.books[p]} books ∙ "
            f"{len(self.hands[p])} cards" for p in range(2))
        return f"deck: {len(self.deck)}\n\n{scores}\n-# {self.last}"


class Poker(Base):
    title, hidden, multi = "five card draw", True, True

    def __init__(self, names):
        super().__init__(names)
        self.deck = deck()
        self.hands = [[self.deck.pop() for _ in range(5)] for _ in range(2)]

    def hand(self, p):
        return f"{show_cards(self.hands[p])}\n{self.rank(self.hands[p])[1]}"

    def actions(self, p):
        return [(f"swap {r}{s}", str(n))
                for n, (r, s) in enumerate(self.hands[p])]

    def act(self, p, key):
        for n in key.split(",") if key else []:
            self.hands[p][int(n)] = self.deck.pop()
        if p == 0:
            self.turn = 1
        else:
            a, b = (self.rank(h)[0] for h in self.hands)
            self.win(None if a == b else 0 if a > b else 1)

    def bot_move(self, p):
        ranks = [r for r, _ in self.hands[p]]
        if self.rank(self.hands[p])[0][0] >= 4:
            return self.act(p, "")
        self.act(p, ",".join(str(n) for n, r in enumerate(ranks)
                             if ranks.count(r) == 1 and r not in "AK"))

    @staticmethod
    def rank(hand):
        values = [14 if r == "A" else RANKS.index(r) + 1 for r, _ in hand]
        groups = sorted(((values.count(v), v) for v in set(values)),
                        reverse=True)
        shape = [g[0] for g in groups]
        order = [g[1] for g in groups]
        flush = len({s for _, s in hand}) == 1
        straight = len(groups) == 5 and max(values) - min(values) == 4
        if sorted(values) == [2, 3, 4, 5, 14]:
            straight, order = True, [5, 4, 3, 2, 1]
        if straight and flush:
            level, name = 8, "straight flush"
        elif shape[0] == 4:
            level, name = 7, "four of a kind"
        elif shape == [3, 2]:
            level, name = 6, "full house"
        elif flush:
            level, name = 5, "flush"
        elif straight:
            level, name = 4, "straight"
        elif shape[0] == 3:
            level, name = 3, "three of a kind"
        elif shape[:2] == [2, 2]:
            level, name = 2, "two pair"
        elif shape[0] == 2:
            level, name = 1, "a pair"
        else:
            level, name = 0, "high card"
        return (level, order), name

    def public(self):
        if self.over:
            return "\n\n".join(f"{self.tag(p)}\n{self.hand(p)}"
                               for p in range(2))
        return "\n".join(self.tag(p) for p in range(2)) + "\n-# swapping cards"


class Eights(Base):
    title, hidden = "crazy eights", True

    def __init__(self, names):
        super().__init__(names)
        self.deck = deck()
        self.hands = [[self.deck.pop() for _ in range(5)] for _ in range(2)]
        self.pile = [self.deck.pop()]
        self.suit, self.last = self.pile[0][1], "match the rank or suit."

    def hand(self, p):
        return show_cards(self.hands[p])

    def actions(self, p):
        moves = [("draw a card", "draw")]
        for n, (rank, suit) in enumerate(self.hands[p]):
            if rank == "8":
                moves += [(f"{rank}{suit} call {s}", f"{n}:{i}")
                          for i, s in enumerate(SUITS)]
            elif rank == self.pile[-1][0] or suit == self.suit:
                moves.append((f"play {rank}{suit}", f"{n}:-"))
        return moves[:25]

    def act(self, p, key):
        if key == "draw":
            if not self.deck:
                self.deck, self.pile = self.pile[:-1], self.pile[-1:]
                random.shuffle(self.deck)
            if self.deck:
                self.hands[p].append(self.deck.pop())
            self.last = f"{self.names[p]} drew a card."
        else:
            n, called = key.split(":")
            card = self.hands[p].pop(int(n))
            self.pile.append(card)
            self.suit = card[1] if called == "-" else SUITS[int(called)]
            self.last = f"{self.names[p]} played {card[0]}{card[1]}."
            if not self.hands[p]:
                return self.win(p)
        self.turn = 1 - p

    def bot_move(self, p):
        moves = self.actions(p)
        self.act(p, random.choice(moves[1:] or moves)[1])

    def public(self):
        counts = "\n".join(f"{self.tag(p)} ∙ {len(self.hands[p])} cards"
                           for p in range(2))
        return (f"top card {show_cards(self.pile[-1:])}  suit {self.suit}\n\n"
                f"{counts}\n-# {self.last}")


class Chess(Base):
    title = "chess"

    def __init__(self, names):
        super().__init__(names)
        self.board, self.last = chess.Board(), "white to start."

    def actions(self, p):
        return [("make a move", "move"), ("resign", "resign")]

    def act(self, p, key):
        if key == "resign":
            return self.win(1 - p)
        try:
            move = self.board.parse_san(key)
        except ValueError:
            try:
                move = self.board.parse_uci(key.lower())
            except ValueError:
                self.last = f"{key} isn't a legal move. try e4 or e2e4."
                return
        self.last = f"{self.names[p]} played {self.board.san(move)}."
        self.board.push(move)
        if self.board.is_game_over():
            self.win(p if self.board.is_checkmate() else None)
        else:
            self.turn = 1 - p

    def bot_move(self, p):
        def worth(move):
            self.board.push(move)
            mate = self.board.is_checkmate()
            self.board.pop()
            taken = self.board.piece_type_at(move.to_square) or 0
            return (mate, taken, random.random())
        self.act(p, max(self.board.legal_moves, key=worth).uci())

    def public(self):
        grid = self.board.unicode(empty_square="·", invert_color=True)
        rows = "\n".join(f"{8 - n} {line}"
                         for n, line in enumerate(grid.split("\n")))
        return (f"{self.tag(1)} ∙ black\n```\n{rows}\n  a b c d e f g h\n```\n"
                f"{self.tag(0)} ∙ white\n-# {self.last}")


class Squirt(Base):
    """russian roulette, with water."""
    title = "water roulette"

    def __init__(self, names):
        super().__init__(names)
        self.chambers, self.loaded = 0, random.randrange(6)
        self.last = "one of six chambers is full."

    def actions(self, p):
        return [("squirt yourself", "go")]

    def act(self, p, key):
        if self.chambers == self.loaded:
            self.last = f"💦 {self.names[p]} got soaked!"
            return self.win(1 - p)
        self.chambers += 1
        self.last = "*click...* still dry."
        self.turn = 1 - p

    def public(self):
        return (f"{self.tag(0)} vs {self.tag(1)}\n{self.last}\n"
                f"-# chambers tried: {self.chambers}/6")


GAMES = {"water pistol": Squirt, "scissors": Rps, "spade suit": Blackjack, "heart suit": GoFish,
         "diamond suit": Poker, "club suit": Eights, "chess pawn": Chess}


def button(text, action, **kwargs):
    kwargs.setdefault("style", discord.ButtonStyle.secondary)
    b = ui.Button(label=text, **kwargs)
    b.callback = action
    return b


async def nope(interaction, message):
    await interaction.response.send_message(message, ephemeral=True)


def controls(game, p, run):
    """buttons or a dropdown for whatever this player can do."""
    actions = game.actions(p)
    if len(actions) <= 5 and not game.multi:
        return [ui.ActionRow(*[
            button(text, lambda i, k=key: run(i, k)) for text, key in actions])]
    select = ui.Select(
        options=[discord.SelectOption(label=t, value=k) for t, k in actions],
        min_values=1, max_values=len(actions) if game.multi else 1,
        placeholder="choose")
    select.callback = lambda i: run(i, ",".join(select.values))
    rows = [ui.ActionRow(select)]
    if game.multi:
        rows.append(ui.ActionRow(button("keep all", lambda i: run(i, ""))))
    return rows


class MoveModal(ui.Modal, title="your move"):
    move = ui.Label(text="for example e4, Nf3 or e2e4",
                    component=ui.TextInput(max_length=8))

    def __init__(self, run):
        super().__init__()
        self.run = run

    async def on_submit(self, interaction):
        await self.run(interaction, self.move.component.value.strip(),
                       typed=True)


class Match:
    """one game, drawn on the owner's item card."""

    def __init__(self, view, cls, users, card):
        self.view, self.cls, self.users, self.card = view, cls, users, card
        self.ids = [u.id if u else None for u in users]
        bot_name = "dealer" if cls is Blackjack else "bot"
        self.game = cls([discord.utils.escape_markdown(u.display_name)
                         if u else bot_name for u in users])
        if None in self.ids and cls is Blackjack:
            self.game.bot = 1
        self.dead = False  # set when a rematch replaces this game
        view.guests = {i for i in self.ids if i}

    def draw(self):
        game = self.game
        body = f"-# {game.title}\n{game.public()}"
        if game.over:
            body += f"\n\n{game.over}"
            rows = [ui.ActionRow(button("rematch", self.rematch))]
        elif game.hidden:
            rows = [ui.ActionRow(button("my hand", self.private))]
        else:
            rows = controls(game, game.turn, self.run)
        self.view.build(body, rows=rows)

    def seat(self, user_id):
        return self.ids.index(user_id) if user_id in self.ids else None

    def apply(self, p, key):
        self.game.act(p, key)
        if None in self.ids:
            bot = self.ids.index(None)
            while self.game.can_act(bot):
                self.game.bot_move(bot)
        self.draw()

    async def run(self, interaction, key, typed=False):
        p = self.seat(interaction.user.id)
        if self.dead or p is None or not self.game.can_act(p):
            await nope(interaction, "it's not your turn")
        elif key == "move" and not typed:
            await interaction.response.send_modal(MoveModal(self.run))
        else:
            self.apply(p, key)
            await interaction.response.edit_message(view=self.view)

    async def rematch(self, interaction):
        if self.seat(interaction.user.id) is None or self.dead:
            return await nope(interaction, "you weren't in this game")
        self.dead = True
        again = Match(self.view, self.cls, self.users, self.card)
        again.draw()
        await interaction.response.edit_message(view=self.view)

    def panel(self, p):
        """the private hand, which only its owner can see."""
        view = ui.LayoutView(timeout=600)
        hand = self.game.hand(p)
        view.add_item(ui.TextDisplay(
            f"**your hand**\n{hand}" if hand else "**make your choice**"))
        if self.game.can_act(p) and not self.dead:
            async def run(interaction, key):
                if self.dead or not self.game.can_act(p):
                    return await interaction.response.defer()
                self.apply(p, key)
                await interaction.response.edit_message(view=self.panel(p))
                try:
                    await self.card.edit(view=self.view)
                except discord.HTTPException:
                    pass
            view.add_item(ui.Separator())
            for row in controls(self.game, p, run):
                view.add_item(row)
        else:
            view.add_item(ui.TextDisplay(
                "-# wait for your turn, then press my hand again."))
        return view

    async def private(self, interaction):
        p = self.seat(interaction.user.id)
        if p is None:
            await nope(interaction, "you're not in this game")
        else:
            await interaction.response.send_message(
                view=self.panel(p), ephemeral=True)


def memory_best(user_id):
    best = best_score(user_id, "framed picture")  # stored as a negative
    return f"`best: {f'{-best} moves' if best else 'none yet'}`"


async def play_memory(interaction, view):
    user_id = interaction.user.id
    tiles = ["🍎", "🍋", "🍇", "🍓", "⭐", "🎲", "🔔", "🎈"] * 2
    random.shuffle(tiles)
    found, up, moves = set(), [], 0

    def draw():
        done = len(found) == 16
        head = "**solved!**" if done else f"pairs: {len(found) // 2}/8"
        rows = [ui.ActionRow(*[
            button(None, lambda i, n=n: flip(i, n),
                   emoji=tiles[n] if n in found or n in up else "❔",
                   style=discord.ButtonStyle.success if n in found
                   else discord.ButtonStyle.secondary,
                   disabled=n in found)
            for n in range(start, start + 4)]) for start in range(0, 16, 4)]
        if done:
            rows.append(ui.ActionRow(button(
                "play again", lambda i: play_memory(i, view))))
        view.build(f"-# memory match\n{head} ∙ moves: {moves}\n"
                   f"{memory_best(user_id)}", rows=rows)

    async def flip(click, n):
        nonlocal moves
        if len(up) == 2:  # hide the last miss
            up.clear()
        if n in found or n in up:
            return await click.response.defer()
        up.append(n)
        if len(up) == 2:
            moves += 1
            if tiles[up[0]] == tiles[up[1]]:
                found.update(up)
                up.clear()
                if len(found) == 16:
                    save_score(user_id, "framed picture", -moves)
        draw()
        await click.response.edit_message(view=view)

    view.guests = set()
    draw()
    await interaction.response.edit_message(view=view)


async def use_game(interaction, view):
    cls, host = GAMES[view.name], interaction.user
    if cls is Chess and chess is None:
        return await nope(interaction, "chess needs: pip install chess")
    taken = False

    def choose():
        view.guests, view.open = set(), False
        view.build(f"-# {cls.title}\nwho do you want to play?", rows=[
            ui.ActionRow(button("bot", versus_bot),
                         button("player", versus_player))])

    async def begin(click, opponent):
        view.open = False
        match = Match(view, cls, [host, opponent], click.message)
        match.draw()
        await click.response.edit_message(view=view)

    async def versus_bot(click):
        await begin(click, None)

    async def versus_player(click):
        nonlocal taken
        taken, view.open = False, True  # anyone may press join
        name = discord.utils.escape_markdown(host.display_name)
        view.build(f"-# {cls.title}\n**{name}** is looking for an opponent",
                   rows=[ui.ActionRow(button("join", join),
                                      button("cancel", cancel))])
        await click.response.edit_message(view=view)

    async def join(click):
        nonlocal taken
        if click.user.id == host.id or taken:
            return await nope(click, "waiting for someone else")
        taken = True
        await begin(click, click.user)

    async def cancel(click):
        if click.user.id != host.id:
            return await nope(click, "only the host can cancel")
        choose()
        await click.response.edit_message(view=view)

    choose()
    await interaction.response.edit_message(view=view)