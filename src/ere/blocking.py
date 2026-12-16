"""
Blocking Key Module
===================

Computes deterministic blocking keys from extracted entity properties.
Used to partition the search space and reduce the number of similarity
comparisons at scale.

Multiple keys per entity ensure that typos in one field don't prevent
matching via another key.
"""

import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)


def compute_blocking_keys(parsed_representation: Optional[str]) -> list[str]:
    """Compute blocking keys from an entity's parsed_representation JSON.

    Produces multiple keys to reduce false negatives:
    1. country_code + "_" + first 4 chars of legal_name (uppercased)
    2. First 6 chars of legal_identifier (uppercased), prefixed with "ID_"

    Returns an empty list if no properties are available (signals: skip blocking).

    Args:
        parsed_representation: JSON string of extracted key=value pairs.

    Returns:
        List of blocking key strings. Empty if properties are missing.
    """
    if not parsed_representation:
        return []

    try:
        props = json.loads(parsed_representation)
    except (json.JSONDecodeError, TypeError):
        return []

    keys: list[str] = []

    # Key 1: country_code + first 4 chars of legal_name
    country = (props.get("country_code") or "").strip().upper()
    legal_name = (props.get("legal_name") or "").strip().upper()
    if country and legal_name and len(legal_name) >= 4:
        keys.append(f"{country}_{legal_name[:4]}")

    # Key 2: First 6 chars of legal_identifier
    legal_id = (props.get("legal_identifier") or "").strip().upper()
    if legal_id and len(legal_id) >= 6:
        keys.append(f"ID_{legal_id[:6]}")

    return keys
