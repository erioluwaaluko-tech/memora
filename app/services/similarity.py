"""
Lexical similarity scoring — Phase 6 (EVALUATE).

DISCLOSED ENGINEERING DECISION: this computes a blend of word-level and
character-level TF-IDF cosine similarity (scikit-learn), NOT dense neural
embeddings (e.g. sentence-transformers).

Why: sentence-transformers requires downloading pretrained model weights
from huggingface.co at runtime. That domain is not reachable from this
environment (verified empirically: a direct request returns HTTP 403), so
any code path depending on it would silently fail the moment DEMO_MODE is
off or the assessment is actually exercised — the opposite of "make
important algorithms deterministic where possible" and "optimize for a
reliable hackathon demonstration." TF-IDF cosine similarity needs no
pretrained model or network access at all: it is computed fresh from just
the two texts being compared.

This is a heuristic LEXICAL similarity proxy, not a measure of true
semantic understanding — two answers that mean the same thing in
completely different words (no shared vocabulary at all, in whole-word or
substring form) will score low. See docs/assessment_engine.md for the full
methodology and limitations, and the empirical calibration notes there for
why word-level AND character-level similarity are blended (character
n-grams tolerate morphological variation like "divide"/"dividing" without
needing a stemmer or lemmatizer, which was not accurate enough alone to
reliably separate correct-but-unnamed answers from plausible-but-wrong
ones in calibration testing).

This module is intentionally swappable: if a real embedding model or
hosted embeddings API becomes available later, only this file needs to
change — every caller depends solely on compute_similarity()'s signature.
"""
import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def compute_similarity(text_a: str, text_b: str) -> float:
    """
    Returns a 0-1 lexical similarity score between two texts. 0.0 if
    either text is empty/whitespace-only or shares no vocabulary at all
    (e.g. both consist only of stopwords, leaving an empty vocabulary).
    """
    if not text_a.strip() or not text_b.strip():
        return 0.0
    word_score = _tfidf_cosine(text_a, text_b, analyzer="word", ngram_range=(1, 2), stop_words="english")
    char_score = _tfidf_cosine(text_a, text_b, analyzer="char_wb", ngram_range=(3, 5), stop_words=None)
    return (word_score + char_score) / 2.0


def mentions_any_word(name: str, text: str, *, min_word_length: int = 4) -> bool:
    """
    Loose (not exact-phrase) check for whether any significant word from
    `name` appears as a whole word in `text`. Deliberately loose: an exact
    multi-word phrase match (e.g. requiring the literal substring "Firewall
    Configuration") misses completely natural answers that say "firewall
    rules" instead of the full compound name. Short/common words (below
    `min_word_length`) are excluded to avoid spurious matches.
    """
    words = re.findall(r"[a-zA-Z]+", name.lower())
    text_lower = text.lower()
    return any(
        len(word) >= min_word_length and re.search(rf"\b{re.escape(word)}\b", text_lower)
        for word in words
    )


def _tfidf_cosine(
    text_a: str, text_b: str, *, analyzer: str, ngram_range: tuple[int, int], stop_words: str | None
) -> float:
    vectorizer = TfidfVectorizer(analyzer=analyzer, ngram_range=ngram_range, stop_words=stop_words)
    try:
        matrix = vectorizer.fit_transform([text_a, text_b])
    except ValueError:
        # Empty vocabulary after tokenization/stopword removal (e.g. both
        # texts are only stopwords, or only punctuation) -- no signal.
        return 0.0
    return float(cosine_similarity(matrix[0], matrix[1])[0][0])
