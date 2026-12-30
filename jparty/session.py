"""NoParty session schema, loader and validator.

A *session* is a folder containing a ``session.json`` file and (optionally)
a ``media/`` directory holding the media files referenced by questions.

Schema (``schema_version: 1``)::

    {
      "schema_version": 1,
      "name": "Game Night 2026",
      "teams": [
        {"id": "alpha", "name": "Team Alpha"},
        {"id": "beta",  "name": "Team Beta"}
      ],
      "boards": [
        {
          "id": "board-1",
          "name": "Round 1",
          "multiplier": 1.0,
          "categories": [
            {
              "name": "History",
              "questions": [
                {
                  "id": "b1c1q1",
                  "type": "text",
                  "question": "The clue as read aloud by the moderator.",
                  "answer": "The correct response.",
                  "boost": false
                }
              ]
            }
          ]
        }
      ],
      "final_jeopardy": {
        "category": "Final Topic",
        "question": "...",
        "answer": "..."
      }
    }

Rules enforced by the validator:
  - ``teams``: 1 or more, unique string ``id``, non-empty ``name``.
  - ``boards``: 1 or more, unique ``id``; each board has exactly **5
    categories** with exactly **5 questions** each (a 5x5 board).
    ``multiplier`` > 0; clue values are computed as
    ``[100, 200, 300, 400, 500][row] * multiplier`` (rounded to int),
    so they are *not* stored in the JSON.
  - question ``id``s are unique across the whole session.
  - ``final_jeopardy``: non-empty ``category``/``question``/``answer``.
  - media paths are relative to the session folder and must not escape it.

Question types and their extra fields (all paths relative to the session
folder; see :data:`QUESTION_TYPES`):
  - ``text``              - question + answer only.
  - ``image``             - ``image`` (required).
  - ``pixel_image``       - ``image`` (required); optional legacy
    ``pixel_size`` (starting block size in px, >= 2, default 40) and
    ``duration`` (seconds for the full reveal, default 12), or
    ``keyframes`` with ``percent`` (0..100), ``pixel_size`` (int >= 1),
    and optional ``easing`` (``ease`` or ``linear``).
  - ``zoom_image``        - ``image`` (required); optional legacy
    ``start_zoom`` (> ``end_zoom``, default 6), ``end_zoom`` (>= 1,
    default 1), ``duration`` (default 12), and normalized focus point
    ``focus_x`` / ``focus_y`` (0..1, default 0.5 = image centre).
    Alternatively ``keyframes`` holds two or more objects with
    ``percent`` (0..100), ``zoom`` (>= 1), ``focus_x`` / ``focus_y``
    (0..1), and optional ``easing`` (``ease`` or ``linear``).
  - ``video``             - ``video`` (required).
  - ``audio``             - ``audio`` (required at authoring time, but a
    missing audio file is only a *warning* so sessions still load).
  - ``audio_video_reveal``- ``video`` (required); the video's audio plays
    with the picture hidden during the question, then the video is revealed
    when the answer resolves.
  - ``image_video_reveal`` - ``image`` + ``video`` (required); image shows
    during the question, the video is revealed when the answer resolves.
    The answer caption stays visible under the media.
  - ``spotify``           - ``url`` (required); opened manually on the host.

Usage::

    from jparty.session import load_session
    session = load_session("sessions/sample")
"""

from __future__ import annotations

import json
import logging
import math
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1

MAX_KEYFRAMES = 128
MAX_JSON_DEPTH = 64
MAX_PIXEL_SIZE = 1_000_000
MAX_DURATION = 1_000_000.0
MAX_ZOOM = 1_000_000.0
MAX_MULTIPLIER = 1_000_000.0

#: Base clue values per row (steps of 100). The board ``multiplier`` scales
#: them, e.g. 1.5 -> 150/300/450/600/750.
BASE_VALUES = (100, 200, 300, 400, 500)

#: A board is exactly this many categories x this many questions.
BOARD_CATEGORIES = 5
BOARD_QUESTIONS = 5

QUESTION_TYPES = (
    "text",
    "image",
    "pixel_image",
    "zoom_image",
    "video",
    "audio",
    "audio_video_reveal",
    "image_video_reveal",
    "spotify",
)

#: Question/answer languages. ``en`` lives in the base question/answer fields.
LANGUAGES = ("en", "de")
LANGUAGE_LABELS = {"en": "English", "de": "Deutsch"}
DEFAULT_LANGUAGE = "en"


def localized_text(item, field: str, language: str = "en") -> str:
    """Return localized question/answer text, falling back to English."""
    if isinstance(item, dict):
        base = item.get(field, "")
        translations = item.get("translations")
    else:
        base = getattr(item, field, "")
        translations = getattr(item, "translations", None)
    if language not in LANGUAGES or language == "en":
        return base
    if not isinstance(translations, dict):
        return base
    block = translations.get(language)
    if not isinstance(block, dict):
        return base
    value = block.get(field)
    if isinstance(value, str) and value.strip():
        return value
    return base

#: question fields that hold media paths relative to the session folder
_MEDIA_FIELDS = ("image", "video", "audio")

#: easing modes accepted on zoom_image keyframes
ZOOM_EASINGS = ("ease", "linear")


class SessionError(Exception):
    """Raised when a session folder/JSON is missing or invalid.

    ``errors`` carries every problem found by the validator so authors get
    one complete list instead of fixing errors one run at a time.
    """

    def __init__(self, message, errors=None):
        super().__init__(message)
        self.errors = list(errors or [])


# --------------------------------------------------------------------------
# data model
# --------------------------------------------------------------------------


@dataclass
class Question:
    """One clue. ``value`` is computed from the board multiplier at load time."""

    id: str
    type: str
    question: str
    answer: str
    value: int = 0
    boost: bool = False

    # media (relative to the session folder; None when unused)
    image: str | None = None
    video: str | None = None
    audio: str | None = None
    url: str | None = None  # spotify

    # effect configuration
    pixel_size: int = 40  # pixel_image: starting block size in px
    duration: float = 12.0  # pixel_image/zoom_image: reveal time in seconds
    start_zoom: float = 6.0  # zoom_image
    end_zoom: float = 1.0  # zoom_image
    focus_x: float = 0.5  # zoom_image legacy: normalized start focus (0..1)
    focus_y: float = 0.5  # zoom_image legacy: normalized start focus (0..1)
    keyframes: list[dict] = field(default_factory=list)  # zoom_image timeline
    translations: dict[str, dict[str, str]] = field(default_factory=dict)

    def media_path(self, session: "Session", which: str) -> Path | None:
        """Absolute path of the ``which`` media file, or None if unset."""
        rel = getattr(self, which, None)
        if not rel:
            return None
        return session.media_path(rel)


@dataclass
class Category:
    name: str
    questions: list[Question] = field(default_factory=list)


@dataclass
class Board:
    id: str
    name: str
    multiplier: float
    categories: list[Category] = field(default_factory=list)

    @property
    def value_rows(self):
        """The five clue values of this board, e.g. [100, 200, ...] * multiplier."""
        return [round(v * self.multiplier) for v in BASE_VALUES]

    def complete(self):
        """True once every clue of the board has been played (25 clues)."""
        return all(
            getattr(q, "_played", False) for cat in self.categories for q in cat.questions
        )


@dataclass
class Team:
    id: str
    name: str


@dataclass
class FinalJeopardy:
    category: str
    question: str
    answer: str
    translations: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class Session:
    """A loaded session: teams, boards and the Final Jeopardy question."""

    path: Path
    name: str
    schema_version: int
    teams: list[Team]
    boards: list[Board]
    final_jeopardy: FinalJeopardy

    def media_path(self, relative: str) -> Path:
        """Resolve a media path relative to the session folder.

        Raises ``SessionError`` if the path would escape the session folder.
        """
        p = (self.path / relative).resolve()
        try:
            p.relative_to(self.path.resolve())
        except ValueError:
            raise SessionError(f"media path escapes session folder: {relative}")
        return p

    def teams_by_id(self) -> dict:
        """{team_id: Team} for quick membership lookups."""
        return {team.id: team for team in self.teams}


# --------------------------------------------------------------------------
# validation
# --------------------------------------------------------------------------


def _is_str(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _text_problem(value) -> str | None:
    """Return why a question/answer text is invalid, or ``None``."""
    if not _is_str(value):
        return "must be a non-empty string"
    if value.isascii() and value.isprintable():
        return None
    for char in value:
        code = ord(char)
        if 0xD800 <= code <= 0xDFFF:
            return "must not contain invalid Unicode characters"
        if (
            (code < 32 and char not in "\t\n\r")
            or 127 <= code <= 159
            or code in (0x061C, 0x200E, 0x200F)
            or 0x202A <= code <= 0x202E
            or 0x2066 <= code <= 0x2069
        ):
            return "must not contain control or bidirectional override characters"
    return None


def _json_depth_problem(data) -> str | None:
    """Reject containers nested beyond ``MAX_JSON_DEPTH`` (including cycles)."""
    stack = [(data, 0)]
    while stack:
        value, depth = stack.pop()
        if not isinstance(value, (dict, list)):
            continue
        if depth >= MAX_JSON_DEPTH:
            return (
                f"session.json is nested more than {MAX_JSON_DEPTH} "
                "levels deep"
            )
        next_depth = depth + 1
        if isinstance(value, dict):
            stack.extend((item, next_depth) for item in value.values())
        else:
            stack.extend((item, next_depth) for item in value)
    return None


def _safe_repr(value) -> str:
    try:
        text = repr(value)
    except Exception:
        return f"<{type(value).__name__}>"
    if len(text) > 80:
        return text[:77] + "..."
    return text


def _is_finite_number(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def validate_session(data) -> list[str]:
    """Validate a decoded ``session.json``. Returns a list of error strings
    (empty list == valid). Audio-file existence is only a warning and is
    therefore *not* reported here; see :func:`warn_missing_media`."""
    errors: list[str] = []

    if not isinstance(data, dict):
        return ["session.json must contain a JSON object"]
    depth_problem = _json_depth_problem(data)
    if depth_problem:
        return [depth_problem]

    version = data.get("schema_version")
    if not (isinstance(version, int) and not isinstance(version, bool)
            and version == SCHEMA_VERSION):
        errors.append(
            f"schema_version must be {SCHEMA_VERSION}, got {_safe_repr(version)}"
        )

    if not _is_str(data.get("name")):
        errors.append("'name' must be a non-empty string")

    # ---- teams ----
    teams = data.get("teams")
    if not isinstance(teams, list) or not teams:
        errors.append("'teams' must be a non-empty list")
        teams = []
    team_ids = set()
    for i, team in enumerate(teams):
        where = f"teams[{i}]"
        if not isinstance(team, dict):
            errors.append(f"{where}: must be an object")
            continue
        tid = team.get("id")
        if not _is_str(tid):
            errors.append(f"{where}: 'id' must be a non-empty string")
        elif tid in team_ids:
            errors.append(f"{where}: duplicate team id {tid!r}")
        else:
            team_ids.add(tid)
        if not _is_str(team.get("name")):
            errors.append(f"{where}: 'name' must be a non-empty string")

    # ---- boards ----
    boards = data.get("boards")
    if not isinstance(boards, list) or not boards:
        errors.append("'boards' must be a non-empty list")
        boards = []
    board_ids = set()
    question_ids = set()
    for bi, board in enumerate(boards):
        bwhere = f"boards[{bi}]"
        if not isinstance(board, dict):
            errors.append(f"{bwhere}: must be an object")
            continue
        bid = board.get("id")
        if not _is_str(bid):
            errors.append(f"{bwhere}: 'id' must be a non-empty string")
        elif bid in board_ids:
            errors.append(f"{bwhere}: duplicate board id {bid!r}")
        else:
            board_ids.add(bid)
        if not _is_str(board.get("name")):
            errors.append(f"{bwhere}: 'name' must be a non-empty string")
        multiplier = board.get("multiplier", 1.0)
        valid_multiplier = (
            _is_finite_number(multiplier)
            and 0.005 <= float(multiplier) <= MAX_MULTIPLIER
        )
        if not valid_multiplier or (
            valid_multiplier and round(100 * float(multiplier)) < 1
        ):
            errors.append(
                f"{bwhere}: 'multiplier' must be a finite number between "
                f"0.005 and {MAX_MULTIPLIER:g}"
            )

        categories = board.get("categories")
        if not isinstance(categories, list) or len(categories) != BOARD_CATEGORIES:
            errors.append(
                f"{bwhere}: 'categories' must have exactly {BOARD_CATEGORIES} entries"
            )
            categories = categories if isinstance(categories, list) else []
        for ci, category in enumerate(categories[:BOARD_CATEGORIES]):
            cwhere = f"{bwhere}.categories[{ci}]"
            if not isinstance(category, dict):
                errors.append(f"{cwhere}: must be an object")
                continue
            if not _is_str(category.get("name")):
                errors.append(f"{cwhere}: 'name' must be a non-empty string")
            questions = category.get("questions")
            if not isinstance(questions, list) or len(questions) != BOARD_QUESTIONS:
                errors.append(
                    f"{cwhere}: 'questions' must have exactly {BOARD_QUESTIONS} entries"
                )
                questions = questions if isinstance(questions, list) else []
            for qi, q in enumerate(questions[:BOARD_QUESTIONS]):
                qwhere = f"{cwhere}.questions[{qi}]"
                errors.extend(_validate_question(q, qwhere, question_ids))

    # ---- final jeopardy ----
    fj = data.get("final_jeopardy")
    if not isinstance(fj, dict):
        errors.append("'final_jeopardy' must be an object")
    else:
        if not _is_str(fj.get("category")):
            errors.append(
                "final_jeopardy: 'category' must be a non-empty string"
            )
        for key in ("question", "answer"):
            problem = _text_problem(fj.get(key))
            if problem:
                errors.append(f"final_jeopardy: '{key}' {problem}")
        errors.extend(_validate_translations(fj, "final_jeopardy"))

    return errors


def _validate_translations(obj: dict, where: str) -> list[str]:
    if "translations" not in obj:
        return []
    translations = obj.get("translations")
    if not isinstance(translations, dict):
        return [f"{where}: 'translations' must be an object"]
    errors: list[str] = []
    for language, block in translations.items():
        if (
            not isinstance(language, str)
            or language not in LANGUAGES
            or language == "en"
        ):
            errors.append(
                f"{where}: unsupported translation language "
                f"{_safe_repr(language)}"
            )
            continue
        bwhere = f"{where}.translations.{language}"
        if not isinstance(block, dict):
            errors.append(f"{bwhere}: must be an object")
            continue
        for key in block:
            if key not in ("question", "answer"):
                errors.append(
                    f"{bwhere}: unknown field {_safe_repr(key)}"
                )
        for key in ("question", "answer"):
            problem = _text_problem(block.get(key))
            if problem:
                errors.append(f"{bwhere}: '{key}' {problem}")
    return errors


def _parse_translations(raw) -> dict[str, dict[str, str]]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, str]] = {}
    for language in LANGUAGES:
        if language == "en":
            continue
        block = raw.get(language)
        if not isinstance(block, dict):
            continue
        question = block.get("question")
        answer = block.get("answer")
        if (
            isinstance(question, str)
            and question.strip()
            and isinstance(answer, str)
            and answer.strip()
        ):
            out[language] = {
                "question": question,
                "answer": answer,
            }
    return out


def _translations_to_dict(translations) -> dict:
    if not isinstance(translations, dict):
        return {}
    out = {}
    for language in LANGUAGES:
        if language == "en":
            continue
        block = translations.get(language)
        if isinstance(block, dict):
            out[language] = {
                "question": block.get("question", ""),
                "answer": block.get("answer", ""),
            }
    return out


def _validate_pixel_keyframes(keyframes, where: str) -> list[str]:
    if not isinstance(keyframes, list) or len(keyframes) < 2:
        return [f"{where}: 'keyframes' must be a list of at least 2 keyframes"]
    if len(keyframes) > MAX_KEYFRAMES:
        return [
            f"{where}: 'keyframes' may contain at most {MAX_KEYFRAMES} entries"
        ]
    errors: list[str] = []
    allowed = {"percent", "pixel_size", "easing"}
    prev_percent: float | None = None
    for index, keyframe in enumerate(keyframes):
        kwhere = f"{where}.keyframes[{index}]"
        if not isinstance(keyframe, dict):
            errors.append(f"{kwhere}: must be an object")
            prev_percent = None
            continue
        for key in keyframe:
            if key not in allowed:
                errors.append(f"{kwhere}: unknown field {_safe_repr(key)}")
        for key in ("percent", "pixel_size"):
            if key not in keyframe:
                errors.append(f"{kwhere}: '{key}' is required")
        if "percent" in keyframe:
            value = keyframe["percent"]
            if not _is_finite_number(value) or not (0.0 <= float(value) <= 100.0):
                errors.append(
                    f"{kwhere}: 'percent' must be a finite number between 0 and 100"
                )
            elif prev_percent is not None and float(value) <= prev_percent:
                errors.append(
                    f"{kwhere}: keyframe percent values must be strictly increasing"
                )
            if _is_finite_number(value):
                prev_percent = float(value)
        if "pixel_size" in keyframe:
            value = keyframe["pixel_size"]
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or not (1 <= value <= MAX_PIXEL_SIZE)
            ):
                errors.append(
                    f"{kwhere}: 'pixel_size' must be an integer between 1 "
                    f"and {MAX_PIXEL_SIZE}"
                )
        if "easing" in keyframe and keyframe["easing"] not in ZOOM_EASINGS:
            errors.append(
                f"{kwhere}: 'easing' must be 'ease' or 'linear'"
            )
    return errors


def _validate_zoom_keyframes(keyframes, where: str) -> list[str]:
    if not isinstance(keyframes, list) or len(keyframes) < 2:
        return [f"{where}: 'keyframes' must be a list of at least 2 keyframes"]
    if len(keyframes) > MAX_KEYFRAMES:
        return [
            f"{where}: 'keyframes' may contain at most {MAX_KEYFRAMES} entries"
        ]
    errors: list[str] = []
    allowed = {"percent", "zoom", "focus_x", "focus_y", "easing"}
    prev_percent: float | None = None
    for index, keyframe in enumerate(keyframes):
        kwhere = f"{where}.keyframes[{index}]"
        if not isinstance(keyframe, dict):
            errors.append(f"{kwhere}: must be an object")
            prev_percent = None
            continue
        for key in keyframe:
            if key not in allowed:
                errors.append(f"{kwhere}: unknown field {_safe_repr(key)}")
        for key in ("percent", "zoom", "focus_x", "focus_y"):
            if key not in keyframe:
                errors.append(f"{kwhere}: '{key}' is required")
        if "percent" in keyframe:
            value = keyframe["percent"]
            if not _is_finite_number(value) or not (0.0 <= float(value) <= 100.0):
                errors.append(
                    f"{kwhere}: 'percent' must be a finite number between 0 and 100"
                )
            elif prev_percent is not None and float(value) <= prev_percent:
                errors.append(
                    f"{kwhere}: keyframe percent values must be strictly increasing"
                )
            if _is_finite_number(value):
                prev_percent = float(value)
        if "zoom" in keyframe:
            value = keyframe["zoom"]
            if not _is_finite_number(value) or not (
                1.0 <= float(value) <= MAX_ZOOM
            ):
                errors.append(
                    f"{kwhere}: 'zoom' must be a finite number between 1.0 "
                    f"and {MAX_ZOOM:g}"
                )
        for key in ("focus_x", "focus_y"):
            if key not in keyframe:
                continue
            value = keyframe[key]
            if not _is_finite_number(value) or not (0.0 <= float(value) <= 1.0):
                errors.append(
                    f"{kwhere}: '{key}' must be a finite number between 0 and 1"
                )
        if "easing" in keyframe and keyframe["easing"] not in ZOOM_EASINGS:
            errors.append(
                f"{kwhere}: 'easing' must be 'ease' or 'linear'"
            )
    return errors


def _validate_question(q, where: str, question_ids: set) -> list[str]:
    errors: list[str] = []
    if not isinstance(q, dict):
        return [f"{where}: must be an object"]

    qid = q.get("id")
    if not _is_str(qid):
        errors.append(f"{where}: 'id' must be a non-empty string")
    elif qid in question_ids:
        errors.append(f"{where}: duplicate question id {qid!r}")
    else:
        question_ids.add(qid)

    for key in ("question", "answer"):
        problem = _text_problem(q.get(key))
        if problem:
            errors.append(f"{where}: '{key}' {problem}")

    boost = q.get("boost", False)
    if not isinstance(boost, bool):
        errors.append(f"{where}: 'boost' must be a boolean")

    qtype = q.get("type")
    if qtype not in QUESTION_TYPES:
        errors.append(f"{where}: 'type' must be one of {', '.join(QUESTION_TYPES)}")
        return errors

    # media requirements per type
    required = {
        "image": ("image",),
        "pixel_image": ("image",),
        "zoom_image": ("image",),
        "video": ("video",),
        "audio": ("audio",),
        "audio_video_reveal": ("video",),
        "image_video_reveal": ("image", "video"),
        "spotify": ("url",),
        "text": (),
    }[qtype]
    for key in required:
        if not _is_str(q.get(key)):
            errors.append(f"{where}: '{key}' is required for type {qtype!r}")

    # reject media fields that don't belong to the type (typos): only the
    # fields this question type actually uses are allowed
    allowed = set(required)
    if qtype in ("pixel_image", "zoom_image"):
        allowed |= {"pixel_size", "duration", "keyframes"}
    if qtype == "zoom_image":
        allowed |= {
            "start_zoom", "end_zoom", "focus_x", "focus_y"
        }
    for key in q:
        if key in ("id", "type", "question", "answer", "boost", "translations"):
            continue
        if key not in allowed:
            errors.append(
                f"{where}: unknown field {_safe_repr(key)} for type {qtype!r}"
            )
    errors.extend(_validate_translations(q, where))

    # effect configuration ranges
    if "pixel_size" in q:
        ps = q["pixel_size"]
        if (
            not isinstance(ps, int)
            or isinstance(ps, bool)
            or not (2 <= ps <= MAX_PIXEL_SIZE)
        ):
            errors.append(
                f"{where}: 'pixel_size' must be an integer between 2 and "
                f"{MAX_PIXEL_SIZE}"
            )
    if "duration" in q:
        dur = q["duration"]
        if not _is_finite_number(dur) or not (
            0.0 < float(dur) <= MAX_DURATION
        ):
            errors.append(
                f"{where}: 'duration' must be a finite number > 0 and at most "
                f"{MAX_DURATION:g}"
            )
    has_keyframes = "keyframes" in q
    if has_keyframes and qtype == "zoom_image":
        errors.extend(_validate_zoom_keyframes(q["keyframes"], where))
    elif has_keyframes and qtype == "pixel_image":
        errors.extend(_validate_pixel_keyframes(q["keyframes"], where))
    if "start_zoom" in q or "end_zoom" in q:
        sz = q.get("start_zoom", 6.0)
        ez = q.get("end_zoom", 1.0)
        finite = _is_finite_number(sz) and _is_finite_number(ez)
        in_range = finite and float(sz) <= MAX_ZOOM and float(ez) <= MAX_ZOOM
        if has_keyframes:
            ok = in_range and sz >= 1.0 and ez >= 1.0
            message = (
                f"{where}: zoom requires start_zoom and end_zoom between 1.0 "
                f"and {MAX_ZOOM:g} (got "
                f"start_zoom={_safe_repr(sz)}, end_zoom={_safe_repr(ez)})"
            )
        else:
            ok = in_range and sz > ez and ez >= 1.0
            message = (
                f"{where}: zoom requires start_zoom > end_zoom >= 1.0 and at "
                f"most {MAX_ZOOM:g} (got "
                f"start_zoom={_safe_repr(sz)}, end_zoom={_safe_repr(ez)})"
            )
        if not ok:
            errors.append(message)
    if qtype == "zoom_image":
        for key in ("focus_x", "focus_y"):
            if key not in q:
                continue
            value = q[key]
            if not _is_finite_number(value) or not (
                0.0 <= float(value) <= 1.0
            ):
                errors.append(
                    f"{where}: '{key}' must be a finite number between 0 and 1"
                )

    # media paths must stay inside the session folder (checked structurally
    # here; existence is checked by the loader)
    for key in _MEDIA_FIELDS:
        val = q.get(key)
        if isinstance(val, str) and val:
            if Path(val).is_absolute() or ".." in Path(val).parts:
                errors.append(f"{where}: '{key}' must be a relative path inside the session folder")

    if isinstance(q.get("url"), str) and q["url"]:
        url = q["url"]
        if not (url.startswith("https://open.spotify.com/") or url.startswith("spotify:")):
            errors.append(f"{where}: 'url' should be a spotify link (https://open.spotify.com/... or spotify:...)")

    return errors


def warn_missing_media(session: Session) -> list[str]:
    """Check that referenced media files exist. Returns *warnings* (missing
    audio is tolerated - the question still loads, it just plays silently)."""
    warnings: list[str] = []
    for board in session.boards:
        for category in board.categories:
            for question in category.questions:
                for which in _MEDIA_FIELDS:
                    rel = getattr(question, which)
                    if not rel:
                        continue
                    # media_path() enforces the path-escape check
                    path = question.media_path(session, which)
                    if not path.is_file():
                        msg = f"{board.id}/{category.name}/{question.id}: media file missing: {rel}"
                        if which == "audio":
                            warnings.append(msg)
                        else:
                            raise SessionError(msg)
    return warnings


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------


def _reject_nonfinite(name):
    raise ValueError(f"{name} is not valid JSON (NaN/Infinity are not allowed)")


def read_session_data(folder) -> dict:
    """Read, parse and validate ``folder/session.json``, returning raw JSON."""
    folder = Path(folder).resolve()
    path = folder / "session.json"
    if not folder.is_dir():
        raise SessionError(f"session folder not found: {folder}")
    if not path.is_file():
        raise SessionError(f"no session.json in {folder}")

    try:
        data = json.loads(
            path.read_text(encoding="utf-8"), parse_constant=_reject_nonfinite
        )
    except ValueError as e:
        # ValueError covers JSONDecodeError and our NaN/Infinity rejection
        raise SessionError(f"session.json is not valid JSON: {e}")
    except RecursionError:
        raise SessionError("session.json is nested too deeply")
    except OSError as e:
        raise SessionError(f"cannot read {path}: {e}")

    errors = validate_session(data)
    if errors:
        raise SessionError("invalid session", errors)
    return data


def load_session(folder) -> Session:
    """Load and validate the session in ``folder``.

    Raises :class:`SessionError` with a full list of problems on failure.
    """
    folder = Path(folder).resolve()
    data = read_session_data(folder)
    return build_session(folder, data)


def build_session(folder: Path, data: dict) -> Session:
    """Build the typed :class:`Session` from already-validated JSON."""
    folder = Path(folder).resolve()

    teams = [Team(id=t["id"], name=t["name"]) for t in data["teams"]]

    boards = []
    for board_data in data["boards"]:
        multiplier = float(board_data.get("multiplier", 1.0))
        categories = []
        for ci, category_data in enumerate(board_data["categories"]):
            questions = []
            for qi, q in enumerate(category_data["questions"]):
                # NOTE: round() is banker's rounding (round(2.5) == 2);
                # values are multiples of 100 * multiplier, so halves only
                # occur with odd multipliers and are rounded to even.
                value = round(BASE_VALUES[qi] * multiplier)
                if q["type"] == "pixel_image":
                    keyframes = [
                        {
                            "percent": float(k["percent"]),
                            "pixel_size": int(k["pixel_size"]),
                            "easing": str(k.get("easing", "ease")),
                        }
                        for k in (q.get("keyframes") or [])
                    ]
                else:
                    keyframes = [
                        {
                            "percent": float(k["percent"]),
                            "zoom": float(k["zoom"]),
                            "focus_x": float(k["focus_x"]),
                            "focus_y": float(k["focus_y"]),
                            "easing": str(k.get("easing", "ease")),
                        }
                        for k in (q.get("keyframes") or [])
                    ]
                questions.append(
                    Question(
                        id=q["id"],
                        type=q["type"],
                        question=q["question"],
                        answer=q["answer"],
                        value=value,
                        boost=bool(q.get("boost", False)),
                        image=q.get("image"),
                        video=q.get("video"),
                        audio=q.get("audio"),
                        url=q.get("url"),
                        pixel_size=int(q.get("pixel_size", 40)),
                        duration=float(q.get("duration", 12.0)),
                        start_zoom=float(q.get("start_zoom", 6.0)),
                        end_zoom=float(q.get("end_zoom", 1.0)),
                        focus_x=float(q.get("focus_x", 0.5)),
                        focus_y=float(q.get("focus_y", 0.5)),
                        keyframes=keyframes,
                        translations=_parse_translations(
                            q.get("translations")
                        ),
                    )
                )
            categories.append(Category(name=category_data["name"], questions=questions))
        boards.append(
            Board(
                id=board_data["id"],
                name=board_data["name"],
                multiplier=multiplier,
                categories=categories,
            )
        )

    fj_data = data["final_jeopardy"]
    session = Session(
        path=folder,
        name=data["name"],
        schema_version=data["schema_version"],
        teams=teams,
        boards=boards,
        final_jeopardy=FinalJeopardy(
            category=fj_data["category"],
            question=fj_data["question"],
            answer=fj_data["answer"],
            translations=_parse_translations(
                fj_data.get("translations")
            ),
        ),
    )
    for warning in warn_missing_media(session):
        logger.warning("session media warning: %s", warning)
    return session


def session_to_dict(session: Session) -> dict:
    """Convert a :class:`Session` back into validator-ready JSON data."""
    boards_data = []
    for board in session.boards:
        categories_data = []
        for category in board.categories:
            questions_data = []
            for q in category.questions:
                qd = {
                    "id": q.id,
                    "type": q.type,
                    "question": q.question,
                    "answer": q.answer,
                    "boost": bool(q.boost),
                }
                if q.type in (
                    "image", "pixel_image", "zoom_image", "image_video_reveal"
                ):
                    if q.image:
                        qd["image"] = q.image
                if q.type in ("pixel_image", "zoom_image"):
                    qd["duration"] = q.duration
                if q.type == "pixel_image":
                    if q.keyframes:
                        qd["keyframes"] = [
                            {
                                "percent": float(k["percent"]),
                                "pixel_size": int(k["pixel_size"]),
                                "easing": str(k.get("easing", "ease")),
                            }
                            for k in q.keyframes
                        ]
                    else:
                        qd["pixel_size"] = q.pixel_size
                if q.type == "zoom_image":
                    if q.keyframes:
                        qd["keyframes"] = [
                            {
                                "percent": float(k["percent"]),
                                "zoom": float(k["zoom"]),
                                "focus_x": float(k["focus_x"]),
                                "focus_y": float(k["focus_y"]),
                                "easing": str(k.get("easing", "ease")),
                            }
                            for k in q.keyframes
                        ]
                    else:
                        qd["start_zoom"] = q.start_zoom
                        qd["end_zoom"] = q.end_zoom
                        qd["focus_x"] = q.focus_x
                        qd["focus_y"] = q.focus_y
                if q.type in ("video", "audio_video_reveal", "image_video_reveal"):
                    if q.video:
                        qd["video"] = q.video
                if q.type == "audio":
                    if q.audio:
                        qd["audio"] = q.audio
                if q.type == "spotify" and q.url:
                    qd["url"] = q.url
                translations = _translations_to_dict(q.translations)
                if translations:
                    qd["translations"] = translations
                questions_data.append(qd)
            categories_data.append(
                {"name": category.name, "questions": questions_data}
            )
        boards_data.append(
            {
                "id": board.id,
                "name": board.name,
                "multiplier": board.multiplier,
                "categories": categories_data,
            }
        )
    final_translations = _translations_to_dict(
        session.final_jeopardy.translations
    )
    final_data = {
        "category": session.final_jeopardy.category,
        "question": session.final_jeopardy.question,
        "answer": session.final_jeopardy.answer,
    }
    if final_translations:
        final_data["translations"] = final_translations
    return {
        "schema_version": SCHEMA_VERSION,
        "name": session.name,
        "teams": [{"id": t.id, "name": t.name} for t in session.teams],
        "boards": boards_data,
        "final_jeopardy": final_data,
    }


def write_session_json(folder, data: dict) -> Path:
    """Validate ``data`` and write it as ``folder/session.json``.

    Raises :class:`SessionError` (with all validator problems) if invalid.
    Returns the path of the written file.
    """
    errors = validate_session(data)
    if errors:
        raise SessionError("invalid session", errors)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "session.json"
    try:
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        text.encode("utf-8")
    except RecursionError:
        raise SessionError("session data is nested too deeply to save")
    except UnicodeEncodeError:
        raise SessionError(
            "session data contains invalid Unicode characters"
        )
    except ValueError:
        raise SessionError("session data cannot be saved as JSON")
    fd, tmp_name = tempfile.mkstemp(
        prefix=".session.", suffix=".tmp", dir=str(folder)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def list_sessions(root) -> list[Path]:
    """Return session folders directly inside ``root`` (those containing a
    ``session.json``), sorted by name. Missing root -> empty list."""
    root = Path(root)
    if not root.is_dir():
        return []
    return sorted(
        (p for p in root.iterdir() if p.is_dir() and (p / "session.json").is_file()),
        key=lambda p: p.name.lower(),
    )


def default_sessions_root() -> Path:
    """Where the welcome screen looks for sessions by default: a ``sessions``
    folder next to the app (frozen) or in the working directory (dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "sessions"
    return Path.cwd() / "sessions"


# --------------------------------------------------------------------------
# CLI: python -m jparty.session <session-folder>
# --------------------------------------------------------------------------


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: python -m jparty.session <session-folder> [...]")
        return 2
    failures = 0
    for folder in argv:
        try:
            session = load_session(folder)
        except SessionError as e:
            failures += 1
            print(f"FAIL {folder}")
            print(f"  {e}")
            for err in e.errors:
                print(f"  - {err}")
            continue
        n_q = sum(len(c.questions) for b in session.boards for c in b.categories)
        print(
            f"OK   {folder}: {session.name!r}, {len(session.teams)} teams, "
            f"{len(session.boards)} boards x {BOARD_CATEGORIES}x{BOARD_QUESTIONS} "
            f"({n_q} questions), 1 final question"
        )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
