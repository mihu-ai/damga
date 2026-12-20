"""Spelling repair applied to ITN input before the grammars (pure Python, no pynini).

Restores dropped diacritics (``yuz elli``) and splits glued number words (``yirmibeş``).  Only the closed vocabulary
below is touched: a token is rewritten only when it folds to exactly one known word that is not itself another word,
and only by restoring diacritics, never by removing or changing one (``Ön``, ``Kürüş``, ``Kaşım`` are place names,
not ``on``, ``kuruş``, ``kasım``).  In a text that otherwise writes its diacritics, a diacritic-less word is restored
only next to another number word or a digit (``Hendek alti Mahallesi`` keeps ``alti``; ``dokuz mayis`` → ``mayıs``).
"""
from __future__ import annotations

import re

from ...core.unicode import tr_upper
from ..lexicon import CURRENCY_WORDS, MONTHS, NUMBER_WORDS

_FOLD = str.maketrans("çğıöşüÇĞİÖŞÜâîû", "cgiosuCGIOSUaiu")

# Words whose ASCII fold is another real word: never rewrite these.
_AMBIGUOUS = {"uç"}
# Idioms / titles that read as one word although they are made of number words: never split these.
_NO_SPLIT = {"binbir"}

_ORDINALS = [
    "birinci", "ikinci", "üçüncü", "dördüncü", "beşinci", "altıncı", "yedinci", "sekizinci", "dokuzuncu", "onuncu",
    "yirminci", "otuzuncu", "kırkıncı", "ellinci", "altmışıncı", "yetmişinci", "sekseninci", "doksanıncı", "yüzüncü",
    "bininci",
]
_EXTRA = ["buçuk", "çeyrek", "yüzde", "binde", "kuruş", "çizgi", "saat", "türk", "lirası", "kilometre", "yüz"]

_VOCAB: set[str] = set(NUMBER_WORDS) | set(MONTHS) | set(CURRENCY_WORDS) | set(_ORDINALS) | set(_EXTRA)
_FOLDED: dict[str, str] = {}
for _w in sorted(_VOCAB):
    if _w in _AMBIGUOUS or " " in _w:
        continue
    _FOLDED.setdefault(_w.translate(_FOLD), _w)

# Glue splitting uses only cardinal words; "on"/"bin" are short, so require the whole token to segment.
_GLUE_WORDS: list[str] = sorted(
    {w for w in NUMBER_WORDS if w not in ("artı", "eksi", "virgül")} | set(_ORDINALS), key=len, reverse=True
)
_GLUE_FOLDED: dict[str, str] = {w.translate(_FOLD): w for w in _GLUE_WORDS}


_BACK = "aıou"
_VOICELESS = "çfhkpsşt"
_VOWELS = "aeıioöuü"


def _case_suffixes(stem: str) -> list[str]:
    """Ablative / locative / dative forms of ``stem`` with Turkish vowel harmony.

    Accusative and genitive are left out on purpose: ``besi`` (feeding, or the letter name "be" + i) and similar
    folded forms are real words, and the recognizer produces them as letter spellings.
    """
    v = next(c for c in reversed(stem) if c in _VOWELS)
    two = "a" if v in _BACK else "e"
    d = "t" if stem[-1] in _VOICELESS else "d"
    vowel_end = stem[-1] in _VOWELS
    y = "y" if vowel_end else ""
    return [stem + d + two + "n", stem + d + two, stem + y + two]


# Suffixed folded forms (``sifirdan``, ``bese``, ``dortte``): only stems that actually lose a diacritic, and never
# ``yüz`` (``yuzu`` = face as often as hundred) or the ambiguous ``uç``; ``beste`` (composition) is a real word.
_FOLDED_SUFFIXED: dict[str, str] = {}
for _w in sorted(_VOCAB):
    if " " in _w or _w in _AMBIGUOUS or _w in ("yüz",) or _w.translate(_FOLD) == _w or len(_w) < 3:
        continue
    for _form in _case_suffixes(_w):
        if _form.translate(_FOLD) != "beste":
            _FOLDED_SUFFIXED.setdefault(_form.translate(_FOLD), _form)

_TR_LETTERS = set("çğıöşüÇĞİÖŞÜ")
# A token ending a sentence: a capital after it starts the next one.
_SENTENCE_END = re.compile(r"[.!?…:]['\")»]*$")

_TOKEN = re.compile(r"^([^\wçğıöşüÇĞİÖŞÜ']*)([\wçğıöşüÇĞİÖŞÜ]+)([^\wçğıöşüÇĞİÖŞÜ]*)$")


def _lower(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def _ascii_lower(s: str) -> str:
    """Lower-case for matching only: recognizers and all-caps text do not keep the i / ı distinction."""
    return s.replace("İ", "i").replace("I", "i").lower().translate(_FOLD)


def _restores(src: str, word: str) -> bool:
    """``word`` is ``src`` (lower-cased) with dropped diacritics put back: every letter is the same, the folded form
    of ``word``'s letter, or i for ı (``yuz`` → ``yüz``); never another letter (``ön`` is not ``on``)."""
    return len(src) == len(word) and all(
        a == b or a == b.translate(_FOLD) or {a, b} == {"i", "ı"} for a, b in zip(src, word))


def _segment(folded: str) -> list[str] | None:
    """Split ``folded`` into >= 2 cardinal words, fewest segments first; None if impossible."""
    n = len(folded)
    best: list[list[str] | None] = [None] * (n + 1)
    best[0] = []
    for i in range(1, n + 1):
        for fw, w in _GLUE_FOLDED.items():
            L = len(fw)
            if L <= i and folded.startswith(fw, i - L) and best[i - L] is not None:
                cand = best[i - L] + [w]  # type: ignore[operator]
                if best[i] is None or len(cand) < len(best[i]):  # type: ignore[arg-type]
                    best[i] = cand
    seg = best[n]
    return seg if seg and len(seg) >= 2 else None


def _match_case(src: str, out: str) -> str:
    if src.isupper() and len(src) > 1:
        return tr_upper(out)
    if src[:1].isupper():
        return tr_upper(out[:1]) + out[1:]
    return out


def _repair(core: str, split: bool = True) -> tuple[str, bool]:
    """``(repaired token, whether a diacritic was restored)``; ``split=False`` keeps a glued token whole."""
    low = _lower(core)
    if low in _VOCAB or low in _AMBIGUOUS:
        return core, False
    folded = _ascii_lower(core)
    if folded in _NO_SPLIT:
        return core, False
    for hit in (_FOLDED.get(folded), _FOLDED_SUFFIXED.get(folded)):
        if hit is not None and _restores(low, hit):
            return _match_case(core, hit), True
    seg = _segment(folded) if split else None
    if seg is not None and _restores(low, "".join(seg)):
        return _match_case(core, " ".join(seg)), low != "".join(seg)
    return core, False


def repair_token(core: str) -> str:
    return _repair(core)[0]


# Letter names that are not ordinary words.  ``ve``/``de``/``da``/``ne``/``se``/``te``/``me``/``ye``/``e`` and the
# vowel names are left out, so three of these in a row are a spelled acronym ("a be ce" → ABC, "ka pe ka" → KPK).
_LETTER_NAMES = {"be": "B", "ce": "C", "çe": "Ç", "fe": "F", "ge": "G", "he": "H", "je": "J", "ke": "K", "ka": "K",
                 "le": "L", "pe": "P", "re": "R", "şe": "Ş", "ze": "Z"}
_LETTER_A = "a"


def _join_letter_names(tokens: list[str]) -> list[str]:
    """Join runs of >= 3 spelled letter names into one upper-case token (no two equal letters in a row, so a laugh
    like ``he he he`` is not an acronym; ``a`` only counts next to consonant names)."""
    out: list[str] = []
    i, n = 0, len(tokens)
    while i < n:
        j = i
        letters: list[str] = []
        while j < n and (tokens[j] == "" or tokens[j].lower() in _LETTER_NAMES or tokens[j].lower() == _LETTER_A):
            if tokens[j] == "":
                break
            low = tokens[j].lower()
            letter = "A" if low == _LETTER_A else _LETTER_NAMES[low]
            if letters and letters[-1] == letter:
                break
            letters.append(letter)
            j += 1
        consonants = sum(1 for tok in tokens[i:j] if tok.lower() != _LETTER_A)
        if len(letters) >= 3 and consonants >= 2:
            out.append("".join(letters))
            i = j
        else:
            out.append(tokens[i])
            i += 1
    return out


def repair_spelling(text: str) -> str:
    """Return ``text`` with folded / glued number words restored and spelled-out letters joined; everything else is
    left byte-identical.

    A capitalised glued token inside a sentence or before another name is a name (``İkiyüz Evler Mahallesi``,
    ``Otuziki Evler Mahallesi``) and is not split."""
    toks = text.split(" ")
    matches = [_TOKEN.match(tok) for tok in toks]
    ascii_text = not (_TR_LETTERS & set(text))
    fixes: list[tuple[str, bool] | None] = []
    for i, m in enumerate(matches):
        if m is None:
            fixes.append(None)
            continue
        core = m.group(2)
        title = core[:1].isupper() and not core.isupper()
        nxt_m = matches[i + 1] if i + 1 < len(toks) else None
        nxt = nxt_m.group(2) if nxt_m is not None else ""
        # inside a sentence, or before another capitalised word that is no number word or month (``Otuziki Evler``)
        name = title and ((i > 0 and not _SENTENCE_END.search(toks[i - 1]))
                          or (nxt[:1].isupper() and _lower(nxt) not in _VOCAB and _FOLDED.get(_ascii_lower(nxt)) is None))
        fixes.append(_repair(core, split=not name))

    def numeric(j: int) -> bool:
        if j < 0 or j >= len(toks):
            return False
        if any(c.isdigit() for c in toks[j]):
            return True
        m, fix = matches[j], fixes[j]
        word = fix[0] if fix is not None else (m.group(2) if m is not None else "")
        return _lower(word.split(" ")[0]) in _VOCAB

    out = []
    for i, (tok, m, fix) in enumerate(zip(toks, matches, fixes)):
        if m is None or fix is None:
            out.append(tok)
            continue
        new, restored = fix
        if restored and not (ascii_text or _TR_LETTERS & set(m.group(2)) or numeric(i - 1) or numeric(i + 1)):
            new = m.group(2)
        out.append(m.group(1) + new + m.group(3))
    return " ".join(_join_letter_names(out))


# ``yarım`` is 12:30 only where it clearly names a time (``saat yarımda``), not ``yarımda kaldı`` or ``yarım saat``.
_HALF_PAST_TWELVE = [
    (re.compile(r"\b(saat )yarım(da|dan|a)?\b(?! (?:saat|kilo|ekmek|kürede|küre))", re.IGNORECASE),
     lambda m: m.group(1) + "12:30" + (f"'{m.group(2)}" if m.group(2) else "")),
    (re.compile(r"(?<!saat )\byarımda\b(?! kal)", re.IGNORECASE), lambda m: "12:30'da"),
    (re.compile(r"\byarıma(?= kadar\b)", re.IGNORECASE), lambda m: "12:30'a"),
    (re.compile(r"\byarımdan(?= (?:sonra|önce|itibaren)\b)", re.IGNORECASE), lambda m: "12:30'dan"),
]


def colloquial_times(text: str) -> str:
    """``yarımda geleceğim`` → ``12:30'da geleceğim``; ``yarım`` meaning half is left alone."""
    for pattern, repl in _HALF_PAST_TWELVE:
        text = pattern.sub(repl, text)
    return text
