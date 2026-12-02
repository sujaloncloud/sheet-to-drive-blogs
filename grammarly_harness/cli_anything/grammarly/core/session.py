"""Stateful session management with file locking and undo/redo history."""

from __future__ import annotations

import copy
import json
import os
from datetime import datetime, timezone
from typing import Any, Optional


def _locked_save_json(path: str, data: dict[str, Any], **dump_kwargs: Any) -> None:
    """Atomically write JSON with exclusive file locking."""
    abs_path = os.path.abspath(path)
    try:
        f = open(abs_path, "r+", encoding="utf-8")
    except FileNotFoundError:
        parent = os.path.dirname(abs_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        f = open(abs_path, "w", encoding="utf-8")

    with f:
        locked = False
        try:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            locked = True
        except (ImportError, OSError):
            pass
        try:
            f.seek(0)
            f.truncate()
            kwargs = {"indent": 2, "ensure_ascii": False}
            kwargs.update(dump_kwargs)
            json.dump(data, f, **kwargs)
            f.write("\n")
            f.flush()
        finally:
            if locked:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


class Session:
    """Manage the active Grammarly QA project, undo/redo stacks, and persistence."""

    def __init__(self, max_history: int = 50) -> None:
        self.project: Optional[dict[str, Any]] = None
        self.project_path: Optional[str] = None
        self._modified: bool = False
        self._max_history: int = max_history
        self._undo_stack: list[dict[str, Any]] = []
        self._redo_stack: list[dict[str, Any]] = []
        self._history_log: list[dict[str, Any]] = []

    def has_project(self) -> bool:
        """Return True if a project is currently loaded."""
        return self.project is not None

    @property
    def modified(self) -> bool:
        """Return True when in-memory state has unsaved changes."""
        return self._modified

    def set_project(
        self,
        project: dict[str, Any],
        project_path: Optional[str] = None,
        modified: bool = False,
    ) -> None:
        """Attach a project dictionary to this session."""
        self.project = project
        self.project_path = project_path
        self._modified = modified
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._history_log.clear()

    def snapshot(self, action: str = "mutation") -> None:
        """Record an undo snapshot prior to mutating the active project."""
        if self.project is None:
            raise RuntimeError("No project is loaded in the session.")
        self._undo_stack.append(
            {
                "action": action,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "state": copy.deepcopy(self.project),
            }
        )
        if len(self._undo_stack) > self._max_history:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        self._history_log.append(
            {
                "action": action,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        self._modified = True

    def mark_modified(self) -> None:
        """Mark the active project as modified."""
        self._modified = True

    def undo(self) -> dict[str, Any]:
        """Restore the most recent snapshot and push current state to redo."""
        if self.project is None:
            raise RuntimeError("No project is loaded in the session.")
        if not self._undo_stack:
            raise RuntimeError("Nothing to undo.")
        entry = self._undo_stack.pop()
        self._redo_stack.append(
            {
                "action": entry["action"],
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "state": copy.deepcopy(self.project),
            }
        )
        self.project = entry["state"]
        self._modified = True
        return {
            "undone": entry["action"],
            "undo_depth": len(self._undo_stack),
            "redo_depth": len(self._redo_stack),
        }

    def redo(self) -> dict[str, Any]:
        """Re-apply the most recently undone snapshot."""
        if self.project is None:
            raise RuntimeError("No project is loaded in the session.")
        if not self._redo_stack:
            raise RuntimeError("Nothing to redo.")
        entry = self._redo_stack.pop()
        self._undo_stack.append(
            {
                "action": entry["action"],
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "state": copy.deepcopy(self.project),
            }
        )
        self.project = entry["state"]
        self._modified = True
        return {
            "redone": entry["action"],
            "undo_depth": len(self._undo_stack),
            "redo_depth": len(self._redo_stack),
        }

    def save_session(self, path: Optional[str] = None) -> str:
        """Save the active project to disk using exclusive file locking."""
        if self.project is None:
            raise RuntimeError("No project is loaded in the session.")
        target = path or self.project_path
        if not target:
            raise RuntimeError("No project path specified. Pass --project or path.")
        self.project["updated_at"] = datetime.now(timezone.utc).isoformat()
        _locked_save_json(target, self.project)
        self.project_path = os.path.abspath(target)
        self._modified = False
        return self.project_path

    def status(self) -> dict[str, Any]:
        """Return JSON-serializable session metadata."""
        return {
            "has_project": self.has_project(),
            "project_name": self.project.get("name") if self.project else None,
            "project_path": self.project_path,
            "modified": self._modified,
            "undo_depth": len(self._undo_stack),
            "redo_depth": len(self._redo_stack),
            "check_runs": len(self.project.get("checks", [])) if self.project else 0,
        }

    def history(self) -> list[dict[str, Any]]:
        """Return the chronological log of recorded session mutations."""
        return list(self._history_log)
