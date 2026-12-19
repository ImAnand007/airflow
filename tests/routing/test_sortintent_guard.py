"""Price-order words only sort a results page when the clause is actually a sort request."""
import pytest

from runtime.fast import BRAIN, READY, Router

EBAY = "https://www.ebay.com/sch/i.html?_nkw=keyboard"
AMAZON = "https://www.amazon.com/s?k=teclado"
MERCADO_LIBRE = "https://listado.mercadolibre.com.ar/zapatillas"


def router() -> Router:
    """Build a router on fake apps and no browser lookup."""
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None

    return rules


@pytest.mark.parametrize(("text", "code", "site"), [
    ("delete the cheapest item", "en", EBAY),
    ("remove the cheapest one", "en", AMAZON),
    ("buy the cheapest laptop", "en", EBAY),
    ("add the cheapest to cart", "en", AMAZON),
    ("borrá el más barato", "es", MERCADO_LIBRE),
    ("eliminá el más barato", "es", AMAZON),
    ("comprá el más barato", "es", MERCADO_LIBRE),
    ("agregá el más barato al carrito", "es", AMAZON),
])
def test_a_dangerous_command_about_the_cheapest_item_never_sorts_or_runs(
        text: str, code: str, site: str) -> None:
    """A price extreme inside an action clause is not a sort request or a ready action."""
    steps = router().parse(text, code, final=True, site=site)

    assert all(step.status == BRAIN for step in steps)
    assert all(step.line is None for step in steps)


@pytest.mark.parametrize(("text", "code", "site"), [
    ("show me the cheapest laptop", "en", AMAZON),
    ("the cheapest phone", "en", EBAY),
    ("which is the cheapest", "en", AMAZON),
    ("i want the cheapest one", "en", EBAY),
    ("mostrame la notebook más barata", "es", MERCADO_LIBRE),
    ("la notebook más barata", "es", AMAZON),
    ("cuál es la más barata", "es", MERCADO_LIBRE),
    ("quiero la más barata", "es", AMAZON),
])
def test_an_ambiguous_shopping_prompt_does_not_sort_by_price(
        text: str, code: str, site: str) -> None:
    """Asking about a cheapest product is not the same as asking to order the results."""
    steps = router().parse(text, code, final=True, site=site)

    assert all(step.status != READY for step in steps)
    assert all(step.line is None for step in steps)


@pytest.mark.parametrize(("text", "code", "site", "suffix"), [
    ("cheapest first", "en", EBAY, '&_sop=15"'),
    ("cheapest", "en", AMAZON, "s=price-asc-rank\""),
    ("sort by lowest price", "en", EBAY, '&_sop=15"'),
    ("show me the cheapest", "en", AMAZON, "s=price-asc-rank\""),
    ("highest price", "en", EBAY, '&_sop=16"'),
    ("de menor a mayor", "es", MERCADO_LIBRE, '_OrderId_PRICE_NoIndex_True"'),
    ("ordená por menor precio", "es", MERCADO_LIBRE, '_OrderId_PRICE_NoIndex_True"'),
    ("mostrame los más caros", "es", AMAZON, "s=price-desc-rank\""),
    ("precio ascendente", "es", MERCADO_LIBRE, '_OrderId_PRICE_NoIndex_True"'),
])
def test_explicit_short_sort_requests_still_order_the_results(
        text: str, code: str, site: str, suffix: str) -> None:
    """Bare price orders and framed sort requests keep producing the sorted address."""
    steps = router().parse(text, code, final=True, site=site)

    assert len(steps) == 1
    assert steps[0].status == READY
    assert steps[0].line is not None and steps[0].line.endswith(suffix)
