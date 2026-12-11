"""
Tests del schema Pydantic para featureslist.json.

Cubre todas las reglas de validación: formato de id, estados de ticket,
integridad referencial, campos requeridos por estado, unicidad de IDs.

"El spell checker del modelo de negocio" no puede tener agujeros.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from agents.tools.feature_schema import (
    Feature,
    FeaturesList,
    VALID_STATUSES,
    validate_json,
    validate_json_quiet,
    summary,
)


# ---------------------------------------------------------------------------
# Feature — campos básicos
# ---------------------------------------------------------------------------

def test_feature_valida_con_todo_minimo():
    f = Feature(id="DATA-001", title="x", description="x", acceptance_criteria=["a"])
    assert f.id == "DATA-001"
    assert f.status == "pending"
    assert f.depends_on == []
    assert f.touched_files == []


def test_feature_con_todos_los_campos():
    f = Feature(
        id="API-002",
        title="Crear endpoint",
        description="GET /users",
        acceptance_criteria=["devuelve 200", "devuelve lista"],
        status="in_progress",
        depends_on=["DATA-001"],
        touched_files=["app/users.py"],
        started="2026-12-01",
        review_rounds=2,
        closed=None,
    )
    assert f.status == "in_progress"
    assert f.touched_files == ["app/users.py"]
    assert f.review_rounds == 2


# ---------------------------------------------------------------------------
# Feature — validación de id (PREFIX-NNN)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("id_value", "debe_rechazar"),
    [
        ("bad", True),           # sin guion ni número
        ("X-0", True),           # solo un dígito
        ("x-01", True),          # minúsculas
        ("DATA-01", False),      # 2 dígitos → OK
        ("FEATURE-1234", False), # 4 dígitos → OK
        ("A-B-01", True),        # guion extra
        ("DATA01", True),        # sin guion
        ("DATA-01-extra", True), # guion extra después
    ],
)
def test_validacion_id(id_value: str, debe_rechazar: bool) -> None:
    if debe_rechazar:
        with pytest.raises(Exception):  # noqa: PT011 — cualquier ValidationError
            Feature(id=id_value, title="x", description="x", acceptance_criteria=["a"])
    else:
        f = Feature(id=id_value, title="x", description="x", acceptance_criteria=["a"])
        assert f.id == id_value


# ---------------------------------------------------------------------------
# Feature — validación de status
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("status", "debe_rechazar", "extra"),
    [
        ("pending", False, {}),
        ("spec_ready", False, {}),
        ("in_progress", False, {"started": "2026-12-01"}),
        ("done", False, {"closed": "2026-12-01"}),
        ("blocked", False, {}),
        ("TODO", True, {}),
        ("donee", True, {}),
        ("PENDING", True, {}),
        ("", True, {}),
    ],
)
def test_validacion_status(status: str, debe_rechazar: bool, extra: dict) -> None:
    if debe_rechazar:
        with pytest.raises(Exception):  # noqa: PT011
            Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"], status=status)
    else:
        f = Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"], status=status, **extra)
        assert f.status == status


def test_validos_son_los_cinco_estados():
    assert VALID_STATUSES == frozenset(("pending", "spec_ready", "in_progress", "done", "blocked"))


# ---------------------------------------------------------------------------
# Feature — acceptance_criteria
# ---------------------------------------------------------------------------

def test_criterios_no_vacios():
    f = Feature(id="T-01", title="x", description="x", acceptance_criteria=["algo"])
    assert len(f.acceptance_criteria) == 1


def test_criterios_vacios_rechaza():
    with pytest.raises(Exception):  # noqa: PT011
        Feature(id="T-01", title="x", description="x", acceptance_criteria=[])


def test_criterios_sin_espacios_solos_rechaza():
    with pytest.raises(Exception):  # noqa: PT011
        Feature(id="T-01", title="x", description="x", acceptance_criteria=["   ", ""])


def test_criterios_se_limpiar_espacios():
    f = Feature(id="T-01", title="x", description="x", acceptance_criteria=["  hacer algo  ", "otra cosa"])
    assert f.acceptance_criteria == ["hacer algo", "otra cosa"]


# ---------------------------------------------------------------------------
# Feature — consistencia de status
# ---------------------------------------------------------------------------

def test_done_requiere_closed():
    with pytest.raises(Exception):  # noqa: PT011
        Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"], status="done")


def test_done_con_closed_valido():
    f = Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"], status="done", closed="2026-12-01")
    assert f.closed == "2026-12-01"


def test_in_progress_requiere_started():
    with pytest.raises(Exception):  # noqa: PT011
        Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"], status="in_progress")


def test_in_progress_con_started_valido():
    f = Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"], status="in_progress", started="2026-12-01")
    assert f.started == "2026-12-01"


def test_blocked_no_requiere_campo_extra():
    f = Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"], status="blocked")
    assert f.status == "blocked"


def test_pending_no_requiere_campo_extra():
    f = Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"], status="pending")
    assert f.status == "pending"


# ---------------------------------------------------------------------------
# Feature — touched_files tipo
# ---------------------------------------------------------------------------

def test_touched_files_puede_ser_vacio():
    f = Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"], touched_files=[])
    assert f.touched_files == []


# ---------------------------------------------------------------------------
# FeaturesList — campos requeridos
# ---------------------------------------------------------------------------

def test_featureslist_requiere_project():
    with pytest.raises(Exception):  # noqa: PT011
        FeaturesList(features=[Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"])])


def test_featureslist_version_minimo_1():
    with pytest.raises(Exception):  # noqa: PT011
        FeaturesList(version=0, project="test", features=[])


def test_featureslist_version_ok():
    f = FeaturesList(version=1, project="test", features=[
        Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"])
    ])
    assert f.version == 1


# ---------------------------------------------------------------------------
# FeaturesList — unicidad de IDs
# ---------------------------------------------------------------------------

def test_ids_duplicados_rechazan():
    feat1 = Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"])
    feat2 = Feature(id="T-01", title="y", description="y", acceptance_criteria=["b"])
    with pytest.raises(Exception):  # noqa: PT011
        FeaturesList(project="test", features=[feat1, feat2])


def test_ids_unicos_validos():
    feat1 = Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"])
    feat2 = Feature(id="T-02", title="y", description="y", acceptance_criteria=["b"])
    f = FeaturesList(project="test", features=[feat1, feat2])
    assert len(f.features) == 2


# ---------------------------------------------------------------------------
# FeaturesList — integridad referencial
# ---------------------------------------------------------------------------

def test_depends_on_roto_rechaza():
    feat1 = Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"], depends_on=["NO-EXISTE"])
    feat2 = Feature(id="T-02", title="y", description="y", acceptance_criteria=["b"])
    with pytest.raises(Exception):  # noqa: PT011
        FeaturesList(project="test", features=[feat1, feat2])


def test_depends_on_valido():
    feat1 = Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"])
    feat2 = Feature(id="T-02", title="y", description="y", acceptance_criteria=["b"], depends_on=["T-01"])
    f = FeaturesList(project="test", features=[feat1, feat2])
    assert f.features[1].depends_on == ["T-01"]


def test_depends_on_vacio_ok():
    f = FeaturesList(project="test", features=[
        Feature(id="T-01", title="x", description="x", acceptance_criteria=["a"], depends_on=[])
    ])
    assert f.features[0].depends_on == []


# ---------------------------------------------------------------------------
# validate_json()
# ---------------------------------------------------------------------------

def test_validate_json_fichero_no_existe(tmp_path: Path) -> None:
    ok, errs = validate_json(tmp_path / "no_existe.json")
    assert ok is False
    assert len(errs) == 1
    assert "No existe" in errs[0]


def test_validate_json_json_invalido(tmp_path: Path) -> None:
    (tmp_path / "f.json").write_text("{bad json")
    ok, errs = validate_json(tmp_path / "f.json")
    assert ok is False
    assert "no es JSON válido" in errs[0]


def test_validate_json_no_es_dict(tmp_path: Path) -> None:
    (tmp_path / "f.json").write_text("[1, 2, 3]")
    ok, errs = validate_json(tmp_path / "f.json")
    assert ok is False
    assert "debe ser un objeto JSON" in errs[0]


def test_validate_json_falta_features(tmp_path: Path) -> None:
    (tmp_path / "f.json").write_text(json.dumps({"project": "x"}))
    ok, errs = validate_json(tmp_path / "f.json")
    assert ok is False
    assert '"features"' in errs[0]


def test_validate_json_features_no_es_lista(tmp_path: Path) -> None:
    (tmp_path / "f.json").write_text(json.dumps({"project": "x", "features": "no lista"}))
    ok, errs = validate_json(tmp_path / "f.json")
    assert ok is False
    assert "debe ser una lista" in errs[0]


def test_validate_json_schema_valido(tmp_path: Path) -> None:
    datos = {
        "project": "test",
        "features": [
            {"id": "T-01", "title": "x", "description": "x", "acceptance_criteria": ["a"]}
        ],
    }
    (tmp_path / "f.json").write_text(json.dumps(datos))
    ok, errs = validate_json(tmp_path / "f.json")
    assert ok is True
    assert errs == []


def test_validate_json_status_invalido(tmp_path: Path) -> None:
    datos = {
        "project": "test",
        "features": [
            {"id": "T-01", "title": "x", "description": "x", "acceptance_criteria": ["a"], "status": "TODO"},
        ],
    }
    (tmp_path / "f.json").write_text(json.dumps(datos))
    ok, errs = validate_json(tmp_path / "f.json")
    assert ok is False
    assert len(errs) == 1
    assert "Schema inválido" in errs[0]


# ---------------------------------------------------------------------------
# validate_json_quiet()
# ---------------------------------------------------------------------------

def test_validate_json_quiet_ok(tmp_path: Path) -> None:
    datos = {"project": "test", "features": [
        {"id": "T-01", "title": "x", "description": "x", "acceptance_criteria": ["a"]}
    ]}
    (tmp_path / "f.json").write_text(json.dumps(datos))
    assert validate_json_quiet(tmp_path / "f.json") is True


def test_validate_json_quiet_bad(tmp_path: Path) -> None:
    (tmp_path / "f.json").write_text("not json")
    assert validate_json_quiet(tmp_path / "f.json") is False


# ---------------------------------------------------------------------------
# summary()
# ---------------------------------------------------------------------------

def test_summary_cuentas_por_estado(tmp_path: Path) -> None:
    datos = {
        "project": "test",
        "features": [
            {"id": "T-01", "title": "x", "description": "x", "acceptance_criteria": ["a"], "status": "pending"},
            {"id": "T-02", "title": "y", "description": "y", "acceptance_criteria": ["b"], "status": "pending"},
            {"id": "T-03", "title": "z", "description": "z", "acceptance_criteria": ["c"], "status": "done"},
            {"id": "T-04", "title": "w", "description": "w", "acceptance_criteria": ["d"], "status": "blocked"},
            {"id": "T-05", "title": "v", "description": "v", "acceptance_criteria": ["e"], "status": "in_progress", "started": "2026-12-01"},
        ],
    }
    (tmp_path / "f.json").write_text(json.dumps(datos))
    s = summary(tmp_path / "f.json")
    assert s["total"] == 5
    assert s["counts"]["pending"] == 2
    assert s["counts"]["done"] == 1
    assert s["counts"]["blocked"] == 1
    assert s["counts"]["in_progress"] == 1


def test_summary_in_progress_en_lista(tmp_path: Path) -> None:
    datos = {
        "project": "test",
        "features": [
            {"id": "T-01", "title": "x", "description": "x", "acceptance_criteria": ["a"], "status": "in_progress", "started": "2026-12-01"},
            {"id": "T-02", "title": "y", "description": "y", "acceptance_criteria": ["b"], "status": "in_progress", "started": "2026-12-02"},
        ],
    }
    (tmp_path / "f.json").write_text(json.dumps(datos))
    s = summary(tmp_path / "f.json")
    assert s["in_progress"] == ["T-01", "T-02"]


def test_summary_next_prefiere_in_progress_sobre_pending(tmp_path: Path) -> None:
    datos = {
        "project": "test",
        "features": [
            {"id": "P-01", "title": "Pending primero", "description": "x", "acceptance_criteria": ["a"], "status": "pending"},
            {"id": "I-01", "title": "In progress segundo", "description": "y", "acceptance_criteria": ["b"], "status": "in_progress", "started": "2026-12-01"},
        ],
    }
    (tmp_path / "f.json").write_text(json.dumps(datos))
    s = summary(tmp_path / "f.json")
    assert s["next"]["id"] == "I-01"
    assert s["next"]["title"] == "In progress segundo"


def test_summary_next_sin_in_progress_muestra_pending(tmp_path: Path) -> None:
    datos = {
        "project": "test",
        "features": [
            {"id": "P-01", "title": "Primer pending", "description": "x", "acceptance_criteria": ["a"], "status": "pending"},
            {"id": "P-02", "title": "Segundo pending", "description": "y", "acceptance_criteria": ["b"], "status": "pending"},
        ],
    }
    (tmp_path / "f.json").write_text(json.dumps(datos))
    s = summary(tmp_path / "f.json")
    assert s["next"]["id"] == "P-01"


def test_summary_vacio_no_next(tmp_path: Path) -> None:
    datos = {"project": "test", "features": []}
    (tmp_path / "f.json").write_text(json.dumps(datos))
    s = summary(tmp_path / "f.json")
    assert s["next"] is None


def test_summary_no_existe(tmp_path: Path) -> None:
    s = summary(tmp_path / "no.json")
    assert "error" in s
    assert "No existe" in s["error"]


def test_summary_json_invalido(tmp_path: Path) -> None:
    (tmp_path / "f.json").write_text("{bad")
    s = summary(tmp_path / "f.json")
    assert "error" in s


# ---------------------------------------------------------------------------
# Integración con el proyecto real
# ---------------------------------------------------------------------------

def test_validate_json_featureslist_real():
    """El featureslist.json del repo debe ser válido."""
    ok, errs = validate_json(Path("harness/featureslist.json"))
    assert ok is True, f"Errores: {errs}"


def test_summary_featureslist_real():
    """El summary del featureslist real debe devolver counts."""
    s = summary(Path("harness/featureslist.json"))
    assert "counts" in s
    assert s["total"] > 0
    assert sum(s["counts"].values()) == s["total"]
