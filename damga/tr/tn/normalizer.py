from __future__ import annotations

import pathlib
import re
from typing import Any, Callable, Iterable, Sequence

from ...core.categories import resolve_categories
from ...core.data import load_tsv
from ...core.engine import Engine
from ...core.tokens import NormalizationResult
from ...core.unicode import TURKISH, preprocess
from ...core.variants import best, combine, parse_record, pick_scored, rank, resolve_variants
from ..lexicon import LETTER_NAMES
from ..morph import SUFFIX_KIND, VOWELS, _harmony, case_suffixes, more_suffixes
from .spoken_forms import (
    DIGIT_NAMES,
    drop_zero_fraction,
    drop_zero_kurus,
    drop_zero_lira,
    harmonise,
    mark_dotted_times,
    read_fractions,
    read_left_slashes,
    read_number_slashes,
    read_ranges,
    read_vulgar_fractions,
    read_word_slashes,
)

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
LEXICON = ROOT / "lexicon.py"

# ``N.`` after a minus sign or ``0.`` is no ordinal the grammars read (``-3. kat``, ``0. kuvveti``): left unmarked.
_ORDINAL_MARK = re.compile(r"(?<![\w.,−])(?<!(?<![^\s(])-)(?!0\.)(\d+)\.(?= [a-zçğıöşü])")
# Before a capitalised word ``N.`` usually ends a sentence, so only these names make it an ordinal
# (``1. Dünya Savaşı``); other capitalised followers are a variant (``capital_ordinals``).
ORDINAL_NAMES = (
    "Dünya", "Haçlı", "Ordu", "Kolordu", "Tümen", "Lig", "Dönem", "Yasama", "Abdülhamit", "Abdülhamid",
    "Kılıç", "Alaaddin", "Keyhüsrev", "Keykubat", "Gıyaseddin", "Gıyasettin",
    "Wilhelm", "Louis", "Napolyon", "Elizabeth", "Henry", "Charles", "George", "Frederick", "Petro", "Katerina",
    "Nikola", "Ramses", "Viyana", "Meşrutiyet", "Balkan", "Kuşak", "Körfez",
)
_ORDINAL_NAME_MARK = re.compile(r"(?<![\w.,−])(?<!(?<![^\s(])-)(?!0\.)(\d+)\.(?= (?:" + "|".join(ORDINAL_NAMES) + r")(?![a-zçğıöşü]))")
# Common given names are ordinals only up to the last sultan of that name (``7. Mustafa`` is not).
SULTANS = {"Mehmet": 6, "Mehmed": 6, "Murat": 5, "Murad": 5, "Mustafa": 4, "Ahmet": 3, "Ahmed": 3, "Selim": 3,
           "Osman": 3, "Mahmut": 2, "Mahmud": 2, "Süleyman": 2, "Beyazıt": 2, "Bayezid": 2}
_SULTAN_MARK = re.compile(r"(?<![\w.,−])(?<!(?<![^\s(])-)([1-9])\.(?= (" + "|".join(SULTANS) + r")(?![a-zçğıöşü]))")


def _mark_sultans(text: str) -> str:
    return _SULTAN_MARK.sub(lambda m: m.group(1) + ("º" if int(m.group(1)) <= SULTANS[m.group(2)] else "."), text)


_ORDINAL_CAPITAL = re.compile(r"(?<![\w.,−])(?<!(?<![^\s(])-)(?!0\.)(\d+)\.(?= [A-ZÇĞİÖŞÜ])")
# ``6.sınıf`` (no space) and the first half of an ordinal range ``7.-8. sınıf``.
_ORDINAL_GLUED = re.compile(r"(?<![\w.,−])(?<!(?<![^\s(])-)(?!0\.)(\d+)\.(?=[a-zçğıöşü]{2,})")
_ORDINAL_RANGE = re.compile(r"(?<![\w.,−])(?<!(?<![^\s(])-)(?!0\.)(\d+)\.(?=-\d+\.(?: [a-zçğıöşü]|$))")
# A free-standing ``-`` is a minus only next to a one-letter variable (``x - 1``); between two plain numbers it is a
# range (``10 - 15``); elsewhere it stays a dash.  ``o`` is a Turkish word, not a variable.
_NUMBER = re.compile(r"^\(?[-+−]?\d[\d.,]*(?:'\w+)?\)?[.,;:]?$")
_RANGE_END = re.compile(r"^\d+$")
_RANGE_START = re.compile(r"^\d+(?:'\w+)?[.,;:]?$")  # whole numbers only: ``09.00 - 17.00`` is left as it is
_VARIABLE = re.compile(r"^\(?(?!o\b)(?:[a-zA-Z]|\d*[a-zA-Z]\d*)(?:'\w+)?\)?[.,;:]?$")


def _mark_minus(text: str) -> str:
    if " - " not in text:
        return text
    toks = text.split(" ")
    out: list[str] = []
    i = 0
    while i < len(toks):
        tok = toks[i]
        if tok == "-" and out and i + 1 < len(toks):
            prev, nxt = out[-1], toks[i + 1]
            if (_VARIABLE.match(prev) and (_NUMBER.match(nxt) or _VARIABLE.match(nxt))) or (
                _VARIABLE.match(nxt) and _NUMBER.match(prev)
            ):
                out.append("−")
                i += 1
                continue
            chain = (len(out) > 1 and out[-2] == "-") or (i + 2 < len(toks) and toks[i + 2] == "-")
            if _RANGE_END.match(prev) and _RANGE_START.match(nxt) and not chain:  # ``0532 - 123 - 45``: not a range
                out[-1] = f"{prev}-{nxt}"
                i += 2
                continue
        out.append(tok)
        i += 1
    return " ".join(out)


# ``3.50 TL``: a point with exactly two digits before a currency is the kuruş/cent separator, as ``3,50 TL``.
_POINT_MONEY = re.compile(r"(?<![\d.,])(\d+)\.(\d\d)(?= ?(?:TL|₺|\$|€|£|USD|EUR|GBP|lira|dolar|euro|avro|sterlin)(?![a-zçğıöşü]))")
# ``5-li``, ``3-lük``, ``2-nci``: a suffix written after a dash instead of an apostrophe.
_DASH_SUFFIX = re.compile(r"(?<=\d)-(?=(?:l[ıiuü]k?|l[ae]r|[ıiuü]?nc[ıiuü])(?![a-zçğıöşü]))")


def mark_ordinals(text: str) -> str:
    """The TN pre-hook: mark ordinal points as ``º`` and minus signs as ``−`` for the grammars."""
    text = _DASH_SUFFIX.sub("'", _POINT_MONEY.sub(r"\1,\2", text))
    text = _ORDINAL_RANGE.sub(r"\1º", text)
    text = _ORDINAL_GLUED.sub(r"\1º ", text)
    text = _ORDINAL_NAME_MARK.sub(r"\1º", text)
    text = _mark_sultans(text)
    return _mark_minus(_ORDINAL_MARK.sub(r"\1º", text))


# Addresses as they are read out: ``No:102/15`` → *numara yüz iki taksim on beş* (building / flat),
# ``No: 97/D`` → *numara doksan yedi de*, ``No: 42/1A`` → *numara kırk iki taksim bir a*, ``kapı numarası
# 13/B`` → *on üç be*, ``C Blok`` → *ce Blok*, ``Ergani/Diyarbakır`` → *Ergani, Diyarbakır*,
# ``Daire: 5`` / ``D:5`` → *daire beş*, ``Kat: 3`` → *kat üç*, each field after a comma (``D Blok Kat: 1 Daire: 3`` → *de Blok,
# kat bir, daire üç*).
_ADDRESS_NO = re.compile(r"\bNo\.?\s*:\s*(\d+)(?:/(?:(\d+)([A-ZÇĞİÖŞÜ])?|([A-ZÇĞİÖŞÜ])))?\b")
# A street number with a slash (``284/3 Sokak``) is said with *taksim* as in an address: *iki yüz seksen dört taksim üç Sokak*.
_STREET_SLASH = re.compile(r"(?<![\w.,/])(\d+)/(\d+)(?= (?:Sokak|Sokağı|Sok\.|Cadde|Caddesi|Cad\.|Bulvar|Bulvarı|Blv\.)(?!\w))")
_ADDRESS_FIELD = re.compile(r"\b(?:(Daire|Kat)|D)\s*:\s*(?=\d)")
_DOOR_LETTER = re.compile(r"(?<![\w.,/])(\d+)/([A-ZÇĞİÖŞÜ])\b")
_BLOCK_LETTER = re.compile(r"(?<![\w.,'])([A-ZÇĞİÖŞÜ])(?= (?:Blok|Blk\.?|Bl\.)(?!\w))")
# ``B12`` is spelled only at a door, block, gate or seat (``F16``, ``A4 kağıt`` keep the letter): *kapı be on iki*
_LETTER_NUMBER = re.compile(r"(?:(?<=\b[Kk]apı )|(?<=\b[Kk]apısı )|(?<=\b[Bb]lok )|(?<=\b[Dd]aire )|(?<=\b[Pp]eron )"
                            r"|(?<=\b[Kk]oltuk )|(?<![\w.,'/-])(?=[A-ZÇĞİÖŞÜ]\d+ [Kk]apı))([A-ZÇĞİÖŞÜ])(\d+)(?![\w/-]|[.,]\d)")
def _mark_address(text: str) -> str:
    def number(m: re.Match) -> str:
        building, flat, flat_letter, door_letter = m.groups()
        said = f"numara {building}"
        if flat:
            said += f" taksim {flat}" + (f" {LETTER_NAMES[flat_letter]}" if flat_letter else "")
        elif door_letter:
            said += f" {LETTER_NAMES[door_letter]}"
        return said

    text = _ADDRESS_NO.sub(number, text)
    text = _STREET_SLASH.sub(r"\1 taksim \2", text)
    def field(m: re.Match) -> str:
        # a comma before the field unless one is there, so a TTS does not run ``Blok kat`` into one word (*blokkat*)
        before = m.string[:m.start()].rstrip()
        return ("" if not before or before.endswith((",", ";", ":")) else ", ") + (m.group(1) or "Daire").lower() + " "

    text = _ADDRESS_FIELD.sub(field, text)
    text = re.sub(r" +, ", ", ", text)
    text = _DOOR_LETTER.sub(lambda m: f"{m.group(1)} {LETTER_NAMES[m.group(2)]}", text)
    text = _BLOCK_LETTER.sub(lambda m: LETTER_NAMES[m.group(1)], text)
    text = _LETTER_NUMBER.sub(lambda m: f"{LETTER_NAMES[m.group(1)]} {m.group(2)}", text)
    return text


# A month name typed without its diacritics after a day (``19 mayis``, ``dokuz Mayis'ta``) is read as the month
# (*on dokuz mayıs*): ITN restores it there too, and a TTS would say *mayis*.
_ASCII_MONTHS = {"subat": "şubat", "mayis": "mayıs", "agustos": "ağustos", "eylul": "eylül", "kasim": "kasım",
                 "aralik": "aralık"}
_ASCII_MONTH = re.compile(r"((?<![\w.,])\d{1,2}|\b(?i:bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|yirmi|otuz)) "
                          r"((?i:" + "|".join(_ASCII_MONTHS) + r"))(?!\w)")


def ascii_months(text: str) -> str:
    """The TN pre-hook step for diacritic-less month names after a day: ``19 mayis`` → ``19 mayıs``."""
    def one(m: re.Match) -> str:
        src = m.group(2)
        if not src.isascii():         # ``(?i)`` also matches ``aralık``: already spelled right
            return m.group(0)
        month = _ASCII_MONTHS[src.lower()]
        month = TURKISH.upper(month) if src.isupper() else TURKISH.upper(month[0]) + month[1:] if src[0].isupper() else month
        return f"{m.group(1)} {month}"
    return _ASCII_MONTH.sub(one, text)


# A month and year with a slash (``08/29``, ``08/2029``, ``12/2027``): an expiry date after ``son kullanma
# (tarihi)``, ``SKT``, ``geçerlilik (tarihi)`` is read as the month and the year
# (*Ağustos iki bin yirmi dokuz*); elsewhere a two-digit month with a four-digit year (``05/2024``) is one too.  Any
# other ``0N/M`` (no fraction the grammars read) is said as written: ``08/29`` → *sıfır sekiz bölü yirmi dokuz*.
MONTH_NAMES = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
               "Aralık")
_SLASH_END = r"(?=(?:'\w+)?(?![\w/'’]|[.,:/-]\d))"
_MONTH_YEAR = re.compile(r"(?<![\w.,/:+−-])(0[1-9]|1[0-2]|[1-9])/(\d{2}|(?:19|20)\d{2})" + _SLASH_END)
_EXPIRY_WORD = re.compile(r"(?i:\bson kullanma|\bSKT|\bS\.K\.T\.?|\bson geçerlilik|\bgeçerlilik)"
                          r"(?: (?i:tarih\w*|tar\.?))?:? $")
_ZERO_SLASH = re.compile(r"(?<![\w.,/:+−-])0(\d)/(\d{1,4})" + _SLASH_END)
_NUMBER_BEFORE = re.compile(r"(?:\b(?:[Nn]o\.?|[Nn]umara\w*|[Kk]apı\w*):?|\d) $")


# An ISO date (``2026-11-03``, ``2026-11-03'te``) is read as the dotted date it means (``03.11.2026``: *üç Kasım iki
# bin yirmi altı*), not as three numbers; two dotted dates joined by a dash (``01.11.2026–30.11.2026``,
# ``01.11.2026 - 30.11.2026``) are a range: *bir Kasım iki bin yirmi altı ile otuz Kasım iki bin yirmi altı*.
_ISO_DATE = re.compile(r"(?<![\w.,/:+−-])((?:19|20)\d\d)-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])('\w+)?(?![\w'’/-]|[.,:]\d)")
_YEAR_LAST = ("bin", "yüz") + ("on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan")
_DATE_RANGE = re.compile(r"(?<![\w.,/:+−-])(\d{1,2}\.\d{1,2}\.(?:19|20)\d\d) ?[-–—] ?(?=\d{1,2}\.\d{1,2}\.(?:19|20)\d\d(?![\d.]\d))")


def read_iso_dates(text: str) -> str:
    """The TN pre-hook step for ISO dates and date ranges; see ``_ISO_DATE``."""
    if "-" not in text and "–" not in text and "—" not in text:
        return text
    def iso(m: re.Match) -> str:
        year, suffix = int(m.group(1)), m.group(4) or ""
        if suffix:
            # the suffix was written for the day (``03'te``) and now follows the year (*iki bin yirmi altıda*)
            last = DIGIT_NAMES[year % 10] if year % 10 else _YEAR_LAST[year // 10 % 10 + 1] if year % 100 else "yüz"
            body = harmonise(last, suffix[1:])
            if body[:1] in "dt":
                body = ("t" if last[-1] in "çfhkpsşt" else "d") + body[1:]
            suffix = "'" + body
        return f"{m.group(3)}.{m.group(2)}.{m.group(1)}{suffix}"

    text = _ISO_DATE.sub(iso, text)
    return _DATE_RANGE.sub(lambda m: f"{m.group(1)} ile ", text)


def mark_slash_dates(text: str) -> str:
    """The TN pre-hook step for ``MM/YY``: ``son kullanma tarihi 08/29`` → ``son kullanma tarihi Ağustos 2029``,
    a bare ``08/29`` → ``sıfır sekiz bölü 29``; see ``_MONTH_YEAR`` for when."""
    if "/" not in text:
        return text

    def month_year(m: re.Match) -> str:
        month, year = m.group(1), m.group(2)
        before = text[:m.start()]
        if _NUMBER_BEFORE.search(before):
            return m.group(0)
        expiry = _EXPIRY_WORD.search(before)
        if not expiry and not (len(month) == 2 and len(year) == 4):
            return m.group(0)
        return f"{MONTH_NAMES[int(month) - 1]} {'20' + year if len(year) == 2 else year}"

    def zero(m: re.Match) -> str:
        if _NUMBER_BEFORE.search(text[:m.start()]):
            return m.group(0)
        den = m.group(2)
        said = " ".join(DIGIT_NAMES[int(c)] for c in den) if den[0] == "0" else den
        return f"sıfır {DIGIT_NAMES[int(m.group(1))]} bölü {said}"

    text = _MONTH_YEAR.sub(month_year, text)
    return _ZERO_SLASH.sub(zero, text)


# A suffix glued to a number without the apostrophe (``saat 14.30da``, ``5te``, ``1990larda``, ``25inde``, ``2nci``,
# ``50 TLden``, ``5 kmde``), as voice-agent LLMs often write it, is read as if the apostrophe were there.  The suffix
# must be one of the closed list of case / possessive / plural / ordinal endings below, in the vowel harmony and
# consonant assimilation of the number's last spoken word (``5te`` *beşte*, ``10da`` *onda*, ``3ü`` *üçü*), so codes stay
# as they are: ``5a`` (beş takes ``e``), ``12i`` (iki takes ``yi``), ``1st``, ``5G``, ``4K``, ``A3B``, ``B12``,
# ``34ABC123``, ``5km``.  Not touched either: a group of a spaced number (``0532 123 45 67de``), a run of seven or more
# digits or one starting with ``0`` (phone numbers, IDs), a code after a code word, and a unit of one letter (``5 mde``).
_CODE_WORD = re.compile(r"(?:\b(?:[Nn]umara\w*|[Nn]o|[Kk]od\w*|[Ss]ipariş\w*|[Tt]akip\w*|[Ff]atura\w*|[Tt]alep\w*|"
                        r"[Mm]üşteri\w*|[Rr]eferans\w*|[Rr]ezervasyon\w*|[Şş]ifre\w*|[Kk]ayıt\w*|[Aa]bone\w*|[Ss]ayaç\w*|PNR|PIN|"
                        r"VKN['’]?\w*|TCKN['’]?\w*|MERSİS|[Mm]ersis|ve ka ne\w*|te ce ka ne\w*)|"
                        r"\bNo\.):? $")
_ACCOUNT_WORD = re.compile(r"\b(?:[Hh]esap|[Şş]ube|[Mm]üşteri) (?:numara\w*|no\.?|kodu\w*):? $")
_ONES = ("", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz")
_TENS = ("", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan")
_SCALES = ("", "bin", "milyon", "milyar", "trilyon")
_GLUED_NUMBER = re.compile(r"(?<![\w.,:/+−'’])(?<!\w-)(?<!\d )(-?\d+(?:[.,:]\d+)*)([a-zçğıöşü]+)(?![\w'’]|[-.,/]\w)")
_CURRENCY_CODES = ("TL", "tl", "USD", "EUR", "GBP", "JPY")
_UNIT_WORDS = {a: b for a, b in load_tsv(HERE / "data" / "units.tsv", lower_first=False) if len(a) > 1 and a.isalpha()}
_GLUED_UNIT = re.compile(r"(?<=\d)( ?)(" + "|".join(sorted({*_CURRENCY_CODES, *_UNIT_WORDS}, key=len, reverse=True))
                         + r")([a-zçğıöşü]+)(?![\w'’]|[-.,/]\w)")


def _last_word(n: int) -> str | None:
    """The last word of the spoken number ``n`` (``1990`` → ``doksan``, ``3000`` → ``bin``)."""
    if n == 0:
        return "sıfır"
    if n % 10:
        return _ONES[n % 10]
    if n % 100:
        return _TENS[n // 10 % 10]
    if n % 1000:
        return "yüz"
    k = 0
    while n % 1000 == 0:
        n //= 1000
        k += 1
    return _SCALES[k] if k < len(_SCALES) else None


def _tail_number(core: str) -> int | None:
    """The number whose reading ends the spoken ``core``: the whole of ``1.250`` / ``3.000``, the hour of ``14.00``,
    the minutes of ``14.30``, the last part of ``2,5`` or ``28.10.2026``; None for a run that is no plain number."""
    parts, seps = re.split(r"[.,:]", core), re.findall(r"[.,:]", core)
    if not seps:
        return None if len(core) >= 7 or (len(core) >= 3 and core[0] == "0") else int(core)
    if set(seps) == {"."} and core[0] != "0" and len(parts[0]) <= 3 and all(len(p) == 3 for p in parts[1:]):
        return int("".join(parts))
    if len(seps) == 1 and seps[0] in ".:" and parts[1] == "00" and int(parts[0]) < 24:
        return int(parts[0])
    return int(parts[-1])


def _suffixes(word: str) -> set[str]:
    """The written suffixes the closed list allows after the spoken ``word`` (without the ordinal ``-ncı``)."""
    a, i = _harmony(word)
    out = {sfx for _, sfx in case_suffixes(word)}
    for kind, forms in more_suffixes(word).items():
        if kind != "past":
            out.update(sfx for _, sfx in forms)
    poss = ("s" + i) if word[-1] in VOWELS else i
    pl = "lar" if a == "a" else "ler"
    pi = "ı" if a == "a" else "i"
    out |= {poss + "yl" + a, pl + "l" + a, pl + pi + "n" + i, pl + pi + "nd" + a + "n", pl + pi + "yl" + a}
    return out


def _suffix_fits(word: str | None, suffix: str) -> bool:
    if not word:
        return False
    if suffix in _suffixes(word):
        return True
    _, i = _harmony(word)
    ordinal = ("" if word[-1] in VOWELS else i) + "nc" + i        # 2nci, 5inci, 3üncü, 10uncu, 6ncı + any ending
    return suffix.startswith(ordinal)


def glue_suffixes(text: str) -> str:
    """Put the apostrophe back between a number and a Turkish suffix written without it (``14.30da`` → ``14.30'da``,
    ``50 TLden`` → ``50 TL'den``, ``5 kmde`` → ``5 km'de``); see ``_GLUED_NUMBER`` for what is left alone."""
    def number(m: re.Match) -> str:
        core, suffix = m.group(1), m.group(2)
        n = _tail_number(core.lstrip("-"))
        # ``2,5'ta`` is *iki buçukta*, ``2,5'te`` *iki virgül beşte*: a half takes the suffix of either reading
        if n is None or not (_suffix_fits(_last_word(n), suffix)
                             or (re.search(r",5$", core) is not None and _suffix_fits("buçuk", suffix))):
            return m.group(0)
        if not re.search(r"[.,:]", core) and len(core.lstrip("-")) >= 4 and (
                _CODE_WORD.search(text[:m.start()]) or _ACCOUNT_WORD.search(text[:m.start()])):
            return m.group(0)
        return f"{core}'{suffix}"

    def unit(m: re.Match) -> str:
        space, abbr, suffix = m.groups()
        if abbr in _CURRENCY_CODES:
            ok = suffix in SUFFIX_KIND                      # the money grammar inflects it on *Türk lirası* / *dolar*
        else:
            ok = suffix in _suffixes(_UNIT_WORDS[abbr].split()[-1])
        return f"{space}{abbr}'{suffix}" if ok else m.group(0)

    if not any(c.isdigit() for c in text):
        return text
    return _GLUED_UNIT.sub(unit, _GLUED_NUMBER.sub(number, text))


def capital_ordinals(text: str) -> str:
    """Every ``N.`` before a capitalised word read as an ordinal: the alternative reading with variants."""
    return _ORDINAL_CAPITAL.sub(r"\1º", text)

def _reader(cats, custom_vocab):
    from .readers.sentence import SentenceReader
    return SentenceReader(cats, custom_vocab=custom_vocab).fst


def _writer(cats, **kw):
    from .writers.sentence import SentenceWriter
    return SentenceWriter(cats, **kw).fst

class TextNormalizer:

    def __init__(
        self,
        categories: Sequence[str] | None = None,
        custom_vocab: dict[str, str] | None = None,
        cache_dir: str | pathlib.Path | None = None,
        use_cache: bool = True,
        diagnostics: bool = False,
        lowercase: bool = False,
        backend: str = "auto",
        variants: bool = False,
        deterministic: bool | None = None,
    ):
        from .categories import ALL_CATEGORIES

        self.variants = resolve_variants(variants, deterministic)
        self._say_cache: dict[str, str] = {}
        self._itn: Any = None

        cats = resolve_categories(categories, ALL_CATEGORIES)
        self.categories = cats
        self.custom_vocab = dict(custom_vocab or {})
        cfg = f"cats={','.join(sorted(cats))}"
        self.engine = Engine(
            mode="tn",
            build_reader=lambda: _reader(cats, self.custom_vocab),
            build_writer=lambda: _writer(cats),
            source_dirs=[HERE, ROOT / "itn", ROOT.parent / "core", LEXICON],
            config_key=cfg,
            cache_dir=pathlib.Path(cache_dir) if cache_dir else None,
            use_cache=use_cache,
            lowercase=lowercase,
            diagnostics=diagnostics,
            pre_hook=self._prepare,
            post_hook=self._finish,
            compiled_dir=HERE / "compiled",
            default_config=(cats == ALL_CATEGORIES),
            backend=backend,
            custom_vocab=self.custom_vocab,
        )

    def normalize(self, text: str) -> str:
        return self.engine.normalize(text).text

    def normalize_with_details(self, text: str) -> NormalizationResult:
        return self.engine.normalize(text)

    def normalize_batch(self, texts: Iterable[str]) -> list[str]:
        return [self.normalize(t) for t in texts]

    def normalize_variants(self, text: str, n: int = 10) -> list[str]:
        """Spoken readings of ``text``, the default (``normalize(text)``) first, at most ``n``.

        With ``variants=False`` (the default) this is just ``[normalize(text)]``; otherwise tokens add their
        alternative readings (``09:30`` → ``dokuz otuz``, ``dokuz buçuk``)."""
        default = self.normalize(text)
        if not self.variants or n <= 1:
            return [default]
        from .variants import alternatives

        engine = self.engine
        clean = engine.prepare(text)
        out = [default]
        cleans = [clean]
        alt = capital_ordinals(clean)
        if alt != clean:
            cleans.append(alt)
        if re.search(r"\d ?[-–] ?\d", text):       # ``10-15 kişi`` is also said *on on beş kişi*, without *ile*
            alt = self._prepare(preprocess(text, lowercase=engine.lowercase, casing=engine.casing), ranges=False)
            if alt not in cleans:
                cleans.append(alt)
        for c in cleans:
            record = engine.read(c) if c else None
            tokens = parse_record(record) if record else None
            if not tokens:
                continue
            options = []
            for tok in tokens:
                first = engine.write_record(tok.raw)
                if first is None:
                    break
                options.append([first, *alternatives(tok, first, self._say)])
            else:
                for v in combine(options, n * 2):
                    v = engine.finish(text, c, v)
                    if "º" in v or "−" in v:  # a mark the grammars did not consume: not a reading
                        continue
                    if v not in out:
                        out.append(v)
        return out[:n]

    def normalize_matching(self, text: str, heard: str, n: int = 50, max_distance: float | None = None) -> str:
        """The reading of ``text`` closest to ``heard``, e.g. a recognizer transcript:
        ``("Saat 09:30", "saat dokuz buçuk")`` → ``Saat dokuz buçuk``.  Needs ``variants=True``; ties keep the
        default (see ``damga.core.variants.closest``).

        ``max_distance``: when even the closest reading is further from ``heard`` than this (the ``rank_matching``
        distance), the default is returned.  ``None`` (the default) always takes the closest reading."""
        from ..lexicon import ZERO
        from .variants import is_number_word

        if self._itn is None:
            from ..itn.normalizer import InverseNormalizer

            self._itn = InverseNormalizer(backend=self.engine.backend, use_cache=True)
        reading, distance = best(self.normalize_variants(text, n=n), heard, is_number=is_number_word,
                                 written=self._itn.normalize, zero=ZERO)
        if max_distance is not None and distance > max_distance:
            return self.normalize_variants(text, n=1)[0]
        return reading

    def rank_matching(self, text: str, heard: str, n: int = 50) -> list[tuple[str, float]]:
        """Every reading of ``text`` with its distance to ``heard`` (about errors per heard word), closest first."""
        from ..lexicon import ZERO
        from .variants import is_number_word

        if self._itn is None:
            from ..itn.normalizer import InverseNormalizer

            self._itn = InverseNormalizer(backend=self.engine.backend, use_cache=True)
        return rank(self.normalize_variants(text, n=n), heard, is_number=is_number_word,
                    written=self._itn.normalize, zero=ZERO)

    def normalize_in_context(self, text: str, score: Callable[[Sequence[str]], Sequence[float]], n: int = 10,
                             margin: float = 0.0) -> str:
        """The reading of ``text`` a scorer (e.g. a language model) finds most natural.

        ``score`` gets the readings (default first) and returns one number per reading, higher is better.  The default
        is kept unless another scores more than ``margin`` higher.  Needs ``variants=True``."""
        variants = self.normalize_variants(text, n=n)
        if len(variants) == 1:
            return variants[0]
        return pick_scored(variants, list(score(variants)), margin=margin)

    def _say(self, digits: str) -> str:
        if digits not in self._say_cache:
            spoken = self.engine.write_record(f'cardinal(integer="{digits}")')
            self._say_cache[digits] = spoken if spoken is not None else digits
        return self._say_cache[digits]

    def _prepare(self, text: str, ranges: bool = True) -> str:
        """The TN pre-hook: the forms the grammars do not read, then the ordinal and minus marks."""
        text = read_vulgar_fractions(read_number_slashes(text, self._say), self._say)
        text = read_ranges(text, self._say) if ranges else text
        text = read_iso_dates(mark_slash_dates(ascii_months(text)))
        text = read_fractions(mark_dotted_times(drop_zero_fraction(drop_zero_kurus(text))), self._say)
        return mark_ordinals(glue_suffixes(_mark_address(read_word_slashes(text))))

    def _finish(self, out: str) -> str:
        return drop_zero_lira(read_left_slashes(out, self._say))
