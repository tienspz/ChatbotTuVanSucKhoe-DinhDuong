import re
import unicodedata


NON_ALPHANUMERIC_PATTERN = re.compile(r"[^a-z0-9]+")


def normalize_lookup_text(value: str) -> str:
    """Normalize Vietnamese text for deterministic, accent-insensitive lookup."""
    decomposed = unicodedata.normalize("NFKD", value).casefold()
    without_marks = "".join(
        character
        for character in decomposed
        if unicodedata.category(character) != "Mn"
    ).replace("đ", "d")
    return NON_ALPHANUMERIC_PATTERN.sub(" ", without_marks).strip()
