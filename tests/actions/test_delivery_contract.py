from runtime.background import Delivery, as_result
from runtime.effects import Effect
from runtime.result import FAILED, Result


def test_result_and_delivery_keep_their_positional_fields_with_an_explicit_effect() -> None:
    result = Result("done", "type", "detail", None, None, 1.0, "label", "app", "target", True)
    verified = Result("done", "type", effect=Effect.VERIFIED)
    delivery = Delivery("ax-press", True, "", False, False, False)

    assert result.detail == "detail" and result.new_tab and not result.verified
    assert verified.verified and verified.effect is Effect.VERIFIED
    assert delivery.effect is Effect.UNCERTAIN


def test_empty_or_claimed_success_without_evidence_cannot_verify_a_delivery() -> None:
    for detail in ("", "read back"):
        receipt = as_result(Delivery("ax-press", True, detail), "press #1")
        assert receipt is not None and not receipt.verified
    assert not Result(FAILED, "press #1", effect=Effect.VERIFIED).verified
