from __future__ import annotations

import pathlib
import re
from typing import Iterable, Sequence

from ...core.categories import resolve_categories
from ...core.engine import Engine
from ...core.tokens import NormalizationResult
from ...core.unicode import tr_lower
from ...core.variants import reject_variants
from ..lexicon import LETTER_NAMES
from .repair import colloquial_times, repair_spelling

HERE = pathlib.Path(__file__).resolve().parent
CORE = HERE.parent.parent / "core"
LEXICON = HERE.parent / "lexicon.py"

# A four-digit amount before an inflected currency word keeps its thousands point, like one before ``TL``
# (``bin liradan fazla`` → ``1.000 liradan fazla``, ``beş bin dolarlık`` → ``5.000 dolarlık``).
_MONEY_FOUR = re.compile(r"(?<![\d.,])(\d)(\d{3})(?=(?:,\d+)? (?:[Tt]ürk )?(?:lira|dolar|euro|avro|sterlin|kuruş)\w*)")


def money_points(text: str) -> str:
    return _MONEY_FOUR.sub(r"\1.\2", text)


# After a street word "numara" is the house number (``atatürk caddesi numara on iki`` → ``Atatürk Caddesi No: 12``);
# elsewhere it stays a word (``masa numarası yirmi yedi`` → ``masa numarası 27``).  Spelling it "no" here lets the
# address grammar write ``No:`` while the place grammar still capitalises the street.
_STREET_NUMBER = re.compile(r"(?i)\b(caddesi|cadde|sokak|sokağı|bulvarı|bulvar|mahallesi|apartmanı|sitesi|yolu)"
                            r"(,?) (?:numara(?:sı)?\b;?|no;)")


# A recognizer may write the case ending of a date's month as a word of its own (``on iki Ekim de``, ``on beş ekim
# den``, ``bir ekim e kadar``): after a day number it is glued back behind an apostrophe (``Ekim'de``), only when it
# is an ending of that month; one heard with the wrong hard/soft consonant or vowel (``üç Ağustos da``, ``beş nisan
# ta``) becomes the month's own ending (``Ağustos'ta``, ``Nisan'da``).  Without a day (``Ekim de geldi``) ``de`` stays
# a conjunction.
_DAY_WORD = r"(?:(?:yirmi|otuz) (?:bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz)|on (?:bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz)|" \
            r"bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|yirmi|otuz|\d{1,2})"
_MONTH_NAMES = ("ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül", "ekim", "kasım", "aralık")
_SPLIT_MONTH_SUFFIX = re.compile(rf"(?i)(?<![\w'])({_DAY_WORD} )({'|'.join(_MONTH_NAMES)}) ([a-zçğıöşü]+)(?![\w'])")


def _month_endings(month: str) -> set[str]:
    last = [c for c in month if c in "aeıioöuü"][-1]
    a = "a" if last in "aıou" else "e"
    i = {"a": "ı", "ı": "ı", "o": "u", "u": "u", "e": "i", "i": "i", "ö": "ü", "ü": "ü"}[last]
    d = "t" if month[-1] in "çfhkpsşt" else "d"
    return {d + a, d + a + "n", d + a + "ki", a, i, i + "n", i + "nd" + a, i + "n" + a, i + "nd" + a + "n", "l" + a,
            i + "nd" + a + "ki"}


# An ending with its consonant hardness and vowel harmony taken out: ``ta``/``da``/``te``/``de`` are one ending.
_LOOSE = str.maketrans("teıuüo", "daiiii")
_MONTH_ENDINGS = {m: {e.translate(_LOOSE): e for e in _month_endings(m)} for m in _MONTH_NAMES}


_NUMBER_WORDS = {"sıfır", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz", "on", "yirmi", "otuz",
                 "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan", "yüz", "bin"}


def join_month_suffix(text: str) -> str:
    """``on iki Ekim de`` → ``on iki Ekim'de``, ``üç Ağustos da`` → ``üç Ağustos'ta``: a split-off case ending of a
    month after a day number, in the month's own harmony."""
    def one(m: re.Match) -> str:
        if tr_lower(m.group(3)) in _NUMBER_WORDS:
            return m.group(0)       # ``bir haziran on iki temmuz``: ``on`` is the next day, not the ending ``'ın``
        ending = _MONTH_ENDINGS[tr_lower(m.group(2))].get(m.group(3).translate(_LOOSE))
        if ending is None:
            return m.group(0)
        return f"{m.group(1)}{m.group(2)}'{ending}"
    return _SPLIT_MONTH_SUFFIX.sub(one, text)


# ``Türk lirası`` with a case ending after an amount is written ``TL`` like the bare word (``75 Türk lirasına`` →
# ``75 TL'ye``, ``Türk lirasından`` → ``TL'den``); a bare ``lira`` + ending keeps its word (``100 liraya``).
_TL_CASES = {"sı": "", "sına": "'ye", "sından": "'den", "sında": "'de", "sını": "'yi", "sıyla": "'yle",
             "sının": "'nin", "lık": "'lik"}
_TURK_LIRASI = re.compile(r"(\d) [Tt]ürk lira(" + "|".join(sorted(_TL_CASES, key=len, reverse=True))
                          + r")(?![\w'’])")


def turkish_lira_cases(text: str) -> str:
    if "ürk lira" not in text:
        return text
    return _TURK_LIRASI.sub(lambda m: f"{m.group(1)} TL{_TL_CASES[m.group(2)]}", text)


# A kuruş amount right after an inflected lira amount belongs to it (``iki bin dört yüz elli liraya otuz kuruş``); read
# alone it would become its own ``0,30 TL``.  It is written back as kuruş next to the lira word: ``2.450 liraya 30
# kuruş``.
_KURUS_CASES = {"ye": "a", "den": "tan", "de": "ta", "yi": "u", "nin": "un", "yle": "la"}
_LONE_KURUS = re.compile(r"(\d lira[a-zçğıöşü]+) 0,(\d\d) TL(?:'(ye|den|de|yi|nin|yle)\b)?")


def keep_kurus_after_lira(text: str) -> str:
    if "0," not in text:
        return text
    return _LONE_KURUS.sub(lambda m: f"{m.group(1)} {int(m.group(2))} kuruş{_KURUS_CASES.get(m.group(3) or '', '')}",
                           text)


# ``taksim`` between two parts of an address number is the slash, as ``bölü`` (``numara on iki taksim dört`` → ``No: 12/4``,
# ``iki yüz seksen dört taksim üç sokak`` → ``284/3 sokak``); only after a number: elsewhere (``Taksim Meydanı``,
# ``Üsküdar taksim İstanbul``) it stays a word.
_TAKSIM = re.compile(r"(?<![\w'’])(" + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True)) + r"|\d+) taksim (?=\w)")
_STREET_SLASH = re.compile(r"(?<![\w/])(\d+) [Bb]ölü (\d+)(?= (?:[Ss]oka|[Cc]add|[Bb]ulvar)\w*)")
# ``numara 12 bölü 4`` / ``numara 42 bölü bir a`` (after *taksim* became *bölü*): the building / flat number of an address
_UNITS = {"bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9}
_LETTER_OF_NAME = {n: u for u, n in LETTER_NAMES.items() if " " not in n}
_NUMBER_SLASH = re.compile(r"\b[Nn]umara(?:sı)? (\d+) [Bb]ölü (\d+|" + "|".join(_UNITS) + r")(?: (" +
                           "|".join(sorted(_LETTER_OF_NAME, key=len, reverse=True)) + r"))?(?![\w'’])")


def address_slashes(text: str) -> str:
    def one(m: re.Match) -> str:
        flat = m.group(2) if m.group(2).isdigit() else str(_UNITS[m.group(2)])
        return f"No: {m.group(1)}/{flat}" + (_LETTER_OF_NAME[m.group(3)] if m.group(3) else "")
    return _NUMBER_SLASH.sub(one, _STREET_SLASH.sub(r"\1/\2", text)) if "ölü " in text else text


def _reader(cats, custom_vocab):
    from .readers.sentence import SentenceReader
    return SentenceReader(cats, custom_vocab=custom_vocab).fst


def _writer(cats, **kw):
    from .writers.sentence import SentenceWriter
    return SentenceWriter(cats, **kw).fst

class InverseNormalizer:

    def __init__(
        self,
        categories: Sequence[str] | None = None,
        strict: bool = False,
        custom_vocab: dict[str, str] | None = None,
        cache_dir: str | pathlib.Path | None = None,
        use_cache: bool = True,
        group_thousands: bool = True,
        group_four_digits: bool | None = None,
        scale_words: bool = False,
        preserve_case: bool = True,
        diagnostics: bool = False,
        backend: str = "auto",
        repair_spelling: bool = True,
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
        self.repair_spelling = repair_spelling
        cfg = f"cats={','.join(sorted(cats))}|group={group_thousands}|four={group_four_digits}|scale={scale_words}"
        self.engine = Engine(
            mode="itn",
            build_reader=lambda: _reader(cats, self.custom_vocab),
            build_writer=lambda: _writer(cats, group_thousands=group_thousands, group_four_digits=group_four_digits,
                                               scale_words=scale_words),
            source_dirs=[HERE, CORE, LEXICON],
            config_key=cfg,
            cache_dir=pathlib.Path(cache_dir) if cache_dir else None,
            use_cache=use_cache,
            lowercase=True,
            preserve_case=preserve_case,
            diagnostics=diagnostics,
            compiled_dir=HERE / "compiled",
            default_config=(cats == ALL_CATEGORIES and group_thousands and group_four_digits is None and not scale_words),
            backend=backend,
            custom_vocab=self.custom_vocab,
            post_hook=money_points if group_four_digits is None and group_thousands else None,
        )

    def normalize(self, text: str) -> str:
        return self.normalize_with_details(text).text

    def normalize_with_details(self, text: str) -> NormalizationResult:
        """``repair_spelling`` restores diacritic-less (``yuz``, ``uc``) and glued (``onbeş``) number words first;
        ``yarım`` naming a time is written 12:30 (``yarımda geleceğim`` → ``12:30'da geleceğim``)."""
        # an address is said with *taksim* for the slash, as ``bölü``
        said = _TAKSIM.sub(r"\1 bölü ", text) if " taksim " in text else text
        fixed = colloquial_times(repair_spelling(said) if self.repair_spelling else said)
        fixed = join_month_suffix(_STREET_NUMBER.sub(r"\1\2 no", fixed))
        result = self.engine.normalize(fixed)
        joined = address_slashes(keep_kurus_after_lira(turkish_lira_cases(result.text)))
        if joined != result.text:
            result.text, result.changed = joined, True
        if fixed != text:
            result.original = text
            result.changed = True if result.text != text else result.changed
        return result

    def normalize_batch(self, texts: Iterable[str]) -> list[str]:
        return [self.normalize(t) for t in texts]
