import pytest

from phone_numbers import canonical, canonical_nanp


@pytest.mark.parametrize("raw,key,nanp", [
    ("+15550001111", "15550001111", True), ("15550001111", "15550001111", True),
    ("(555) 000-1111", "15550001111", True), ("+1 555 000 1111", "15550001111", True),
    ("+6591234567", "6591234567", False),   # Singapore: ten digits, but not US
    ("+447700900123", "447700900123", False), ("555000", "555000", False),
    ("1234567890", "11234567890", False),   # no US area code starts with 1
    ("", "", False), (None, "", False), ("anonymous", "", False),
])
def test_numbers(raw, key, nanp):
    assert canonical(raw) == key
    assert canonical_nanp(raw) == (key if nanp else None)
