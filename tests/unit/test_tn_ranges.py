"""Turkish TN: a range is read with *ile*; the reading without it stays available as a variant."""
from damga import TextNormalizer


def test_range_variant_without_ile():
    tn = TextNormalizer(variants=True, backend="native")
    readings = tn.normalize_variants("10-15 kişi")
    assert readings[0] == "on ile on beş kişi"
    assert "on on beş kişi" in readings
    assert tn.normalize_matching("10-15 kişi", "on on beş kişi") == "on on beş kişi"
