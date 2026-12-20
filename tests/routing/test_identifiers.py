from urllib.parse import parse_qs, urlsplit

import pytest

from runtime.fast import Router


@pytest.mark.parametrize(("code", "request_text", "expected"), [
    ("es", "Buscame sobre una RX noventa setenta", "RX 9070"),
    ("es", "buscame sobre una RX 9070", "RX 9070"),
    ("es", "busca un video sobre una RX noventa setenta en youtube", "RX 9070"),
    ("es", "busca precio de ZX cuatro cero ocho cero", "precio de ZX 4080"),
    ("en", "search for an MX forty ninety review", "MX 4090 review"),
    ("en", "search for AX 30 seventy", "AX 3070"),
    ("es", "busca canciones de los noventa", "canciones de los noventa"),
    ("es", 'buscame "RX noventa setenta"', "RX noventa setenta"),
    ("en", "search for twenty thirty predictions", "twenty thirty predictions"),
    ("es", "busca AX noventa y siete", "AX noventa y siete"),
])
def test_search_identifiers_keep_numeric_groups(code: str, request_text: str, expected: str) -> None:
    router = Router(is_folder=lambda _: False)
    router._apps_index = lambda: {}
    step, = router.parse(request_text, code, final=True)

    assert step.line and step.line.startswith("open_url ")
    query = parse_qs(urlsplit(step.line.split('"')[1]).query)
    assert next(iter(query.values())) == [expected]
