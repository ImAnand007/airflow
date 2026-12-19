from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone

import yaml

from . import environment, support
from .lessons import FAILURE_CODES, LANGUAGES, Failure, Lesson, lesson_from_failure
from .lessontemplates import load_templates

FILE_NAME = "lessons.json"
VERSION = 1
MAX_LESSONS = 200


def _file_stamp(path: str) -> tuple[int, int] | None:
    try:
        info = os.stat(path)
        return info.st_ino, info.st_mtime_ns
    except OSError:
        return None


def _to_dict(lesson: Lesson) -> dict:
    return {"id": lesson.id, "code": lesson.code, "lang": lesson.lang, "made": lesson.made}


def _from_dict(data: object) -> Lesson | None:
    if not isinstance(data, dict):
        return None
    try:
        lesson_id, code = str(data["id"]), str(data["code"])
        lang, made = str(data["lang"]), str(data["made"])
    except (KeyError, TypeError):
        return None
    if code not in FAILURE_CODES or lang not in LANGUAGES:
        return None

    return Lesson(id=lesson_id, code=code, lang=lang, made=made)


class LessonStore:
    def __init__(self, path: str | None = None, clock=None):
        chosen = path or environment.variable("LESSONS_FILE")
        self.path = os.path.expanduser(chosen) if chosen else support.user_file(FILE_NAME)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._templates = load_templates()
        self._lessons = self._read()
        self._stamp = _file_stamp(self.path)

    def _read(self) -> list[Lesson]:
        try:
            with open(self.path, encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, ValueError):
            return []
        if not isinstance(data, dict) or data.get("version") != VERSION:
            return []
        entries = data.get("lessons")
        if not isinstance(entries, list):
            return []

        return [lesson for lesson in (_from_dict(entry) for entry in entries) if lesson is not None][-MAX_LESSONS:]

    def _write(self) -> None:
        folder = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(folder, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=folder, prefix=".lessons-", suffix=".json")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump({"version": VERSION, "lessons": [_to_dict(lesson) for lesson in self._lessons]},
                          file, ensure_ascii=False, indent=2)
                file.write("\n")
            os.replace(temporary, self.path)
            self._stamp = _file_stamp(self.path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def record(self, failure: Failure) -> Lesson | None:
        """Keep the lesson for a failure, or None when its code has no template.

        A lesson already kept for the same code, language and second is not stored twice.
        """
        lesson = lesson_from_failure(failure, self._clock())
        if lesson is None or any(existing.id == lesson.id for existing in self._lessons):
            return lesson
        self._lessons.append(lesson)
        self._lessons = self._lessons[-MAX_LESSONS:]
        self._write()

        return lesson

    def items(self) -> list[Lesson]:
        """Every lesson, oldest first."""
        return list(self._lessons)

    def is_changed_on_disk(self) -> bool:
        """Whether the file changed since this store read or wrote it, so a kept lesson is not
        written back over a deletion made somewhere else."""
        return _file_stamp(self.path) != self._stamp

    def forget(self, lesson_id: str) -> bool:
        """Drop one lesson; True when there was one."""
        kept = [lesson for lesson in self._lessons if lesson.id != lesson_id]
        if len(kept) == len(self._lessons):
            return False
        self._lessons = kept
        self._write()

        return True

    def clear(self) -> int:
        """Drop every lesson and say how many there were."""
        count = len(self._lessons)
        self._lessons = []
        self._write()

        return count

    def export(self, path: str) -> int:
        """Write the lessons as a benchmark task file (`benchmark/tasks.py`) and say how many."""
        tasks = [self._task(lesson) for lesson in self._lessons]
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            yaml.safe_dump(tasks, file, allow_unicode=True, sort_keys=False)

        return len(tasks)

    def _task(self, lesson: Lesson) -> dict:
        template = self._templates[lesson.code]

        return {"id": lesson.id, "say": dict(template.say), "start": list(template.start),
                "expect": [dict(check) for check in template.expect],
                "max_seconds": template.max_seconds, "tags": list(template.tags)}
