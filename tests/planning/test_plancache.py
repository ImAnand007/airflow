"""The plan cache: normalisation, what is worth learning, and the file it lives in.

Everything runs on a fake clock and a temporary path, so nothing here touches the real Mac or
the user's own plans.
"""
import json
from datetime import datetime, timezone

from runtime import plancache


class FakeClock:
    """A clock that never moves by itself; a test sets `.when` to travel."""

    def __init__(self, when=None):
        self.when = when or datetime(2026, 1, 1, tzinfo=timezone.utc)

    def __call__(self):
        return self.when


def done(line: str) -> dict:
    return {"line": line, "status": "done"}


def cache_at(tmp_path, clock=None) -> plancache.PlanCache:
    return plancache.PlanCache(str(tmp_path / "plans.json"), clock=clock)


# --- normalisation --------------------------------------------------------------------------

def test_fillers_and_courtesy_words_are_stripped_from_both_ends():
    assert plancache.normalise("Che, andá a mi perfil por favor", "es") == "anda a mi perfil"
    assert plancache.normalise("andá a mi perfil", "es") == "anda a mi perfil"
    assert plancache.normalise("por favor andá a mi perfil por favor", "es") == "anda a mi perfil"
    assert plancache.normalise("a ver mi perfil", "es") == "mi perfil"
    assert plancache.normalise("Hey, open my profile please", "en") == "open my profile"


def test_accents_case_and_punctuation_do_not_matter():
    assert plancache.normalise("Andá a MI perfil", "es") == "anda a mi perfil"
    assert plancache.normalise("andá... a mi perfil!!!", "es") == "anda a mi perfil"
    assert plancache.normalise("  andá   a  mi perfil  ", "es") == "anda a mi perfil"


def test_a_request_of_only_fillers_normalises_to_nothing():
    assert plancache.normalise("che, por favor", "es") == ""


def test_an_unknown_language_keeps_every_word():
    assert plancache.normalise("Che, andá a mi perfil", "xx") == "che anda a mi perfil"


# --- place_of -------------------------------------------------------------------------------

def test_place_of_is_the_host_without_www_then_the_bundle_id():
    assert plancache.place_of("https://www.github.com/a/b", None) == "github.com"
    assert plancache.place_of("https://GitHub.com/a", None) == "github.com"
    assert plancache.place_of("github.com/x", None) == "github.com"
    assert plancache.place_of(None, "com.apple.Notes") == "com.apple.Notes"
    assert plancache.place_of("https://x.com", "com.apple.Safari") == "x.com"
    assert plancache.place_of(None, None) == ""
    assert plancache.place_of("", "") == ""


# --- learn: the reasons for None ------------------------------------------------------------

def test_nothing_is_learnt_without_an_action(tmp_path):
    cache = cache_at(tmp_path)
    assert cache.learn("andá a mi perfil", "github.com", "es", [], None, "https://github.com/me") is None
    assert cache.learn("andá a mi perfil", "github.com", "es",
                       [{"line": "  ", "status": "done"}], None, "https://github.com/me") is None
    assert cache.items() == []


def test_nothing_is_learnt_when_an_action_did_not_finish(tmp_path):
    cache = cache_at(tmp_path)
    for status in ("failed", "refused", "stopped", "stale", "dry_run", "skipped"):
        acts = [done("press #1"), {"line": "press #2", "status": status}]
        assert cache.learn("andá a mi perfil", "github.com", "es", acts, None, "https://github.com/me") is None
    assert cache.items() == []


def test_a_noop_action_still_lets_a_plan_be_learnt(tmp_path):
    # The executor reports `done`, `wait` and `read` as `noop`: they have nothing to do, they are
    # not a failure, so a plan that ends on one is still worth keeping.
    cache = cache_at(tmp_path)
    plan = cache.learn("nueva nota", "com.apple.Notes", "es",
                       [{"line": 'open_app "Notes"', "status": "done"},
                        {"line": "key cmd+n", "status": "noop"}], None, None)
    assert plan is not None and plan.kind == "lines"


def test_nothing_is_learnt_when_the_request_looks_secret(tmp_path):
    cache = cache_at(tmp_path)
    acts = [done("press #1")]
    assert cache.learn("mi código es 123456", "github.com", "es", acts, None, "https://github.com/me") is None
    assert cache.learn("mandá mail a ana@ejemplo.com", "github.com", "es", acts, None, "https://github.com/me") is None
    assert cache.items() == []


def test_nothing_is_learnt_when_text_was_typed_or_pasted_or_copied(tmp_path):
    cache = cache_at(tmp_path)
    for line in ('type #3 "hola"', 'type "hola"', "paste", "paste #3", "copy", "copy #3"):
        assert cache.learn("andá a mi perfil", "github.com", "es", [done(line)], None, "https://github.com/me") is None
    assert cache.items() == []


# --- learn: url plans -----------------------------------------------------------------------

def test_a_navigation_plan_remembers_the_page_it_ended_on(tmp_path):
    cache = cache_at(tmp_path)
    plan = cache.learn("andá a mi perfil", "github.com", "es",
                       [done("press #2"), done("press #5")], "https://github.com", "https://github.com/me")
    assert plan is not None and plan.kind == "url"
    assert plan.url == "https://github.com/me"
    assert plan.request == "anda a mi perfil"
    assert plan.place == "github.com" and plan.lang == "es"
    assert cache.lookup("andá a mi perfil", "github.com", "es") is plan


def test_every_navigation_verb_counts(tmp_path):
    cache = cache_at(tmp_path)
    for line in ("press #1", "back", "forward", "scroll down", "scroll #1", "tab new", "key enter"):
        plan = cache.learn(f"ir {line}", "github.com", "es", [done(line)], None, "https://github.com/me")
        assert plan is not None and plan.kind == "url", line


def test_a_key_that_is_not_enter_is_not_a_navigation(tmp_path):
    cache = cache_at(tmp_path)
    plan = cache.learn("abrí pestaña", "github.com", "es", [done("key cmd+l")], None, "https://github.com/me")
    assert plan is not None and plan.kind == "lines" and plan.lines == ("key cmd+l",)


def test_a_page_is_required_and_it_must_differ_from_where_it_started(tmp_path):
    cache = cache_at(tmp_path)
    assert cache.learn("perfil", "github.com", "es", [done("press #1")], None, None) is None
    assert cache.learn("perfil", "github.com", "es", [done("press #1")], None, "ftp://github.com/me") is None
    same = "https://github.com/me"
    assert cache.learn("perfil", "github.com", "es", [done("press #1")], same, same) is None
    assert cache.items() == []


def test_tracking_parameters_are_stripped_from_the_remembered_url(tmp_path):
    cache = cache_at(tmp_path)
    for junk in ("utm_source=x", "utm_campaign=y", "ref=z", "ref_src=tw", "source=news",
                 "fbclid=abc", "gclid=def"):
        plan = cache.learn(f"ir {junk}", "x.com", "es", [done("press #1")], None,
                           f"https://x.com/p?{junk}&q=1")
        assert plan is not None and plan.url == "https://x.com/p?q=1", junk


def test_a_token_like_query_or_a_long_fragment_is_not_remembered(tmp_path):
    cache = cache_at(tmp_path)
    token = "abcdefghijklmnopqrstuvwx"          # 24 letters and digits
    assert cache.learn("perfil", "x.com", "es", [done("press #1")], None,
                       f"https://x.com/p?code={token}") is None
    assert cache.learn("perfil", "x.com", "es", [done("press #1")], None,
                       "https://x.com/p#" + "a" * 41) is None
    assert cache.items() == []


def test_a_fragment_of_40_characters_or_less_is_kept(tmp_path):
    cache = cache_at(tmp_path)
    url = "https://x.com/p#" + "a" * 40
    plan = cache.learn("perfil", "x.com", "es", [done("press #1")], None, url)
    assert plan is not None and plan.url == url


# --- learn: lines plans ---------------------------------------------------------------------

def test_a_fixed_sequence_without_element_ids_becomes_a_lines_plan(tmp_path):
    cache = cache_at(tmp_path)
    plan = cache.learn("nueva nota", "com.apple.Notes", "es",
                       [done('open_app "Notes"'), done("key cmd+n")], None, None)
    assert plan is not None and plan.kind == "lines"
    assert plan.lines == ('open_app "Notes"', "key cmd+n")
    assert plan.url == ""


def test_a_line_that_names_an_element_id_is_not_replayable(tmp_path):
    cache = cache_at(tmp_path)
    assert cache.learn("nueva nota", "com.apple.Notes", "es",
                       [done('open_app "Notes"'), done("press #3")], None, None) is None
    assert cache.items() == []


def test_an_open_url_line_without_a_page_is_still_a_fixed_line(tmp_path):
    cache = cache_at(tmp_path)
    plan = cache.learn("abrí el panel", "com.apple.Safari", "es",
                       [done('open_url "https://example.com/panel"')], None, None)
    assert plan is not None and plan.kind == "lines"
    assert plan.lines == ('open_url "https://example.com/panel"',)


def test_a_lines_plan_never_keeps_a_one_time_url(tmp_path):
    cache = cache_at(tmp_path)
    token = "abcdefghijklmnopqrstuvwx"
    assert cache.learn("abrí el panel", "com.apple.Safari", "es",
                       [done(f'open_url "https://x.com/p?code={token}"')], None, None) is None
    assert cache.items() == []


# --- learn: replacement ---------------------------------------------------------------------

def test_a_new_plan_replaces_the_one_for_the_same_request(tmp_path):
    cache = cache_at(tmp_path)
    first = cache.learn("andá a mi perfil", "github.com", "es",
                        [done("press #1")], None, "https://github.com/me")
    second = cache.learn("andá a mi perfil", "github.com", "es",
                         [done("press #9")], None, "https://github.com/settings")
    assert first is not second
    assert len(cache.items()) == 1
    assert cache.lookup("andá a mi perfil", "github.com", "es").url == "https://github.com/settings"


# --- lookup ---------------------------------------------------------------------------------

def test_lookup_misses_across_place_and_language(tmp_path):
    cache = cache_at(tmp_path)
    cache.learn("andá a mi perfil", "github.com", "es",
                [done("press #1")], None, "https://github.com/me")
    assert cache.lookup("Che, andá a mi perfil por favor", "github.com", "es") is not None
    assert cache.lookup("andá a mi perfil", "gitlab.com", "es") is None
    assert cache.lookup("andá a mi perfil", "github.com", "en") is None
    assert cache.lookup("otra cosa", "github.com", "es") is None


# --- used -----------------------------------------------------------------------------------

def test_used_counts_and_dates_and_persists(tmp_path):
    clock = FakeClock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    cache = cache_at(tmp_path, clock=clock)
    plan = cache.learn("andá a mi perfil", "github.com", "es",
                       [done("press #1")], None, "https://github.com/me")
    assert plan.made == "2026-01-01" and plan.last == "2026-01-01" and plan.uses == 0

    clock.when = datetime(2026, 2, 3, tzinfo=timezone.utc)
    cache.used(plan)
    cache.used(plan)
    assert plan.uses == 2 and plan.last == "2026-02-03"

    again = plancache.PlanCache(str(tmp_path / "plans.json"), clock=clock)
    reloaded = again.lookup("andá a mi perfil", "github.com", "es")
    assert reloaded is not None and reloaded.uses == 2 and reloaded.last == "2026-02-03"


def test_using_an_unknown_plan_changes_nothing(tmp_path):
    cache = cache_at(tmp_path)
    stray = plancache.Plan(request="x", place="x.com", lang="es", kind="url")
    cache.used(stray)
    assert stray.uses == 0
    assert cache.items() == []


# --- forget ---------------------------------------------------------------------------------

def test_forget_drops_one_plan(tmp_path):
    cache = cache_at(tmp_path)
    cache.learn("andá a mi perfil", "github.com", "es", [done("press #1")], None, "https://github.com/me")
    assert cache.forget("Che, andá a mi perfil por favor", "github.com", "es") is True
    assert cache.forget("andá a mi perfil", "github.com", "es") is False
    assert cache.lookup("andá a mi perfil", "github.com", "es") is None


def test_forget_last_drops_what_was_learnt_or_used_most_recently(tmp_path):
    cache = cache_at(tmp_path)
    cache.learn("uno", "github.com", "es", [done("press #1")], None, "https://github.com/1")
    cache.learn("dos", "github.com", "es", [done("press #2")], None, "https://github.com/2")
    last = cache.forget_last()
    assert last is not None and last.request == "dos"
    assert [p.request for p in cache.items()] == ["uno"]

    cache.used(cache.lookup("uno", "github.com", "es"))
    assert cache.forget_last().request == "uno"
    assert cache.forget_last() is None


# --- the 300-plan limit ---------------------------------------------------------------------

def test_at_most_300_plans_are_kept_and_the_least_recently_used_go(tmp_path):
    cache = cache_at(tmp_path)
    for i in range(305):
        cache.learn(f"pedido {i}", "github.com", "es", [done('open_app "Notes"')], None, None)
    assert len(cache.items()) == 300
    assert cache.lookup("pedido 4", "github.com", "es") is None
    assert cache.lookup("pedido 5", "github.com", "es") is not None
    assert cache.lookup("pedido 304", "github.com", "es") is not None


def test_a_use_saves_a_plan_from_the_limit(tmp_path):
    cache = cache_at(tmp_path)
    for i in range(300):
        cache.learn(f"pedido {i}", "github.com", "es", [done('open_app "Notes"')], None, None)
    cache.used(cache.lookup("pedido 0", "github.com", "es"))
    cache.learn("pedido 300", "github.com", "es", [done('open_app "Notes"')], None, None)
    assert cache.lookup("pedido 0", "github.com", "es") is not None
    assert cache.lookup("pedido 1", "github.com", "es") is None


# --- the file itself ------------------------------------------------------------------------

def test_a_write_is_atomic_and_leaves_no_temporary_file(tmp_path):
    path = tmp_path / "plans.json"
    cache = plancache.PlanCache(str(path))
    cache.learn("andá a mi perfil", "github.com", "es", [done("press #1")], None, "https://github.com/me")
    cache.used(cache.lookup("andá a mi perfil", "github.com", "es"))
    cache.forget_last()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["plans.json"]
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == plancache.VERSION and data["plans"] == []


def test_a_lines_plan_round_trips_through_the_file(tmp_path):
    path = tmp_path / "plans.json"
    plancache.PlanCache(str(path)).learn(
        "nueva nota", "com.apple.Notes", "es", [done('open_app "Notes"'), done("key cmd+n")], None, None)
    plan = plancache.PlanCache(str(path)).lookup("nueva nota", "com.apple.Notes", "es")
    assert plan is not None and plan.kind == "lines"
    assert plan.lines == ('open_app "Notes"', "key cmd+n")


def test_a_missing_or_broken_file_is_an_empty_cache(tmp_path):
    path = tmp_path / "plans.json"
    assert plancache.PlanCache(str(path)).items() == []
    path.write_text("{ this is not json", encoding="utf-8")
    assert plancache.PlanCache(str(path)).items() == []
    path.write_text('{"version": 99, "plans": [{"request": "x"}]}', encoding="utf-8")
    assert plancache.PlanCache(str(path)).items() == []
    path.write_text(json.dumps({"version": plancache.VERSION, "plans": "nope"}), encoding="utf-8")
    assert plancache.PlanCache(str(path)).items() == []
    plancache.PlanCache(str(path)).learn("perfil", "x.com", "es", [done("press #1")], None, "https://x.com/me")
    assert plancache.PlanCache(str(path)).items() != []


def test_a_malformed_entry_is_skipped_not_fatal(tmp_path):
    path = tmp_path / "plans.json"
    path.write_text(json.dumps({"version": plancache.VERSION, "plans": [
        {"request": "uno", "place": "x.com", "lang": "es", "kind": "url", "url": "https://x.com/1", "last": "2026-01-01"},
        "not a plan",
        {"place": "x.com", "lang": "es", "kind": "url"},
    ]}), encoding="utf-8")
    items = plancache.PlanCache(str(path), clock=FakeClock()).items()
    assert [p.request for p in items] == ["uno"]


def test_the_path_is_the_argument_then_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_PLANS", str(tmp_path / "env.json"))
    assert plancache.PlanCache().path == str(tmp_path / "env.json")
    assert plancache.PlanCache(str(tmp_path / "given.json")).path == str(tmp_path / "given.json")
    monkeypatch.delenv("FREEFALL_PLANS")
    monkeypatch.delenv("CHE_PLANS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert plancache.PlanCache().path == str(tmp_path / "Library/Application Support/Freefall/plans.json")


def test_the_older_plans_variable_still_names_the_file(tmp_path, monkeypatch):
    monkeypatch.delenv("FREEFALL_PLANS", raising=False)
    monkeypatch.setenv("CHE_PLANS", str(tmp_path / "old.json"))

    assert plancache.PlanCache().path == str(tmp_path / "old.json")
