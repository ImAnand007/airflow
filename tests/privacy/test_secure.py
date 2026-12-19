"""Tests for runtime.secure: secure input and the period-substitution setting.

The Carbon library and `defaults` are injected as fakes, so nothing here loads a framework or
runs a command.
"""
from collections import namedtuple

import pytest

from runtime import secure

Completed = namedtuple("Completed", "returncode stdout stderr")


class FakeLib:
    def __init__(self, value=True, boom=False):
        self.value, self.boom = value, boom

    def IsSecureEventInputEnabled(self):
        if self.boom:
            raise AttributeError("IsSecureEventInputEnabled")   # what ctypes raises when absent
        return self.value


def test_secure_input_active_reads_the_library():
    assert secure.secure_input_active(FakeLib(True)) is True
    assert secure.secure_input_active(FakeLib(False)) is False


def test_secure_input_active_fails_closed_when_it_cannot_be_asked():
    assert secure.secure_input_active(FakeLib(boom=True)) is True


class FakeUnreadableLib:
    def IsSecureEventInputEnabled(self):
        raise OSError("Carbon is unavailable")


def test_secure_input_active_fails_closed_when_the_probe_raises_oserror():
    assert secure.secure_input_active(FakeUnreadableLib()) is True


class FakeDefaults:
    """Stands in for `defaults`: keeps the value and records every call."""

    def __init__(self, value="1", readable=True):
        self.value, self.readable, self.calls = value, readable, []

    def __call__(self, argv, **kw):
        self.calls.append(list(argv))
        if argv[1] == "read":
            if not self.readable:
                return Completed(1, "", "not found")
            return Completed(0, self.value + "\n", "")
        self.value = argv[-1]
        return Completed(0, "", "")


def test_period_substitution_restores_the_users_value_on_exit():
    run = FakeDefaults("1")
    with secure.period_substitution(run):
        assert run.value == "0"
    assert run.value == "1"
    assert run.calls[0][1] == "read"
    assert run.calls[1][1] == "write" and run.calls[1][-1] == "0"
    assert run.calls[2][1] == "write" and run.calls[2][-1] == "1"


def test_period_substitution_restores_after_an_exception():
    run = FakeDefaults("1")
    with pytest.raises(ValueError):
        with secure.period_substitution(run):
            raise ValueError("boom")
    assert run.value == "1"


def test_period_substitution_leaves_it_alone_when_off():
    run = FakeDefaults("0")
    with secure.period_substitution(run):
        assert run.value == "0"
    assert all(call[1] == "read" for call in run.calls)


def test_period_substitution_does_nothing_when_unreadable():
    run = FakeDefaults("1", readable=False)
    with secure.period_substitution(run):
        pass
    assert run.value == "1"
    assert all(call[1] == "read" for call in run.calls)
