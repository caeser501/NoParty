"""Tests for :mod:`jparty.session`.

Covers: loading the bundled sample session, clue-value computation from the
board multiplier, every validation failure path, media path traversal,
``warn_missing_media`` semantics and ``list_sessions`` discovery.

The repo root is resolved from this file's location, so the suite passes
regardless of the current working directory.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from jparty.session import (  # noqa: E402
    BASE_VALUES,
    BOARD_CATEGORIES,
    BOARD_QUESTIONS,
    QUESTION_TYPES,
    SessionError,
    build_session,
    list_sessions,
    load_session,
    localized_text,
    read_session_data,
    session_to_dict,
    validate_session,
    warn_missing_media,
    write_session_json,
)

SAMPLE_SESSION = REPO_ROOT / "sessions" / "sample"
TESTGAME_SESSION = REPO_ROOT / "sessions" / "testgame"


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def all_questions(session):
    for board in session.boards:
        for category in board.categories:
            yield from category.questions


def minimal_session_data() -> dict:
    """A minimal but *valid* session dict: 1 team, 1 board, 5x5 text clues."""
    categories = []
    for ci in range(BOARD_CATEGORIES):
        questions = [
            {
                "id": f"t{ci}q{qi}",
                "type": "text",
                "question": f"Question {ci}-{qi}?",
                "answer": f"Answer {ci}-{qi}.",
            }
            for qi in range(BOARD_QUESTIONS)
        ]
        categories.append({"name": f"Category {ci + 1}", "questions": questions})
    return {
        "schema_version": 1,
        "name": "Test Session",
        "teams": [{"id": "red", "name": "Team Red"}],
        "boards": [
            {
                "id": "board-1",
                "name": "Board One",
                "multiplier": 1.0,
                "categories": categories,
            }
        ],
        "final_jeopardy": {
            "category": "Final Category",
            "question": "The final question?",
            "answer": "The final answer.",
        },
    }


def write_session(tmp_path: Path, data: dict) -> Path:
    (tmp_path / "session.json").write_text(json.dumps(data), encoding="utf-8")
    return tmp_path


def assert_rejected(tmp_path: Path, data: dict, *needles: str) -> None:
    """Assert ``load_session`` rejects ``data`` and every needle appears in
    the collected error messages."""
    write_session(tmp_path, data)
    with pytest.raises(SessionError) as excinfo:
        load_session(tmp_path)
    joined = "\n".join(excinfo.value.errors)
    for needle in needles:
        assert needle in joined, f"expected {needle!r} in errors:\n{joined}"


# --------------------------------------------------------------------------
# the bundled sample session
# --------------------------------------------------------------------------


class TestTestgameSession:
    def test_loads_and_covers_every_feature(self):
        session = load_session(TESTGAME_SESSION)
        assert "Testgame" in session.name
        assert len(session.teams) == 3
        assert len(session.boards) == 3
        assert [b.multiplier for b in session.boards] == [1.0, 1.5, 2.0]
        clues = list(all_questions(session))
        assert len(clues) == 75
        assert {q.type for q in clues} == set(QUESTION_TYPES)
        boosts = [q for q in clues if q.boost]
        assert len(boosts) >= 4
        assert {"text", "image", "audio", "audio_video_reveal"} <= {
            q.type for q in boosts
        }
        # the optional missing audio clue is present and the session still loads
        assert any(
            q.type == "audio" and q.audio == "media/optional_missing_audio.wav"
            for q in clues
        )
        assert not (TESTGAME_SESSION / "media" / "optional_missing_audio.wav").exists()
        assert session.final_jeopardy.answer == "Final Jeopardy"


class TestSampleSession:
    def test_loads_successfully(self):
        session = load_session(SAMPLE_SESSION)
        assert session.name == "Sample Game Night"
        assert session.schema_version == 1
        assert len(session.teams) == 3
        assert len(session.boards) == 3
        assert len(session.final_jeopardy.category) > 0
        assert len(session.final_jeopardy.question) > 0
        assert len(session.final_jeopardy.answer) > 0

    def test_boards_are_5x5(self):
        session = load_session(SAMPLE_SESSION)
        for board in session.boards:
            assert len(board.categories) == BOARD_CATEGORIES
            for category in board.categories:
                assert len(category.questions) == BOARD_QUESTIONS

    def test_question_ids_unique_across_session(self):
        session = load_session(SAMPLE_SESSION)
        ids = [q.id for q in all_questions(session)]
        assert len(ids) == 3 * BOARD_CATEGORIES * BOARD_QUESTIONS
        assert len(set(ids)) == len(ids)

    def test_mixed_question_types_and_boosts(self):
        session = load_session(SAMPLE_SESSION)
        questions = list(all_questions(session))
        types = {q.type for q in questions}
        assert {"text", "image", "pixel_image", "zoom_image", "audio"} <= types
        boosts = [q for q in questions if q.boost]
        assert 2 <= len(boosts) <= 3

    def test_value_computation(self):
        """Board multiplier scales BASE_VALUES: 1.0/1.5/2.0 boards."""
        session = load_session(SAMPLE_SESSION)
        expected = {
            "board-1": [round(v * 1.0) for v in BASE_VALUES],
            "board-2": [150, 300, 450, 600, 750],
            "board-3": [round(v * 2.0) for v in BASE_VALUES],
        }
        by_id = {board.id: board for board in session.boards}
        assert set(by_id) == set(expected)
        for board_id, values in expected.items():
            board = by_id[board_id]
            assert board.value_rows == values
            for category in board.categories:
                assert [q.value for q in category.questions] == values

    def test_multiplier_1_5_values(self):
        """Explicit check for the 1.5x board: [150, 300, 450, 600, 750]."""
        session = load_session(SAMPLE_SESSION)
        board = next(b for b in session.boards if b.id == "board-2")
        assert board.multiplier == 1.5
        for category in board.categories:
            assert [q.value for q in category.questions] == [
                150,
                300,
                450,
                600,
                750,
            ]

    def test_all_referenced_media_files_exist(self):
        session = load_session(SAMPLE_SESSION)
        for question in all_questions(session):
            for which in ("image", "video", "audio"):
                rel = getattr(question, which)
                if rel:
                    assert (session.path / rel).is_file(), f"missing {rel}"

    def test_no_media_warnings(self):
        session = load_session(SAMPLE_SESSION)
        assert warn_missing_media(session) == []


# --------------------------------------------------------------------------
# validation failures (each written to tmp_path)
# --------------------------------------------------------------------------


class TestValidationFailures:
    def test_missing_name(self, tmp_path):
        data = minimal_session_data()
        del data["name"]
        assert_rejected(tmp_path, data, "'name'")

    def test_empty_teams(self, tmp_path):
        data = minimal_session_data()
        data["teams"] = []
        assert_rejected(tmp_path, data, "'teams'")

    def test_board_with_four_categories(self, tmp_path):
        data = minimal_session_data()
        data["boards"][0]["categories"] = data["boards"][0]["categories"][:4]
        assert_rejected(tmp_path, data, "categories", "exactly 5")

    def test_category_with_four_questions(self, tmp_path):
        data = minimal_session_data()
        data["boards"][0]["categories"][0]["questions"] = (
            data["boards"][0]["categories"][0]["questions"][:4]
        )
        assert_rejected(tmp_path, data, "questions", "exactly 5")

    def test_duplicate_question_ids(self, tmp_path):
        data = minimal_session_data()
        first = data["boards"][0]["categories"][0]["questions"][0]["id"]
        data["boards"][0]["categories"][1]["questions"][0]["id"] = first
        assert_rejected(tmp_path, data, "duplicate question id", repr(first))

    def test_unknown_question_type(self, tmp_path):
        data = minimal_session_data()
        data["boards"][0]["categories"][0]["questions"][0]["type"] = "hologram"
        assert_rejected(tmp_path, data, "'type'")

    def test_missing_required_media_field_for_type(self, tmp_path):
        data = minimal_session_data()
        question = data["boards"][0]["categories"][0]["questions"][0]
        question["type"] = "image"  # but no 'image' field provided
        assert_rejected(tmp_path, data, "'image' is required")

    def test_zoom_start_must_exceed_end(self, tmp_path):
        data = minimal_session_data()
        question = data["boards"][0]["categories"][0]["questions"][0]
        question["type"] = "zoom_image"
        question["image"] = "media/x.png"
        question["start_zoom"] = 2.0
        question["end_zoom"] = 3.0
        assert_rejected(tmp_path, data, "zoom", "start_zoom")

    def test_zoom_focus_point_loads_and_validates(self, tmp_path):
        media_dir = tmp_path / "media"
        media_dir.mkdir()
        (media_dir / "x.png").write_bytes(b"x")
        data = minimal_session_data()
        question = data["boards"][0]["categories"][0]["questions"][0]
        question.update({
            "type": "zoom_image",
            "image": "media/x.png",
            "start_zoom": 4.0,
            "end_zoom": 1.0,
            "focus_x": 0.25,
            "focus_y": 0.75,
        })
        write_session(tmp_path, data)
        loaded = load_session(tmp_path)
        q = loaded.boards[0].categories[0].questions[0]
        assert (q.focus_x, q.focus_y) == (0.25, 0.75)

        for bad in (-0.1, 1.1, True, "0.5"):
            bad_data = minimal_session_data()
            bad_q = bad_data["boards"][0]["categories"][0]["questions"][0]
            bad_q.update({
                "type": "zoom_image",
                "image": "media/x.png",
                "focus_x": bad,
            })
            assert_rejected(tmp_path, bad_data, "focus_x")

        wrong_type = minimal_session_data()
        wrong_q = wrong_type["boards"][0]["categories"][0]["questions"][0]
        wrong_q.update({
            "type": "pixel_image",
            "image": "media/x.png",
            "focus_x": 0.5,
        })
        assert_rejected(tmp_path, wrong_type, "unknown field 'focus_x'")

    def test_zoom_keyframes_load_roundtrip_and_allow_zoom_in(self, tmp_path):
        media_dir = tmp_path / "media"
        media_dir.mkdir()
        (media_dir / "x.png").write_bytes(b"x")
        data = minimal_session_data()
        question = data["boards"][0]["categories"][0]["questions"][0]
        question.update({
            "type": "zoom_image",
            "image": "media/x.png",
            "duration": 8.0,
            "keyframes": [
                {
                    "percent": 0,
                    "zoom": 1.0,
                    "focus_x": 0.2,
                    "focus_y": 0.3,
                    "easing": "linear",
                },
                {
                    "percent": 60,
                    "zoom": 4.0,
                    "focus_x": 0.6,
                    "focus_y": 0.7,
                    "easing": "ease",
                },
                {
                    "percent": 100,
                    "zoom": 2.0,
                    "focus_x": 0.5,
                    "focus_y": 0.5,
                },
            ],
        })
        write_session(tmp_path, data)
        loaded = load_session(tmp_path)
        q = loaded.boards[0].categories[0].questions[0]
        assert [f["percent"] for f in q.keyframes] == [0.0, 60.0, 100.0]
        assert [f["zoom"] for f in q.keyframes] == [1.0, 4.0, 2.0]
        assert q.keyframes[0]["easing"] == "linear"
        assert q.keyframes[2]["easing"] == "ease"
        out = session_to_dict(loaded)
        qd = out["boards"][0]["categories"][0]["questions"][0]
        assert qd["keyframes"] == q.keyframes
        assert "start_zoom" not in qd and "focus_x" not in qd

    def test_zoom_keyframe_validation_errors(self, tmp_path):
        def with_keyframes(keyframes):
            data = minimal_session_data()
            q = data["boards"][0]["categories"][0]["questions"][0]
            q.update({
                "type": "zoom_image",
                "image": "media/x.png",
                "keyframes": keyframes,
            })
            return data

        good = lambda **overrides: {
            "percent": 0,
            "zoom": 4.0,
            "focus_x": 0.5,
            "focus_y": 0.5,
            **overrides,
        }
        assert_rejected(tmp_path, with_keyframes([good()]), "at least 2")
        assert_rejected(
            tmp_path,
            with_keyframes([good(percent=50), good(percent=50)]),
            "strictly increasing",
        )
        assert_rejected(
            tmp_path,
            with_keyframes([good(percent=0), good(percent=101)]),
            "percent",
        )
        assert_rejected(
            tmp_path,
            with_keyframes([good(zoom=0.5), good(percent=100)]),
            "zoom",
        )
        assert_rejected(
            tmp_path,
            with_keyframes([good(focus_x=1.5), good(percent=100)]),
            "focus_x",
        )
        assert_rejected(
            tmp_path,
            with_keyframes([good(easing="bounce"), good(percent=100)]),
            "easing",
        )
        assert_rejected(
            tmp_path,
            with_keyframes([good(extra=1), good(percent=100)]),
            "unknown field 'extra'",
        )
        wrong_type = minimal_session_data()
        q = wrong_type["boards"][0]["categories"][0]["questions"][0]
        q.update({
            "type": "image",
            "image": "media/x.png",
            "keyframes": [good(), good(percent=100)],
        })
        assert_rejected(
            tmp_path, wrong_type, "unknown field 'keyframes'"
        )

    def test_pixel_keyframes_load_roundtrip_and_validate(self, tmp_path):
        media_dir = tmp_path / "media"
        media_dir.mkdir()
        (media_dir / "x.png").write_bytes(b"x")
        data = minimal_session_data()
        question = data["boards"][0]["categories"][0]["questions"][0]
        keyframes = [
            {
                "percent": 0,
                "pixel_size": 40,
                "easing": "ease",
            },
            {
                "percent": 35,
                "pixel_size": 8,
                "easing": "linear",
            },
            {
                "percent": 100,
                "pixel_size": 1,
            },
        ]
        question.update({
            "type": "pixel_image",
            "image": "media/x.png",
            "duration": 8.0,
            "keyframes": keyframes,
        })
        write_session(tmp_path, data)
        loaded = load_session(tmp_path)
        q = loaded.boards[0].categories[0].questions[0]
        assert [f["pixel_size"] for f in q.keyframes] == [40, 8, 1]
        assert q.keyframes[1]["easing"] == "linear"
        assert q.keyframes[2]["easing"] == "ease"
        out = session_to_dict(loaded)
        qd = out["boards"][0]["categories"][0]["questions"][0]
        assert qd["keyframes"] == [
            {"percent": 0.0, "pixel_size": 40, "easing": "ease"},
            {"percent": 35.0, "pixel_size": 8, "easing": "linear"},
            {"percent": 100.0, "pixel_size": 1, "easing": "ease"},
        ]
        assert "pixel_size" not in qd

        bad_cases = [
            ([{"percent": 0, "pixel_size": 40}], "at least 2"),
            (
                [
                    {"percent": 50, "pixel_size": 40},
                    {"percent": 50, "pixel_size": 8},
                ],
                "strictly increasing",
            ),
            (
                [
                    {"percent": 0, "pixel_size": 0},
                    {"percent": 100, "pixel_size": 1},
                ],
                "pixel_size",
            ),
            (
                [
                    {"percent": 0, "pixel_size": 40.5},
                    {"percent": 100, "pixel_size": 1},
                ],
                "pixel_size",
            ),
            (
                [
                    {"percent": 0, "pixel_size": 40, "easing": "bounce"},
                    {"percent": 100, "pixel_size": 1},
                ],
                "easing",
            ),
            (
                [
                    {"percent": 0, "pixel_size": 40, "zoom": 2},
                    {"percent": 100, "pixel_size": 1},
                ],
                "unknown field 'zoom'",
            ),
        ]
        for frames, needle in bad_cases:
            bad = minimal_session_data()
            bad_q = bad["boards"][0]["categories"][0]["questions"][0]
            bad_q.update({
                "type": "pixel_image",
                "image": "media/x.png",
                "keyframes": frames,
            })
            assert_rejected(tmp_path, bad, needle)

    def test_extreme_numbers_and_keyframe_counts_are_rejected(self, tmp_path):
        huge = 10**400
        for bad_version in (huge, 10**5000):
            data = minimal_session_data()
            data["schema_version"] = bad_version
            errors = validate_session(data)
            assert any("schema_version" in err for err in errors)
        cases = [
            ({"multiplier": 1e308}, "multiplier"),
            ({"multiplier": huge}, "multiplier"),
            ({"multiplier": 1_000_001.0}, "multiplier"),
        ]
        for overrides, needle in cases:
            data = minimal_session_data()
            data["boards"][0].update(overrides)
            errors = validate_session(data)
            assert any(needle in err for err in errors), errors

        question_cases = [
            {"type": "zoom_image", "image": "media/x.png", "duration": huge},
            {"type": "zoom_image", "image": "media/x.png", "duration": 1e7},
            {
                "type": "zoom_image",
                "image": "media/x.png",
                "start_zoom": huge,
                "end_zoom": 1.0,
            },
            {
                "type": "zoom_image",
                "image": "media/x.png",
                "start_zoom": 2.0,
                "end_zoom": 1.0,
                "keyframes": [
                    {"percent": 0, "zoom": huge, "focus_x": 0.5, "focus_y": 0.5},
                    {"percent": 100, "zoom": 1, "focus_x": 0.5, "focus_y": 0.5},
                ],
            },
            {
                "type": "pixel_image",
                "image": "media/x.png",
                "pixel_size": 10**20,
            },
            {
                "type": "pixel_image",
                "image": "media/x.png",
                "keyframes": [
                    {"percent": 0, "pixel_size": 10**20},
                    {"percent": 100, "pixel_size": 1},
                ],
            },
            {
                "type": "pixel_image",
                "image": "media/x.png",
                "keyframes": [
                    {"percent": 0.0, "pixel_size": 8}
                    for _ in range(129)
                ],
            },
        ]
        for overrides in question_cases:
            data = minimal_session_data()
            data["boards"][0]["categories"][0]["questions"][0].update(overrides)
            errors = validate_session(data)
            assert errors, overrides
            assert any(
                "at most 128" in err or "duration" in err or "zoom" in err
                or "pixel_size" in err
                for err in errors
            ), errors

        zoom_many = [
            {
                "percent": i / 2.0,
                "zoom": 2.0,
                "focus_x": 0.5,
                "focus_y": 0.5,
                "easing": "linear",
            }
            for i in range(129)
        ]
        data = minimal_session_data()
        data["boards"][0]["categories"][0]["questions"][0].update({
            "type": "zoom_image",
            "image": "media/x.png",
            "keyframes": zoom_many,
        })
        assert any(
            "at most 128" in e for e in validate_session(data)
        )

    def test_translations_load_roundtrip_and_validate(self, tmp_path):
        data = minimal_session_data()
        q = data["boards"][0]["categories"][0]["questions"][0]
        q["translations"] = {
            "de": {
                "question": "Deutsche Frage?",
                "answer": "Deutsche Antwort.",
            }
        }
        data["final_jeopardy"]["translations"] = {
            "de": {
                "question": "Deutsche Finalfrage?",
                "answer": "Deutsche Finalantwort.",
            }
        }
        assert validate_session(data) == []
        write_session(tmp_path, data)
        loaded = load_session(tmp_path)
        loaded_q = loaded.boards[0].categories[0].questions[0]
        assert loaded_q.translations == {
            "de": {
                "question": "Deutsche Frage?",
                "answer": "Deutsche Antwort.",
            }
        }
        assert localized_text(loaded_q, "question", "de") == "Deutsche Frage?"
        assert localized_text(loaded_q, "question", "en") == q["question"]
        assert (
            localized_text(loaded.final_jeopardy, "answer", "de")
            == "Deutsche Finalantwort."
        )
        assert (
            localized_text(loaded.final_jeopardy, "answer", "fr")
            == loaded.final_jeopardy.answer
        )
        out = session_to_dict(loaded)
        out_q = out["boards"][0]["categories"][0]["questions"][0]
        assert out_q["translations"] == q["translations"]
        assert "translations" in out["final_jeopardy"]

        bad_cases = [
            ("de", {"question": "Nur Frage"}, "answer"),
            ("de", {"question": "", "answer": "A"}, "question"),
            ("de", {"question": "Q", "answer": "A", "extra": 1}, "extra"),
            ("en", {"question": "Q", "answer": "A"}, "unsupported"),
            ("fr", {"question": "Q", "answer": "A"}, "unsupported"),
        ]
        for language, block, needle in bad_cases:
            bad = minimal_session_data()
            bad_q = bad["boards"][0]["categories"][0]["questions"][0]
            bad_q["translations"] = {language: block}
            errors = validate_session(bad)
            assert any(needle in err for err in errors), errors
        not_object = minimal_session_data()
        not_object["boards"][0]["categories"][0]["questions"][0][
            "translations"
        ] = "de"
        assert any(
            "translations" in err for err in validate_session(not_object)
        )
        bad_final = minimal_session_data()
        bad_final["final_jeopardy"]["translations"] = {
            "de": {"question": "Q"}
        }
        assert any(
            "final_jeopardy" in err for err in validate_session(bad_final)
        )

    def test_question_text_has_no_artificial_length_limit(self):
        data = minimal_session_data()
        long_text = ("Eine sehr lange Frage " * 400).strip()
        q = data["boards"][0]["categories"][0]["questions"][0]
        q["question"] = long_text
        q["answer"] = long_text + " Antwort"
        q["translations"] = {
            "de": {"question": long_text + " DE", "answer": long_text + " DA"}
        }
        data["final_jeopardy"]["question"] = long_text
        data["final_jeopardy"]["answer"] = long_text + " Final"
        data["final_jeopardy"]["translations"] = {
            "de": {"question": long_text + " FD", "answer": long_text + " FA"}
        }
        assert validate_session(data) == []

    def test_question_text_rejects_control_and_bidi_characters(self):
        samples = ["bad\x00text", "bell\x07", "esc\x1b[31m", "bidi\u202e", "iso\u2066"]

        def assert_rejected_text(mutate):
            data = minimal_session_data()
            mutate(data)
            errors = validate_session(data)
            assert any(
                "control or bidirectional" in err for err in errors
            ), errors

        for sample in samples:

            def set_question(data, value=sample):
                data["boards"][0]["categories"][0]["questions"][0][
                    "question"
                ] = value

            def set_translation(data, value=sample):
                data["boards"][0]["categories"][0]["questions"][0][
                    "translations"
                ] = {"de": {"question": "Q", "answer": value}}

            def set_final(data, value=sample):
                data["final_jeopardy"]["answer"] = value

            assert_rejected_text(set_question)
            assert_rejected_text(set_translation)
            assert_rejected_text(set_final)

        allowed = minimal_session_data()
        allowed["boards"][0]["categories"][0]["questions"][0]["question"] = (
            "Zeile eins\nZeile zwei\tEnde"
        )
        assert validate_session(allowed) == []

    def test_parse_translations_ignores_incomplete_or_non_string_blocks(
        self, tmp_path
    ):
        data = minimal_session_data()
        data["boards"][0]["categories"][0]["questions"][0]["translations"] = {
            "de": {"question": "Nur Frage"}
        }
        session = build_session(tmp_path, data)
        assert (
            session.boards[0].categories[0].questions[0].translations == {}
        )

        data2 = minimal_session_data()
        data2["boards"][0]["categories"][0]["questions"][0]["translations"] = {
            "de": {"question": 123, "answer": True}
        }
        session2 = build_session(tmp_path, data2)
        assert (
            session2.boards[0].categories[0].questions[0].translations == {}
        )

    def test_deeply_nested_json_raises_session_error(self, tmp_path):
        depth = 5000
        payload = "[" * depth + "0" + "]" * depth
        (tmp_path / "session.json").write_text(payload, encoding="utf-8")
        with pytest.raises(SessionError, match="nested too deeply"):
            read_session_data(tmp_path)

    def test_validate_session_rejects_excessive_container_depth(self, tmp_path):
        data = minimal_session_data()
        nested = {}
        current = nested
        for _ in range(100):
            current["next"] = {}
            current = current["next"]
        data["extra"] = nested
        assert any(
            "nested more than" in err for err in validate_session(data)
        )
        with pytest.raises(SessionError):
            write_session_json(tmp_path, data)

    def test_lone_surrogates_rejected_or_saved_as_session_error(
        self, tmp_path
    ):
        data = minimal_session_data()
        data["boards"][0]["categories"][0]["questions"][0][
            "question"
        ] = "bad\ud800text"
        errors = validate_session(data)
        assert any("invalid Unicode" in err for err in errors)

        data2 = minimal_session_data()
        data2["teams"][0]["name"] = "bad\ud800team"
        with pytest.raises(SessionError, match="Unicode"):
            write_session_json(tmp_path, data2)

    def test_write_session_json_rejects_circular_data_as_session_error(
        self, tmp_path
    ):
        data = minimal_session_data()
        circular = {}
        circular["self"] = circular
        data["extra"] = circular
        with pytest.raises(SessionError):
            write_session_json(tmp_path, data)

    def test_pixel_size_below_two(self, tmp_path):
        data = minimal_session_data()
        question = data["boards"][0]["categories"][0]["questions"][0]
        question["type"] = "pixel_image"
        question["image"] = "media/x.png"
        question["pixel_size"] = 1
        assert_rejected(tmp_path, data, "pixel_size")

    def test_absolute_media_path_rejected(self, tmp_path):
        data = minimal_session_data()
        question = data["boards"][0]["categories"][0]["questions"][0]
        question["type"] = "image"
        question["image"] = str(tmp_path / "outside.png")  # absolute on any OS
        assert_rejected(tmp_path, data, "relative path")

    def test_path_traversal_media_path_rejected(self, tmp_path):
        data = minimal_session_data()
        question = data["boards"][0]["categories"][0]["questions"][0]
        question["type"] = "image"
        question["image"] = "../../etc/passwd"
        assert_rejected(
            tmp_path, data, "relative path inside the session folder"
        )

    def test_image_video_reveal_requires_both_media_fields(self, tmp_path):
        data = minimal_session_data()
        media_dir = tmp_path / "media"
        media_dir.mkdir()
        (media_dir / "x.png").write_bytes(b"image")
        (media_dir / "clip.mp4").write_bytes(b"video")

        missing_video = minimal_session_data()
        q = missing_video["boards"][0]["categories"][0]["questions"][0]
        q.update({
            "type": "image_video_reveal",
            "image": "media/x.png",
        })
        assert_rejected(tmp_path, missing_video, "'video' is required")

        missing_image = minimal_session_data()
        q = missing_image["boards"][0]["categories"][0]["questions"][0]
        q.update({
            "type": "image_video_reveal",
            "video": "media/clip.mp4",
        })
        assert_rejected(tmp_path, missing_image, "'image' is required")

        extra_audio = minimal_session_data()
        q = extra_audio["boards"][0]["categories"][0]["questions"][0]
        q.update({
            "type": "image_video_reveal",
            "image": "media/x.png",
            "video": "media/clip.mp4",
            "audio": "media/clip.mp4",
        })
        assert_rejected(tmp_path, extra_audio, "unknown field 'audio'")

        valid = minimal_session_data()
        q = valid["boards"][0]["categories"][0]["questions"][0]
        q.update({
            "type": "image_video_reveal",
            "image": "media/x.png",
            "video": "media/clip.mp4",
        })
        loaded = load_session(write_session(tmp_path, valid))
        loaded_q = loaded.boards[0].categories[0].questions[0]
        assert loaded_q.type == "image_video_reveal"
        assert (loaded_q.image, loaded_q.video) == (
            "media/x.png", "media/clip.mp4"
        )
        raw = session_to_dict(loaded)
        raw_q = raw["boards"][0]["categories"][0]["questions"][0]
        assert raw_q["image"] == "media/x.png"
        assert raw_q["video"] == "media/clip.mp4"
        assert "audio" not in raw_q

    def test_media_path_escape_refused_at_runtime(self):
        """Even on a loaded session, media_path() refuses to escape."""
        session = load_session(SAMPLE_SESSION)
        with pytest.raises(SessionError, match="escapes session folder"):
            session.media_path("../../etc/passwd")

    def test_missing_final_jeopardy_fields(self, tmp_path):
        data = minimal_session_data()
        del data["final_jeopardy"]["answer"]
        data["final_jeopardy"]["category"] = ""
        assert_rejected(tmp_path, data, "final_jeopardy", "'answer'", "'category'")

    def test_wrong_schema_version(self, tmp_path):
        data = minimal_session_data()
        data["schema_version"] = 99
        assert_rejected(tmp_path, data, "schema_version")


# --------------------------------------------------------------------------
# warn_missing_media semantics
# --------------------------------------------------------------------------


class TestWarnMissingMedia:
    def test_missing_audio_is_a_warning_not_an_error(self, tmp_path):
        data = minimal_session_data()
        question = data["boards"][0]["categories"][0]["questions"][0]
        question["type"] = "audio"
        question["audio"] = "media/missing.wav"
        session = load_session(write_session(tmp_path, data))  # must not raise
        warnings = warn_missing_media(session)
        assert len(warnings) == 1
        assert "media/missing.wav" in warnings[0]
        assert "missing" in warnings[0]

    def test_audio_video_reveal_uses_video_only(self, tmp_path):
        media_dir = tmp_path / "media"
        media_dir.mkdir()
        (media_dir / "clip.mp4").write_bytes(b"video")
        data = minimal_session_data()
        question = data["boards"][0]["categories"][0]["questions"][0]
        question.update(
            {
                "type": "audio_video_reveal",
                "video": "media/clip.mp4",
            }
        )
        assert validate_session(data) == []
        loaded = load_session(write_session(tmp_path, data))
        q = loaded.boards[0].categories[0].questions[0]
        assert q.video == "media/clip.mp4"
        assert q.audio is None
        out = session_to_dict(loaded)
        out_q = out["boards"][0]["categories"][0]["questions"][0]
        assert out_q["video"] == "media/clip.mp4"
        assert "audio" not in out_q

        legacy = minimal_session_data()
        legacy_q = legacy["boards"][0]["categories"][0]["questions"][0]
        legacy_q.update(
            {
                "type": "audio_video_reveal",
                "audio": "media/clip.wav",
                "video": "media/clip.mp4",
            }
        )
        assert any(
            "unknown field 'audio'" in err
            for err in validate_session(legacy)
        )

    def test_missing_image_raises_session_error(self, tmp_path):
        data = minimal_session_data()
        question = data["boards"][0]["categories"][0]["questions"][0]
        question["type"] = "image"
        question["image"] = "media/missing.png"
        with pytest.raises(SessionError, match="media file missing"):
            load_session(write_session(tmp_path, data))


# --------------------------------------------------------------------------
# list_sessions discovery
# --------------------------------------------------------------------------


class TestListSessions:
    def test_finds_folders_with_session_json_ignores_others(self, tmp_path):
        good = tmp_path / "good-session"
        good.mkdir()
        (good / "session.json").write_text("{}", encoding="utf-8")
        (tmp_path / "not-a-session").mkdir()  # folder without session.json
        (tmp_path / "stray.txt").write_text("hello", encoding="utf-8")  # file
        found = list_sessions(tmp_path)
        assert found == [good]

    def test_results_sorted_by_name(self, tmp_path):
        for name in ("zeta", "Alpha"):
            folder = tmp_path / name
            folder.mkdir()
            (folder / "session.json").write_text("{}", encoding="utf-8")
        assert [p.name for p in list_sessions(tmp_path)] == ["Alpha", "zeta"]

    def test_missing_root_returns_empty_list(self, tmp_path):
        assert list_sessions(tmp_path / "does-not-exist") == []
