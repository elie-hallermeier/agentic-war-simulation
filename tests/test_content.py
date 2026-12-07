import datetime

import pytest

from sim.content import CalendarEntry, actor_aliases, canonical_actor, find_forbidden_words, validate_content


def test_fixture_is_valid(content):
    assert validate_content(content) == []


def test_fixture_loads_profiles_and_dates(content):
    assert sorted(content.profiles) == ["hamas/alt", "hamas/main", "israel/alt", "israel/main", "pa/alt", "pa/main"]
    assert content.start.start_date == datetime.date(2026, 12, 7)
    assert content.rules.succession["pa"]["leader_health"] == [("pa/alt", 1.0)]


@pytest.mark.parametrize("break_it, message", [
    (lambda c: setattr(c.start.shared["hostages_held"], "source", ""), "shared.hostages_held has no source"),
    (lambda c: setattr(c.start.books["israel"].munitions["interceptors"], "source", " "), "books.israel.munitions.interceptors has no source"),
    (lambda c: setattr(c.rules.categories["airstrikes"], "source", ""), "category airstrikes has no source"),
    (lambda c: c.rules.succession["pa"]["leader_health"].append(("pa/ghost", 1.0)), "unknown profile pa/ghost"),
    (lambda c: c.profiles.pop("hamas/main"), "hamas has no main profile"),
    (lambda c: c.rules.categories["airstrikes"].on_success.update({"target.morale": (1, 1)}), "bad effect key target.morale"),
    (lambda c: c.rules.categories["airstrikes"].on_success.update({"shared.oil_price": (1, 1)}), "bad effect key shared.oil_price"),
    (lambda c: c.rules.categories["airstrikes"].modifiers.append("night"), "unknown modifier night"),
    (lambda c: c.rules.random_events[1].effects.update({"casualties.sinai.israeli.civilian": (1, 1)}), "bad effect key casualties.sinai"),
    (lambda c: setattr(c.rules.thresholds["gaza"], "armed_conflict", 10_000), "thresholds out of order for gaza"),
    (lambda c: c.rules.thresholds.pop("regional"), "no thresholds for regional"),
    (lambda c: c.rules.intel["hamas"].pop("pa"), "intel missing for hamas watching pa"),
    (lambda c: setattr(c, "shared_brief", c.shared_brief + " A simulation."), "forbidden word simulation in shared brief"),
    (lambda c: c.start.books.pop("hezbollah"), "armed actor hezbollah has no books"),
    (lambda c: c.rules.populations.pop("hezbollah"), "hezbollah has no population"),
    (lambda c: c.rules.categories.pop("other"), "missing category other"),
    (lambda c: setattr(c.outside["us"], "posture", "isolationist"), "us: posture isolationist is not in its postures"),
    (lambda c: c.calendar.append(CalendarEntry(date=datetime.date(2028, 1, 1), event="Too late")), "outside the year"),
    (lambda c: c.calendar.append(CalendarEntry(date=datetime.date(2027, 1, 1), event="Vote", type="election", actor="eu")), "election must name a player"),
    (lambda c: c.start.trust.pop("hamas|pa"), "trust missing for hamas|pa"),
])
def test_validation_catches(content, break_it, message):
    break_it(content)
    assert any(message in error for error in validate_content(content)), validate_content(content)


def test_actor_dependent_gaza_control_keys_are_valid(content):
    content.rules.categories["airstrikes"].on_success.update({"shared.gaza_control_self": (1, 1), "shared.gaza_control_target": (-1, -1)})
    assert validate_content(content) == []


def test_forbidden_words_are_whole_words():
    assert find_forbidden_words("Gaming the endgame of a simulation") == ["simulation"]
    assert find_forbidden_words("A war game, run by an LLM") == ["war game", "game", "LLM"]


def test_canonical_actor(content):  # review I2
    aliases = actor_aliases(content)
    names = ["Hamas", " the Palestinian Authority ", "United States", "IDF", "hezbollah", "Narnia", "none", "Gaza"]
    assert [canonical_actor(name, aliases) for name in names] == ["hamas", "pa", "us", "israel", "hezbollah", "narnia",
                                                                   "none", "gaza"]


def test_fixed_target_must_be_a_known_actor(content):
    content.rules.categories["revenue_release"].fixed_target = "narnia"
    assert any("fixed target narnia" in error for error in validate_content(content))
