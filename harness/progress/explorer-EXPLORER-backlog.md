# explorer · EXPLORER-backlog

- **Fecha:** 2026-12-11
- **Veredicto:** ok

## Respuesta
Informe de investigación sobre Pydantic y el formato del backlog en MeshHarmes.

## 1. Uso de Pydantic en el proyecto

- **En uv.lock:** pydantic 2.13.4 y pydantic-settings 2.14.2 aparecen como dependencias.
- **En pyproject.toml:** no aparece ninguna referencia a `pydantic` (ni en `[project.dependencies]`, ni en `[project.optional-dependencies]`, ni en `[tool.uv]`).
- **En imports Python:** **cero archivos importan pydantic**. El grep de `from pydantic|import pydantic` sobre todo el árbol `.py` devuelve 0 coincidencias.

**Conclusión:** Pydantic está en el lockfile (probablemente como dependencia transitiva de otra lib, o añadida pero sin usar aún) pero **nada en el código lo importa**. Es un paquete disponible pero no usado.

## 2. Dónde se lee featureslist.json (5 lugares)

| Fichero | Línea | Uso |
|---------|-------|-----|
| `agents/agents/harness_agent.py` | 151-161 | `_load()` → lee, parsea JSON, valida `dict` + `features` como `list`. Es el **lector principal** del agente harness. |
| `agents/agents/bootstrap_agent.py` | 209-215 | `_backlog()` → lectura similar, pero con return de lista vacía en vez de error si falla. |
| `agents/tools/rag_tool.py` | 686-707 | `_backlog_a_markdown()` → convierte a markdown para indexación RAG. |
| `agents/evals/runner.py` | 259-281 | `_check_backlog()` → validación de esquema para tests de evals. |
| `agents/agents/doctor_agent.py` | 229-241 | Lectura básica para diagnóstico. |
| `init.sh` | 137-233 | Validación de formato via script Python inline. |

**Regla:** Todos usan `json.load()` / `json.loads()` + `isinstance(doc, dict)`. No hay tipado estático.

## 3. Validación existente del formato del backlog

Hay **tres validadores independientes** que comprueban el mismo esquema (sin compartir código):

### a) init.sh (shell, línea 141-213)
Valida:
- JSON válido
- `features` es una lista
- Cada feature es un objeto `dict`
- Campos requeridos: `id`, `title`, `description`, `acceptance_criteria`, `status`
- `id` duplicado → error
- `status` en `("pending", "spec_ready", "in_progress", "done", "blocked")`
- `acceptance_criteria` es lista no vacía
- `depends_on` referencia IDs existentes
- `touched_files` si existe, es lista de strings
- Advertencia si >1 feature `in_progress` a la vez
- Advertencia si un `touched_files` es reclamado por varias features

### b) agents/evals/runner.py `_problemas_backlog()` (línea 227-256)
Mismas validaciones que init.sh pero **sin "spec_ready"** en `HARNESS_STATUS` (solo `pending`, `in_progress`, `done`, `blocked`). No valida `touched_files`.

### c) agents/agents/harness_agent.py `_load()` (línea 151-161)
Validación **mínima**: solo comprueba `dict` + `features` como lista. No valida campos internos.

## 4. Formato exacto de featureslist.json

```json
{
  "$comment": "Comentario opcional (no se valida)",
  "version": 1,
  "project": "nombre-proyecto",
  "features": [
    {
      "id": "SCOPE-001",
      "title": "Título",
      "description": "Descripción",
      "acceptance_criteria": ["criterio1", "criterio2"],
      "status": "pending",
      "depends_on": []
    }
  ]
}
```

**Campos de feature:**
| Campo | Obligatorio | Tipo | Valores válidos / notas |
|-------|-------------|------|------------------------|
| `id` | Sí | string | Único, patrón `PREFIX-NNN` |
| `title` | Sí | string | |
| `description` | Sí | string | |
| `acceptance_criteria` | Sí | list[string] | No vacía |
| `status` | Sí | string | `pending`, `spec_ready`, `in_progress`, `done`, `blocked` |
| `depends_on` | No | list[string] | IDs de otras features; deben existir |
| `touched_files` | No | list[string] | Rutas de ficheros afectados |
| `started` | No | string | Fecha (ej. `"2026-08-04") — campo opcional de tracking |
| `review_rounds` | No | int | Contador de rondas de review |
| `closed` | No | string | Fecha de cierre |
| `version` | No | int | Versión del backlog |
| `project` | No | string | Nombre del proyecto |

## 5. init.sh — validación específica

init.sh ejecuta un bloque Python inline (líneas 137-221) que:
1. Verifica JSON + estructura `features` (lista)
2. Valida campos requeridos y tipos por feature
3. Comprueba unicidad de `id` y validez de `depends_on`
4. Emite `ok`, `warn` o `fail` para cada problema
5. Muestra resumen de conteo por estado y próxima tarea

Es la validación **más completa** y es la que se usa como puerta (gate) antes de permitir trabajar.

## 6. Tests existentes para el formato

- **`agents/tests/test_harness_agent.py`**: ~30 tests que cubren el ciclo completo del agente harness (status, next, start, gate, finish, record, block, add, claim, release). Prueban la lógica de manejo del backlog pero **no validan explícitamente el esquema JSON** — asumen que el JSON es correcto y prueban la semántica de estados y dependencias.
- **`agents/tests/test_bootstrap_agent.py`**: 3 tests que crean backlog in-memory para probar `status()` y `seed()`.
- **`agents/evals/runner.py` `_check_backlog()`**: es una función de validación de esquema pero **no tiene tests unitarios propios** — solo se llama desde la suite de evals general.

**Brecha identificada:** No hay tests unitarios que verifiquen explícitamente las reglas de validación del esquema del backlog (campos requeridos, valores de status, unicidad de id, referencias de depends_on). La validación existe en código pero no está cubierta por tests.
