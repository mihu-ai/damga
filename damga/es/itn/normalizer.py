from __future__ import annotations

import pathlib
import re
from typing import Iterable, Sequence

from ...core.categories import resolve_categories
from ...core.engine import Engine
from ...core.tokens import NormalizationResult
from ...core.variants import reject_variants
from ..lexicon import CASING, DIGITS, HUNDREDS, TEENS, TIES, TWENTIES, reattach

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
LEXICON = ROOT / "lexicon.py"
NUMBERS = ROOT / "numbers.py"

# Accentless spellings of number words → the accented forms the grammars expect.
_ACCENTS = {"dieciseis": "dieciséis", "veintidos": "veintidós", "veintitres": "veintitrés", "veintiseis": "veintiséis",
            "veintiun": "veintiún", "millon": "millón", "billon": "billón", "decimo": "décimo"}
_ACCENT = re.compile(r"\b(" + "|".join(_ACCENTS) + r")\b")


def restore_accents(text: str) -> str:
    return _ACCENT.sub(lambda m: _ACCENTS[m.group(1)], text)


_ONES = {int(d): w for w, d in DIGITS}
_SMALL = {int(d): w for w, d in TEENS + TWENTIES}
_TIES = {int(d) * 10: w for w, d in TIES}
_HUNDREDS = {int(d) * 100: w for w, d in HUNDREDS}


def say_below_thousand(n: int, apocope: bool = False) -> str:
    """1..999 in words; ``apocope`` for the form before mil/millones (veintiún, treinta y un, ciento un)."""
    if n >= 100:
        if n == 100:
            return "cien"
        head, rest = divmod(n, 100)
        return _HUNDREDS[head * 100] + (" " + say_below_thousand(rest, apocope) if rest else "")
    if n >= 30:
        tens, unit = divmod(n, 10)
        return _TIES[tens * 10] + (" y " + say_below_thousand(unit, apocope) if unit else "")
    if n == 1 and apocope:
        return "un"
    if n == 21 and apocope:
        return "veintiún"
    return _ONES.get(n) or _SMALL[n]


# Recognizers write a number half in digits: "12 mil quinientos", "3 millones doscientos mil", "12 mil 500".  The
# digits next to mil/millón(es) are spelled out so the cardinal grammar reads the whole number ("12.500").  A bare
# "3 millones" / "1 millón" stays as written; digits glued to other digits or separators are left alone.
_NUMBER_WORDS = ("cero|uno|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|quince|"
                 "dieci\\w+|veinte|veinti\\w+|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa|cien|ciento|"
                 "\\w+cientos|\\w+cientas|mil|millón|millones")
_DIGITS_SCALE = re.compile(r"(?<![\d.,:/-])\b(\d{1,3}) (mil|millón|millones)\b(?=( (?:" + _NUMBER_WORDS
                           + r"|\d{1,3})\b(?![.,:/]\d))?)")
_SCALE_DIGITS = re.compile(r"\b(mil|millón|millones) (\d{1,3})\b(?![\d.,:/-]?\d)")


def spell_mixed_numbers(text: str) -> str:
    def scale(m: re.Match) -> str:
        n, word, more = int(m.group(1)), m.group(2), m.group(3)
        if n == 0 or (word != "mil" and not more) or (n == 1) != (word == "millón") or (word == "mil" and n == 1):
            return m.group(0)
        return say_below_thousand(n, apocope=True) + " " + word

    if not any(c.isdigit() for c in text) or "mil" not in text:
        return text
    text = _DIGITS_SCALE.sub(scale, text)
    return _SCALE_DIGITS.sub(lambda m: m.group(1) + " " + say_below_thousand(int(m.group(2)))
                             if int(m.group(2)) else m.group(0), text)


def _prepare(text: str) -> str:
    return spell_mixed_numbers(restore_accents(text))


def _reader(cats, custom_vocab, group):
    from .readers.sentence import SentenceReader
    return SentenceReader(cats, custom_vocab=custom_vocab, group=group).fst


def _writer(cats):
    from .writers.sentence import SentenceWriter
    return SentenceWriter(cats).fst


class InverseNormalizer:
    """Spanish inverse text normalization (spoken → written): ``veinticinco mil`` → ``25.000``, ``cinco coma cuatro
    por ciento`` → ``5,4 %``.  Lone numbers up to ten stay words."""

    def __init__(
        self,
        categories: Sequence[str] | None = None,
        strict: bool = False,
        custom_vocab: dict[str, str] | None = None,
        cache_dir: str | pathlib.Path | None = None,
        use_cache: bool = True,
        group_thousands: bool = True,
        preserve_case: bool = True,
        diagnostics: bool = False,
        backend: str = "auto",
        variants: bool = False,
        deterministic: bool | None = None,
    ):
        from .categories import ALL_CATEGORIES

        reject_variants(variants, deterministic)
        cats = resolve_categories(categories, ALL_CATEGORIES)
        if strict:
            cats = tuple(c for c in cats if c not in ("cardinal", "ordinal", "decimal"))
        self.categories = cats
        self.custom_vocab = dict(custom_vocab or {})
        self.engine = Engine(
            mode="itn",
            build_reader=lambda: _reader(cats, self.custom_vocab, group_thousands),
            build_writer=lambda: _writer(cats),
            source_dirs=[HERE, ROOT.parent / "core", LEXICON, NUMBERS],
            config_key=f"lang=es|cats={','.join(sorted(cats))}|group={group_thousands}",
            cache_dir=pathlib.Path(cache_dir) if cache_dir else None,
            use_cache=use_cache,
            lowercase=True,
            preserve_case=preserve_case,
            diagnostics=diagnostics,
            pre_hook=_prepare,
            compiled_dir=HERE / "compiled",
            default_config=(cats == ALL_CATEGORIES and group_thousands),
            backend=backend,
            custom_vocab=self.custom_vocab,
            casing=CASING,
        )

    def normalize(self, text: str) -> str:
        return self.normalize_with_details(text).text

    def normalize_with_details(self, text: str) -> NormalizationResult:
        result = self.engine.normalize(text)
        result.text = reattach(result.text)
        return result

    def normalize_batch(self, texts: Iterable[str]) -> list[str]:
        return [self.normalize(t) for t in texts]
