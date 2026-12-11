"""
agents.tools.feature_schema — Modelo Pydantic para featureslist.json.

"El spell checker del modelo de negocio": si las features no pasan el schema,
nada de lo que escriba encima tiene contra qué validar. Este módulo es el
único punto de validación; init.sh y evals/runner.py pueden importarlo en vez
de replicar las mismas reglas.

Campos:
    id: str — identificador único (formato: PREFIX-NNN)
    title: str — título descriptivo
    description: str — descripción de la feature
    acceptance_criteria: list[str] — lista de criterios (mínimo 1)
    status: str — pending | spec_ready | in_progress | done | blocked
    depends_on: list[str] — IDs de dependencias (referencial)
    touched_files: list[str] — ficheros tocados (solo in_progress)
    started: str | None — fecha de inicio (YYYY-MM-DD)
    review_rounds: int — rondas de revisión
    closed: str | None — fecha de cierre (YYYY-MM-DD)
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

try:
    from pydantic import BaseModel, Field, field_validator, model_validator  # type: ignore[import-not-found]
except ImportError:
    BaseModel = object  # type: ignore[assignment, misc]

    def Field(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        return lambda x: x

    def field_validator(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        return lambda f: f

    def model_validator(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        return lambda f: f  # noqa: RET503

VALID_STATUSES = frozenset(("pending", "spec_ready", "in_progress", "done", "blocked"))
_ID_PATTERN = re.compile(r"^[A-Z]+-\d{2,}$")


class Feature(BaseModel, frozen=True, strict=True):
    id: str = Field(..., min_length=1, pattern=r"^[A-Z]+-\d{2,}$")
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    acceptance_criteria: list[str] = Field(..., min_length=1)
    status: str = Field(default="pending")
    depends_on: list[str] = Field(default_factory=list)
    touched_files: list[str] = Field(default_factory=list)
    started: str | None = None
    review_rounds: int = Field(default=0, ge=0)
    closed: str | None = None

    @field_validator("id")
    @classmethod
    def valid_id(cls, value: str) -> str:  # noqa: ANN205
        if not _ID_PATTERN.match(value):
            raise ValueError(f"id debe ser PREFIX-NNN (ej. DATA-001), got '{value}'")
        return value

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str) -> str:  # noqa: ANN205
        if value not in VALID_STATUSES:
            raise ValueError(f"status debe ser {VALID_STATUSES}, got '{value}'")
        return value

    @field_validator("acceptance_criteria")
    @classmethod
    def non_empty_criteria(cls, value: list[str]) -> list[str]:  # noqa: ANN205
        if not value or all(not c.strip() for c in value):
            raise ValueError("acceptance_criteria debe tener al menos un criterio no vacío")
        return [c.strip() for c in value if c.strip()]

    @model_validator(mode="after")
    def _check_status_consistency(self) -> "Feature":  # noqa: ANN201
        status = self.status
        if status == "done":
            if not self.closed:
                raise ValueError("status='done' requiere campo 'closed'")
        elif status == "in_progress":
            if not self.started:
                raise ValueError("status='in_progress' requiere campo 'started'")
        return self


class FeaturesList(BaseModel, frozen=True, strict=True):
    version: int = Field(default=1, ge=1)
    project: str = Field(..., min_length=1)
    features: list[Feature] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> "FeaturesList":  # noqa: ANN201
        ids = [f.id for f in self.features]
        if len(ids) != len(set(ids)):
            seen: set[str] = set()
            dupes = [i for i in ids if i in seen or seen.add(i)]  # type: ignore[union-attr]
            raise ValueError(f"IDs duplicados: {', '.join(dupes)}")
        return self

    @model_validator(mode="after")
    def _referential_integrity(self) -> "FeaturesList":  # noqa: ANN201
        all_ids = {f.id for f in self.features}
        bad: list[tuple[str, str]] = []
        for f in self.features:
            for dep in f.depends_on:
                if dep not in all_ids:
                    bad.append((f.id, dep))
        if bad:
            msgs = [f"'{fid}' depends_on='{dep}'" for fid, dep in bad]
            raise ValueError(f"Referencias rotas: {'; '.join(msgs)}")
        return self


# ---- utilidades para init.sh y evals ----


def validate_json(path: Path) -> tuple[bool, list[str]]:
    """
    Valida un fichero featureslist.json contra el schema Pydantic.

    Retorna (ok: bool, errores: list[str]).
    Si ok es True, errores está vacía.
    """
    errores: list[str] = []

    if not path.exists():
        return False, [f"No existe {path}"]

    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        return False, [f"Error leyendo {path}: {exc}"]

    # JSON parseable
    try:
        datos = json.loads(raw)
    except json.JSONDecodeError as exc:
        return False, [f"harness/featureslist.json no es JSON válido: {exc}"]

    if not isinstance(datos, dict):
        return False, ["featureslist.json debe ser un objeto JSON, no un array ni scalar"]

    if "features" not in datos:
        return False, ['falta la clave "features" en featureslist.json']

    if not isinstance(datos["features"], list):
        return False, ['"features" debe ser una lista, no ' + type(datos["features"]).__name__]

    # Pydantic validación completa
    try:
        FeaturesList.model_validate(datos)
    except Exception as exc:  # noqa: BLE001
        errores.append(f"Schema inválido: {exc}")

    return len(errores) == 0, errores


def validate_json_quiet(path: Path) -> bool:
    """Version silenciosa: True/False."""
    ok, _ = validate_json(path)
    return ok


def summary(path: Path) -> dict[str, Any]:
    """
    Devuelve un resumen del backlog: counts por estado, tareas in_progress y próxima tarea.

    Retorna:
        {"counts": {"pending": N, ...}, "in_progress": [...], "next": {"id", "title", "status"} | None}

    Si el fichero no existe o no es válido, retorna {"error": mensaje}.
    """
    if not path.exists():
        return {"error": f"No existe {path}"}

    try:
        datos = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return {"error": str(exc)}

    if not isinstance(datos, dict):
        return {"error": "featureslist.json debe ser un objeto JSON"}

    features = datos.get("features")
    if not isinstance(features, list):
        return {"error": '"features" debe ser una lista'}

    VALID_STATUSES = ("pending", "spec_ready", "in_progress", "done", "blocked")
    counts: dict[str, int] = {s: 0 for s in VALID_STATUSES}
    for f in features:
        if isinstance(f, dict):
            s = f.get("status", "pending")
            counts[s] = counts.get(s, 0) + 1

    in_progress = [f["id"] for f in features if isinstance(f, dict) and f.get("status") == "in_progress"]

    next_task = None
    for f in features:
        if not isinstance(f, dict):
            continue
        if f.get("status") == "in_progress":
            next_task = {"id": f["id"], "title": f["title"], "status": f["status"]}
            break
        if next_task is None and f.get("status") == "pending":
            next_task = {"id": f["id"], "title": f["title"], "status": f["status"]}

    return {
        "counts": counts,
        "total": len(features),
        "in_progress": in_progress,
        "next": next_task,
    }
