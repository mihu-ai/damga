from __future__ import annotations

import pathlib

import pynini
from pynini.lib import pynutil

from ....core.rules import DIGIT, Rule, drop_space
from .cardinal import CardinalReader
from .decimal import DecimalReader

DATA = pathlib.Path(__file__).resolve().parent.parent / "data" / "currency.tsv"

# A case ending on the minor unit moves to the currency symbol, in the symbol's own harmony
# (``yüz doksan dokuz lira doksan dokuz kuruşa`` → ``199,99 TL'ye``, ``beş dolar elli sentten`` → ``5,50 $'dan``).
MINOR_CASES = {
    "kuruş": {"a": "dat", "tan": "abl", "ta": "loc", "u": "acc", "un": "gen", "la": "ins"},
    "sent": {"e": "dat", "ten": "abl", "te": "loc", "i": "acc", "in": "gen", "le": "ins"},
    "peni": {"ye": "dat", "den": "abl", "de": "loc", "yi": "acc", "nin": "gen", "yle": "ins"},
}
SYMBOL_CASES = {
    "TL": {"dat": "ye", "abl": "den", "loc": "de", "acc": "yi", "gen": "nin", "ins": "yle"},
    "$": {"dat": "a", "abl": "dan", "loc": "da", "acc": "ı", "gen": "ın", "ins": "la"},
    "€": {"dat": "ya", "abl": "dan", "loc": "da", "acc": "yu", "gen": "nun", "ins": "yla"},
    "£": {"dat": "e", "abl": "den", "loc": "de", "acc": "i", "gen": "in", "ins": "le"},
}


def _minor_two_digits(cardinal: CardinalReader) -> pynini.Fst:
    return pynini.union(cardinal.two_digit, DIGIT + DIGIT, pynutil.insert("0") + pynini.difference(DIGIT, "0"))

class MoneyReader(Rule):
    name = "money"
    kind = "read"

    def build(self, cardinal: CardinalReader, decimal: DecimalReader, variants: bool = False):
        rows = []
        for line in DATA.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.split("\t")]
            rows.append((parts[0], parts[1], parts[2] if len(parts) > 2 else None))

        integer = pynutil.insert('integer="') + cardinal.graph_mixed + pynutil.insert('"')
        two = _minor_two_digits(cardinal)
        branches = []
        for spoken, symbol, minor in rows:
            cur = pynutil.insert(f' currency="{symbol}"')
            unit = pynutil.delete(spoken)

            branches.append(integer + drop_space + unit + cur)
            branches.append(decimal.graph + drop_space + unit + cur)

            branches.append(integer + pynutil.delete(" buçuk ") + unit + pynutil.insert(' fractional="50"') + cur)
            if minor:
                frac = pynutil.insert(' fractional="') + two + pynutil.insert('"')

                branches.append(integer + drop_space + unit + pynutil.delete(pynini.closure(",", 0, 1)) + drop_space + frac + pynutil.delete(" " + minor) + cur)
                cases = [(sfx, SYMBOL_CASES[symbol][case]) for sfx, case in MINOR_CASES.get(minor, {}).items()
                         if symbol in SYMBOL_CASES]
                if cases:
                    suffixed = pynini.union(*[pynini.cross(minor + sfx, f' currency="{symbol}\'{out}"') for sfx, out in cases])
                    branches.append(integer + drop_space + unit + pynutil.delete(pynini.closure(",", 0, 1)) + drop_space
                                    + frac + pynutil.delete(" ") + suffixed)

                branches.append(pynutil.insert('integer="0"') + frac + pynutil.delete(" " + minor) + cur)
        graph = pynini.union(*branches)
        self.graph = graph.optimize()
        return self.wrap(decimal.optional_minus + self.graph)
