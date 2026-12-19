import json
from datetime import datetime, timezone

from runtime import plancache
from tests.planning.test_plancache import FakeClock, done

START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def cache_at(tmp_path, clock=None) -> plancache.PlanCache:
    return plancache.PlanCache(str(tmp_path / "plans.json"), clock=clock)


def stored(kind: str, **extra) -> dict:
    entry = {"request": "go to my profile", "place": "github.com", "lang": "en", "kind": kind,
             "app": "com.apple.Safari", "made": "2026-01-01", "last": "2026-01-01"}
    entry.update(extra)
    return entry


def written(tmp_path, plans: list[dict], clock=None) -> plancache.PlanCache:
    path = tmp_path / "plans.json"
    path.write_text(json.dumps({"version": plancache.VERSION, "plans": plans}), encoding="utf-8")
    return plancache.PlanCache(str(path), clock=clock or FakeClock(START))


# --- bounded equivalence --------------------------------------------------------------------

def test_an_equivalent_phrase_reaches_the_same_plan(tmp_path):
    cache = cache_at(tmp_path)
    plan = cache.learn("open my profile", "github.com", "en", [done("press #1")], None,
                       "https://github.com/me")

    assert cache.lookup("open my own profile", "github.com", "en") is plan


def test_an_equivalent_phrase_works_in_spanish_and_with_plurals(tmp_path):
    singular = cache_at(tmp_path)
    plan = singular.learn("andá a mi perfil", "github.com", "es", [done("press #1")], None,
                          "https://github.com/me")
    assert singular.lookup("andá a mi propio perfil", "github.com", "es") is plan
    assert singular.lookup("andá a mi propia perfil", "github.com", "es") is plan

    plural = cache_at(tmp_path)
    plan = plural.learn("andá a mis perfiles", "github.com", "es", [done("press #1")], None,
                        "https://github.com/me")
    assert plural.lookup("andá a mis propios perfiles", "github.com", "es") is plan
    assert plural.lookup("andá a mis propias perfiles", "github.com", "es") is plan


def test_an_equivalent_phrase_never_reaches_a_different_request(tmp_path):
    cache = cache_at(tmp_path)
    cache.learn("open my profile", "github.com", "en", [done("press #1")], None,
                "https://github.com/me")

    for request in ("open my photos", "don't open my profile", "open my profile 2",
                    "open my very own profile", "open my own profile now"):
        assert cache.lookup(request, "github.com", "en") is None, request
    assert cache.lookup("open my own profile", "github.com", "es") is None


def test_a_request_two_words_away_is_planned_again(tmp_path):
    cache = cache_at(tmp_path)
    cache.learn("open my profile", "github.com", "en", [done("press #1")], None,
                "https://github.com/me")

    assert cache.lookup("open my very own profile", "github.com", "en") is None


def test_a_request_one_word_from_two_plans_is_planned_again(tmp_path):
    cache = cache_at(tmp_path)
    cache.learn("save my profile now", "github.com", "en", [done("press #1")], None,
                "https://github.com/me")
    cache.learn("save my profile today", "github.com", "en", [done("press #2")], None,
                "https://github.com/settings")

    assert cache.lookup("save my profile", "github.com", "en") is None


def test_an_equivalent_phrase_never_crosses_place_or_app(tmp_path):
    cache = cache_at(tmp_path)
    cache.learn("open my profile", "github.com", "en", [done("press #1")], None, "https://github.com/me")

    assert cache.lookup("open my own profile", "gitlab.com", "en") is None
    assert cache.lookup("open my own profile", "github.com", "en", "com.google.Chrome") is None


def test_a_request_that_matches_no_plan_is_planned_again_with_many_plans(tmp_path):
    cache = cache_at(tmp_path)
    cache.learn("save my profile now", "github.com", "en", [done("press #1")], None, "https://github.com/me")
    for number in range(30):
        cache.learn(f"unrelated request {number}", "github.com", "en", [done("press #1")], None,
                    "https://github.com/x")
    cache.learn("save my profile today", "github.com", "en", [done("press #2")], None,
                "https://github.com/settings")

    assert cache.lookup("save my profile", "github.com", "en") is None


# --- expiry and context ---------------------------------------------------------------------

def test_a_plan_holds_for_thirty_days_and_no_longer(tmp_path):
    clock = FakeClock(START)
    cache = cache_at(tmp_path, clock)
    cache.learn("go to my profile", "github.com", "en", [done("press #1")], None,
                "https://github.com/me")

    clock.when = datetime(2026, 1, 31, tzinfo=timezone.utc)
    assert cache.lookup("go to my profile", "github.com", "en") is not None

    clock.when = datetime(2026, 2, 1, tzinfo=timezone.utc)
    assert cache.lookup("go to my profile", "github.com", "en") is None
    assert cache.items() == []


def test_a_plan_learnt_in_another_app_is_not_replayed(tmp_path):
    cache = cache_at(tmp_path)
    cache.learn("go to my profile", "github.com", "en", [done("press #1")], None,
                "https://github.com/me", "com.apple.Safari")

    assert cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari") is not None
    assert cache.lookup("go to my profile", "github.com", "en", "com.google.Chrome") is None


def test_a_plan_without_an_app_is_not_replayed_when_the_app_is_known(tmp_path):
    cache = cache_at(tmp_path)
    cache.learn("go to my profile", "github.com", "en", [done("press #1")], None,
                "https://github.com/me")

    assert cache.lookup("go to my profile", "github.com", "en") is not None
    assert cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari") is None


def test_a_plan_file_from_before_the_app_field_is_not_used(tmp_path):
    """Version 1 held plans with no app: they can never match an app, so the file is dropped."""
    path = tmp_path / "plans.json"
    entry = stored("url", url="https://github.com/me")
    entry.pop("app")
    path.write_text(json.dumps({"version": 1, "plans": [entry]}), encoding="utf-8")

    cache = plancache.PlanCache(str(path), clock=FakeClock(START))

    assert cache.items() == []


# --- what a stored plan may never replay ----------------------------------------------------

def test_a_stored_page_on_another_host_is_not_replayed(tmp_path):
    cache = written(tmp_path, [stored("url", url="https://evil.example/me")])

    assert cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari") is None
    assert cache.items() == []


def test_a_stored_line_with_an_element_id_or_point_is_not_replayed(tmp_path):
    for line in ("press #3", "press #3 10 20", "open #4", "drag #4 10 20"):
        cache = written(tmp_path, [stored("lines", lines=[line])])
        assert cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari") is None, line


def test_a_stored_line_that_deletes_quits_or_closes_is_not_replayed(tmp_path):
    for line in ("key cmd+q", "key cmd+w", "key cmd+delete", "tab close", "erase", "confirm \"Send it?\""):
        cache = written(tmp_path, [stored("lines", lines=[line])])
        assert cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari") is None, line


def test_a_stored_key_that_is_not_safe_navigation_is_not_replayed(tmp_path):
    for line in ("key enter", "key cmd+enter", "key shift+enter", "key cmd+q", "key cmd+s"):
        cache = written(tmp_path, [stored("lines", lines=[line])])
        assert cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari") is None, line


def test_a_stored_safe_key_line_is_replayed(tmp_path):
    for line in ("key cmd+l", "key cmd+n", "key cmd+t"):
        cache = written(tmp_path, [stored("lines", lines=[line])])
        plan = cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari")
        assert plan is not None and plan.lines == (line,), line


def test_a_stored_line_for_a_one_time_page_is_not_replayed(tmp_path):
    token = "abcdefghijklmnopqrstuvwx"
    cache = written(tmp_path, [stored("lines", lines=[f'open_url "https://x.com/p?code={token}"'])])

    assert cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari") is None


def test_a_stored_plan_with_a_missing_date_is_not_replayed(tmp_path):
    cache = written(tmp_path, [stored("url", url="https://github.com/me", last="")])

    assert cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari") is None


# --- what is never learnt -------------------------------------------------------------------

def test_destructive_volatile_and_unsafe_lines_are_never_learnt(tmp_path):
    cache = cache_at(tmp_path)
    for line in ("key cmd+q", "tab close", "erase", "scroll down", 'confirm "Send it?"',
                 'open_path "~/Downloads"', "press #3", "press #3 10 20"):
        assert cache.learn("andá a mi perfil", "github.com", "es", [done(line)], None, None) is None, line
    assert cache.items() == []


def test_a_sending_key_is_never_learnt(tmp_path):
    cache = cache_at(tmp_path)
    for line in ("key enter", "key cmd+enter", "key cmd+s"):
        assert cache.learn("abrí pestaña", "github.com", "es", [done(line)], None, None) is None, line
    assert cache.items() == []


def test_a_page_on_another_host_is_not_learnt(tmp_path):
    cache = cache_at(tmp_path)

    assert cache.learn("go to my profile", "github.com", "en", [done("press #1")], "https://github.com/",
                       "https://evil.example/me") is None


def test_nothing_is_learnt_without_a_place(tmp_path):
    cache = cache_at(tmp_path)

    assert cache.learn("abrí una nota", "", "es", [done('open_app "Notes"')], None, None) is None
    assert cache.items() == []


def test_a_lines_plan_from_another_app_is_learnt_with_its_app(tmp_path):
    cache = cache_at(tmp_path)
    plan = cache.learn("nueva nota", "com.apple.Notes", "es",
                       [done('open_app "Notes"'), done("key cmd+n")], None, None, "com.apple.Notes")

    assert plan is not None and plan.app == "com.apple.Notes"
    assert cache.lookup("nueva nota", "com.apple.Notes", "es", "com.apple.Notes") is plan


# --- invalidation ---------------------------------------------------------------------------

def test_forget_drops_only_the_plans_of_the_app_that_failed(tmp_path):
    cache = cache_at(tmp_path)
    cache.learn("go to my profile", "github.com", "en", [done("press #1")], None,
                "https://github.com/me", "com.apple.Safari")
    cache.learn("go to my profile", "github.com", "en", [done("press #1")], None,
                "https://github.com/me", "com.google.Chrome")

    assert cache.forget("go to my profile", "github.com", "en", "com.apple.Safari") is True

    assert cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari") is None
    assert cache.lookup("go to my profile", "github.com", "en", "com.google.Chrome") is not None
