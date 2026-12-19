import threading

from runtime.sightclaim import SightClaim


def test_closing_a_sight_claim_while_ok_to_send_waits_keeps_the_claim_exactly_once():
    entered, release = threading.Event(), threading.Event()
    calls = []

    class Request:
        def ok_to_send(self, snapshot, picture):
            calls.append(picture)
            entered.set()
            assert release.wait(2)
            return True

    claim = SightClaim(Request())
    picture = object()

    outcome = []
    thread = threading.Thread(target=lambda: outcome.append(claim.claim(object(), picture)), daemon=True)
    thread.start()
    assert entered.wait(2)
    closed = threading.Event()
    closer = threading.Thread(target=lambda: (claim.close(), closed.set()), daemon=True)
    closer.start()
    assert closed.wait(1)
    release.set()
    thread.join(2)
    closer.join(2)

    assert outcome == [False] and calls == [picture]
    assert claim.claim(object(), picture) is False
    assert calls == [picture]
