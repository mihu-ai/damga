"""TN output for a TTS: typographic quotes become plain ones and a closing quote or bracket left after a sentence end
with a space (French typography: ``oui. »``) is attached to its sentence, so a TTS sentence splitter never sees a
"sentence" made of a lone quote.  Apostrophes inside words stay."""
import pytest

from damga.core.unicode import plain_quotes

UNIT = [
    # closing quote / bracket after a sentence end
    ("Il a dit oui. »", 'Il a dit oui."'),
    ('Bonjour. "', 'Bonjour."'),
    ("« Ce n'est pas un au revoir. C'est une page qui se tourne. »", "\"Ce n'est pas un au revoir. C'est une page qui se tourne.\""),
    ("Fin. ) Suite", "Fin.) Suite"),
    ("Fin ! ]", "Fin !]"),
    ("Vraiment ? ›", "Vraiment ?'"),
    ("Er sagte: „Ja. “", 'Er sagte: "Ja."'),
    # an opening quote of the next sentence stays where it is
    ('Il a dit. "Bonjour" et il est parti.', 'Il a dit. "Bonjour" et il est parti.'),
    ('Il a dit. " Bonjour " et il est parti.', 'Il a dit. " Bonjour " et il est parti.'),
    ('"Oui." "Non."', '"Oui." "Non."'),
    # typographic quotes -> plain, without the spaces inside
    ("Il a dit « oui » hier.", 'Il a dit "oui" hier.'),
    ("Ha detto: «Sì.»", 'Ha detto: "Sì."'),
    ("Er sagte: „Ja.“", 'Er sagte: "Ja."'),
    ("»Ja«, sagte er.", '"Ja", sagte er.'),
    ("He said “yes” twice.", 'He said "yes" twice.'),
    ("Il dit ‹ non › encore.", "Il dit 'non' encore."),
    ("oui » hier", 'oui" hier'),
    # apostrophes inside words and text without quotes are untouched
    ("l'homme est là aujourd'hui.", "l'homme est là aujourd'hui."),
    ("Ankara'da kaldı.", "Ankara'da kaldı."),
    ("It's Tom's (old) car.", "It's Tom's (old) car."),
    ("Bonjour.", "Bonjour."),
    ("", ""),
]


@pytest.mark.parametrize("text,expected", UNIT, ids=[c[0][:30] or "empty" for c in UNIT])
def test_plain_quotes(text, expected):
    assert plain_quotes(text) == expected


@pytest.mark.parametrize("text", [c[1] for c in UNIT])
def test_plain_quotes_is_idempotent(text):
    assert plain_quotes(text) == text


TN = [
    ("fr", "Il a dit oui. »", 'Il a dit oui."'),
    ("fr", 'Bonjour. "', 'Bonjour."'),
    ("fr", "« Ce n'est pas un au revoir. C'est une page qui se tourne, et une autre qui s'ouvre. »",
     "\"Ce n'est pas un au revoir. C'est une page qui se tourne, et une autre qui s'ouvre.\""),
    ("fr", "Il a dit « oui » hier.", 'Il a dit "oui" hier.'),
    ("fr", "L’homme est là aujourd’hui.", "L'homme est là aujourd'hui."),
    ("fr", "Il a payé 21 euros. »", 'Il a payé vingt et un euros."'),
    ("de", "Er sagte: „Ja.“", 'Er sagte: "Ja."'),
    ("de", "»Ja«, sagte er.", '"Ja", sagte er.'),
    ("it", "Ha detto: «Sì.»", 'Ha detto: "Sì."'),
    ("it", "Ha detto sì. »", 'Ha detto sì."'),
    ("es", "Dijo que sí. »", 'Dijo que sí."'),
    ("en", "He said “yes”.", 'He said "yes".'),
    ("en", "He left. )", "He left.)"),
    ("tr", "Ali geldi. »", 'Ali geldi."'),
]


@pytest.fixture(scope="module")
def normalizers():
    from damga import TextNormalizer
    cache = {}

    def get(lang):
        if lang not in cache:
            cache[lang] = TextNormalizer(lang=lang, use_cache=False) if lang != "tr" else TextNormalizer(use_cache=False)
        return cache[lang]
    return get


@pytest.mark.parametrize("lang,text,expected", TN, ids=[f"{c[0]}:{c[1][:30]}" for c in TN])
def test_tn_quotes(normalizers, lang, text, expected):
    assert normalizers(lang).normalize(text) == expected


def test_itn_keeps_quotes():
    from damga import InverseNormalizer
    assert "«" in InverseNormalizer(lang="fr", use_cache=False).normalize("il a dit « oui » hier")
