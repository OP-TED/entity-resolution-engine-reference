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
    - remove_company_suffixes → strip_company_suffixes: Remove common company
      legal form suffixes (NV, N.V., SaRL, GmbH, Ltd, Inc, etc.)
    - strip_telephone_chars: Normalize phone numbers (replace leading 00
      with +, remove spaces/punctuation/hyphens).
    - numeric: Keep only digit characters as a single string.
    - strip_dots: Remove all dot/period characters from the content.
    - strip_spaces: Remove all space characters from the content.
    - alphanumeric: Keep only characters in [a-zA-Z0-9], remove everything else.
    - last_part_of_url: If the value is a URL, keep only the text after the
      last "/" and stop processing further filters. Non-URL values pass through
      unchanged.

Usage:
    from ere.preprocessing import PreprocessingFilter

    result = PreprocessingFilter.apply("  Hello World!  ", "trim")
    # "Hello World!"

    result = PreprocessingFilter.apply("ACME Corporation N.V.", "strip_company_suffixes")
    # "ACME Corporation"

    result = PreprocessingFilter.apply("0031 20 555-1234", "strip_telephone_chars")
    # "+31205551234"

    result = PreprocessingFilter.apply("NL 5765 B", "numeric")
    # "5765"

    result = PreprocessingFilter.apply("N.V. Corp.", "strip_dots")
    # "NV Corp"

    result = PreprocessingFilter.apply("Hello World", "strip_spaces")
    # "HelloWorld"

    result = PreprocessingFilter.apply("ABC-123 (test)", "alphanumeric")
    # "ABC123test"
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
        normalized = unicodedata.normalize("NFKD", value)
        ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-zA-Z0-9\s]", "", ascii_text)

    # Common company legal form suffixes (case-insensitive matching).
    # Order matters: longer/dotted forms first to avoid partial matches.
    _COMPANY_SUFFIXES = [
        # Dutch
        r"N\.V\.", r"B\.V\.", r"C\.V\.", "NV", "BV", "CV", "VOF",
        # German
        r"GmbH & Co\. KG", r"GmbH & Co\.KG", "GmbH", "AG", "KG", "OHG", "eG",
        r"e\.V\.",
        # French / Belgian
        r"S\.A\.R\.L\.", r"S\.A\.R\.L", "SARL", r"S\.A\.", "SA", r"S\.A\.S\.",
        "SAS", r"S\.C\.A\.", "SCA", r"S\.N\.C\.", "SNC", "SPRL", "SCRL",
        # Italian
        r"S\.r\.l\.", r"S\.r\.l", "Srl", r"S\.p\.A\.", r"S\.p\.A", "SpA",
        r"S\.a\.s\.", "Sas",
        # Spanish / Portuguese
        r"S\.L\.", "SL", r"S\.A\.", "SA", "Lda", "Ltda",
        # UK / US / International
        "Limited", "Ltd", r"Ltd\.", "Inc", r"Inc\.", "Corp", r"Corp\.",
        "Corporation", "LLC", r"L\.L\.C\.", "LLP", r"L\.L\.P\.",
        "PLC", r"P\.L\.C\.", "Plc",
        # Nordic
        "AB", "A/S", r"A\.S\.", "ApS", "ASA", "HB", "KB", "Oy", "Oyj",
        # Other
        "SE", r"S\.E\.", "EEIG", "EWIV", "SCE",
        r"d\.o\.o\.", "doo", r"d\.d\.", "dd", "AD",
    ]

    # Pre-compiled regex: match any suffix at word boundary (end of string or before punctuation/space)
    _SUFFIX_PATTERN = re.compile(
        r"\b(?:" + "|".join(_COMPANY_SUFFIXES) + r")\.?\s*$",
        re.IGNORECASE,
    )

    @staticmethod
    def strip_company_suffixes(value: str) -> str:
        """Remove common company legal form suffixes from the end of the string.

        Handles suffixes like NV, N.V., GmbH, Ltd., SaRL, S.A., Inc., etc.
        Applied repeatedly until no more suffixes match (handles cases like
        "Company GmbH & Co. KG").

        Args:
            value: Input string (typically a company legal name).

        Returns:
            The string with trailing company suffixes removed and trimmed.
        """
        result = value.strip()
        # Apply repeatedly to handle stacked suffixes (e.g., "GmbH & Co. KG")
        for _ in range(5):  # max iterations to avoid infinite loops
            cleaned = PreprocessingFilter._SUFFIX_PATTERN.sub("", result).strip()
            # Also remove trailing commas or hyphens left behind
            cleaned = re.sub(r"[,\-\s]+$", "", cleaned)
            if cleaned == result:
                break
            result = cleaned
        return result

    @staticmethod
    def strip_spaces(value: str) -> str:
        """Remove all space/whitespace characters from the content.

        Args:
            value: Input string.

        Returns:
            The string with all whitespace characters removed.
        """
        return re.sub(r"\s", "", value)

    @staticmethod
    def alphanumeric(value: str) -> str:
        """Keep only alphanumeric characters [a-zA-Z0-9], remove everything else.

        Args:
            value: Input string.

        Returns:
            String containing only letters and digits.
        """
        return re.sub(r"[^a-zA-Z0-9]", "", value)

    @staticmethod
    def last_part_of_url(value: str) -> str:
        """If the value is a URL, keep only the text after the last '/'.

        Detects URLs by checking for 'http://' or 'https://' prefix.
        If the value is a URL, extracts the last path segment.
        If the value is NOT a URL, returns it unchanged.

        This filter is special: when it extracts a URL tail, subsequent
        filters in the chain are skipped (handled by the pipeline).

        Args:
            value: Input string (possibly a URL).

        Returns:
            The last path segment if URL, or the original string if not.

        Example:
            >>> PreprocessingFilter.last_part_of_url("http://example.org/authority/env-pro")
            'env-pro'
            >>> PreprocessingFilter.last_part_of_url("plain text value")
            'plain text value'
        """
        stripped = value.strip()
        if stripped.startswith("http://") or stripped.startswith("https://"):
            # Extract the text after the last '/'
            last_segment = stripped.rsplit("/", 1)[-1]
            # Also strip any trailing fragment or query (shouldn't be there but defensive)
            last_segment = last_segment.split("#")[0].split("?")[0]
            return last_segment
        return value

    @staticmethod
    def strip_telephone_chars(value: str) -> str:
        """Normalize telephone number strings.

        Process:
            1. Replace leading "00" with "+" (international dialing prefix).
            2. Remove all spaces, hyphens, parentheses, dots, and slashes.
            3. Keep only digits and the leading "+" if present.

        Args:
            value: Input string (typically a phone number).

        Returns:
            Normalized phone string (e.g., "+31205551234").
        """
        result = value.strip()
        # Replace leading 00 with +
        if result.startswith("00"):
            result = "+" + result[2:]
        # Remove spaces, hyphens, parentheses, dots, slashes
        result = re.sub(r"[\s\-\(\)\./]", "", result)
        # Keep only digits and leading +
        if result.startswith("+"):
            return "+" + re.sub(r"[^\d]", "", result[1:])
        return re.sub(r"[^\d]", "", result)

    @staticmethod
    def numeric(value: str) -> str:
        """Keep only digit characters, concatenated as a single string.

        Args:
            value: Input string (e.g., "NL 5765 B").

        Returns:
            String containing only the digits (e.g., "5765").
        """
        return re.sub(r"[^\d]", "", value)

    @staticmethod
    def strip_dots(value: str) -> str:
        """Remove all dot/period characters from the content.

        Args:
            value: Input string.

        Returns:
            The string with all '.' characters removed.
        """
        return value.replace(".", "")

    # Filters that halt the filter chain when they transform the value.
    # If last_part_of_url detects a URL and extracts the tail, no further
    # filters in the chain are applied.
    STOP_FILTERS = {"last_part_of_url"}

    @staticmethod
    def is_stop_filter(filter_name: str) -> bool:
        """Check if a filter halts subsequent processing when it transforms the value."""
        return filter_name in PreprocessingFilter.STOP_FILTERS

    @staticmethod
    def did_transform(filter_name: str, before: str, after: str) -> bool:
        """Check if a stop-filter actually transformed the value (URL was detected)."""
        return filter_name in PreprocessingFilter.STOP_FILTERS and before != after

    @staticmethod
    def apply(value: str, filter_name: str) -> str:
        """Apply the named filter to the given value.

        Args:
            value: The input string to transform.
            filter_name: One of the supported filter names.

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
            case "strip_company_suffixes":
                result = PreprocessingFilter.strip_company_suffixes(value)
            case "strip_telephone_chars":
                result = PreprocessingFilter.strip_telephone_chars(value)
            case "numeric":
                result = PreprocessingFilter.numeric(value)
            case "strip_dots":
                result = PreprocessingFilter.strip_dots(value)
            case "strip_spaces":
                result = PreprocessingFilter.strip_spaces(value)
            case "alphanumeric":
                result = PreprocessingFilter.alphanumeric(value)
            case "last_part_of_url":
                result = PreprocessingFilter.last_part_of_url(value)
            case _:
                raise ValueError(
                    f"Unknown filter: '{filter_name}'. "
                    f"Valid filters: uppercase, lowercase, trim, remove_special_characters, "
                    f"strip_company_suffixes, strip_telephone_chars, numeric, strip_dots, "
                    f"strip_spaces, alphanumeric, last_part_of_url"
                )
        logger.info("preprocessing-apply filter=%s in_len=%d out_len=%d", filter_name, len(value), len(result))
        return result
