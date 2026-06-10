"""
Preprocessing Filters Module
=============================

Provides text transformation filters for normalizing extracted property
values before embedding. Each filter is idempotent — applying it twice
produces the same result as applying it once.

Supported Filters:
    - uppercase:  Convert all characters to uppercase.
    - lowercase:  Convert all characters to lowercase.
    - trim:       Remove all leading/trailing Unicode whitespace.
    - remove_special_characters: NFKD normalize, discard non-ASCII,
      then remove non-alphanumeric non-whitespace characters.

Usage:
    from ere.preprocessing import PreprocessingFilter

    result = PreprocessingFilter.apply("  Hello World!  ", "trim")
    # "Hello World!"

    result = PreprocessingFilter.apply("Café Résumé", "remove_special_characters")
    # "Cafe Resume"
"""

import logging
import re
import unicodedata

logger = logging.getLogger(__name__)


class PreprocessingFilter:
    """Applies text transformations to extracted property values.

    All filters are exposed through the static `apply` dispatch method,
    which selects the appropriate transformation based on the filter name.
    """

    @staticmethod
    def uppercase(value: str) -> str:
        """Convert all characters to uppercase.

        Args:
            value: Input string.

        Returns:
            The input string with all characters uppercased.
        """
        return value.upper()

    @staticmethod
    def lowercase(value: str) -> str:
        """Convert all characters to lowercase.

        Args:
            value: Input string.

        Returns:
            The input string with all characters lowercased.
        """
        return value.lower()

    @staticmethod
    def trim(value: str) -> str:
        """Remove all leading and trailing Unicode whitespace.

        Uses Python's str.strip() which handles all Unicode whitespace
        categories (spaces, tabs, newlines, zero-width spaces, etc.).

        Args:
            value: Input string.

        Returns:
            The input string with leading/trailing whitespace removed.
        """
        return value.strip()

    @staticmethod
    def remove_special_characters(value: str) -> str:
        """Normalize Unicode and remove non-alphanumeric non-whitespace characters.

        Process:
            1. Apply NFKD Unicode normalization (decompose accented characters).
            2. Encode to ASCII, discarding non-ASCII characters.
            3. Remove all remaining characters that are not alphanumeric or whitespace.

        Args:
            value: Input string.

        Returns:
            ASCII-only string with only alphanumeric characters and whitespace.
        """
        # Step 1: NFKD normalization decomposes accented characters
        normalized = unicodedata.normalize("NFKD", value)
        # Step 2: Discard non-ASCII characters
        ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
        # Step 3: Remove non-alphanumeric, non-whitespace characters
        return re.sub(r"[^a-zA-Z0-9\s]", "", ascii_text)

    @staticmethod
    def apply(value: str, filter_name: str) -> str:
        """Apply the named filter to the given value.

        Args:
            value: The input string to transform.
            filter_name: One of "uppercase", "lowercase", "trim",
                or "remove_special_characters".

        Returns:
            The transformed string.

        Raises:
            ValueError: If filter_name is not a recognized filter.
        """
        match filter_name:
            case "uppercase":
                result = PreprocessingFilter.uppercase(value)
            case "lowercase":
                result = PreprocessingFilter.lowercase(value)
            case "trim":
                result = PreprocessingFilter.trim(value)
            case "remove_special_characters":
                result = PreprocessingFilter.remove_special_characters(value)
            case _:
                raise ValueError(
                    f"Unknown filter: '{filter_name}'. "
                    f"Valid filters: uppercase, lowercase, trim, remove_special_characters"
                )
        logger.info("preprocessing-apply filter=%s in_len=%d out_len=%d", filter_name, len(value), len(result))
        return result
