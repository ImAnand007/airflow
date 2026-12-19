"""Tests for runtime/answerevidence.py: evidence checking of planner answers.

Uses only fakes: no real screen, network, or installed apps.
"""
from __future__ import annotations

from runtime import answerevidence
from runtime.axtree import Element, Snapshot


def _snapshot_with(*labels: str) -> Snapshot:
    elements = [
        Element(id=i + 1, role="AXButton", kind="button", label=label, handle=f"h{i + 1}")
        for i, label in enumerate(labels)
    ]
    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 1}, elements=elements)


def _snapshot_with_texts(elements: list[tuple[str, str]], texts: list[str] | None = None) -> Snapshot:
    els = [
        Element(id=i + 1, role=role, kind="button" if "utton" in role else "row", label=label, handle=f"h{i + 1}")
        for i, (role, label) in enumerate(elements)
    ]
    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 1},
                    elements=els, texts=texts or [])


class TestIsFactClaim:
    def test_number_makes_fact(self):
        assert answerevidence.is_fact_claim("The price is $150", "en")

    def test_imperative_is_not_fact(self):
        assert not answerevidence.is_fact_claim("you should check the settings", "en")

    def test_recommendation_is_not_fact(self):
        assert not answerevidence.is_fact_claim("I recommend trying again", "en")

    def test_state_is_fact(self):
        assert answerevidence.is_fact_claim("the button says Submit", "en")

    def test_advice_marker_overrides_fact_marker(self):
        result = answerevidence.is_fact_claim("I suggest it costs $5", "en")
        assert not result

    def test_es_fact_con_numero(self):
        assert answerevidence.is_fact_claim("tiene 42 resultados", "es")

    def test_es_consejo(self):
        assert not answerevidence.is_fact_claim("te recomiendo que lo abras", "es")

    def test_es_estado_es_fact(self):
        assert answerevidence.is_fact_claim("el botón dice Enviar", "es")

    def test_empty_is_not_fact(self):
        assert not answerevidence.is_fact_claim("", "en")


class TestCheckAnswerHasEvidence:
    def test_answer_with_number_seen_on_screen(self):
        snap = _snapshot_with("Price: $150", "Buy now")
        result = answerevidence.check_answer("The price is $150", snap, None, False, "en")
        assert result.all_facts_backed

    def test_answer_with_number_not_on_screen(self):
        snap = _snapshot_with("Price: $100", "Buy now")
        result = answerevidence.check_answer("The price is $150", snap, None, False, "en")
        assert not result.all_facts_backed

    def test_answer_with_no_screen_data_requires_evidence(self):
        result = answerevidence.check_answer("It costs 20 dollars", None, None, False, "en")
        assert not result.all_facts_backed

    def test_pure_advice_passes_without_evidence(self):
        snap = _snapshot_with("Settings")
        result = answerevidence.check_answer("You should check the settings page", snap, None, False, "en")
        assert result.all_facts_backed

    def test_long_answer_without_evidence_is_flagged(self):
        long_answer = "This is a very long answer that goes on and on and on and on and on " \
            "with way more than fifty words total in this sentence that keeps going forever " \
            "and ever and ever and ever and ever and ever and ever and ever and ever"
        result = answerevidence.check_answer(long_answer, None, None, False, "en")
        assert not result.all_facts_backed

    def test_long_answer_with_evidence_passes(self) -> None:
        rows = [
            'The workshop starts at 10 in the main hall with a short introduction to the tools.',
            'The morning session covers design and testing with examples from the sample project.',
            'The afternoon session includes a guided exercise and time for questions about the material.',
            'Participants can download the slides and exercise files after the workshop.',
        ]
        snap = _snapshot_with_texts([], rows)

        result = answerevidence.check_answer(' '.join(rows), snap, None, False, 'en')

        assert result.all_facts_backed

    def test_picture_counts_as_evidence_when_set(self):
        result = answerevidence.check_answer("It shows 5 items", None, None, True, "en")

        assert result.all_facts_backed
        assert result.claims[0].evidence_source == "picture"

    def test_picture_does_not_count_when_set_false(self):
        policy = answerevidence.Policy(picture_is_evidence=False)
        result = answerevidence.check_answer("It shows 5 items", None, None, True, "en", policy=policy)

        assert not result.all_facts_backed

    def test_read_text_provides_evidence(self):
        snap = Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome"}, elements=[])
        read = ["The page says: total 42 repositories"]
        result = answerevidence.check_answer("You have 42 repositories", snap, read, False, "en")
        assert result.all_facts_backed

    def test_read_text_missing_number_fails(self):
        snap = Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome"}, elements=[])
        read = ["The page says: total 30 repositories"]
        result = answerevidence.check_answer("You have 42 repositories", snap, read, False, "en")
        assert not result.all_facts_backed

    def test_claimed_label_matches_screen_label(self):
        snap = _snapshot_with("Inbox (3)", "Drafts", "Sent")
        result = answerevidence.check_answer("Your inbox has 3 unread messages", snap, None, False, "en")
        assert result.all_facts_backed

    def test_multiple_fact_sentences_mixed(self):
        snap = _snapshot_with("Price: $500", "In stock")
        result = answerevidence.check_answer("The price is $500. You should buy it now.", snap, None, False, "en")
        assert result.all_facts_backed

    def test_mixed_facts_some_missing(self):
        snap = _snapshot_with("Price: $500")
        result = answerevidence.check_answer("The price is $500. There are 3 in stock.", snap, None, False, "en")
        assert not result.all_facts_backed

    def test_es_consejo_con_hecho_faltante(self):
        snap = _snapshot_with("Precio: $500")
        result = answerevidence.check_answer(
            "El precio es $500. Quedan 3 en stock. Te recomiendo comprarlo.", snap, None, False, "es",
        )
        assert not result.all_facts_backed

    def test_require_evidence_false_skips_check(self):
        policy = answerevidence.Policy(require_evidence_for_facts=False)
        result = answerevidence.check_answer("There are 100 items", None, None, False, "en", policy=policy)

        assert result.all_facts_backed
        assert not result.any_evidence

    def test_chess_board_missing_abstains(self):
        result = answerevidence.check_answer("White has a slight advantage", None, None, False, "en")
        assert not result.all_facts_backed

    def test_visible_tile_feedback_passes_with_snapshot(self):
        snap = _snapshot_with("Tile B3", "Piece: King", "Position: d5")
        result = answerevidence.check_answer("The king is on d5", snap, None, False, "en")
        assert result.all_facts_backed

    def test_visible_tile_feedback_missing_snapshot(self):
        result = answerevidence.check_answer("The king is on d5", None, None, False, "en")
        assert not result.all_facts_backed


class TestRepair:
    def test_rejected_row_removed(self):
        result = answerevidence.repair(
            "The price is $500. There are 3 in stock. You should buy it.",
            "Price: $500", "en",
        )
        assert "price" not in result.lower()

    def test_rejected_row_keeps_advice(self):
        result = answerevidence.repair(
            "The price is $500. You should buy it now.",
            "$500", "en",
        )
        assert "buy" in result.lower()

    def test_all_removed_falls_back(self):
        result = answerevidence.repair("The price is $500", "$500", "en")
        assert result

    def test_es_reparacion(self):
        result = answerevidence.repair(
            "El precio es $500. Quedan 3. Te conviene comprar.",
            "$500", "es",
        )
        assert "Corrijo" in result

    def test_nothing_to_remove_returns_original(self):
        result = answerevidence.repair("You should buy it", "unrelated", "en")
        assert "buy" in result.lower()

    def test_rejected_row_fold_matching(self):
        result = answerevidence.repair(
            "The PRICE is $500. You should buy it.", "price", "en",
        )
        assert "$500" not in result


class TestEvidenceCheckClaims:
    def test_claims_list_facts_and_advice(self):
        snap = _snapshot_with("Total: 42", "Public")
        result = answerevidence.check_answer(
            "You have 42 total repositories. You should organize them.", snap, None, False, "en",
        )
        assert len(result.claims) > 0
        fact_claims = [c for c in result.claims if c.is_fact]
        advice_claims = [c for c in result.claims if not c.is_fact]
        assert len(fact_claims) >= 1
        assert len(advice_claims) >= 1

    def test_fact_claim_lacks_evidence(self):
        snap = _snapshot_with("Total: 30")
        result = answerevidence.check_answer("You have 42 repositories", snap, None, False, "en")
        fact = result.claims[0]
        assert fact.is_fact
        assert not fact.has_evidence


class TestIntegration:
    def test_check_from_session_pattern(self):
        snap = _snapshot_with("Stars: 128", "Forks: 54")
        check = answerevidence.check_answer("This repo has 128 stars", snap, None, False, "en")
        assert check.all_facts_backed
        assert not check.suggestion

    def test_check_without_screen_suggests_remedy(self):
        check = answerevidence.check_answer("There are 100 items left", None, None, False, "en")
        assert not check.all_facts_backed
        assert check.suggestion

    def test_check_with_only_picture_differentiates(self):
        check = answerevidence.check_answer("The button is blue", None, None, True, "en")
        assert check.picture_available
        assert check.all_facts_backed

    def test_empty_answer_is_checked(self):
        check = answerevidence.check_answer("", None, None, False, "en")
        assert check.any_evidence is False

    def test_none_snapshot_and_no_read_yields_no_evidence(self):
        check = answerevidence.check_answer("It costs $5", None, [], False, "en")
        assert not check.any_evidence

    def test_read_results_detected(self):
        snap = Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome"})
        check = answerevidence.check_answer("ok", snap, ["page text here"], False, "en")
        assert check.read_results
