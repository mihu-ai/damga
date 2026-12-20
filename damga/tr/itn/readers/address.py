from __future__ import annotations

import pynini
from pynini.lib import pynutil

from ....core.rules import DIGIT, Rule
from ...lexicon import LETTER_NAMES
from .cardinal import CardinalReader


class AddressReader(Rule):
    name = "address"
    kind = "read"

    def build(self, cardinal: CardinalReader, variants: bool = False):
        number = cardinal.graph_mixed @ (pynini.difference(DIGIT, "0") + pynini.closure(DIGIT, 0, 4))
        osp = pynutil.delete(pynini.closure(" ", 0, 1))
        colon = pynutil.delete(pynini.closure(pynini.union(":", ".", ","), 0, 1))

        # a case ending on the house number, as TN reads ``No: 17'de`` (*numara on yedide*): ``No: 17'de``, not
        # ``No: 10 7'de``
        suffixed = CardinalReader.with_suffix(number, keep_apostrophe=True)

        def part(keywords, field, more=None, suffix=False):
            kw = pynutil.delete(pynini.union(*keywords)) + colon + osp
            value = number if more is None else number + more
            if suffix:
                value = pynini.union(value, suffixed)
            return kw + pynutil.insert(f'{field}="') + value + pynutil.insert('"')

        # building / flat (``yüz iki bölü on beş`` → ``102/15``) or a door letter (``on üç be`` → ``13/B``), as TN
        # reads ``No:102/15`` and ``13/B``; only letter names that are not also common words
        letters = [(n, u) for u, n in LETTER_NAMES.items() if " " not in n and n not in ("de", "ne", "ve", "ye", "e", "o",
                                                                                         "i", "ı", "u", "ü", "ö", "me")]
        # after ``bölü`` every letter name is a door letter, as TN reads ``No: 97/D`` (*numara doksan yedi bölü de*)
        all_letters = pynini.string_map([(n, u) for u, n in LETTER_NAMES.items() if " " not in n])
        slash_letter = pynini.cross(" bölü ", "/") + all_letters
        door = pynini.union(pynini.cross(" bölü ", "/") + number, slash_letter,
                            pynini.cross(" ", "/") + pynini.string_map(letters))
        # "numara"/"numarası" is "No:" only after a street word (below); on its own it stays a word ("masa numarası
        # yirmi yedi" → "masa numarası 27"), only a spoken "no" is "No:".
        no = part(["no", "nu"], "no", pynini.closure(door, 0, 1), suffix=True)
        # a building number with a door letter is an address even without a street word: after ``bölü`` any letter
        # (``numara doksan yedi bölü de`` → ``No: 97/D``), without it only a name that is no common word
        # (``numara yüz ce`` → ``No: 100/C``)
        numara_door = part(["numara", "numarası"], "no",
                           pynini.union(slash_letter, pynini.cross(" ", "/") + pynini.string_map(letters)))

        street = pynini.union("caddesi", "cadde", "sokak", "sokağı", "sokağında", "mahallesi", "mahalle", "bulvarı", "bulvar",
                              "yolu", "apartmanı", "sitesi", "sokaktan", "caddesinde")
        street_no = (pynutil.insert('street="') + street + pynini.closure(pynini.accep(","), 0, 1) + pynutil.insert('" ')
                     + pynutil.delete(" ")
                     + pynutil.add_weight(part(["nokta", "na", "no", "nu", "numara", "numarası", "nokta,"], "no",
                                               pynini.closure(door, 0, 1), suffix=True), 0.2))
        daire = pynini.union(part(["daire", "dairesi"], "daire"), pynutil.add_weight(pynini.cross("daireydi", 'daire="7"'), 0.5))
        kat = part(["kat", "katı"], "kat")
        # a comma between the parts stays (``No: 34, Daire: 18``)
        sep = pynini.union(pynutil.delete(pynini.closure(" ", 1, 3)) + pynutil.insert(" "),
                           pynini.accep(",") + pynutil.delete(pynini.closure(pynini.union(" ", ","), 0, 2)) + pynutil.insert(" "))
        tail = pynini.closure(sep + pynini.union(daire, kat), 0, 2)
        # flat and floor on their own are an address only together ("kat dört, daire on altı"); a lone "daire on
        # dokuz" after "kapı numarası" stays a word
        graph = pynini.union(no + tail, numara_door + tail, street_no + tail, daire + sep + kat, kat + sep + daire)
        return self.wrap(graph.optimize())
