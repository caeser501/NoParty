"""Headless tests for the in-app session editor (:mod:`jparty.editor`)."""

from __future__ import annotations

import asyncio
import json
import shutil
import sys
import types
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QDialog, QMessageBox

from jparty.controller import BuzzerController
from jparty.editor import (
    QuestionEditorDialog,
    SessionEditorDialog,
    import_media,
    new_session_data,
)
from jparty.game import Game
from jparty.media import QuestionMediaWidget
from jparty.session import (
    SessionError,
    build_session,
    load_session,
    read_session_data,
    session_to_dict,
    validate_session,
    write_session_json,
)
from jparty.welcome_widget import SessionSetupWidget

SAMPLE_SESSION = Path(__file__).resolve().parents[1] / "sessions" / "sample"


# --------------------------------------------------------------------------
# serialization
# --------------------------------------------------------------------------


class TestSerialization:
    def test_sample_roundtrip_is_valid_and_preserves_fields(self, tmp_path):
        session = load_session(SAMPLE_SESSION)
        data = session_to_dict(session)
        assert validate_session(data) == []

        # fields that don't belong to the type must not be emitted
        for board in data["boards"]:
            for category in board["categories"]:
                for q in category["questions"]:
                    if q["type"] == "text":
                        assert set(q) == {"id", "type", "question", "answer", "boost"}

        # write a copy of the session with its media and reload it
        folder = tmp_path / "copy"
        shutil.copytree(SAMPLE_SESSION, folder)
        path = write_session_json(folder, data)
        assert path == folder / "session.json"
        again = load_session(folder)
        assert again.name == session.name
        assert [t.id for t in again.teams] == [t.id for t in session.teams]
        assert [b.id for b in again.boards] == [b.id for b in session.boards]
        orig_qs = [
            q for b in session.boards for c in b.categories for q in c.questions
        ]
        new_qs = [q for b in again.boards for c in b.categories for q in c.questions]
        assert [
            (q.id, q.type, q.question, q.answer, q.boost, q.image, q.audio,
             q.video, q.url, q.pixel_size, q.duration, q.start_zoom, q.end_zoom,
             q.focus_x, q.focus_y, q.keyframes)
            for q in orig_qs
        ] == [
            (q.id, q.type, q.question, q.answer, q.boost, q.image, q.audio,
             q.video, q.url, q.pixel_size, q.duration, q.start_zoom, q.end_zoom,
             q.focus_x, q.focus_y, q.keyframes)
            for q in new_qs
        ]

    def test_zoom_keyframes_roundtrip_and_preserve_easing(self, tmp_path):
        media_dir = tmp_path / "media"
        media_dir.mkdir()
        (media_dir / "zoom.png").write_bytes(b"img")
        data = {
            "schema_version": 1,
            "name": "Zoom Keyframes",
            "teams": [{"id": "team-1", "name": "Team 1"}],
            "boards": [
                {
                    "id": "board-1",
                    "name": "Board 1",
                    "multiplier": 1.0,
                    "categories": [
                        {
                            "name": f"Category {ci + 1}",
                            "questions": [
                                {
                                    "id": f"b1c{ci}q{qi}",
                                    "type": "text",
                                    "question": "Q?",
                                    "answer": "A",
                                }
                                for qi in range(5)
                            ],
                        }
                        for ci in range(5)
                    ],
                }
            ],
            "final_jeopardy": {
                "category": "Final",
                "question": "Q?",
                "answer": "A",
            },
        }
        question = data["boards"][0]["categories"][0]["questions"][0]
        question.update({
            "type": "zoom_image",
            "image": "media/zoom.png",
            "duration": 12.0,
            "keyframes": [
                {
                    "percent": 0,
                    "zoom": 8.0,
                    "focus_x": 0.2,
                    "focus_y": 0.3,
                    "easing": "ease",
                },
                {
                    "percent": 40,
                    "zoom": 3.0,
                    "focus_x": 0.5,
                    "focus_y": 0.5,
                    "easing": "linear",
                },
                {
                    "percent": 100,
                    "zoom": 1.0,
                    "focus_x": 0.8,
                    "focus_y": 0.7,
                },
            ],
        })
        assert validate_session(data) == []
        write_session_json(tmp_path, data)
        loaded = load_session(tmp_path)
        q = loaded.boards[0].categories[0].questions[0]
        assert [frame["percent"] for frame in q.keyframes] == [0.0, 40.0, 100.0]
        assert q.keyframes[0]["easing"] == "ease"
        assert q.keyframes[1]["easing"] == "linear"
        assert q.keyframes[2]["easing"] == "ease"
        out = session_to_dict(loaded)
        out_q = out["boards"][0]["categories"][0]["questions"][0]
        assert "start_zoom" not in out_q
        assert out_q["keyframes"] == [
            {
                "percent": 0.0,
                "zoom": 8.0,
                "focus_x": 0.2,
                "focus_y": 0.3,
                "easing": "ease",
            },
            {
                "percent": 40.0,
                "zoom": 3.0,
                "focus_x": 0.5,
                "focus_y": 0.5,
                "easing": "linear",
            },
            {
                "percent": 100.0,
                "zoom": 1.0,
                "focus_x": 0.8,
                "focus_y": 0.7,
                "easing": "ease",
            },
        ]

    def test_write_session_json_rejects_invalid_data(self, tmp_path):
        data = new_session_data("Bad")
        data["teams"] = []
        with pytest.raises(SessionError) as exc:
            write_session_json(tmp_path / "bad", data)
        assert exc.value.errors
        assert not (tmp_path / "bad" / "session.json").exists()

    def test_write_session_json_is_atomic(self, tmp_path, monkeypatch):
        data = new_session_data("Original")
        write_session_json(tmp_path, data)
        path = tmp_path / "session.json"
        assert json.loads(path.read_text(encoding="utf-8"))["name"] == "Original"

        data["name"] = "Changed"
        monkeypatch.setattr(
            "jparty.session.os.replace",
            lambda *_a: (_ for _ in ()).throw(OSError("simulated replace failure")),
        )
        with pytest.raises(OSError):
            write_session_json(tmp_path, data)
        assert json.loads(path.read_text(encoding="utf-8"))["name"] == "Original"
        assert not list(tmp_path.glob(".session.*.tmp"))

    def test_new_session_data_validates(self):
        data = new_session_data("My Game")
        assert validate_session(data) == []
        assert data["name"] == "My Game"
        assert len(data["boards"]) == 1
        assert len(data["boards"][0]["categories"]) == 5
        assert all(len(c["questions"]) == 5 for c in data["boards"][0]["categories"])
        ids = [
            q["id"]
            for c in data["boards"][0]["categories"]
            for q in c["questions"]
        ]
        assert len(set(ids)) == 25

    def test_import_media_copies_and_uniquifies(self, tmp_path):
        src1 = tmp_path / "pic.png"
        src1.write_bytes(b"one")
        session_dir = tmp_path / "session"
        rel = import_media(session_dir, src1)
        assert rel == "media/pic.png"
        assert (session_dir / rel).read_bytes() == b"one"
        # same content -> reused path
        assert import_media(session_dir, src1) == rel
        # different content with same filename -> unique path
        other = tmp_path / "other"
        other.mkdir()
        src2 = other / "pic.png"
        src2.write_bytes(b"two")
        rel2 = import_media(session_dir, src2)
        assert rel2 == "media/pic-2.png"
        assert (session_dir / rel2).read_bytes() == b"two"


# --------------------------------------------------------------------------
# question editor
# --------------------------------------------------------------------------


class TestQuestionEditor:
    def test_type_switching_shows_relevant_fields(self, qapp, tmp_path):
        dlg = QuestionEditorDialog(
            {"id": "q1", "type": "text", "question": "Q?", "answer": "A", "boost": False},
            tmp_path,
        )
        # text: no media rows, no effect spins
        assert dlg.image_row.isHidden()
        assert dlg.audio_row.isHidden()
        assert dlg.video_row.isHidden()
        assert dlg.url_row.isHidden()
        assert dlg.pixel_size_spin.isHidden()

        dlg.type_combo.setCurrentText("pixel_image")
        assert not dlg.image_row.isHidden()
        assert dlg.audio_row.isHidden()
        assert dlg.pixel_size_spin.isHidden()
        assert not dlg.duration_spin.isHidden()
        assert not dlg.effect_editor.isHidden()
        assert not dlg.focus_panel.isHidden()
        assert dlg.focus_picker.isHidden()
        assert not dlg.keyframe_timeline.isHidden()
        assert dlg.keyframe_zoom_label.text() == "Pixel size"

        dlg.type_combo.setCurrentText("zoom_image")
        assert dlg.pixel_size_spin.isHidden()
        assert not dlg.effect_editor.isHidden()
        assert not dlg.focus_panel.isHidden()
        assert not dlg.keyframe_timeline.isHidden()
        assert not dlg.keyframe_time_spin.isHidden()
        assert not dlg.keyframe_zoom_spin.isHidden()
        assert not dlg.keyframe_easing_combo.isHidden()
        assert not dlg.focus_picker.isHidden()
        assert dlg.keyframe_zoom_label.text() == "Zoom"

        dlg.type_combo.setCurrentText("audio_video_reveal")
        assert dlg.audio_row.isHidden()
        assert not dlg.video_row.isHidden()
        assert dlg.url_row.isHidden()
        dlg.video_edit.setText("media/clip.mp4")
        collected = dlg.collect()
        assert collected["type"] == "audio_video_reveal"
        assert collected["video"] == "media/clip.mp4"
        assert "audio" not in collected
        assert dlg.validate_collected(collected) == []
        collected["video"] = ""
        assert any(
            "'video' is required" in e
            for e in dlg.validate_collected(collected)
        )
        dlg.video_edit.setText("media/clip.mp4")

        dlg.type_combo.setCurrentText("image_video_reveal")
        assert not dlg.image_row.isHidden()
        assert not dlg.video_row.isHidden()
        assert dlg.audio_row.isHidden()
        assert dlg.url_row.isHidden()
        dlg.image_edit.setText("media/pic.png")
        dlg.video_edit.setText("media/clip.mp4")
        collected = dlg.collect()
        assert collected["type"] == "image_video_reveal"
        assert collected["image"] == "media/pic.png"
        assert collected["video"] == "media/clip.mp4"
        assert "audio" not in collected
        assert dlg.validate_collected(collected) == []
        collected["image"] = ""
        assert any(
            "'image' is required" in e
            for e in dlg.validate_collected(collected)
        )
        collected["image"] = "media/pic.png"
        collected["video"] = ""
        assert any(
            "'video' is required" in e
            for e in dlg.validate_collected(collected)
        )

        dlg.type_combo.setCurrentText("spotify")
        assert not dlg.url_row.isHidden()
        assert dlg.image_row.isHidden()
        dlg.deleteLater()

    def test_collect_pixel_image_fields(self, qapp, tmp_path):
        src = tmp_path / "pic.png"
        src.write_bytes(b"img")
        dlg = QuestionEditorDialog(
            {"id": "q1", "type": "text", "question": "Q?", "answer": "A", "boost": True},
            tmp_path / "sess",
        )
        dlg.type_combo.setCurrentText("pixel_image")
        dlg.image_edit.setText("media/pic.png")
        dlg.keyframe_zoom_spin.setValue(12)
        dlg.duration_spin.setValue(8.5)
        dlg.question_edit.setPlainText("What is this?")
        dlg.answer_edit.setPlainText("A cat")
        d = dlg.collect()
        assert d == {
            "id": "q1",
            "type": "pixel_image",
            "question": "What is this?",
            "answer": "A cat",
            "boost": True,
            "image": "media/pic.png",
            "duration": 8.5,
            "keyframes": [
                {
                    "percent": 0.0,
                    "pixel_size": 12,
                    "easing": "ease",
                },
                {
                    "percent": 100.0,
                    "pixel_size": 1,
                    "easing": "ease",
                },
            ],
        }
        assert dlg.validate_collected(d) == []
        dlg.deleteLater()

    def test_editor_values_are_not_silently_clamped(self, qapp, tmp_path):
        dlg = QuestionEditorDialog(
            {
                "id": "q1",
                "type": "pixel_image",
                "question": "Q",
                "answer": "A",
                "image": "media/pic.png",
                "pixel_size": 999,
                "duration": 9999.0,
            },
            tmp_path,
        )
        assert dlg.keyframe_zoom_spin.value() == 999
        assert dlg.duration_spin.value() == 9999.0
        collected = dlg.collect()
        assert collected["keyframes"][0]["pixel_size"] == 999
        assert collected["duration"] == 9999.0
        dlg.deleteLater()

        zd = QuestionEditorDialog(
            {
                "id": "q2",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/pic.png",
                "start_zoom": 60.0,
                "end_zoom": 1.0,
                "duration": 5.0,
            },
            tmp_path,
        )
        assert len(zd._keyframes) == 2
        assert zd.keyframe_zoom_spin.value() == 60.0
        zd._on_keyframe_selected(1)
        assert zd.keyframe_zoom_spin.value() == 1.0
        collected = zd.collect()
        assert collected["keyframes"][0]["zoom"] == 60.0
        assert zd.validate_collected(collected) == []
        zd.deleteLater()

        sd = SessionEditorDialog(new_session_data("S"), tmp_path)
        sd.multiplier_spin.setValue(0.1)
        assert sd.multiplier_spin.value() == 0.1
        assert sd.data["boards"][0]["multiplier"] == 0.1
        sd.deleteLater()

    def test_question_translation_tabs_edit_collect_and_validate(
        self, qapp, tmp_path
    ):
        dlg = QuestionEditorDialog(
            {
                "id": "q-tr",
                "type": "text",
                "question": "English Q?",
                "answer": "English A.",
                "boost": False,
                "translations": {
                    "de": {
                        "question": "Deutsche Frage?",
                        "answer": "Deutsche Antwort.",
                    }
                },
            },
            tmp_path,
        )
        assert dlg.language_tabs.count() == 2
        assert [dlg.language_tabs.tabText(i) for i in range(2)] == [
            "English",
            "Deutsch",
        ]
        assert dlg.question_edit.toPlainText() == "English Q?"
        assert dlg.answer_edit.toPlainText() == "English A."
        assert dlg.question_edit_de.toPlainText() == "Deutsche Frage?"
        assert dlg.answer_edit_de.toPlainText() == "Deutsche Antwort."
        assert dlg.question_edit.accessibleName() == "English question"
        assert dlg.answer_edit.accessibleName() == "English answer"
        assert dlg.question_edit_de.accessibleName() == "German question"
        assert dlg.answer_edit_de.accessibleName() == "German answer"
        for index in range(dlg.language_tabs.count()):
            page_lay = dlg.language_tabs.widget(index).layout()
            assert page_lay.itemAt(page_lay.count() - 1).spacerItem() is not None
        dlg.question_edit_de.setPlainText("Neue Frage?")
        dlg.answer_edit_de.setPlainText("Neue Antwort.")
        collected = dlg.collect()
        assert collected["translations"] == {
            "de": {
                "question": "Neue Frage?",
                "answer": "Neue Antwort.",
            }
        }
        assert dlg.validate_collected(collected) == []

        dlg.answer_edit_de.setPlainText("")
        partial = dlg.collect()
        errs = dlg.validate_collected(partial)
        assert any("German question and answer" in err for err in errs)
        dlg.question_edit_de.setPlainText("")
        cleared = dlg.collect()
        assert "translations" not in cleared
        assert dlg.validate_collected(cleared) == []

        dlg.question_edit.setPlainText("Bad\u202eEnglish")
        errs = dlg.validate_collected(dlg.collect())
        assert any(
            "control or bidirectional" in err for err in errs
        ), errs
        dlg.question_edit.setPlainText("English Q?")
        dlg.question_edit_de.setPlainText("Deutsche Frage?")
        dlg.answer_edit_de.setPlainText("Bad\u202eGerman")
        errs = dlg.validate_collected(dlg.collect())
        assert any(
            "German answer" in err and "control or bidirectional" in err
            for err in errs
        ), errs
        dlg.deleteLater()

        english_only = QuestionEditorDialog(
            {"id": "q-en", "type": "text", "question": "Q", "answer": "A"},
            tmp_path,
        )
        assert english_only.question_edit_de.toPlainText() == ""
        assert "translations" not in english_only.collect()
        english_only.deleteLater()

    def test_session_editor_final_translation_tabs(self, qapp, tmp_path):
        data = new_session_data("Translations")
        data["final_jeopardy"]["translations"] = {
            "de": {
                "question": "Deutsche Finalfrage?",
                "answer": "Deutsche Finalantwort.",
            }
        }
        dlg = SessionEditorDialog(data, tmp_path)
        assert dlg.final_language_tabs.count() == 2
        assert [
            dlg.final_language_tabs.tabText(i) for i in range(2)
        ] == ["English", "Deutsch"]
        assert dlg.fj_question_edit_de.toPlainText() == "Deutsche Finalfrage?"
        assert dlg.fj_answer_edit_de.toPlainText() == "Deutsche Finalantwort."
        assert (
            dlg.fj_question_edit.accessibleName()
            == "Final Question prompt (English)"
        )
        assert (
            dlg.fj_answer_edit.accessibleName()
            == "Final Question answer (English)"
        )
        assert (
            dlg.fj_question_edit_de.accessibleName()
            == "Final Question prompt (German)"
        )
        assert (
            dlg.fj_answer_edit_de.accessibleName()
            == "Final Question answer (German)"
        )
        for index in range(dlg.final_language_tabs.count()):
            page_lay = dlg.final_language_tabs.widget(index).layout()
            assert page_lay.itemAt(page_lay.count() - 1).spacerItem() is not None
        dlg.fj_question_edit_de.setPlainText("Neue Finalfrage?")
        collected = dlg.collect()
        assert collected["final_jeopardy"]["translations"] == {
            "de": {
                "question": "Neue Finalfrage?",
                "answer": "Deutsche Finalantwort.",
            }
        }
        dlg.fj_answer_edit_de.setPlainText("")
        partial = dlg.collect()
        assert any(
            "final_jeopardy.translations.de" in err
            for err in validate_session(partial)
        )
        dlg.fj_question_edit_de.setPlainText("")
        cleared = dlg.collect()
        assert "translations" not in cleared["final_jeopardy"]
        dlg.deleteLater()

    def test_editor_text_fields_tolerate_non_string_values(
        self, qapp, tmp_path
    ):
        dlg = QuestionEditorDialog(
            {
                "id": "q-raw",
                "type": "text",
                "question": 123,
                "answer": None,
                "translations": {
                    "de": {"question": 456, "answer": True}
                },
            },
            tmp_path,
        )
        assert dlg.question_edit.toPlainText() == ""
        assert dlg.answer_edit.toPlainText() == ""
        assert dlg.question_edit_de.toPlainText() == ""
        assert dlg.answer_edit_de.toPlainText() == ""
        dlg.deleteLater()

        data = new_session_data("Raw Final")
        data["final_jeopardy"]["question"] = 123
        data["final_jeopardy"]["answer"] = None
        data["final_jeopardy"]["translations"] = {
            "de": {"question": 789, "answer": False}
        }
        session_dlg = SessionEditorDialog(data, tmp_path)
        assert session_dlg.fj_question_edit.toPlainText() == ""
        assert session_dlg.fj_answer_edit.toPlainText() == ""
        assert session_dlg.fj_question_edit_de.toPlainText() == ""
        assert session_dlg.fj_answer_edit_de.toPlainText() == ""
        session_dlg.deleteLater()

    def test_collect_drops_fields_from_previous_type(self, qapp, tmp_path):
        dlg = QuestionEditorDialog(
            {
                "id": "q1",
                "type": "pixel_image",
                "question": "Q",
                "answer": "A",
                "image": "media/pic.png",
                "pixel_size": 10,
                "duration": 5.0,
            },
            tmp_path,
        )
        dlg.type_combo.setCurrentText("text")
        d = dlg.collect()
        assert "image" not in d
        assert "pixel_size" not in d
        assert "duration" not in d
        dlg.deleteLater()

        zoom_dlg = QuestionEditorDialog(
            {
                "id": "q2",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/pic.png",
                "duration": 5.0,
                "keyframes": [
                    {
                        "percent": 0,
                        "zoom": 4.0,
                        "focus_x": 0.2,
                        "focus_y": 0.3,
                        "easing": "ease",
                    },
                    {
                        "percent": 100,
                        "zoom": 1.0,
                        "focus_x": 0.5,
                        "focus_y": 0.5,
                        "easing": "ease",
                    },
                ],
            },
            tmp_path,
        )
        zoom_dlg.type_combo.setCurrentText("text")
        dropped = zoom_dlg.collect()
        assert "image" not in dropped
        assert "duration" not in dropped
        assert "keyframes" not in dropped
        zoom_dlg.deleteLater()

    def test_validation_reports_missing_and_bad_values(self, qapp, tmp_path, monkeypatch):
        warnings = []
        monkeypatch.setattr(
            QMessageBox, "warning", lambda *a, **k: warnings.append(a)
        )
        dlg = QuestionEditorDialog(
            {"id": "q1", "type": "text", "question": "Q", "answer": "A"},
            tmp_path,
        )
        dlg.type_combo.setCurrentText("zoom_image")
        errs = dlg.validate_collected(dlg.collect())
        assert any("image" in e for e in errs)
        bad_focus = dlg.collect()
        bad_focus["keyframes"][0]["focus_x"] = 1.2
        assert any("focus_x" in e for e in dlg.validate_collected(bad_focus))
        bad_time = dlg.collect()
        bad_time["keyframes"][1]["percent"] = 0.0
        assert any(
            "ascending" in e for e in dlg.validate_collected(bad_time)
        )
        bad_zoom = dlg.collect()
        bad_zoom["keyframes"][0]["zoom"] = 0.5
        assert any("zoom" in e.lower() for e in dlg.validate_collected(bad_zoom))
        bad_easing = dlg.collect()
        bad_easing["keyframes"][0]["easing"] = "bounce"
        assert any(
            "easing" in e.lower() for e in dlg.validate_collected(bad_easing)
        )
        dlg._on_save()  # shows warning, does not accept
        assert warnings
        assert dlg.result() == 0

        # spotify URL validation
        dlg.type_combo.setCurrentText("spotify")
        dlg.url_edit.setText("https://example.com/not-spotify")
        errs = dlg.validate_collected(dlg.collect())
        assert any("Spotify" in e for e in errs)
        dlg.url_edit.setText("https://open.spotify.com/track/abc")
        assert dlg.validate_collected(dlg.collect()) == []
        dlg.deleteLater()

    def test_editor_tolerates_malformed_spin_inputs_and_type_switch_keys(
        self, qapp, tmp_path
    ):
        for bad in ("abc", None, 10**400):
            dlg = QuestionEditorDialog(
                {
                    "id": "q-bad",
                    "type": "pixel_image",
                    "question": "Q",
                    "answer": "A",
                    "image": "media/pic.png",
                    "pixel_size": bad,
                    "duration": bad,
                },
                tmp_path,
            )
            assert dlg.pixel_size_spin.value() >= 2
            assert dlg.duration_spin.value() > 0
            dlg.deleteLater()

        pixel_dlg = QuestionEditorDialog(
            {
                "id": "q-pk",
                "type": "pixel_image",
                "question": "Q",
                "answer": "A",
                "image": "media/pic.png",
                "duration": 8.0,
                "keyframes": [
                    {"percent": 0, "pixel_size": 40, "easing": "ease"},
                    {"percent": 100, "pixel_size": 1, "easing": "ease"},
                ],
            },
            tmp_path,
        )
        pixel_dlg.type_combo.setCurrentText("zoom_image")
        qapp.processEvents()
        assert [f["zoom"] for f in pixel_dlg._keyframes] != [1.0, 1.0]
        assert all(f["zoom"] >= 1.0 for f in pixel_dlg._keyframes)
        assert [f["pixel_size"] for f in pixel_dlg._pixel_keyframes] == [40, 1]
        pixel_dlg.deleteLater()

        many = [
            {
                "percent": i * 100.0 / 500.0,
                "zoom": 2.0,
                "focus_x": 0.5,
                "focus_y": 0.5,
                "easing": "linear",
            }
            for i in range(500)
        ]
        capped = QuestionEditorDialog(
            {
                "id": "q-initial-cap",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/pic.png",
                "duration": 10.0,
                "keyframes": many,
            },
            tmp_path,
        )
        assert len(capped._keyframes) == 128
        capped.deleteLater()
        capped_pixel = QuestionEditorDialog(
            {
                "id": "q-initial-cap-p",
                "type": "pixel_image",
                "question": "Q",
                "answer": "A",
                "image": "media/pic.png",
                "duration": 10.0,
                "keyframes": [
                    {
                        "percent": i * 100.0 / 500.0,
                        "pixel_size": 40,
                        "easing": "linear",
                    }
                    for i in range(500)
                ],
            },
            tmp_path,
        )
        assert len(capped_pixel._pixel_keyframes) == 128
        capped_pixel.deleteLater()

        cap_dlg = QuestionEditorDialog(
            {"id": "q-cap", "type": "zoom_image", "question": "Q", "answer": "A"},
            tmp_path,
        )
        frames = [
            {
                "percent": i * 100.0 / 129.0,
                "zoom": 2.0,
                "focus_x": 0.5,
                "focus_y": 0.5,
                "easing": "linear",
            }
            for i in range(129)
        ]
        errs = cap_dlg.validate_collected(
            {
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/x.png",
                "duration": 10.0,
                "keyframes": frames,
            }
        )
        assert any("at most 128" in err for err in errs)
        cap_dlg.deleteLater()

        for bad_multiplier in (10**5000, 1e308, float("inf"), "abc"):
            data = new_session_data("Hostile multiplier")
            data["boards"][0]["multiplier"] = bad_multiplier
            session_dlg = SessionEditorDialog(data, tmp_path)
            assert 0.005 <= session_dlg.multiplier_spin.value() <= 1_000_000.0
            session_dlg.deleteLater()

    def test_zoom_preview_scrub_focus_and_collect(self, qapp, tmp_path):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtGui import QColor, QPixmap
        from PyQt6.QtTest import QTest

        session_dir = tmp_path / "zoom-sess"
        (session_dir / "media").mkdir(parents=True)
        pix = QPixmap(200, 100)
        pix.fill(QColor("#336699"))
        assert pix.save(str(session_dir / "media" / "zoom.png"))
        dlg = QuestionEditorDialog(
            {
                "id": "q-z",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/zoom.png",
                "duration": 10.0,
                "start_zoom": 4.0,
                "end_zoom": 1.0,
                "focus_x": 0.2,
                "focus_y": 0.3,
            },
            session_dir,
        )
        dlg.show()
        qapp.processEvents()
        QTest.qWait(30)
        assert not dlg.effect_editor.isHidden()
        assert not dlg.focus_panel.isHidden()
        assert dlg.preview_canvas._source is not None
        assert dlg.effect_side_panel.width() >= 460
        assert dlg.preview_canvas.width() >= 400
        assert dlg.preview_canvas.height() >= 200
        assert dlg.focus_picker.height() >= 210
        assert (dlg.focus_x, dlg.focus_y) == pytest.approx((0.2, 0.3))
        assert dlg.preview_slider.value() == 0
        assert dlg.preview_time_label.text() == "0.00 / 10.00 s"

        dlg.preview_slider.setValue(500)
        qapp.processEvents()
        assert dlg._preview_progress == pytest.approx(0.5)
        assert dlg.preview_time_label.text() == "5.00 / 10.00 s"

        rect = dlg.focus_picker._image_rect()
        assert not rect.isEmpty()
        point = QPoint(
            int(round(rect.x() + rect.width() * 0.75)),
            int(round(rect.y() + rect.height() * 0.25)),
        )
        QTest.mouseClick(
            dlg.focus_picker, Qt.MouseButton.LeftButton, pos=point
        )
        qapp.processEvents()
        assert dlg.focus_x == pytest.approx(0.75, abs=0.03)
        assert dlg.focus_y == pytest.approx(0.25, abs=0.03)
        assert dlg.focus_readout.text() == (
            f"{int(round(dlg.focus_x * 100))}%, "
            f"{int(round(dlg.focus_y * 100))}%"
        )
        collected = dlg.collect()
        assert collected["keyframes"][0]["focus_x"] == dlg.focus_x
        assert collected["keyframes"][0]["focus_y"] == dlg.focus_y
        assert "focus_x" not in collected
        assert dlg.validate_collected(collected) == []

        dlg.focus_reset_btn.click()
        qapp.processEvents()
        assert (dlg.focus_x, dlg.focus_y) == (0.5, 0.5)

        dlg.preview_slider.setValue(1000)
        qapp.processEvents()
        assert dlg.preview_play_btn.text() == "Replay"
        dlg.preview_slider.setValue(0)
        dlg.preview_play_btn.click()
        qapp.processEvents()
        assert dlg._preview_playing is True
        assert dlg._preview_timer.isActive()
        assert dlg.preview_play_btn.text() == "Pause"
        dlg.preview_play_btn.click()
        qapp.processEvents()
        assert dlg._preview_playing is False
        assert not dlg._preview_timer.isActive()
        dlg.close()
        dlg.deleteLater()

    def test_zoom_keyframe_timeline_inspector_and_serialization(
        self, qapp, tmp_path
    ):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtGui import QColor, QPixmap
        from PyQt6.QtTest import QTest

        session_dir = tmp_path / "zoom-keyframe-sess"
        (session_dir / "media").mkdir(parents=True)
        pix = QPixmap(200, 100)
        pix.fill(QColor("#336699"))
        assert pix.save(str(session_dir / "media" / "zoom.png"))
        dlg = QuestionEditorDialog(
            {
                "id": "q-kf",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/zoom.png",
                "duration": 10.0,
                "start_zoom": 4.0,
                "end_zoom": 1.0,
                "focus_x": 0.2,
                "focus_y": 0.3,
            },
            session_dir,
        )
        dlg.show()
        qapp.processEvents()
        QTest.qWait(30)
        assert len(dlg._keyframes) == 2
        assert dlg.keyframe_title_label.text() == "Keyframe 1 of 2"
        assert dlg.keyframe_easing_combo.isEnabled()
        assert not dlg.keyframe_remove_btn.isEnabled()
        assert dlg.keyframe_time_spin.suffix() == " s"
        assert dlg.keyframe_time_spin.value() == pytest.approx(0.0)
        assert dlg.keyframe_zoom_spin.value() == pytest.approx(4.0)

        dlg.preview_slider.setValue(500)
        qapp.processEvents()
        assert dlg._preview_progress == pytest.approx(0.5)
        dlg.keyframe_add_btn.click()
        qapp.processEvents()
        assert len(dlg._keyframes) == 3
        assert dlg._selected_keyframe == 1
        inserted = dlg._keyframes[1]
        assert inserted["percent"] == pytest.approx(50.0, abs=0.01)
        assert inserted["zoom"] == pytest.approx(2.5, abs=0.02)
        assert inserted["focus_x"] == pytest.approx(0.2, abs=0.02)
        assert inserted["focus_y"] == pytest.approx(0.3, abs=0.02)
        assert inserted["easing"] == "linear"
        assert dlg.keyframe_title_label.text() == "Keyframe 2 of 3"
        assert dlg.keyframe_remove_btn.isEnabled()
        assert dlg.keyframe_easing_combo.isEnabled()

        dlg.keyframe_zoom_spin.setValue(3.0)
        qapp.processEvents()
        assert dlg._keyframes[1]["zoom"] == pytest.approx(3.0)
        linear_index = dlg.keyframe_easing_combo.findData("linear")
        assert linear_index >= 0
        dlg.keyframe_easing_combo.setCurrentIndex(linear_index)
        qapp.processEvents()
        assert dlg._keyframes[1]["easing"] == "linear"

        rect = dlg.focus_picker._image_rect()
        assert not rect.isEmpty()
        point = QPoint(
            int(round(rect.x() + rect.width() * 0.75)),
            int(round(rect.y() + rect.height() * 0.25)),
        )
        QTest.mouseClick(
            dlg.focus_picker, Qt.MouseButton.LeftButton, pos=point
        )
        qapp.processEvents()
        assert dlg._keyframes[1]["focus_x"] == pytest.approx(0.75, abs=0.03)
        assert dlg._keyframes[1]["focus_y"] == pytest.approx(0.25, abs=0.03)
        assert dlg._keyframes[0]["focus_x"] == pytest.approx(0.2, abs=0.001)

        dlg.keyframe_time_spin.setValue(7.5)
        qapp.processEvents()
        assert dlg._keyframes[1]["percent"] == pytest.approx(75.0, abs=0.01)

        timeline = dlg.keyframe_timeline
        marker_x = timeline._marker_x(0)
        QTest.mouseClick(
            timeline,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(round(marker_x)), timeline.rect().center().y()),
        )
        qapp.processEvents()
        assert dlg._selected_keyframe == 0
        assert dlg.keyframe_title_label.text() == "Keyframe 1 of 3"
        assert dlg.keyframe_easing_combo.isEnabled()

        dlg._on_keyframe_selected(2)
        qapp.processEvents()
        assert dlg.keyframe_title_label.text() == "Keyframe 3 of 3"
        assert not dlg.keyframe_easing_combo.isEnabled()

        dlg._on_keyframe_selected(1)
        dlg._on_keyframe_moved(1, 100.0)
        qapp.processEvents()
        assert dlg._keyframes[1]["percent"] == pytest.approx(99.9, abs=0.01)

        dlg.keyframe_remove_btn.click()
        qapp.processEvents()
        assert len(dlg._keyframes) == 2
        assert not dlg.keyframe_remove_btn.isEnabled()
        assert dlg.keyframe_title_label.text() == "Keyframe 2 of 2"

        dlg._on_keyframe_selected(0)
        dlg.keyframe_zoom_spin.setValue(6.0)
        qapp.processEvents()
        collected = dlg.collect()
        assert "start_zoom" not in collected and "focus_x" not in collected
        assert collected["keyframes"][0]["zoom"] == pytest.approx(6.0)
        assert collected["keyframes"][0]["percent"] == pytest.approx(0.0)
        assert collected["keyframes"][1]["percent"] == pytest.approx(100.0)
        assert dlg.validate_collected(collected) == []
        dlg.close()
        dlg.deleteLater()

    def test_zoom_playhead_keyboard_double_click_and_accessibility(
        self, qapp, tmp_path
    ):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtGui import QColor, QPixmap
        from PyQt6.QtTest import QTest

        session_dir = tmp_path / "zoom-nav-sess"
        (session_dir / "media").mkdir(parents=True)
        pix = QPixmap(200, 100)
        pix.fill(QColor("#336699"))
        assert pix.save(str(session_dir / "media" / "zoom.png"))
        dlg = QuestionEditorDialog(
            {
                "id": "q-kf-nav",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/zoom.png",
                "duration": 10.0,
                "start_zoom": 4.0,
                "end_zoom": 1.0,
                "focus_x": 0.2,
                "focus_y": 0.3,
            },
            session_dir,
        )
        dlg.show()
        qapp.processEvents()
        QTest.qWait(30)
        assert dlg.keyframe_timeline.accessibleName() == "Keyframe timeline"
        assert dlg.focus_picker.accessibleName()
        assert dlg.preview_slider.accessibleName()
        assert dlg.keyframe_time_spin.accessibleName()
        assert dlg.keyframe_zoom_spin.accessibleName()
        assert dlg.keyframe_easing_combo.accessibleName()
        assert (
            dlg.keyframe_easing_label.buddy() is dlg.keyframe_easing_combo
        )

        dlg.preview_slider.setValue(500)
        qapp.processEvents()
        dlg.keyframe_add_btn.click()
        qapp.processEvents()
        assert len(dlg._keyframes) == 3
        assert dlg._selected_keyframe == 1
        assert dlg._preview_progress == pytest.approx(0.5)

        timeline = dlg.keyframe_timeline
        track = timeline._track_rect()
        y = timeline.rect().center().y()
        double_x = track.left() + 0.75 * track.width()
        QTest.mouseDClick(
            timeline,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(round(double_x)), y),
        )
        qapp.processEvents()
        assert len(dlg._keyframes) == 4
        assert dlg._selected_keyframe == 2
        assert dlg._keyframes[2]["percent"] == pytest.approx(75.0, abs=0.2)
        assert dlg._preview_progress == pytest.approx(0.75, abs=0.01)

        dlg.preview_play_btn.click()
        qapp.processEvents()
        assert dlg._preview_playing is True
        assert dlg.preview_play_btn.accessibleName() == "Pause effect preview"
        first_x = timeline._marker_x(0)
        QTest.mouseClick(
            timeline,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(round(first_x)), y),
        )
        qapp.processEvents()
        assert dlg._selected_keyframe == 0
        assert dlg._preview_playing is False
        assert not dlg._preview_timer.isActive()
        assert dlg._preview_progress == pytest.approx(0.0)
        assert dlg.preview_slider.value() == 0
        assert dlg.preview_play_btn.accessibleName() == "Play effect preview"

        scrub_x = track.left() + 0.25 * track.width()
        QTest.mouseClick(
            timeline,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(round(scrub_x)), y),
        )
        qapp.processEvents()
        assert dlg._preview_progress == pytest.approx(0.25, abs=0.01)
        assert dlg._selected_keyframe == 0

        dlg.keyframe_zoom_spin.setValue(3.5)
        qapp.processEvents()
        assert dlg._keyframes[0]["zoom"] == pytest.approx(3.5)
        assert dlg._preview_progress == pytest.approx(0.0)

        timeline.setFocus()
        QTest.keyClick(timeline, Qt.Key.Key_PageDown)
        qapp.processEvents()
        assert dlg._selected_keyframe == 1
        assert dlg._preview_progress == pytest.approx(
            dlg._keyframes[1]["percent"] / 100.0, abs=0.01
        )
        QTest.keyClick(timeline, Qt.Key.Key_End)
        qapp.processEvents()
        assert dlg._selected_keyframe == 3
        assert dlg._preview_progress == pytest.approx(1.0)
        assert not dlg.keyframe_easing_combo.isEnabled()
        assert dlg.keyframe_easing_label.text() == "Easing (last)"
        assert dlg.preview_play_btn.accessibleName() == "Replay effect preview"
        QTest.keyClick(timeline, Qt.Key.Key_PageDown)
        qapp.processEvents()
        assert dlg._selected_keyframe == 0
        assert dlg._preview_progress == pytest.approx(0.0)

        timeline.keyframeMoved.emit(0, 20.0)
        qapp.processEvents()
        assert dlg._keyframes[0]["percent"] == pytest.approx(20.0)
        assert dlg._selected_keyframe == 0
        assert dlg._preview_progress == pytest.approx(0.2)
        assert dlg.preview_slider.value() == 200

        QTest.keyClick(timeline, Qt.Key.Key_PageDown)
        qapp.processEvents()
        selected_before = dlg._selected_keyframe
        assert selected_before == 1
        QTest.keyClick(timeline, Qt.Key.Key_Delete)
        qapp.processEvents()
        assert len(dlg._keyframes) == 3
        dlg.close()
        dlg.deleteLater()

    def test_question_editor_splitter_resizes_sidebar_and_preview(
        self, qapp, tmp_path
    ):
        from PyQt6.QtGui import QColor, QPixmap

        session_dir = tmp_path / "split-sess"
        (session_dir / "media").mkdir(parents=True)
        pix = QPixmap(400, 240)
        pix.fill(QColor("#336699"))
        assert pix.save(str(session_dir / "media" / "zoom.png"))
        dlg = QuestionEditorDialog(
            {
                "id": "q-split",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/zoom.png",
                "duration": 10.0,
                "start_zoom": 4.0,
                "end_zoom": 1.0,
            },
            session_dir,
        )
        dlg.show()
        qapp.processEvents()
        default_side = dlg.effect_side_panel.width()
        default_preview_w = dlg.preview_canvas.width()
        default_preview_h = dlg.preview_canvas.height()
        assert dlg.main_splitter.handleWidth() >= 8
        assert dlg.main_splitter.handle(1).toolTip()

        dlg.resize(1400, 880)
        qapp.processEvents()
        assert dlg.preview_canvas.width() > default_preview_w
        assert dlg.preview_canvas.height() > default_preview_h

        dlg.main_splitter.setSizes([900, 360])
        qapp.processEvents()
        narrow_side = dlg.effect_side_panel.width()
        assert narrow_side < default_side

        dlg.main_splitter.setSizes([400, 900])
        qapp.processEvents()
        assert dlg.effect_side_panel.width() > narrow_side
        assert dlg.preview_canvas.width() > default_preview_w
        dlg.close()
        dlg.deleteLater()

    def test_zoom_legacy_conversion_and_split_preserve_linear_motion(
        self, qapp, tmp_path
    ):
        from jparty.media import sample_zoom_keyframes

        dlg = QuestionEditorDialog(
            {
                "id": "q-kf-legacy",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/zoom.png",
                "duration": 10.0,
                "start_zoom": 4.0,
                "end_zoom": 1.0,
                "focus_x": 0.5,
                "focus_y": 0.5,
            },
            tmp_path,
        )
        assert dlg._keyframes[0]["easing"] == "linear"
        assert dlg._keyframes[1]["easing"] == "linear"
        assert sample_zoom_keyframes(dlg._keyframes, 0.25) == pytest.approx(
            (3.25, 0.5, 0.5)
        )
        dlg.preview_slider.setValue(250)
        qapp.processEvents()
        dlg.keyframe_add_btn.click()
        qapp.processEvents()
        assert len(dlg._keyframes) == 3
        inserted = dlg._keyframes[1]
        assert inserted["percent"] == pytest.approx(25.0, abs=0.01)
        assert inserted["zoom"] == pytest.approx(3.25, abs=0.01)
        assert inserted["easing"] == "linear"
        assert sample_zoom_keyframes(dlg._keyframes, 0.5) == pytest.approx(
            (2.5, 0.5, 0.5), abs=0.01
        )
        collected = dlg.collect()
        assert [f["easing"] for f in collected["keyframes"]] == [
            "linear",
            "linear",
            "linear",
        ]
        assert dlg.validate_collected(collected) == []
        dlg.deleteLater()

        fresh = QuestionEditorDialog(
            {
                "id": "q-kf-new",
                "type": "text",
                "question": "Q",
                "answer": "A",
            },
            tmp_path,
        )
        fresh.type_combo.setCurrentText("zoom_image")
        qapp.processEvents()
        assert [f["easing"] for f in fresh._keyframes] == ["ease", "ease"]
        fresh.deleteLater()

    def test_zoom_close_markers_drag_offset_and_clamped_path(
        self, qapp, tmp_path
    ):
        from PyQt6.QtCore import QEvent, QPointF, Qt
        from PyQt6.QtGui import QMouseEvent

        from jparty.editor import _ZoomFocusPicker, _ZoomKeyframeTimeline

        timeline = _ZoomKeyframeTimeline()
        timeline.resize(444, 40)
        timeline.set_state(
            [
                {
                    "percent": 45.0,
                    "zoom": 4.0,
                    "focus_x": 0.5,
                    "focus_y": 0.5,
                    "easing": "ease",
                },
                {
                    "percent": 45.5,
                    "zoom": 3.0,
                    "focus_x": 0.5,
                    "focus_y": 0.5,
                    "easing": "ease",
                },
            ],
            0,
        )
        timeline.show()
        qapp.processEvents()
        positions = [timeline._marker_x(0), timeline._marker_x(1)]
        distance = positions[1] - positions[0]
        r0, p0 = timeline._marker_style_metrics(0, positions)
        r1, p1 = timeline._marker_style_metrics(1, positions)
        assert distance > 0
        assert r0 + p0 / 2.0 + r1 + p1 / 2.0 < distance
        timeline.set_state(
            [
                {
                    "percent": 50.0,
                    "zoom": 4.0,
                    "focus_x": 0.5,
                    "focus_y": 0.5,
                    "easing": "ease",
                },
                {
                    "percent": 50.1,
                    "zoom": 3.0,
                    "focus_x": 0.5,
                    "focus_y": 0.5,
                    "easing": "ease",
                },
            ],
            0,
        )
        gapped_positions = [timeline._marker_x(0), timeline._marker_x(1)]
        gapped_distance = gapped_positions[1] - gapped_positions[0]
        gr0, gp0 = timeline._marker_style_metrics(0, gapped_positions)
        gr1, gp1 = timeline._marker_style_metrics(1, gapped_positions)
        assert gapped_distance > 0
        assert gr0 + gp0 / 2.0 + gr1 + gp1 / 2.0 < gapped_distance
        timeline.close()
        timeline.deleteLater()

        drag_timeline = _ZoomKeyframeTimeline()
        drag_timeline.resize(444, 40)
        drag_timeline.set_state(
            [
                {
                    "percent": 0.0,
                    "zoom": 4.0,
                    "focus_x": 0.5,
                    "focus_y": 0.5,
                    "easing": "ease",
                },
                {
                    "percent": 50.0,
                    "zoom": 2.0,
                    "focus_x": 0.5,
                    "focus_y": 0.5,
                    "easing": "ease",
                },
                {
                    "percent": 100.0,
                    "zoom": 1.0,
                    "focus_x": 0.5,
                    "focus_y": 0.5,
                    "easing": "ease",
                },
            ],
            0,
        )
        drag_timeline.show()
        qapp.processEvents()
        moved: list[float] = []
        drag_timeline.keyframeMoved.connect(
            lambda _index, percent: moved.append(percent)
        )
        x0 = drag_timeline._marker_x(0)
        y = drag_timeline.rect().center().y()
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(x0 + 8.0, y),
            QPointF(x0 + 8.0, y),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        drag_timeline.mousePressEvent(press)
        move = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(x0 + 9.0, y),
            QPointF(x0 + 9.0, y),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        drag_timeline.mouseMoveEvent(move)
        assert moved
        expected = 100.0 / drag_timeline._track_rect().width()
        assert moved[-1] == pytest.approx(expected, abs=0.05)
        drag_timeline.close()
        drag_timeline.deleteLater()

        dlg = QuestionEditorDialog(
            {
                "id": "q-kf-close",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/zoom.png",
                "duration": 10.0,
                "keyframes": [
                    {
                        "percent": 50.0,
                        "zoom": 3.0,
                        "focus_x": 0.5,
                        "focus_y": 0.5,
                        "easing": "ease",
                    },
                    {
                        "percent": 50.05,
                        "zoom": 2.0,
                        "focus_x": 0.5,
                        "focus_y": 0.5,
                        "easing": "ease",
                    },
                    {
                        "percent": 50.1,
                        "zoom": 1.0,
                        "focus_x": 0.5,
                        "focus_y": 0.5,
                        "easing": "ease",
                    },
                ],
            },
            tmp_path,
        )
        dlg._selected_keyframe = 1
        dlg._on_keyframe_moved(1, 100.0)
        qapp.processEvents()
        percents = [f["percent"] for f in dlg._keyframes]
        assert percents[0] < percents[1] < percents[2]
        collected = dlg.collect()
        assert dlg.validate_collected(collected) == []
        dlg.deleteLater()

        precise = QuestionEditorDialog(
            {
                "id": "q-kf-precise",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/zoom.png",
                "duration": 10.0,
                "keyframes": [
                    {
                        "percent": 50.0,
                        "zoom": 3.0,
                        "focus_x": 0.5,
                        "focus_y": 0.5,
                        "easing": "linear",
                    },
                    {
                        "percent": 50.0000005,
                        "zoom": 2.0,
                        "focus_x": 0.5,
                        "focus_y": 0.5,
                        "easing": "linear",
                    },
                    {
                        "percent": 50.000001,
                        "zoom": 1.0,
                        "focus_x": 0.5,
                        "focus_y": 0.5,
                        "easing": "linear",
                    },
                ],
            },
            tmp_path,
        )
        collected_precise = precise.collect()
        assert [f["percent"] for f in collected_precise["keyframes"]] == [
            50.0,
            50.0000005,
            50.000001,
        ]
        assert precise.validate_collected(collected_precise) == []
        precise.deleteLater()

        picker = _ZoomFocusPicker()
        picker.set_state(
            0.0,
            0.5,
            4.0,
            keyframes=[
                {
                    "percent": 0.0,
                    "zoom": 4.0,
                    "focus_x": 0.0,
                    "focus_y": 0.5,
                    "easing": "linear",
                },
                {
                    "percent": 100.0,
                    "zoom": 1.0,
                    "focus_x": 0.0,
                    "focus_y": 0.5,
                    "easing": "linear",
                },
            ],
            selected_index=0,
        )
        points = picker._path_source_points(100.0, 100.0)
        assert any(
            abs(px - (100.0 / 3.0)) < 0.001 and abs(py - 50.0) < 0.001
            for px, py in points
        )
        picker.deleteLater()

    def test_zoom_empty_and_missing_image_states(self, qapp, tmp_path):
        from PyQt6.QtGui import QColor, QPixmap

        session_dir = tmp_path / "zoom-empty-sess"
        (session_dir / "media").mkdir(parents=True)
        dlg = QuestionEditorDialog(
            {
                "id": "q-kf-empty",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "duration": 10.0,
            },
            session_dir,
        )
        dlg.show()
        qapp.processEvents()
        assert not dlg.focus_reset_btn.isEnabled()
        assert not dlg.preview_play_btn.isEnabled()
        assert not dlg.preview_fullscreen_btn.isEnabled()
        assert "Media & options" in dlg.focus_hint.text()
        assert "Media & options" in dlg.focus_picker._message
        assert "Media & options" in dlg.preview_canvas._message

        dlg.image_edit.setText("media/missing.png")
        qapp.processEvents()
        assert dlg.focus_picker._message == "Image unavailable"
        assert dlg.preview_canvas._message == "Image unavailable"
        assert not dlg.focus_reset_btn.isEnabled()
        assert not dlg.preview_play_btn.isEnabled()

        pix = QPixmap(200, 100)
        pix.fill(QColor("#336699"))
        assert pix.save(str(session_dir / "media" / "zoom.png"))
        dlg.image_edit.setText("media/zoom.png")
        qapp.processEvents()
        assert dlg.focus_reset_btn.isEnabled()
        assert dlg.preview_play_btn.isEnabled()
        assert dlg.focus_hint.text().startswith("Click or drag")
        assert dlg.preview_canvas._source is not None
        dlg.close()
        dlg.deleteLater()

    def test_pixel_keyframe_editor_add_easing_and_collect(
        self, qapp, tmp_path
    ):
        from PyQt6.QtGui import QColor, QPixmap

        session_dir = tmp_path / "pixel-kf-sess"
        (session_dir / "media").mkdir(parents=True)
        pix = QPixmap(200, 100)
        pix.fill(QColor("#336699"))
        assert pix.save(str(session_dir / "media" / "pixel.png"))
        dlg = QuestionEditorDialog(
            {
                "id": "q-pkf",
                "type": "pixel_image",
                "question": "Q",
                "answer": "A",
                "image": "media/pixel.png",
                "pixel_size": 20,
                "duration": 10.0,
            },
            session_dir,
        )
        dlg.show()
        qapp.processEvents()
        assert len(dlg._pixel_keyframes) == 2
        assert [f["easing"] for f in dlg._pixel_keyframes] == [
            "linear",
            "linear",
        ]
        assert dlg.keyframe_zoom_label.text() == "Pixel size"
        assert dlg.focus_picker.isHidden()
        assert dlg.keyframe_zoom_spin.value() == pytest.approx(20.0)

        dlg.preview_slider.setValue(500)
        qapp.processEvents()
        dlg.keyframe_add_btn.click()
        qapp.processEvents()
        assert len(dlg._pixel_keyframes) == 3
        assert dlg._selected_pixel_keyframe == 1
        inserted = dlg._pixel_keyframes[1]
        assert inserted["percent"] == pytest.approx(50.0, abs=0.01)
        assert inserted["pixel_size"] == 10
        assert inserted["easing"] == "linear"
        assert dlg.keyframe_zoom_spin.value() == pytest.approx(10.0)

        dlg.keyframe_zoom_spin.setValue(4)
        qapp.processEvents()
        assert dlg._pixel_keyframes[1]["pixel_size"] == 4
        ease_index = dlg.keyframe_easing_combo.findData("ease")
        assert ease_index >= 0
        dlg.keyframe_easing_combo.setCurrentIndex(ease_index)
        qapp.processEvents()
        assert dlg._pixel_keyframes[1]["easing"] == "ease"
        assert dlg._preview_progress == pytest.approx(0.5)

        collected = dlg.collect()
        assert "pixel_size" not in collected
        assert collected["keyframes"][0]["pixel_size"] == 20
        assert collected["keyframes"][1]["pixel_size"] == 4
        assert collected["keyframes"][1]["easing"] == "ease"
        assert dlg.validate_collected(collected) == []
        dlg.close()
        dlg.deleteLater()

    def test_fullscreen_preview_controls_and_media_sidebar(
        self, qapp, tmp_path
    ):
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QColor, QPixmap
        from PyQt6.QtTest import QTest

        from jparty.editor import _FullscreenPreviewDialog

        session_dir = tmp_path / "full-preview-sess"
        (session_dir / "media").mkdir(parents=True)
        pix = QPixmap(320, 200)
        pix.fill(QColor("#336699"))
        assert pix.save(str(session_dir / "media" / "pic.png"))
        (session_dir / "media" / "clip.mp4").write_bytes(b"fake")

        dlg = QuestionEditorDialog(
            {
                "id": "q-img",
                "type": "image",
                "question": "Q",
                "answer": "A",
                "image": "media/pic.png",
            },
            session_dir,
        )
        dlg.show()
        qapp.processEvents()
        assert not dlg.effect_editor.isHidden()
        assert dlg.focus_panel.isHidden()
        assert dlg.preview_canvas._source is not None
        assert dlg.preview_fullscreen_btn.isEnabled()
        assert dlg.preview_time_label.text() == "0.00 / 5.00 s"
        dlg.preview_slider.setValue(250)
        qapp.processEvents()
        assert dlg.preview_time_label.text() == "1.25 / 5.00 s"

        dlg.preview_fullscreen_btn.click()
        qapp.processEvents()
        dialog = dlg._fullscreen_dialog
        assert isinstance(dialog, _FullscreenPreviewDialog)
        assert dialog.mode == "image"
        assert dialog.isVisible()
        assert dialog.windowFlags() & Qt.WindowType.FramelessWindowHint
        assert dialog.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
        assert (
            dialog.windowFlags() & Qt.WindowType.WindowType_Mask
        ) == Qt.WindowType.Window
        assert dialog.controls.isVisible()
        assert dialog.play_btn.toolTip() == "Play preview"
        assert dialog.play_btn.accessibleName() == "Play preview"
        assert "#2196F3" in dialog.controls.styleSheet()
        dialog.slider.setValue(500)
        qapp.processEvents()
        assert dialog.progress == pytest.approx(0.5)
        assert dialog.time_label.text() == "2.50 / 5.00 s"
        dialog.play_btn.click()
        qapp.processEvents()
        QTest.qWait(120)
        assert dialog.progress > 0.5
        dialog.play_btn.click()
        qapp.processEvents()
        final_progress = dialog.progress
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert dlg._fullscreen_dialog is None
        # Closing fullscreen syncs the editor preview position.
        assert dlg._preview_progress == pytest.approx(final_progress)

        dlg.preview_fullscreen_btn.click()
        qapp.processEvents()
        dialog = dlg._fullscreen_dialog
        assert dialog is not None
        assert dialog.exit_btn.text() == ""
        assert dialog.exit_btn.toolTip() == "Exit fullscreen"
        assert dialog.exit_btn.accessibleName() == "Exit fullscreen preview"
        dialog.exit_btn.click()
        qapp.processEvents()
        assert dlg._fullscreen_dialog is None

        zoom_dlg = QuestionEditorDialog(
            {
                "id": "q-z",
                "type": "zoom_image",
                "question": "Q",
                "answer": "A",
                "image": "media/pic.png",
                "duration": 4.0,
                "start_zoom": 4.0,
                "end_zoom": 1.0,
            },
            session_dir,
        )
        zoom_dlg.show()
        qapp.processEvents()
        zoom_dlg.preview_slider.setValue(500)
        qapp.processEvents()
        zoom_dlg.preview_fullscreen_btn.click()
        qapp.processEvents()
        effect_dialog = zoom_dlg._fullscreen_dialog
        assert effect_dialog is not None
        assert effect_dialog.mode == "effect"
        assert effect_dialog.qtype == "zoom_image"
        assert len(effect_dialog.stage.keyframes) == 2
        assert effect_dialog.stage.progress == pytest.approx(0.5)
        effect_dialog.slider.setValue(750)
        qapp.processEvents()
        assert effect_dialog.progress == pytest.approx(0.75)
        effect_dialog.close()
        qapp.processEvents()
        assert zoom_dlg._fullscreen_dialog is None
        zoom_dlg.close()
        zoom_dlg.deleteLater()

        video_dlg = QuestionEditorDialog(
            {
                "id": "q-v",
                "type": "video",
                "question": "Q",
                "answer": "A",
                "video": "media/clip.mp4",
            },
            session_dir,
        )
        video_dlg.show()
        qapp.processEvents()
        assert not video_dlg.effect_editor.isHidden()
        assert video_dlg.focus_panel.isHidden()
        assert " / " in video_dlg.preview_time_label.text()
        assert video_dlg.preview_play_btn.toolTip() == "Play video preview"
        assert (
            video_dlg.preview_play_btn.accessibleName()
            == "Play video preview"
        )
        video_dlg.close()
        video_dlg.deleteLater()

        video_preview = _FullscreenPreviewDialog(
            mode="video",
            qtype="video",
            video_path=session_dir / "media" / "clip.mp4",
            initial_position_ms=0,
        )
        video_preview.show()
        qapp.processEvents()
        assert video_preview.controls.isVisible()
        assert video_preview.play_btn.text() in ("Play", "Pause", "Replay")
        video_preview.slider.setValue(500)
        qapp.processEvents()
        assert video_preview.progress == pytest.approx(0.5)
        video_preview.exit_btn.click()
        qapp.processEvents()
        assert not video_preview.isVisible()

        dlg.type_combo.setCurrentText("pixel_image")
        qapp.processEvents()
        assert dlg.preview_play_btn.toolTip() == "Play effect preview"
        assert dlg.preview_play_btn.accessibleName() == "Play effect preview"
        dlg.type_combo.setCurrentText("zoom_image")
        qapp.processEvents()
        assert dlg.preview_play_btn.toolTip() == "Play effect preview"
        assert dlg.preview_play_btn.accessibleName() == "Play effect preview"

        dlg.close()
        dlg.deleteLater()

    def test_pixel_image_preview_and_missing_image_state(self, qapp, tmp_path):
        from PyQt6.QtGui import QColor, QPixmap

        session_dir = tmp_path / "pix-sess"
        (session_dir / "media").mkdir(parents=True)
        pix = QPixmap(120, 80)
        pix.fill(QColor("#cc8844"))
        assert pix.save(str(session_dir / "media" / "pixel.png"))
        dlg = QuestionEditorDialog(
            {
                "id": "q-p",
                "type": "pixel_image",
                "question": "Q",
                "answer": "A",
                "image": "media/pixel.png",
                "pixel_size": 12,
                "duration": 4.0,
            },
            session_dir,
        )
        dlg.show()
        qapp.processEvents()
        assert not dlg.effect_editor.isHidden()
        assert not dlg.focus_panel.isHidden()
        assert dlg.focus_picker.isHidden()
        assert dlg.preview_canvas._source is not None
        assert dlg.preview_canvas.width() >= 400
        assert dlg.preview_canvas.height() >= 200
        dlg.preview_slider.setValue(250)
        qapp.processEvents()
        assert dlg.preview_time_label.text() == "1.00 / 4.00 s"
        collected = dlg.collect()
        assert "focus_x" not in collected and "focus_y" not in collected
        assert collected["keyframes"][0]["pixel_size"] == 12

        dlg.image_edit.setText("media/missing.png")
        qapp.processEvents()
        assert dlg.preview_canvas._source is None
        assert dlg.preview_canvas._message == "Image unavailable"
        dlg.close()
        dlg.deleteLater()

    def test_browse_media_copies_file(self, qapp, tmp_path, monkeypatch):
        session_dir = tmp_path / "sess"
        src = tmp_path / "photo.png"
        src.write_bytes(b"pixels")
        monkeypatch.setattr(
            "jparty.editor.QFileDialog.getOpenFileName",
            lambda *a, **k: (str(src), "Images (*.png)"),
        )
        dlg = QuestionEditorDialog(
            {"id": "q1", "type": "image", "question": "Q", "answer": "A"},
            session_dir,
        )
        dlg.type_combo.setCurrentText("image")
        dlg._browse_media("image")
        assert dlg.image_edit.text() == "media/photo.png"
        assert (session_dir / "media" / "photo.png").read_bytes() == b"pixels"
        dlg.deleteLater()


# --------------------------------------------------------------------------
# session editor
# --------------------------------------------------------------------------


class TestSessionEditor:
    def test_team_add_rename_remove(self, qapp, tmp_path):
        dlg = SessionEditorDialog(new_session_data("S"), tmp_path)
        assert dlg.teams_list.count() == 2
        dlg.team_edit.setText("Quizzy Quokkas")
        dlg._on_add_team()
        assert dlg.teams_list.count() == 3
        assert dlg.data["teams"][-1]["name"] == "Quizzy Quokkas"
        assert dlg.data["teams"][-1]["id"] == "quizzy-quokkas"

        dlg.teams_list.setCurrentRow(0)
        dlg.team_edit.setText("Renamed Team")
        dlg._on_rename_team()
        assert dlg.data["teams"][0]["name"] == "Renamed Team"
        assert dlg.teams_list.item(0).text() == "Renamed Team"

        dlg.teams_list.setCurrentRow(2)
        dlg._on_remove_team()
        assert dlg.teams_list.count() == 2
        assert all(t["name"] != "Quizzy Quokkas" for t in dlg.data["teams"])
        dlg.deleteLater()

    def test_cannot_remove_the_last_team(self, qapp, tmp_path, monkeypatch):
        infos = []
        monkeypatch.setattr(
            QMessageBox, "information", lambda *a, **k: infos.append(a)
        )
        data = new_session_data("S")
        data["teams"] = [{"id": "only", "name": "Only Team"}]
        dlg = SessionEditorDialog(data, tmp_path)
        dlg.teams_list.setCurrentRow(0)
        dlg._on_remove_team()
        assert len(dlg.data["teams"]) == 1
        assert infos
        dlg.deleteLater()

    def test_editor_preserves_unknown_json_keys(self, qapp, tmp_path):
        data = new_session_data("Original")
        data["custom_top"] = {"keep": True}
        data["teams"][0]["color"] = "red"
        data["boards"][0]["note"] = "keep-board"
        data["boards"][0]["categories"][0]["icon"] = "star"
        data["final_jeopardy"]["note"] = "keep-final"
        write_session_json(tmp_path, data)
        raw = read_session_data(tmp_path)
        dlg = SessionEditorDialog(raw, tmp_path)
        dlg.name_edit.setText("Renamed")
        assert dlg.save() is True
        saved = json.loads((tmp_path / "session.json").read_text(encoding="utf-8"))
        assert saved["name"] == "Renamed"
        assert saved["custom_top"] == {"keep": True}
        assert saved["teams"][0]["color"] == "red"
        assert saved["boards"][0]["note"] == "keep-board"
        assert saved["boards"][0]["categories"][0]["icon"] == "star"
        assert saved["final_jeopardy"]["note"] == "keep-final"
        dlg.deleteLater()

    def test_board_multiplier_add_remove_and_preview(
        self, qapp, tmp_path, monkeypatch
    ):
        infos = []
        monkeypatch.setattr(
            QMessageBox, "information", lambda *a, **k: infos.append(a)
        )
        dlg = SessionEditorDialog(new_session_data("S"), tmp_path)
        assert dlg.board_list.count() == 1
        assert len(dlg.cell_buttons) == 25
        assert len(dlg.category_buttons) == 5
        first_btn = dlg.cell_buttons[(0, 4)]
        assert "500" in first_btn.text()

        dlg.multiplier_spin.setValue(1.5)
        assert dlg.data["boards"][0]["multiplier"] == 1.5
        assert "750" in dlg.cell_buttons[(0, 4)].text()

        dlg._on_add_board()
        assert dlg.board_list.count() == 2
        assert dlg.board_list.currentRow() == 1
        assert len(dlg.cell_buttons) == 25
        assert dlg.data["boards"][1]["name"] == "Board 2"

        dlg._on_remove_board()
        assert dlg.board_list.count() == 1
        # cannot remove the last board (shows an information dialog, never blocks)
        dlg._on_remove_board()
        assert dlg.board_list.count() == 1
        assert infos
        dlg.deleteLater()

    def test_media_question_cells_show_answer_instead_of_question(
        self, qapp, tmp_path
    ):
        data = new_session_data("Media Snippets")
        board = data["boards"][0]
        spotify = board["categories"][0]["questions"][0]
        spotify.update(
            {
                "type": "spotify",
                "question": "New question",
                "answer": "Listen to this track",
                "url": "https://open.spotify.com/track/abc",
            }
        )
        image = board["categories"][1]["questions"][1]
        image.update(
            {
                "type": "image",
                "question": "",
                "answer": "Name this landmark",
                "image": "media/pic.png",
            }
        )
        text_q = board["categories"][2]["questions"][2]
        text_q["question"] = "Text question snippet"
        text_q["answer"] = "Text answer hidden"
        dlg = SessionEditorDialog(data, tmp_path)
        spotify_cell = dlg.cell_buttons[(0, 0)].text()
        assert "Listen to this track" in spotify_cell
        assert "New question" not in spotify_cell
        assert "[spotify]" in spotify_cell
        image_cell = dlg.cell_buttons[(1, 1)].text()
        assert "Name this landmark" in image_cell
        assert "[image]" in image_cell
        text_cell = dlg.cell_buttons[(2, 2)].text()
        assert "Text question snippet" in text_cell
        assert "Text answer hidden" not in text_cell
        dlg.deleteLater()

    def test_edit_question_updates_board_cell(self, qapp, tmp_path, monkeypatch):
        dlg = SessionEditorDialog(new_session_data("S"), tmp_path)
        edited = {
            "id": "b1c1q1",
            "type": "text",
            "question": "Edited clue",
            "answer": "Edited answer",
            "boost": True,
        }

        def fake_exec(self_dlg):
            self_dlg.data = dict(edited)
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(QuestionEditorDialog, "exec", fake_exec)
        dlg._edit_question(0, 0)
        assert dlg.data["boards"][0]["categories"][0]["questions"][0] == edited
        assert "★" in dlg.cell_buttons[(0, 0)].text()
        assert "Edited clue" in dlg.cell_buttons[(0, 0)].text()
        dlg.deleteLater()

    def test_save_writes_and_reloads(self, qapp, tmp_path, monkeypatch):
        folder = tmp_path / "editor-session"
        dlg = SessionEditorDialog(new_session_data("Original"), folder)
        dlg.name_edit.setText("Saved Session")
        dlg.fj_category_edit.setText("Final Topic")
        dlg.fj_question_edit.setPlainText("Final Q?")
        dlg.fj_answer_edit.setPlainText("Final A")
        # board 0 / category 0 / question 0 lives in data and is collected on save
        dlg.data["boards"][0]["categories"][0]["questions"][0][
            "question"
        ] = "First clue"
        assert dlg.save() is True
        assert dlg.saved_path == folder / "session.json"

        session = load_session(folder)
        assert session.name == "Saved Session"
        assert session.final_jeopardy.category == "Final Topic"
        assert session.boards[0].categories[0].questions[0].question == "First clue"
        dlg.deleteLater()

    def test_save_blocks_missing_media_and_invalid_data(self, qapp, tmp_path, monkeypatch):
        warnings = []
        monkeypatch.setattr(
            QMessageBox, "warning", lambda *a, **k: warnings.append(a)
        )
        folder = tmp_path / "bad-media"
        dlg = SessionEditorDialog(new_session_data("S"), folder)
        dlg.data["boards"][0]["categories"][0]["questions"][0].update(
            {"type": "image", "image": "media/missing.png"}
        )
        assert dlg.save() is False
        assert warnings
        assert not (folder / "session.json").exists()

        dlg.data["boards"][0]["categories"][0]["questions"][0].update(
            {"type": "text"}
        )
        dlg.data["boards"][0]["categories"][0]["questions"][0].pop("image", None)
        dlg.name_edit.setText("")
        assert dlg.save() is False
        assert not (folder / "session.json").exists()
        dlg.deleteLater()


# --------------------------------------------------------------------------
# lobby integration
# --------------------------------------------------------------------------


@pytest.fixture
def lobby(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr("jparty.game.play_wave", lambda name: None)
    monkeypatch.setattr("jparty.board_widget.play_wave", lambda name: None)
    monkeypatch.setattr("jparty.question_widget.play_wave", lambda name: None, raising=False)
    sessions_root = tmp_path / "sessions"
    shutil.copytree(SAMPLE_SESSION, sessions_root / "sample")
    session = load_session(sessions_root / "sample")
    controller = BuzzerController(port=0)
    controller.set_teams(session.teams)
    media = QuestionMediaWidget()
    game = Game(session, controller, media)
    setup = SessionSetupWidget(game, sessions_root=sessions_root)
    yield game, setup, sessions_root
    media.deleteLater()


class TestSetupIntegration:
    def test_editor_buttons_and_reload(self, lobby, tmp_path, monkeypatch):
        game, setup, sessions_root = lobby
        assert setup.edit_session_btn.isEnabled()
        assert setup.new_session_btn.isEnabled()

        # a second valid session on disk (same media, different name/team)
        second = tmp_path / "sessions" / "second"
        shutil.copytree(SAMPLE_SESSION, second)
        data = json.loads((second / "session.json").read_text(encoding="utf-8"))
        data["name"] = "Second Session"
        (second / "session.json").write_text(json.dumps(data), encoding="utf-8")

        assert setup._on_session_folder_loaded(str(second)) is True
        assert game.session.name == "Second Session"
        assert "second" in [
            setup.session_combo.itemText(i)
            for i in range(setup.session_combo.count())
        ]
        assert setup.board_list.count() == len(game.session.boards)
        setup.deleteLater()

    def test_new_session_via_editor(self, lobby, tmp_path, monkeypatch):
        game, setup, sessions_root = lobby
        monkeypatch.setattr(
            "jparty.welcome_widget.QInputDialog.getText",
            lambda *a, **k: ("Fresh Night", True),
        )
        monkeypatch.setattr(
            "jparty.welcome_widget.QFileDialog.getExistingDirectory",
            lambda *a, **k: str(sessions_root),
        )

        def fake_exec(dlg):
            assert dlg.save() is True
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(SessionEditorDialog, "exec", fake_exec)
        setup._on_new_session()
        assert game.session.name == "Fresh Night"
        assert game.session.path == (sessions_root / "fresh-night").resolve()
        assert (sessions_root / "fresh-night" / "session.json").is_file()
        assert setup.board_list.count() == 1
        setup.deleteLater()

    def test_edit_current_session_reloads_into_lobby(self, lobby, monkeypatch):
        game, setup, sessions_root = lobby
        folder = sessions_root / "sample"
        path = folder / "session.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["custom_meta"] = {"keep": True}
        path.write_text(json.dumps(raw), encoding="utf-8")

        def fake_exec(dlg):
            dlg.name_edit.setText("Edited Sample")
            assert dlg.save() is True
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(SessionEditorDialog, "exec", fake_exec)
        setup._on_edit_session()
        assert game.session.name == "Edited Sample"
        assert game.session.path == folder.resolve()
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert saved["custom_meta"] == {"keep": True}
        setup.deleteLater()
