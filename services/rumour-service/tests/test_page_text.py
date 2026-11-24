"""Downloaded Bangla pages must stay readable, whatever the server says about them."""

from __future__ import annotations

import pytest

from src.utils.page_text import decode_page

TEXT = "প্রধানমন্ত্রীর সঙ্গে এনসিপির বৈঠক"


@pytest.mark.parametrize("content_type", ["text/html", "text/html; charset=utf-8", 'text/html; charset="UTF-8"', "text/html; charset=nonsense", "", None])
def test_bangla_pages_stay_readable(content_type):
    assert decode_page(bytearray(TEXT.encode("utf-8")), content_type) == TEXT


def test_a_declared_charset_is_used():
    assert decode_page("café".encode("latin-1"), "text/html; charset=iso-8859-1") == "café"


def test_a_page_cut_in_the_middle_of_a_letter_still_decodes():
    assert decode_page(TEXT.encode("utf-8")[:-1], "text/html").startswith(TEXT[:-1])
