"""Synthetic ledger windows for socket-denied tests."""

from collections import defaultdict
from dataclasses import replace
from decimal import Decimal as D
from threading import Lock

from settlement import Attribution, Movement, Observation, Position


class Ledger:
    def __init__(self, clock, opening):
        self.clock, self.opening = clock, opening
        self.movements = []
        self.lock = Lock()

    def move(self, resource, available, held=D(0), *, action=None, reference="external-record"):
        with self.lock:
            self.movements.append(Movement(resource, len(self.movements) + 1, available, held, reference, action))

    def apply(self, venue, identity, actual):
        changes = defaultdict(D)
        for key, delta in actual.deltas:
            changes[key] += delta
        for key, delta in changes.items():
            if delta:
                self.move(key, delta, action=(venue, identity), reference=actual.venue_id)

    def observe(self, resources):
        funds = self.opening(resources)
        with self.lock:
            positions = {}
            for key, amount in funds.items():
                available, held = (amount, D(0)) if isinstance(amount, D) else amount
                for move in self.movements:
                    if move.resource == key:
                        available += move.available
                        held += move.held
                positions[key] = Position(available, held, len(self.movements))
        now = self.clock()
        return Observation(positions, now, now + 5, "fixture-ledger", True)

    def attribute(self, trade, before, actions):
        after = self.observe(before.positions.keys())
        with self.lock:
            moves = tuple(replace(move, action=None) if move.action not in actions else move
                          for move in self.movements
                          if move.resource in before.positions
                          and before.positions[move.resource].cursor < move.cursor <= after.positions[move.resource].cursor)
        return Attribution(after, moves, True)
