"""A shop's results by price, where the site's way of ordering is known: by rule, with no model."""
from runtime.fast import BRAIN, READY, Router, site_sort_url


def test_the_address_of_the_same_results_in_another_order():
    assert site_sort_url("https://listado.mercadolibre.com.ar/zapatillas", "low") == \
        "https://listado.mercadolibre.com.ar/zapatillas_OrderId_PRICE_NoIndex_True"
    assert site_sort_url("https://listado.mercadolibre.com.ar/zapatillas_OrderId_PRICE_NoIndex_True", "high") == \
        "https://listado.mercadolibre.com.ar/zapatillas_OrderId_PRICE*DESC_NoIndex_True"
    assert site_sort_url("https://www.ebay.com/sch/i.html?_nkw=mechanical+keyboard", "low") == \
        "https://www.ebay.com/sch/i.html?_nkw=mechanical+keyboard&_sop=15"
    assert site_sort_url("https://www.ebay.com/sch/i.html?_nkw=x&_sop=15", "high") == "https://www.ebay.com/sch/i.html?_nkw=x&_sop=16"
    assert site_sort_url("https://www.amazon.com/s?k=teclado", "low") == "https://www.amazon.com/s?k=teclado&s=price-asc-rank"


def test_a_page_that_is_not_results_or_a_site_that_is_not_known_gives_nothing():
    assert site_sort_url("https://www.ebay.com/", "low") is None
    assert site_sort_url("https://example.com/search?q=x", "low") is None
    assert site_sort_url(None, "low") is None
    assert site_sort_url("https://www.amazon.com/s?k=teclado", "by name") is None


def test_search_and_sort_in_one_sentence_is_two_addresses_and_no_model():
    steps = Router().parse("buscá zapatillas en Mercado Libre y ordená por menor precio", "es", final=True)
    assert [s.status for s in steps] == [READY, READY]
    assert steps[1].line == 'open_url "https://listado.mercadolibre.com.ar/zapatillas_OrderId_PRICE_NoIndex_True"'
    steps = Router().parse("search eBay for mechanical keyboard and sort by lowest price", "en", final=True)
    assert steps[-1].line.endswith('&_sop=15"')


def test_asked_on_the_results_that_are_already_in_front():
    steps = Router().parse("mostrame los más caros", "es", final=True, site="https://www.amazon.com/s?k=teclado")
    assert [(s.status, s.line) for s in steps] == [(READY, 'open_url "https://www.amazon.com/s?k=teclado&s=price-desc-rank"')]


def test_another_order_or_an_unknown_shop_is_left_to_whoever_can_see_the_screen():
    r = Router()
    assert r.parse("ordená por nombre", "es", final=True, site="https://www.amazon.com/s?k=teclado")[0].status == BRAIN
    assert r.parse("ordená por menor precio", "es", final=True, site="https://example.com/tienda?q=x")[0].status == BRAIN


def test_nothing_is_ordered_before_the_sentence_is_over():
    steps = Router().parse("mostrame los más caros", "es", final=False, site="https://www.amazon.com/s?k=teclado")
    assert all(s.status != READY for s in steps)
