"""
Unit tests for app.services.similarity.

Note: this module's core LIMITATION (cannot reliably recognize
zero-lexical-overlap paraphrases) is tested at the assessment_engine
level, not here -- these tests cover the mechanics of the function itself
(bounds, edge cases, the mention-check helper), not its semantic ceiling.
"""
from app.services.similarity import compute_similarity, mentions_any_word


def test_identical_text_scores_high():
    text = "The practice of dividing a network into smaller pieces."
    assert compute_similarity(text, text) > 0.9


def test_completely_different_text_scores_low():
    a = "The practice of dividing a network into smaller sub-networks."
    b = "Bananas are a good source of potassium and fiber."
    assert compute_similarity(a, b) < 0.1


def test_empty_strings_score_zero():
    assert compute_similarity("", "something") == 0.0
    assert compute_similarity("something", "") == 0.0
    assert compute_similarity("", "") == 0.0
    assert compute_similarity("   ", "something") == 0.0


def test_only_stopwords_does_not_crash():
    assert compute_similarity("the a to of", "in on at by") == 0.0


def test_score_is_bounded_zero_to_one():
    a = "dividing a network into smaller sub-networks for routing efficiency"
    b = "splitting a network into distinct zones for traffic control"
    score = compute_similarity(a, b)
    assert 0.0 <= score <= 1.0


def test_partial_overlap_scores_between_none_and_identical():
    a = "dividing a network into smaller sub-networks for routing efficiency"
    b = "dividing a network into smaller pieces for organization"
    partial = compute_similarity(a, b)
    identical = compute_similarity(a, a)
    unrelated = compute_similarity(a, "bananas are a good source of potassium")
    assert unrelated < partial < identical


def test_mentions_any_word_exact_single_word_name():
    assert mentions_any_word("Subnetting", "I think subnetting is the answer here.") is True
    assert mentions_any_word("Subnetting", "There is no relevant answer here.") is False


def test_mentions_any_word_loose_partial_match_for_compound_name():
    """The core reason this check is loose rather than exact-phrase: a
    natural answer says 'firewall rules', not the literal compound name
    'Firewall Configuration'."""
    assert mentions_any_word("Firewall Configuration", "write firewall rules for this") is True
    assert mentions_any_word("Firewall Configuration", "nothing related here at all") is False


def test_mentions_any_word_respects_min_word_length():
    # Neither "IP" nor "of" clears a min_word_length of 4, even though
    # "ip" literally appears in the text -- short words are excluded.
    assert mentions_any_word("IP", "there is an ip address in this sentence", min_word_length=4) is False


def test_mentions_any_word_uses_word_boundaries_not_substrings():
    assert mentions_any_word("Configuration", "preconfigurationally speaking") is False
