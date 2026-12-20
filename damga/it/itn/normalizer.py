from __future__ import annotations

import pathlib
import re
from typing import Iterable, Sequence

from ...core.categories import resolve_categories
from ...core.engine import Engine
from ...core.tokens import NormalizationResult
from ...core.variants import reject_variants
from ..lexicon import CASING, say_below_thousand

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
LEXICON = ROOT / "lexicon.py"
NUMBERS = ROOT / "numbers.py"

_ELIDED_GAP = re.compile(r"(?i)\b((?:l|dell|all|dall|nell|sull|un|quell|coll)') (?=[\w%])")

# Recognizers write a number half in digits or split a compound: "12 mila 500", "3 milioni 200 mila", "dodici mila
# cinquecento".  The pieces are spelled and glued the way Italian writes them ("dodicimila cinquecento") so the
# cardinal grammar reads the whole number ("12.500").  A bare "3 milioni" stays as written.
_BELOW_THOUSAND = sorted({say_below_thousand(n) for n in range(2, 1000)}, key=len, reverse=True)
_WORD_NUMBER = "(?:" + "|".join(_BELOW_THOUSAND) + ")"
_WORD_MILA = re.compile(r"\b(" + _WORD_NUMBER + r") mila\b")
_SCALES = "mila|milioni|milione|miliardi|miliardo"
_DIGITS_SCALE = re.compile(r"(?<![\d.,:/-])\b(\d{1,3}) (" + _SCALES + r")\b(?=( (?:\d{1,3}\b(?![.,:/]\d)|"
                           + _WORD_NUMBER + r"|cento|mille|e\b))?)")
_SCALE_DIGITS = re.compile(r"\b(" + _WORD_NUMBER + r"mila(?: e)?|(?:un|" + _WORD_NUMBER + r") (?:milioni|milione|miliardi|"
                           r"miliardo)) (\d{1,3})( mila)?\b(?![\d.,:/-]?\d)")


def spell_mixed_numbers(text: str) -> str:
    def scale(m: re.Match) -> str:
        n, word, more = int(m.group(1)), m.group(2), m.group(3)
        if word == "mila":
            return say_below_thousand(n) + "mila" if n > 1 else m.group(0)
        if not more or (n == 1) != word.endswith("e" if word == "milione" else "o"):
            return m.group(0)
        return ("un" if n == 1 else say_below_thousand(n)) + " " + word

    def tail(m: re.Match) -> str:
        n = int(m.group(2))
        if not n or (m.group(3) and n == 1):
            return m.group(0)
        return m.group(1) + " " + say_below_thousand(n) + ("mila" if m.group(3) else "")

    if "mil" not in text:
        return text
    text = _WORD_MILA.sub(r"\1mila", text)
    if not any(c.isdigit() for c in text):
        return text
    text = _DIGITS_SCALE.sub(scale, text)
    return _SCALE_DIGITS.sub(tail, text)


def _reader(cats, custom_vocab):
    from .readers.sentence import SentenceReader
    return SentenceReader(cats, custom_vocab=custom_vocab).fst


def _writer(cats):
    from ...en.itn.writers.sentence import SentenceWriter
    return SentenceWriter(cats).fst


class InverseNormalizer:
    """Italian inverse text normalization (spoken → written): ``duemilasedici`` → ``2016``, ``dieci percento`` →
    ``10%``.  Lone numbers below ten stay words."""

    def __init__(
        self,
        categories: Sequence[str] | None = None,
        strict: bool = False,
        custom_vocab: dict[str, str] | None = None,
        cache_dir: str | pathlib.Path | None = None,
        use_cache: bool = True,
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
            build_reader=lambda: _reader(cats, self.custom_vocab),
            build_writer=lambda: _writer(cats),
            source_dirs=[HERE, ROOT.parent / "core", LEXICON, NUMBERS],
            config_key=f"lang=it|cats={','.join(sorted(cats))}",
            cache_dir=pathlib.Path(cache_dir) if cache_dir else None,
            use_cache=use_cache,
            lowercase=True,
            preserve_case=preserve_case,
            diagnostics=diagnostics,
            pre_hook=spell_mixed_numbers,
            compiled_dir=HERE / "compiled",
            default_config=(cats == ALL_CATEGORIES),
            backend=backend,
            custom_vocab=self.custom_vocab,
            casing=CASING,
        )

    def normalize(self, text: str) -> str:
        return self.normalize_with_details(text).text

    def normalize_with_details(self, text: str) -> NormalizationResult:
        result = self.engine.normalize(text)
        result.text = _ELIDED_GAP.sub(r"\1", result.text)
        return result

    def normalize_batch(self, texts: Iterable[str]) -> list[str]:
        return [self.normalize(t) for t in texts]
