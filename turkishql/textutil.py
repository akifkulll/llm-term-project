"""Turkish-aware text normalisation used by schema/value linking and example retrieval."""
from __future__ import annotations

import re

_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})
_FOLD = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"})
_TOKEN = re.compile(r"[0-9a-zçğıöşüâîû$]+")


def tr_lower(text: str) -> str:
    """Lowercase with Turkish rules (I -> ı, İ -> i). Python's str.lower() gets these wrong."""
    return text.translate(_TR_LOWER).lower()


def fold(text: str) -> str:
    """Lowercase + strip Turkish diacritics, so 'Kadıköy', 'kadikoy' and 'KADIKÖY' compare equal."""
    return tr_lower(text).translate(_FOLD)


def tokens(text: str) -> list[str]:
    """Folded word tokens. Apostrophe suffixes are split off ("Ankara'daki" -> "ankara", "daki")."""
    return _TOKEN.findall(fold(text))


def stem(token: str, n: int = 5) -> str:
    """Very light stemming for an agglutinative language: keep the first n characters."""
    return token[:n]


def token_matches(word: str, token: str) -> bool:
    """True if `token` (from the question) is `word` with optional Turkish suffixes.
    A trailing "$" on `word` forces an exact match ("yaş$" must not match "yaşayan")."""
    if word.endswith("$"):
        return token == word[:-1]
    if len(word) < 3:
        return token == word
    return token.startswith(word)


def phrase_in(phrase: str, question_tokens: list[str]) -> bool:
    """Multi-word phrase match: all words equal, the last may carry a suffix ("kredi kartıyla")."""
    words = tokens(phrase)
    if not words:
        return False
    n = len(words)
    for i in range(len(question_tokens) - n + 1):
        window = question_tokens[i : i + n]
        if all(w == t for w, t in zip(words[:-1], window[:-1])) and token_matches(words[-1], window[-1]):
            return True
    return False
