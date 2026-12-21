from runtime import plancache


def done(line: str) -> dict:
    return {"line": line, "status": "done"}


def test_a_navigation_that_opens_a_new_tab_keeps_the_tab_line(tmp_path):
    cache = plancache.PlanCache(str(tmp_path / "plans.json"))

    plan = cache.learn("abrí el perfil", "github.com", "es",
                       [done('open_url "https://github.com/me" tab')], None, "https://github.com/me")

    assert plan is not None and plan.kind == "lines"
    assert plan.lines == ('open_url "https://github.com/me" tab',)
