"""One spelling per phone number.

Accounts are keyed by digits including the country code. Convert a number once,
where it arrives. Never pass a stored key back through canonical(): a foreign key
can be ten digits long and would be mistaken for a US number.
"""
import re

NANP_ONLY_MSG = "Please enter a US or Canadian phone number."


def canonical(raw):
    """Digits with country code. Ten digits without a leading + are US/Canadian."""
    raw = (raw or "").strip()
    digits = re.sub(r"[^0-9]", "", raw)
    if len(digits) == 10 and not raw.startswith("+"):
        return "1" + digits
    return digits


def canonical_nanp(raw):
    """Like canonical(), but None unless it is a US or Canadian number."""
    key = canonical(raw)
    return key if re.fullmatch(r"1[2-9][0-9]{9}", key) else None
