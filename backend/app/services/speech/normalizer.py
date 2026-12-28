"""Context-aware Indian restaurant terminology and rupee currency normalizer.

All dish-name corrections are gated on restaurant command/domain context so unrelated
natural-language speech is never modified. Indonesian rupiah ('Rp.') and bare numbers
without explicit Indian rupee markers are intentionally left untouched.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

_RESTAURANT_CONTEXT_RE = re.compile(
    r"\b("
    r"add|create|change|update|set|delete|remove|rename|mark|price|prices|menu|item|items|dish|dishes|combo"
    r"|rupee|rupees|rs\.?|inr"
    r"|dosa|dosas|idli|idlis|idly|idlies|idlys|vada|paneer|panir|paner|biryani|biriyani|briyani"
    r"|masala|tikka|naan|roti|paratha|sambar|chutney|chai|coffee|curry"
    r")\b|₹",
    re.IGNORECASE,
)

# Matches "Add those of 500..." only when preceded by a menu verb and followed by a price amount.
_THOSE_OF_DOSA_RE = re.compile(
    r"\b(add|create|change|update|delete|remove|order|make)\s+those\s+of\s+(?=(?:₹|rs\.?\s*|inr\s*)?\d)",
    re.IGNORECASE,
)

# Matches "<dish-modifier> doses" OR "<qty> doses" only when clear restaurant context exists
# (never triggers on medical prose like "Take two doses after lunch.").
_DOSES_RE = re.compile(
    r"\b(masala|rava|plain|ghee|onion|cheese|mysore|set|paper|one|two|three|four|five|\d+)\s+(doses)\b",
    re.IGNORECASE,
)

_IDLI_PLURAL_RE = re.compile(r"\b(idlies|idlys)\b", re.IGNORECASE)
_IDLI_SINGULAR_RE = re.compile(r"\bidly\b", re.IGNORECASE)
_PANEER_RE = re.compile(r"\b(panir|paner)\b", re.IGNORECASE)
_BIRYANI_RE = re.compile(r"\b(biriyani|briyani)\b", re.IGNORECASE)

# Explicit Indian rupee markers ONLY (never matches Indonesian 'Rp' / 'Rp.' or bare numbers).
_RUPEE_SUFFIX_RE = re.compile(r"\b(\d[\d,]*(?:\.\d{1,2})?)\s*(?:rupees?|rs\.?|inr)\b", re.IGNORECASE)
_RUPEE_PREFIX_RE = re.compile(r"\b(?:rs\.?|inr)\s*(\d[\d,]*(?:\.\d{1,2})?)\b", re.IGNORECASE)
_MULTISPACE_RE = re.compile(r"\s{2,}")


@dataclass(frozen=True)
class NormalizedTranscript:
    raw_text: str
    text: str
    corrections: tuple[str, ...] = ()


def _match_case(template: str, replacement: str) -> str:
    if template.isupper():
        return replacement.upper()
    if template[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def _has_restaurant_context(text: str) -> bool:
    return bool(_RESTAURANT_CONTEXT_RE.search(text))


def normalize_restaurant_transcript(raw_text: str) -> NormalizedTranscript:
    """Apply safe, context-gated Indian menu vocabulary and rupee formatting."""
    original = (raw_text or "").strip()
    if not original:
        return NormalizedTranscript(raw_text=original, text="", corrections=())

    text = original
    corrections: list[str] = []

    if _has_restaurant_context(text):
        def _repl_those_of(m: re.Match[str]) -> str:
            corrections.append("those_of->dosa_for")
            return f"{m.group(1)} dosa for "

        text = _THOSE_OF_DOSA_RE.sub(_repl_those_of, text)

        def _repl_doses(m: re.Match[str]) -> str:
            corrections.append("doses->dosas")
            return f"{m.group(1)} {_match_case(m.group(2), 'dosas')}"

        text = _DOSES_RE.sub(_repl_doses, text)

        def _repl_idlies(m: re.Match[str]) -> str:
            corrections.append(f"{m.group(1).lower()}->idlis")
            return _match_case(m.group(1), "idlis")

        text = _IDLI_PLURAL_RE.sub(_repl_idlies, text)

        def _repl_idly(m: re.Match[str]) -> str:
            corrections.append("idly->idli")
            return _match_case(m.group(0), "idli")

        text = _IDLI_SINGULAR_RE.sub(_repl_idly, text)

        def _repl_paneer(m: re.Match[str]) -> str:
            corrections.append(f"{m.group(1).lower()}->paneer")
            return _match_case(m.group(1), "paneer")

        text = _PANEER_RE.sub(_repl_paneer, text)

        def _repl_biryani(m: re.Match[str]) -> str:
            corrections.append(f"{m.group(1).lower()}->biryani")
            return _match_case(m.group(1), "biryani")

        text = _BIRYANI_RE.sub(_repl_biryani, text)

    # Normalize explicit Indian rupee markers ONLY (leaves 'Rp.' and bare numbers untouched)
    def _repl_suffix(m: re.Match[str]) -> str:
        corrections.append("currency_suffix->inr_symbol")
        return f"₹{m.group(1)}"

    def _repl_prefix(m: re.Match[str]) -> str:
        corrections.append("currency_prefix->inr_symbol")
        return f"₹{m.group(1)}"

    text = _RUPEE_SUFFIX_RE.sub(_repl_suffix, text)
    text = _RUPEE_PREFIX_RE.sub(_repl_prefix, text)
    text = _MULTISPACE_RE.sub(" ", text).strip()

    return NormalizedTranscript(
        raw_text=original,
        text=text,
        corrections=tuple(corrections),
    )
