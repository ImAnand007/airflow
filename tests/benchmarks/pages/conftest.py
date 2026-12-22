import pytest

from tests.support.javascript import find_engine, run_javascript
from tests.support.pages import Evaluate, harness


@pytest.fixture(scope="session")
def evaluate(tmp_path_factory: pytest.TempPathFactory) -> Evaluate:
    """Evaluate JavaScript with the pages, their solvers and a fake browser, or skip where nothing runs it."""
    engine = find_engine()
    if engine is None:
        pytest.skip("no JavaScript engine on this computer")

    return lambda expression: run_javascript(engine, harness(expression), tmp_path_factory.mktemp("pages"))
