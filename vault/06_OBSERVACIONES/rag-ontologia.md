# RAG como ontología del arnés

- **Fecha:** 2026-12-11
- **Contexto:** Análisis del artículo SuperRepo y adaptación al arnés MeshHarmes.

## Concepto clave de SuperRepo

SuperRepo usa una **ontología tipada central** contra la que todo escribe: si una
feature propone un cambio que choca con lo definido, se bloquea antes de
escribir. Es un "type-check" a nivel de arquitectura.

## Adaptación a MeshHarmes

En MeshHarmes, lo que hace de "ontología" es el conjunto de:
- `harness/featureslist.json` (backlog con dependencias)
- `agents/contracts.py` (contratos de cada agente)
- `vault/` (objetivo, arquitectura, roadmap)
- RAG index (índice semántico de todo lo anterior)

## Implementación: `check_conflict`

Se añadió `RagTool.check_conflict()` y `RagAgent.check_conflict()` para
permitir a cualquier agente preguntar antes de escribir:

```bash
uv run python -m agents rag check_conflict --query "el líder usa RAG antes de delegar"
```

Si hay solapamiento semántico alto (`similarity >= 0.5`), devuelve los
fragmentos conflictivos. Vacío = OK para continuar.

### Limitaciones
- Solo funciona con similitud vectorial, no con reglas estructurales.
- Un `min_score` muy alto puede pasar por alto conflictos sutiles.
- No bloquea escritura automáticamente — el agente deciden qué hacer con el
  resultado.

## Implementación: `validate_graph`

Se añadió `HarnessAgent.validate_graph()` para detectar:
1. Referencias rotas (`depends_on` → feature inexistente)
2. Ciclos en el grafo de dependencias
3. Bloqueos innecesarios (deps en done pero feature no está en done/in_progress)
4. Features huérfanas (sin depends_on, no son de framework)

Se ejecuta con:
```bash
uv run python -m agents run harness validate_graph
```

## Implementación: Pydantic schema

Se creó `agents/tools/feature_schema.py` con modelos Pydantic para validar
`featureslist.json`:
- `Feature` — campos requeridos, status válido, patrón de id, integridad
- `FeaturesList` — unicidad de IDs, integridad referencial
- `validate_json(path)` → `(ok, errores)` reutilizable por init.sh y evals
- `summary(path)` → resumen con counts, in_progress y próxima tarea
- `validate_json_quiet(path)` → `True/False`

57 tests en `test_feature_schema.py` cubren todas las reglas del schema:
formato de id, 5 estados de ticket, consistencia de status, unicidad,
referencial, parseo JSON, errores, y integración con el proyecto real.

Antes había 3 validadores duplicados (init.sh, evals/runner.py,
harness_agent.py). Ahora existe uno solo centralizado.

### Limitaciones
- Pydantic está en uv.lock pero no en pyproject.toml (dependencia transitiva
  o no declarada). Conviene añadirlo como dependencia explícita.

## Próximos pasos sugeridos

1. ~~**Conectar Pydantic con init.sh**~~ — ✅ hecho en commit `8afd0bb`
2. **Llamar `check_conflict` automáticamente** — antes de marcar una feature
   `in_progress`, que el líder consulte si hay conflictos semánticos.
3. **Ejecutar `validate_graph` en `harness add`** — detectar ciclos y referencias
   rotas inmediatamente al añadir una feature.
4. ~~**Tests unitarios para feature_schema**~~ — ✅ hecho: 57 tests en verde
