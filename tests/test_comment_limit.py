# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the 300 character limit of a plex.tv comment.

No network. A fake plex.tv refuses a longer comment. Every sample text is invented.
Run: pytest tests/test_comment_limit.py
"""
import pytest
from test_plex_issues import DATE, TRACKED, pi, world  # noqa: F401  world is a fixture

LONG = ("word " * 64).strip()  # 319 characters


def units(text):
    """The length in UTF-16 units. An emoji counts as 2."""
    return len(text.encode("utf-16-le")) // 2


@pytest.fixture
def resolved(world, monkeypatch):  # noqa: F811
    """A tracked report whose Seerr issue is resolved with a reply that is too long."""
    gql = pi.plex_gql

    def limited(env, query, variables):
        if "createReportComment" in query and units(variables["input"]["message"]) > 300:
            raise RuntimeError("Must be no more than 300 characters in length")
        return gql(env, query, variables)

    monkeypatch.setattr(pi, "plex_gql", limited)
    world.report("r-1")
    world.issue(42, "r-1", status=pi.SEERR_RESOLVED)
    world.issues[42]["comments"].append({"id": 2, "user": {"id": 1}, "message": LONG})
    world.comments["r-1"] = [TRACKED]
    return world


def pending_state():
    """A state file with the refused long comment still pending."""
    return {"reports": {"r-1": {"date": DATE, "reporter": 38, "issue": 42, "tracked": True,
                                "resolved": False, "comment": {"text": LONG, "seen": 0}}}}


def test_long_reply_is_cut_and_posts_once(resolved):
    state = resolved.poll({})
    resolved.poll(state)
    got = resolved.comments["r-1"]
    assert len(got) == 2
    assert units(got[1]) <= 300 and got[1].endswith("…")
    assert LONG.startswith(got[1][:-1])
    # Lost state: the cut text on the report still matches, so no second comment.
    state = resolved.poll({})
    assert state["reports"]["r-1"]["resolved"] is True
    assert len(resolved.comments["r-1"]) == 2


def test_pending_long_comment_recovers(resolved):
    state = resolved.poll(pending_state())
    assert state["reports"]["r-1"]["resolved"] is True
    assert "comment" not in state["reports"]["r-1"]
    assert len(resolved.comments["r-1"]) == 2


def test_shorter_new_reply_replaces_the_pending_one(resolved):
    resolved.issues[42]["comments"].append({"id": 3, "user": {"id": 1}, "message": "Fixed."})
    resolved.poll(pending_state())
    assert resolved.comments["r-1"] == [TRACKED, "Fixed."]


@pytest.mark.parametrize("text,want", [
    ("x" * 300, "x" * 300),
    ("x" * 301, "x" * 299 + "…"),
    ("x" * 298 + "😀", "x" * 298 + "😀"),
    # The cut falls inside the emoji, so the whole emoji goes.
    ("x" * 298 + "😀" * 5, "x" * 298 + "…"),
])
def test_fit_comment(text, want):
    assert pi.fit_comment(text) == want


def test_plex_error_shows_the_reason(monkeypatch):
    reason = "Must be no more than 300 characters in length"
    errors = [{"message": f'Variable "$input" got invalid value "{LONG}" at "input.message". {reason}'}]
    monkeypatch.setattr(pi, "http", lambda *a, **k: (200, {"errors": errors}))
    with pytest.raises(RuntimeError, match=reason):
        pi.plex_gql({"PLEX_TOKEN": "t"}, "", {})
