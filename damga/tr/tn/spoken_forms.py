"""Python steps around the Turkish TN grammars for written forms the grammars do not read.

Before the grammars:

* ``mark_dotted_times``: a dotted time after a time word (``saat``, ``sabah``, ``akşam``, ``kalkış`` …) and the dotted
  end of a range that starts with a time (``saat 10.30 ile 12.00``) are written with a colon, which the time grammar
  always reads.  Without such a word a dotted ``14.30`` stays a number.
* ``read_ranges``: ``10:00–22:00`` → *ondan yirmi ikiye* (*on ile yirmi iki* before *arası*), ``10-15 kişi`` →
  *on ile on beş kişi*; a falling pair (``3-1``, a score) and a number after a code or address word stay as they are.
* ``read_vulgar_fractions``: ``½ kilo`` → *yarım kilo*, ``2½`` → *iki buçuk*, ``¼'ü`` → *dörtte biri*.
* ``read_fractions``: a fraction with an ending (``2/3'ü`` → *üçte ikisi*); the ending was written for the
  denominator and is said on the numerator.
* ``read_number_slashes`` / ``read_word_slashes``: a slash the words around it explain (``tansiyon 12/8``, ``puan 4/5``,
  ``randevunuz 25/5``, ``250 TL/ay``, ``ve/veya``, ``Beşiktaş/İstanbul``).
* ``drop_zero_kurus`` / ``drop_zero_fraction``: ``12,00 TL`` and ``12,00`` are the whole number.

After the grammars:

* ``read_left_slashes``: a pair still in digits is a division (``25/5`` → *yirmi beş bölü beş*).
* ``drop_zero_lira``: an amount under one lira in kuruş alone (``0,50 TL`` → *elli kuruş*).
"""
from __future__ import annotations

import re
from typing import Callable

from ...core.unicode import TURKISH
from ..lexicon import LETTER_NAMES
from ..morph import VOWELS, _harmony

DIGIT_NAMES = ("sıfır", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz")
_HARD = set("çfhkpsşt")

# ------------------------------------------------------------------------------------------------- dotted times
_TIME_WORD = (r"(?:[Ss]aat(?:i|leri|inde|ine|ler)?|[Ss]abah|[Aa]kşam|[Öö]ğle(?:n|den sonra)?|[Gg]ece|[Kk]alkış|"
              r"[Vv]arış|[Ii]niş)")
_DOTTED = r"(?:[01]?\d|2[0-3])\.[0-5]\d"
_NOT_NUMBER_ON = r"(?![\d,]|\.\d)"
_TIME_AFTER_WORD = re.compile(rf"(?<![\w-])({_TIME_WORD} (?:[Ss]aat )?)({_DOTTED}){_NOT_NUMBER_ON}")
_RANGE_END = re.compile(rf"(?<![\w.])((?:[01]?\d|2[0-3]):[0-5]\d(?:'\w+)?(?: ?(?:-|–) ?| (?:ile|ve|veya|ya da) ))({_DOTTED}){_NOT_NUMBER_ON}")


def mark_dotted_times(text: str) -> str:
    if "." not in text:
        return text
    text = _TIME_AFTER_WORD.sub(lambda m: m.group(1) + m.group(2).replace(".", ":"), text)
    return _RANGE_END.sub(lambda m: m.group(1) + m.group(2).replace(".", ":"), text)


# ------------------------------------------------------------------------------------------------------ fractions
_FRACTION = re.compile(r"(?<![\w.,/])(\d{1,2})/(\d{1,2})['’]([a-zçğıöşü]+)(?![\w/])")
# The ending as written after the denominator, harmony letters folded (I: ıiuü, A: ae, D: dt), and what it says on
# the numerator after the possessive: '' (``2/3'ü`` → *ikisi*), accusative, dative, locative, ablative, genitive, with.
_ENDINGS = {"I": "", "sI": "", "InI": "nI", "sInI": "nI", "InA": "nA", "sInA": "nA", "InDA": "ndA", "sInDA": "ndA",
            "InDAn": "ndAn", "sInDAn": "ndAn", "InIn": "nIn", "sInIn": "nIn", "IylA": "ylA", "sIylA": "ylA"}


def _fold(suffix: str) -> str:
    return suffix.translate(str.maketrans("ıiuüaedt", "IIIIAADD"))


def _locative(word: str) -> str:
    a, _ = _harmony(word)
    return word + ("t" if word[-1] in _HARD else "d") + a


def _possessive(word: str, rest: str) -> str:
    a, i = _harmony(word)
    poss = ("s" + i) if word[-1] in VOWELS else i
    return word + poss + rest.replace("A", a).replace("I", i)


def read_fractions(text: str, say: Callable[[str], str]) -> str:
    if "/" not in text:
        return text

    def one(m: re.Match) -> str:
        num, den, suffix = m.group(1), m.group(2), m.group(3)
        rest = _ENDINGS.get(_fold(suffix))
        if rest is None or not 0 < int(num) < int(den):
            return m.group(0)
        den_w, num_w = say(str(int(den))), say(str(int(num)))
        if not den_w.isalpha() or not num_w.replace(" ", "").isalpha():
            return m.group(0)
        return f"{_locative(den_w)} {_possessive(num_w, rest)}"
    return _FRACTION.sub(one, text)


# ------------------------------------------------------------------------------------------------------- ranges
_TIME_RANGE = re.compile(r"(?<![\d.,:/])([01]?\d|2[0-4])[:.]([0-5]\d)\s*[-–—]\s*([01]?\d|2[0-4])[:.]([0-5]\d)(?![\d.,:]\d|\d)")
# a time range said before *arası* / *arasında* (``09.00-12.00 saatleri arasında``) takes *ile*, not *-dan … -e*
_BETWEEN_AFTER = re.compile(r"\s+(?:saatleri\s+|saatler\s+)?aras[ıi]")
# ``10-15 kişi``, ``1.5-2 saat``, ``1-15 Kasım``: a rising range of two plain numbers (no leading zero, not inside a code,
# a date, a phone number or a chain ``1-2-3``) is said with *ile*; a falling pair (``3-1``, a score) stays as it is
_NUMBER_RANGE = re.compile(r"(?<![\w.,:/+−'’-])(?<!\d [-–—] )([1-9]\d{0,2}|0)(?:([.,])(\d))?\s*[-–—]\s*([1-9]\d{0,2})(?:([.,])(\d))?(?![\w.,:/-]?\d|-|\w| [-–—] ?\d)")
# … and not a score: ``1-2 yenildi``, ``Galatasaray 1 - 2 Fenerbahçe``
_SCORE_AFTER = re.compile(r" (?:(?:kazan|yen|kaybet|bit|berabere|galip|mağlu[bp]|galibiyet|mağlubiyet|öne|önde|geride|geriye|skor|sona er)|set)")
_NAME_BEFORE = re.compile(r"[A-ZÇĞİÖŞÜ][\w'’]* $")
_NAME_AFTER = re.compile(r" (?!(?:Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık)\b)[A-ZÇĞİÖŞÜ][a-zçğıöşü]")
# … but not a number after a code or address word (``Kayıt numaranız 140-186``, ``No: 12-14``, ``kapı 3-5``)
_CODE_BEFORE = re.compile(r"(?i)(?:\bno|\bnumara\w*|\bkod\w*|\bkapı|\bdaire|\bhesap|\bşube|\bsipariş|\bkayıt|\bpnr|\bref\w*)\.?\s*:?\s*$")
# ``½``, ``2½``, ``¼'ü``: the vulgar fraction signs
_VULGAR = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅕": (1, 5), "⅛": (1, 8)}
_VULGAR_RE = re.compile(r"(?<![\w.,])(?:(\d+) ?)?([½¼¾⅓⅔⅕⅛])(?:['’]([a-zçğıöşü]+))?(?!\w)")
_PLAIN_VOWELS = str.maketrans("âîûÂÎÛ", "aiuAIU")


def harmonise(stem: str, suffix: str) -> str:
    """``suffix`` with its vowels in harmony with ``stem`` (``pasvörd`` + ``ımı`` → ``ümü``); the *ki* of
    ``-daki`` / ``-teki`` keeps its vowel."""
    prev = next((c for c in reversed(TURKISH.lower(stem).translate(_PLAIN_VOWELS)) if c in VOWELS), None)
    if prev is None:
        return suffix
    out = []
    for k, c in enumerate(suffix):
        if c in "ıiuü" and not (c == "i" and suffix[k - 1:k] == "k" and suffix[k - 2:k - 1] in ("a", "e")):
            c = _harmony(prev)[1]
        elif c in "ae":
            c = _harmony(prev)[0]
        if c in VOWELS:
            prev = c
        out.append(c)
    return "".join(out)


def _ablative(word: str) -> str:
    return word + harmonise(word, ("tan" if word[-1] in _HARD else "dan"))


def _dative(word: str) -> str:
    if word.endswith("dört"):
        return word[:-1] + "de"
    return word + harmonise(word, ("ya" if word[-1] in "aeıioöuü" else "a"))


def _number_range(m: re.Match) -> str:
    if _CODE_BEFORE.search(m.string, max(0, m.start() - 24), m.start()):
        return m.group(0)
    if _SCORE_AFTER.match(m.string, m.end()) or (
            _NAME_BEFORE.search(m.string, max(0, m.start() - 24), m.start()) and _NAME_AFTER.match(m.string, m.end())):
        return m.group(0)
    a = int(m.group(1)) + (int(m.group(3)) / 10 if m.group(3) else 0)
    b = int(m.group(4)) + (int(m.group(6)) / 10 if m.group(6) else 0)
    if not a < b:
        return m.group(0)
    left = m.group(1) + ("," + m.group(3) if m.group(3) else "")
    right = m.group(4) + ("," + m.group(6) if m.group(6) else "")
    return f"{left} ile {right}"


def _back(suffix: str) -> str:
    return suffix.translate(str.maketrans("ieüö", "ıauo"))


def _vulgar(m: re.Match, say: Callable[[str], str]) -> str:
    whole, (num, den), suffix = m.group(1), _VULGAR[m.group(2)], m.group(3)
    if den == 2 and whole:                       # 2½ *iki buçuk*, 2½'ta *iki buçukta*
        return f"{say(whole)} buçuk" + (_back(suffix) if suffix else "")
    if den == 2:                                 # ½ *yarım*, ½'si *yarısı*, ½'sini *yarısını*
        if suffix and suffix[0] == "s":
            return "yarı" + _back(suffix)
        return "yarım" + (_back(suffix) if suffix else "")
    lead = f"{say(whole)} tam " if whole else ""
    if suffix:                                   # ¼'ü → 1/4'ü: read_fractions says *dörtte biri*
        return f"{lead}{num}/{den}'{suffix}"
    return f"{lead}{_locative(say(str(den)))} {say(str(num))}"


def read_ranges(text: str, say: Callable[[str], str]) -> str:
    """``10:00–22:00`` *ondan yirmi ikiye* (*on ile yirmi iki* before *arası*), ``10-15 kişi`` *10 ile 15 kişi*."""
    def clock(h: str, m: str) -> str:
        return say(str(int(h))) + ("" if m == "00" else " sıfır " + say(m[1]) if m[0] == "0" else " " + say(m))

    def time_range(m: re.Match) -> str:
        a, b = clock(m.group(1), m.group(2)), clock(m.group(3), m.group(4))
        if _BETWEEN_AFTER.match(m.string, m.end()):
            return f"{a} ile {b}"
        return f"{_ablative(a)} {_dative(b)}"

    if re.search(r"\d[:.]\d\d\s*[-–—]", text):
        text = _TIME_RANGE.sub(time_range, text)
    if re.search(r"\d\s*[-–—]\s*\d", text):
        text = _NUMBER_RANGE.sub(_number_range, text)
    return text


def read_vulgar_fractions(text: str, say: Callable[[str], str]) -> str:
    """``½ kilo`` *yarım kilo*, ``½'si`` *yarısı*, ``2½`` *iki buçuk*, ``¾`` *dörtte üç*, ``¼'ü`` *dörtte biri*."""
    return _VULGAR_RE.sub(lambda m: _vulgar(m, say), text) if any(c in text for c in _VULGAR) else text


# -------------------------------------------------------------------------------------------- slashes between words
# A slash the grammars leave in the text is said *bölü* by a TTS.  Between words nobody says it:
# - an amount per time (``250 TL/ay``, ``90 km/saat``): *ayda 250 TL*, *saatte 90 kilometre*; per thing (``300 TL/kişi``):
#   *kişi başına 300 TL*;
# - ``ve/veya`` → *ve veya*; capitals of one or two letters (``AC/DC``, ``A/B testi``): the letter names;
# - other words (``iade/değişim``, ``evet/hayır``, ``iOS/Android``): a pause.
# Two units without such an amount (``mg/dL``, ``km/saat`` alone, ``TL/kWh``) keep the slash: *bölü* is how they are read.
_PER_TIME = {"saniye": "saniyede", "sn": "saniyede", "s": "saniyede", "dakika": "dakikada", "dk": "dakikada", "saat": "saatte",
             "sa": "saatte", "h": "saatte", "gün": "günde", "hafta": "haftada", "ay": "ayda", "yıl": "yılda", "sene": "senede"}
_PER_THING = {"gece": "gecelik", "kişi": "kişi başına", "adet": "adet başına", "kg": "kilo başına", "kilo": "kilo başına",
              "kwh": "kilovatsaat başına", "lt": "litre başına", "litre": "litre başına", "m²": "metrekare başına",
              "m2": "metrekare başına", "çağrı": "çağrı başına", "sefer": "sefer başına", "seans": "seans başına"}
_MONEY = r"TL|₺|\$|€|£|USD|EUR|GBP|[Ll]ira|[Dd]olar|[Ee]uro|[Aa]vro|[Ss]terlin"
_AMOUNT = r"\d[\d.,]*(?: ile \d[\d.,]*)?(?: (?:bin|milyon|milyar))?"
_RATE_UNITS = r"km|mil|m|kg|gr?|mg|lt?|ml|kWh|kW|MB|GB|Mb|Gb|TB|dk|dakika|saat|adet|kez|defa|kişi|çağrı|sayfa|litre|kilo|metre|kilometre"
_PER = "|".join(sorted((re.escape(w) for w in {**_PER_TIME, **_PER_THING}), key=len, reverse=True))
_RATE = re.compile(rf"(?<![\w.,/+−'’-])((?:[$€£₺] ?{_AMOUNT})|{_AMOUNT} ?(?:{_MONEY}|{_RATE_UNITS})) ?/ ?({_PER}|[Kk][Ww][Hh])"
                   r"(?:['’]?([dt][ıiuü]r))?(?![\w/'’²-]|\.\w)")
_RATE_MONEY = re.compile(rf"(?:^[$€£₺]|(?:{_MONEY})$)")
_UNIT_WORDS = frozenset("km m cm mm kg g gr mg µg mcg l lt ml dl cl s sn sa dk h kw kwh w wh v mv ma a hz khz mhz ghz bit mb gb kb tb mbps "
                        "gbps tl usd eur gbp try lira dolar euro avro db rpm bar pa kpa mpa n j kj cal kcal mol mmol iu u".split())
_SLASH_WORD = r"[^\W\d_]+(?:-[^\W\d_]+)*"
_WORD_SLASH = re.compile(rf"(?<![\w/.@\\-])(?<!\w['’])({_SLASH_WORD}(?:(?: / |/){_SLASH_WORD})+)(?![\w/²³-]|\.\w)")
_COPULA = {"TL": "'dir", "km": "'dir"}


def _rate(m: re.Match) -> str:
    amount, per, copula = m.group(1), m.group(2), m.group(3)
    key = per.lower()
    said = _PER_TIME.get(key)
    if said is None:
        if not _RATE_MONEY.search(amount):       # ``10 adet/kişi``, ``5 mg/kg``: no price
            return m.group(0)
        said = _PER_THING[key]
    if copula:
        unit = re.search(r"[^\W\d]+$", amount)
        if not unit or unit.group(0) not in _COPULA:
            return m.group(0)
        amount += _COPULA[unit.group(0)]
    return f"{said} {amount}"


def _word_slash(m: re.Match) -> str:
    words = re.split(r" ?/ ?", m.group(1))
    if [w.lower() for w in words] in (["ve", "veya"], ["ve", "ya"], ["and", "or"]):
        return " ".join(words)
    if all(len(w) <= 2 and w.isupper() and all(c in LETTER_NAMES for c in w) for w in words) and words != ["TL", "TL"]:
        return " ".join(LETTER_NAMES[c] for w in words for c in w)
    if any(len(w) == 1 or w.lower() in _UNIT_WORDS for w in words) and not all(w.isupper() and len(w) == 3 for w in words):
        return m.group(0)                        # ``mg/dL``, ``n/a``, ``TL/ay`` without an amount
    return ", ".join(words)


def read_word_slashes(text: str) -> str:
    """A slash between words is not said *bölü*; see above."""
    if "/" not in text:
        return text
    return _WORD_SLASH.sub(_word_slash, _RATE.sub(_rate, text))


# ------------------------------------------------------------------------------------------- slashes between numbers
# ``25 / 5`` is read as ``25/5``.  Before the grammars, by the words around it: a blood pressure (``tansiyonunuz 12/8``)
# *on iki sekiz*; a score (``puanınız 4/5``, ``4,5/5 puan``) *beş üzerinden dört*; a day and month with a date word
# (``randevunuz 25/5``, ``25/12 Cuma``, ``25/5 saat 10:00``) *yirmi beş Mayıs*; a division (``25/5 = 5``, ``25/5 kaç eder``) *yirmi
# beş bölü beş*; ``kapı numarası 12/8``, ``Caddesi No 45/6`` *… taksim …*.  What no rule and no grammar read (dates, fractions below one,
# addresses) is a division: ``25/5`` → *yirmi beş bölü beş*; left in digits, a TTS says them one by one (*iki beş bölü beş*).
_NUM = r"\d+(?:,\d+)?"
_SPACED_SLASH = re.compile(rf"(?<![\w.,/:+−-]){_NUM}(?: / {_NUM})+(?![\w/]|[.,:]\d)")
_PAIR = r"(?<![\w.,/:+−-])(\d{1,3}(?:,\d)?)/(\d{1,3})(?![\w/]|[.,:]\d)"
_SCORE_WORD = r"(?:[Pp]uan|[Ss]kor)(?!tör)\w*"
_PRESSURE = re.compile(rf"(\b[Tt]ansiyon\w*:?(?: (?!\d)[\w'’]+){{0,3}} ){_PAIR}|{_PAIR}(?= [Tt]ansiyon)")
_SCORE = re.compile(rf"(\b{_SCORE_WORD}:?(?: (?!\d)[\w'’]+){{0,2}} ){_PAIR}(?!['’])|{_PAIR}(?= {_SCORE_WORD})")
_DIVISION = re.compile(rf"{_PAIR.replace('{1,3}', '{1,6}')}(?= ?=| kaç| eder| işlem)")
_DOOR_PAIR = re.compile(r"(\b[Kk]apı (?:numara\w*|[Nn]o\.?):? |\b[Nn]umara:? ?|\b(?:No|NO|no)(?:[.:]+ ?| ))(\d{1,3})/(\d{1,3})(?![\w/]|[.,:]\d)")
_NO_WORD = re.compile(r"^(?:No|NO|no)[.:]* ?$")
_STREET_PAIR = re.compile(rf"{_PAIR.replace('{1,3}', '{1,5}')}(?= (?:sokak|sokağ|sok\.|sk\.|cadde|cad\.))")
_DAY_MONTH = (r"(?<![\w.,/:+−-])(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])(?![\w/'’]|[.,:]\d)")
_WEEKDAY = r"(?:Pazartesi|Salı|Çarşamba|Perşembe|Cumartesi|Cuma|Pazar)"
_DATE_PAIR = re.compile(rf"(\b(?:[Rr]andevu(?:nuz|muz|su|m|yu|n)?|[Ss]on ödeme|[Vv]ade(?:si)?|[Tt]eslim(?:at)?|[Tt]arih(?:i|iniz|imiz)?):? (?:tarihi(?:niz|miz)?:? )?)"
                        rf"{_DAY_MONTH}|{_DAY_MONTH}(?= (?:saat \d|günü|{_WEEKDAY}))")
_MONTHS = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
_LEFT_SLASH = re.compile(rf"(?<![\w.,/:+−-])({_NUM}(?:/{_NUM})+)(?:['’]([a-zçğıöşü]+))?(?![\w/]|[.,:]\d)")


def read_number_slashes(text: str, say: Callable[[str], str]) -> str:
    """Before the grammars: the slashes between numbers that the words around them explain; see above."""
    if "/" not in text:
        return text

    def pair(sep: str, swap: bool = False) -> Callable[[re.Match], str]:
        def one(m: re.Match) -> str:
            groups = m.groups()
            lead, (a, b) = (groups[0] or "", groups[1:3]) if groups[1] else ("", groups[3:5])
            return lead + (f"{b} üzerinden {a}" if swap else f"{say(a)}{sep}{say(b)}")
        return one

    def date(m: re.Match) -> str:
        lead, day, month = (m.group(1), m.group(2), m.group(3)) if m.group(2) else ("", m.group(4), m.group(5))
        return f"{lead}{int(day)} {_MONTHS[int(month) - 1]}"

    text = _SPACED_SLASH.sub(lambda m: m.group(0).replace(" / ", "/"), text)
    text = _PRESSURE.sub(pair(" "), text)
    text = _SCORE.sub(pair("", swap=True), text)
    text = _DATE_PAIR.sub(date, text)
    text = _DOOR_PAIR.sub(lambda m: f"{_NO_WORD.sub('numara ', m.group(1))}{say(m.group(2))} taksim {say(m.group(3))}", text)
    text = _STREET_PAIR.sub(lambda m: f"{say(m.group(1))} taksim {say(m.group(2))}", text)
    return _DIVISION.sub(lambda m: f"{say(m.group(1))} bölü {say(m.group(2))}", text)


def read_left_slashes(text: str, say: Callable[[str], str]) -> str:
    """After the grammars: ``25/5`` still in digits is *yirmi beş bölü beş*; ``50/50`` *elli elli*, two years in a row
    (``2024/2025``) without *bölü*, three numbers (``90/60/90``) with commas."""
    def number(n: str) -> str:
        whole, _, decimals = n.partition(",")
        zeros = len(whole) - len(whole.lstrip("0"))
        said = ["sıfır"] * zeros + ([say(whole.lstrip("0"))] if whole.strip("0") else [])
        if decimals:
            said += ["virgül", *([DIGIT_NAMES[int(c)] for c in decimals] if decimals[0] == "0" else [say(decimals)])]
        return " ".join(said)

    def one(m: re.Match) -> str:
        parts, suffix = m.group(1).split("/"), m.group(2) or ""
        if any(len(p) > 9 for p in parts):
            return m.group(0)
        years = len(parts) == 2 and all(re.fullmatch(r"(?:19|20)\d\d", p) for p in parts) and int(parts[1]) - int(parts[0]) == 1
        sep = ", " if len(parts) > 2 else " " if years or parts in (["50", "50"], ["7", "24"]) else " bölü "
        said = sep.join(number(p) for p in parts)
        if suffix:
            if said.endswith("dört") and suffix[0] in VOWELS:
                said = said[:-1] + "d"
            said += harmonise(said, suffix)
        return said

    return _LEFT_SLASH.sub(one, text) if "/" in text else text


# ------------------------------------------------------------------------------------------------- zero fractions
_ZERO_FRACTION = re.compile(r"(?<![\d.,:/])(\d{1,3})[.,]00(?![\d.,]\d|\d| ?(?:TL|₺|\$|€|£|USD|EUR|lira|dolar|euro|avro|kuruş))")


def drop_zero_fraction(text: str) -> str:
    return _ZERO_FRACTION.sub(r"\1", text) if "00" in text else text


_ZERO_KURUS = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})*|\d+),00(?= ?(?:TL|₺|\$|€|£|USD|EUR|GBP|lira|dolar|euro|avro|sterlin)(?![a-zçğıöşü]))")


_ZERO_LIRA = re.compile(r"\bsıfır (?:lira|Türk lirası),? (?=\S+(?: \S+)? kuruş)")


def drop_zero_lira(text: str) -> str:
    """After the grammars: an amount under one lira is said in kuruş alone (``0,50 TL`` → *elli kuruş*, not *sıfır lira
    elli kuruş*)."""
    return _ZERO_LIRA.sub("", text) if "sıfır " in text else text


def drop_zero_kurus(text: str) -> str:
    return _ZERO_KURUS.sub(r"\1", text) if ",00" in text else text
