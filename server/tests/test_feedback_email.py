import pytest

import app as server


@pytest.mark.parametrize("text,good", [
    ("a@b.co", True), ("first.last+x@mail.example.org", True), ("a@b", False), ("a@.co", False), ("a@b..co", False),
    ("a@b.co.", False), ("@b.co", False), ("a@b@c.co", False), ("a b@c.co", False), ("a@b.co,c@d.co", False),
    ("a@b.co\nBcc: c@d.co", False), ("<a@b.co>", False), ("a" * 200 + "@b.co", False), ("nothing", False)])
def test_reply_address(text, good):
    assert server._looks_like_email(text) is good
