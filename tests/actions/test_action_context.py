from __future__ import annotations

from runtime import me
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.executor import DONE, DRY, FAILED, Executor
from runtime.safety import AllowAll, Confirmer, Risk, StopFlag

APP = {"name": "App", "bundle_id": "app", "pid": 1}


class FakeReader:
    def front(self) -> dict[str, object]:
        return dict(APP)


class FakeExecutor(Executor):
    def __init__(self, confirmer: Confirmer | None = None, secure: bool = False) -> None:
        super().__init__(FakeReader(), confirmer or AllowAll(), StopFlag())
        self.typed: list[str] = []
        self.secure = secure

    def _secure(self) -> bool:
        return self.secure

    def _type_text(self, text: str) -> bool:
        self.typed.append(text)
        return True


class FailingExecutor(FakeExecutor):
    def _type_text(self, text: str) -> bool:
        raise RuntimeError("boom")


class NestedConfirmer(Confirmer):
    def __init__(self, executor: Executor) -> None:
        self.executor = executor
        self.calls = 0

    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        self.calls += 1

        if self.calls == 1:
            self.executor.run(parse_line('type "{me.email}"'), screen(), lang_code)

        return True


def screen() -> Snapshot:
    return Snapshot(app=dict(APP), elements=[])


def test_a_filled_secret_is_cleared_after_typing() -> None:
    executor = FakeExecutor(secure=True)
    executor.vault = me.Vault(secrets=["hunter2"])
    action = parse_line('type "{secret.1}"')

    result = executor.run(action, screen(), "en")

    assert result.status == DONE and executor.typed == ["hunter2"]
    assert result.action == 'type "{secret.1}"'
    assert getattr(executor._ctx, "text", None) is None


def test_a_filled_profile_value_is_cleared_after_a_dry_run_early_return() -> None:
    executor = Executor(FakeReader(), AllowAll(), StopFlag(), dry_run=True)
    executor.vault = me.Vault(profile_data={"email": "ada@example.com"})

    result = executor.run(parse_line('type "{me.email}"'), screen(), "en")

    assert result.status == DRY
    assert getattr(executor._ctx, "text", None) is None


def test_a_filled_profile_value_is_cleared_when_typing_raises() -> None:
    executor = FailingExecutor()
    executor.vault = me.Vault(profile_data={"email": "ada@example.com"})

    result = executor.run(parse_line('type "{me.email}"'), screen(), "en")

    assert result.status == FAILED and result.detail == "RuntimeError: boom"
    assert getattr(executor._ctx, "text", None) is None


def test_a_nested_run_restores_the_outer_resolved_text() -> None:
    executor = FakeExecutor(secure=True)
    executor.vault = me.Vault(profile_data={"email": "ada@example.com"}, secrets=["hunter2"])
    executor.confirmer = NestedConfirmer(executor)

    result = executor.run(parse_line('type "{secret.1}"'), screen(), "en")

    assert result.status == DONE
    assert executor.typed == ["ada@example.com", "hunter2"]
    assert getattr(executor._ctx, "text", None) is None
