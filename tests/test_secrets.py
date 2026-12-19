"""Where a key comes from, with a fake `security` command."""
import subprocess
from types import SimpleNamespace

from runtime import secrets


def fake(stdout="", code=0, seen=None):
    def run(argv, **kw):
        if seen is not None:
            seen.append(argv)
        return SimpleNamespace(stdout=stdout, returncode=code)
    return run


def test_the_environment_wins_and_the_keychain_is_not_asked():
    seen = []
    assert secrets.get("K", run=fake("from-keychain", seen=seen), environ={"K": "from-env"}) == "from-env"
    assert seen == []


def test_the_keychain_answers_when_the_environment_has_nothing():
    assert secrets.get("K", run=fake("abc\n"), environ={}) == "abc"
    assert secrets.get("K", run=fake("", code=44), environ={}) is None


def test_store_replaces_an_older_key():
    seen = []
    assert secrets.store("K", "v", run=fake(seen=seen)) is True
    assert seen[0][1:3] == ["add-generic-password", "-U"] and seen[0][-1] == "v"


def keychain(entries, seen):
    """A fake `security` that holds {(service, account): value} and records each call."""
    def run(argv, **kw):
        seen.append(argv)
        service, account = argv[argv.index("-s") + 1], argv[argv.index("-a") + 1]
        value = entries.get((service, account))
        return SimpleNamespace(stdout=(value or "") + "\n", returncode=0 if value else 44)
    return run


def test_a_key_stored_only_under_the_older_service_is_still_read():
    seen = []
    run = keychain({("che", "K"): "old"}, seen)

    assert secrets.get("K", run=run, environ={}) == "old"
    assert secrets.stored("K", run=run) is True
    assert all(argv[1] == "find-generic-password" for argv in seen)


def test_the_new_service_wins_and_the_older_one_is_not_asked():
    seen = []
    run = keychain({("freefall", "K"): "new", ("che", "K"): "old"}, seen)

    assert secrets.get("K", run=run, environ={}) == "new"
    assert [argv[argv.index("-s") + 1] for argv in seen] == ["freefall"]


def test_a_new_key_is_stored_under_the_new_service_only():
    seen = []

    assert secrets.store("K", "v", run=fake(seen=seen)) is True
    assert len(seen) == 1 and seen[0][seen[0].index("-s") + 1] == "freefall"


def test_a_timed_out_store_fails_without_the_key_reaching_any_output(capsys, caplog):
    secret = "sk-fake-secret-0123456789"

    def timing_out(argv, **kw):
        raise subprocess.TimeoutExpired(cmd=argv, timeout=kw.get("timeout", 10))

    stored = secrets.store("K", secret, run=timing_out)

    captured = capsys.readouterr()
    assert stored is False
    assert secret not in captured.out + captured.err + caplog.text


def test_availability_never_requests_a_password_or_retries_after_denial():
    seen = []
    assert secrets.stored("K", run=keychain({("che", "K"): "legacy"}, seen))
    assert len(seen) == 2
    assert all("-w" not in call and "-g" not in call for call in seen)

    seen.clear()
    assert not secrets.stored("K", run=fake(code=1, seen=seen))
    assert len(seen) == 1
