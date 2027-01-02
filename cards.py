"""two player games, against the bot or another person."""
import random

import discord
from discord import ui

try:
    import chess
except ImportError:  # pip install chess
    chess = None

RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
SUITS = ["♠️", "♥️", "♦️", "♣️"]


def deck():
    cards = [(r, s) for r in RANKS for s in SUITS]
    random.shuffle(cards)
    return cards


def show_cards(cards):
    return "  ".join(r + s for r, s in cards) or "no cards"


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
            return "both players, make your choice."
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
        for p, name in enumerate(self.names):
            cards = self.hands[p]
            if p == self.bot and self.turn == 0 and not self.over:
                lines.append(f"{name}: {show_cards(cards[:1])}  🂠")
            else:
                lines.append(f"{name}: {show_cards(cards)} "
                             f"({self.value(cards)})")
        return "\n".join(lines)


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
            f"{n}: {self.books[p]} books, {len(self.hands[p])} cards"
            for p, n in enumerate(self.names))
        return f"{scores}\ndeck: {len(self.deck)}\n{self.last}"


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
            return "\n".join(f"{n}: {self.hand(p)}"
                             for p, n in enumerate(self.names))
        return f"{self.names[self.turn]} is choosing cards to swap."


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
        counts = ", ".join(f"{n}: {len(self.hands[p])}"
                           for p, n in enumerate(self.names))
        return (f"top card: {show_cards(self.pile[-1:])}\nsuit: {self.suit}\n"
                f"cards left: {counts}\n{self.last}")


class Memory(Base):
    title, columns = "memory match", 4

    def __init__(self, names):
        super().__init__(names)
        self.tiles = ["🍎", "🍋", "🍇", "🍓", "⭐", "🎲", "🔔", "🎈"] * 2
        random.shuffle(self.tiles)
        self.found, self.up, self.miss = set(), [], []
        self.seen, self.score = set(), [0, 0]

    def actions(self, p):
        return [(str(n + 1), str(n)) for n in range(16)
                if n not in self.found and n not in self.up]

    def act(self, p, key):
        n = int(key)
        self.miss = []
        self.up.append(n)
        self.seen.add(n)
        if len(self.up) < 2:
            return
        a, b = self.up
        self.up = []
        if self.tiles[a] == self.tiles[b]:
            self.found |= {a, b}
            self.score[p] += 1
            if len(self.found) == 16:
                x, y = self.score
                self.win(None if x == y else 0 if x > y else 1)
        else:
            self.miss, self.turn = [a, b], 1 - p

    def bot_move(self, p):
        free = [int(k) for _, k in self.actions(p)]
        known = [n for n in free if n in self.seen]
        wanted = [self.tiles[n] for n in self.up]
        match = [n for n in known if self.tiles[n] in wanted]
        # it only remembers some of the time, so it can be beaten
        if match and random.random() < 0.6:
            self.act(p, str(match[0]))
        else:
            self.act(p, str(random.choice(free)))

    def public(self):
        shown = self.found | set(self.up) | set(self.miss)
        grid = "\n".join("".join(
            self.tiles[n] if n in shown else "⬛"
            for n in range(row, row + 4)) for row in range(0, 16, 4))
        score = ", ".join(f"{n}: {s}" for n, s in zip(self.names, self.score))
        return f"{grid}\n{score}"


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
        grid = str(self.board).split("\n")
        rows = "\n".join(f"{8 - n} {line}" for n, line in enumerate(grid))
        return (f"```\n{rows}\n  a b c d e f g h\n```"
                f"capitals are white.\n{self.last}")


GAMES = {"scissors": Rps, "spade suit": Blackjack, "heart suit": GoFish,
         "diamond suit": Poker, "club suit": Eights, "chess pawn": Chess,
         "framed picture": Memory}


def button(text, action, **kwargs):
    b = ui.Button(label=text, style=discord.ButtonStyle.secondary, **kwargs)
    b.callback = action
    return b


def controls(game, p, run):
    """buttons or a dropdown for whatever this player can do."""
    actions = game.actions(p)
    if game.columns:
        flips = dict((int(k), k) for _, k in actions)
        width = game.columns
        return [ui.ActionRow(*[
            button(str(n + 1), lambda i, k=str(n): run(i, k),
                   disabled=n not in flips)
            for n in range(row, row + width)])
            for row in range(0, width * width, width)]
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


class Table(ui.LayoutView):
    def __init__(self, cls, users):
        super().__init__(timeout=3600)
        self.ids = [u.id if u else None for u in users]
        self.game = cls([discord.utils.escape_markdown(u.display_name)
                         if u else "bot" for u in users])
        if None in self.ids and cls is Blackjack:
            self.game.bot = 1
        self.message = None
        self.draw()

    def draw(self):
        self.clear_items()
        game = self.game
        turn = ("" if game.hidden and not game.over else
                f"\n**{game.names[game.turn]}'s turn**")
        parts = [ui.TextDisplay(f"## {game.title}"), ui.Separator(),
                 ui.TextDisplay(game.public()
                                + (f"\n{game.over}" if game.over else turn))]
        if not game.over:
            parts.append(ui.Separator())
            if game.hidden:
                parts.append(ui.ActionRow(button("my hand", self.private)))
            else:
                parts += controls(game, game.turn, self.run)
        self.add_item(ui.Container(*parts, accent_colour=0xFFCC00))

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
        """a move made on the public message."""
        p = self.seat(interaction.user.id)
        if p is None or not self.game.can_act(p):
            await interaction.response.send_message(
                "it's not your turn", ephemeral=True)
        elif key == "move" and not typed:
            await interaction.response.send_modal(MoveModal(self.run))
        else:
            self.apply(p, key)
            await interaction.response.edit_message(view=self)

    def panel(self, p):
        view = ui.LayoutView(timeout=600)
        hand = self.game.hand(p)
        text = f"your hand:\n{hand}" if hand else "make your choice."
        view.add_item(ui.TextDisplay(text))
        if self.game.can_act(p):
            async def run(interaction, key):
                if not self.game.can_act(p):
                    return await interaction.response.defer()
                self.apply(p, key)
                await interaction.response.edit_message(view=self.panel(p))
                if self.message:
                    await self.message.edit(view=self)
            for row in controls(self.game, p, run):
                view.add_item(row)
        else:
            view.add_item(ui.TextDisplay("wait for your turn, then press "
                                         "my hand again."))
        return view

    async def private(self, interaction):
        p = self.seat(interaction.user.id)
        if p is None:
            await interaction.response.send_message(
                "you're not in this game", ephemeral=True)
        else:
            await interaction.response.send_message(
                view=self.panel(p), ephemeral=True)


async def start(interaction, users, cls):
    table = Table(cls, users)
    await interaction.response.send_message(view=table)
    sent = await interaction.original_response()
    # edit through the channel so it still works after 15 minutes
    table.message = interaction.channel.get_partial_message(sent.id)


class Invite(ui.LayoutView):
    def __init__(self, host, cls):
        super().__init__(timeout=600)
        self.host, self.cls, self.taken = host, cls, False
        self.add_item(ui.Container(
            ui.TextDisplay(f"press to play {cls.title} with {host.mention}"),
            ui.ActionRow(button("play", self.join)), accent_colour=0xFFCC00))

    async def join(self, interaction):
        if interaction.user.id == self.host.id or self.taken:
            return await interaction.response.send_message(
                "waiting for someone else" if not self.taken
                else "that game already started", ephemeral=True)
        self.taken = True
        await start(interaction, [self.host, interaction.user], self.cls)


async def use_game(interaction, view):
    cls = GAMES[view.name]
    if cls is Chess and chess is None:
        return await interaction.response.send_message(
            "chess needs: pip install chess", ephemeral=True)

    async def versus_bot(click):
        await start(click, [click.user, None], cls)

    async def versus_player(click):
        await click.response.send_message(
            view=Invite(click.user, cls),
            allowed_mentions=discord.AllowedMentions.none())

    view.build(f"who do you want to play {cls.title} with?", buttons=[
        button("bot", versus_bot), button("player", versus_player)])
    await interaction.response.edit_message(view=view)