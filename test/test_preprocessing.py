"""
Unit Tests — Preprocessing Filters
====================================

Tests for the PreprocessingFilter class including edge cases (empty strings,
Unicode input, already-clean input) and property-based tests for idempotence.

**Validates: Requirements 4.1, 4.2, 4.3, 4.4**
"""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ere.preprocessing import PreprocessingFilter


pytestmark = pytest.mark.unit


# ─── Uppercase Filter Tests ──────────────────────────────────────────────────


class TestUppercaseFilter:
    """Tests for the uppercase filter."""

    def test_basic_uppercase(self):
        """Lowercase text is converted to uppercase."""
        assert PreprocessingFilter.apply("hello world", "uppercase") == "HELLO WORLD"

    def test_mixed_case(self):
        """Mixed case text is fully uppercased."""
        assert PreprocessingFilter.apply("Hello World", "uppercase") == "HELLO WORLD"

    def test_already_uppercase(self):
        """Already uppercase text is unchanged."""
        assert PreprocessingFilter.apply("HELLO", "uppercase") == "HELLO"

    def test_empty_string(self):
        """Empty string returns empty string."""
        assert PreprocessingFilter.apply("", "uppercase") == ""

    def test_unicode_characters(self):
        """Unicode characters are uppercased correctly."""
        assert PreprocessingFilter.apply("café", "uppercase") == "CAFÉ"

    def test_numbers_unchanged(self):
        """Numbers and non-letter characters are unchanged."""
        assert PreprocessingFilter.apply("test 123!", "uppercase") == "TEST 123!"


# ─── Lowercase Filter Tests ──────────────────────────────────────────────────


class TestLowercaseFilter:
    """Tests for the lowercase filter."""

    def test_basic_lowercase(self):
        """Uppercase text is converted to lowercase."""
        assert PreprocessingFilter.apply("HELLO WORLD", "lowercase") == "hello world"

    def test_mixed_case(self):
        """Mixed case text is fully lowercased."""
        assert PreprocessingFilter.apply("Hello World", "lowercase") == "hello world"

    def test_already_lowercase(self):
        """Already lowercase text is unchanged."""
        assert PreprocessingFilter.apply("hello", "lowercase") == "hello"

    def test_empty_string(self):
        """Empty string returns empty string."""
        assert PreprocessingFilter.apply("", "lowercase") == ""

    def test_unicode_characters(self):
        """Unicode characters are lowercased correctly."""
        assert PreprocessingFilter.apply("CAFÉ", "lowercase") == "café"

    def test_numbers_unchanged(self):
        """Numbers and non-letter characters are unchanged."""
        assert PreprocessingFilter.apply("TEST 123!", "lowercase") == "test 123!"


# ─── Trim Filter Tests ───────────────────────────────────────────────────────


class TestTrimFilter:
    """Tests for the trim filter."""

    def test_leading_trailing_spaces(self):
        """Leading and trailing spaces are removed."""
        assert PreprocessingFilter.apply("  hello  ", "trim") == "hello"

    def test_tabs_and_newlines(self):
        """Tabs and newlines are trimmed."""
        assert PreprocessingFilter.apply("\t\nhello\n\t", "trim") == "hello"

    def test_internal_whitespace_preserved(self):
        """Internal whitespace is not affected."""
        assert PreprocessingFilter.apply("  hello   world  ", "trim") == "hello   world"

    def test_already_trimmed(self):
        """Already trimmed text is unchanged."""
        assert PreprocessingFilter.apply("hello", "trim") == "hello"

    def test_empty_string(self):
        """Empty string returns empty string."""
        assert PreprocessingFilter.apply("", "trim") == ""

    def test_whitespace_only(self):
        """Whitespace-only string returns empty string."""
        assert PreprocessingFilter.apply("   \t\n  ", "trim") == ""

    def test_unicode_whitespace(self):
        """Unicode whitespace (e.g., non-breaking space) is trimmed."""
        # \u00a0 is non-breaking space, \u2003 is em-space
        assert PreprocessingFilter.apply("\u00a0hello\u2003", "trim") == "hello"


# ─── Remove Special Characters Filter Tests ──────────────────────────────────


class TestRemoveSpecialCharactersFilter:
    """Tests for the remove_special_characters filter."""

    def test_accented_characters_normalized(self):
        """Accented characters are decomposed to ASCII equivalents."""
        assert PreprocessingFilter.apply("café", "remove_special_characters") == "cafe"

    def test_special_punctuation_removed(self):
        """Special punctuation is removed."""
        assert PreprocessingFilter.apply("hello! world?", "remove_special_characters") == "hello world"

    def test_alphanumeric_preserved(self):
        """Alphanumeric characters and whitespace are preserved."""
        assert PreprocessingFilter.apply("abc 123 XYZ", "remove_special_characters") == "abc 123 XYZ"

    def test_unicode_symbols_removed(self):
        """Non-ASCII Unicode symbols are removed."""
        assert PreprocessingFilter.apply("price: €100", "remove_special_characters") == "price 100"

    def test_empty_string(self):
        """Empty string returns empty string."""
        assert PreprocessingFilter.apply("", "remove_special_characters") == ""

    def test_résumé_normalization(self):
        """Accented résumé is normalized to ASCII."""
        assert PreprocessingFilter.apply("Résumé", "remove_special_characters") == "Resume"

    def test_hyphens_removed(self):
        """Hyphens are removed as they are non-alphanumeric."""
        assert PreprocessingFilter.apply("ACM-12345", "remove_special_characters") == "ACM12345"

    def test_japanese_characters_removed(self):
        """Non-ASCII characters (e.g., Japanese) are entirely removed."""
        assert PreprocessingFilter.apply("hello 世界", "remove_special_characters") == "hello "


# ─── Apply Dispatch Tests ────────────────────────────────────────────────────


class TestApplyDispatch:
    """Tests for the static apply() dispatch method."""

    def test_unknown_filter_raises(self):
        """Unknown filter name raises ValueError."""
        with pytest.raises(ValueError, match="Unknown filter"):
            PreprocessingFilter.apply("test", "capitalize")

    def test_all_valid_filters_dispatch(self):
        """All valid filter names are dispatched without error."""
        for filter_name in ("uppercase", "lowercase", "trim", "remove_special_characters"):
            result = PreprocessingFilter.apply("test", filter_name)
            assert isinstance(result, str)


# ─── Property-Based Tests: Idempotence ───────────────────────────────────────


class TestPreprocessingIdempotence:
    """Property-based tests verifying filter idempotence.

    **Validates: Requirements 4.1, 4.2, 4.3, 4.4**

    For all filters, applying the filter twice produces the same result
    as applying it once: apply(apply(x, f), f) == apply(x, f)
    """

    @given(value=st.text(max_size=200))
    @settings(max_examples=200)
    def test_uppercase_idempotent(self, value: str):
        """uppercase(uppercase(x)) == uppercase(x) for all strings."""
        once = PreprocessingFilter.apply(value, "uppercase")
        twice = PreprocessingFilter.apply(once, "uppercase")
        assert twice == once

    @given(value=st.text(max_size=200))
    @settings(max_examples=200)
    def test_lowercase_idempotent(self, value: str):
        """lowercase(lowercase(x)) == lowercase(x) for all strings."""
        once = PreprocessingFilter.apply(value, "lowercase")
        twice = PreprocessingFilter.apply(once, "lowercase")
        assert twice == once

    @given(value=st.text(max_size=200))
    @settings(max_examples=200)
    def test_trim_idempotent(self, value: str):
        """trim(trim(x)) == trim(x) for all strings."""
        once = PreprocessingFilter.apply(value, "trim")
        twice = PreprocessingFilter.apply(once, "trim")
        assert twice == once

    @given(value=st.text(max_size=200))
    @settings(max_examples=200)
    def test_remove_special_characters_idempotent(self, value: str):
        """remove_special_characters(remove_special_characters(x)) == remove_special_characters(x) for all strings."""
        once = PreprocessingFilter.apply(value, "remove_special_characters")
        twice = PreprocessingFilter.apply(once, "remove_special_characters")
        assert twice == once
