# Ideas de edgebet aplicadas a MeshHarmes + viabilidad de Rust

- **Fecha:** 2026-12-17
- **Contexto:** Revisión de `../edgebet` (instancia real de la plantilla) para
  extraer mejoras aplicables, y evaluación de añadir Rust al arnés.

## Qué se tomó de edgebet

### 1. Reranking léxico del RAG (`rag_rerank.py`)

edgebet reordena los candidatos de la búsqueda híbrida con una señal léxica
explicable antes de devolverlos:

- **cobertura IDF** — pesa más un término raro (`drift`) que uno común (`de`).
- **frase exacta** — la consulta normalizada aparece tal cual en el documento.
- **proximidad** — ventana mínima que cubre todos los términos de la consulta.
- **score previo** (RRF normalizado) como desempate suave.

`rerank` no cambia el conjunto recuperado (recall), solo el orden (MRR y
precisión@k). En MeshHarmes se portó tal cual (`agents/tools/rag_rerank.py`,
10 tests) y se conectó a `rag search`, activo por defecto.

**Medido contra el golden set del proyecto** (12 consultas, top_k=5):

| Métrica (híbrido) | Sin rerank | Con rerank | Δ |
|-------------------|-----------|------------|---|
| hit_rate | 0.667 | 0.75 | +0.083 |
| recall@5 | 0.528 | 0.569 | +0.041 |
| MRR | 0.353 | 0.465 | +0.112 |

Mejora consistente en las tres métricas (y también en solo-vector), a un
coste de ~4 ms sobre una búsqueda de ~485 ms. Por eso es el comportamiento
por defecto: `--rerank false` lo desactiva.

### 2. Acciones del harness expuestas

En edgebet `actions()` incluye `claim`, `release`, `write_feature` y
`approve`. En MeshHarmes los métodos existían (implementados y documentados en
el prompt) pero **no estaban en `actions()`**: no se podían despachar.
Corregido; los prompts AUTOGEN se regeneraron con `prompts_sync --write`.

### 3. Otras ideas evaluadas (no portadas)

| Idea de edgeback | Por qué no |
|------------------|------------|
| `commit_guard.py` (un ticket por commit, código con test) | Reglas atadas a su layout (`qfinNNN_`, `edgebet/`); portar solo tendría sentido con tickets reales por commit |
| Rubric GATE-1..5 / certeza / evidencia plausible en `finish` | **Ya está en MeshHarmes** (`_evidencia_plausible`, veredicto de reviewer, umbral de certeza) — la plantilla ya recibió esa mejora |
| Hook `SessionEnd` con `init.sh --quick` | Pequeño, pero cambia la configuración de `.claude/` del usuario; se deja como propuesta |
| `project_state.py` (4 dimensiones IMPLEMENTED/TESTED/INTEGRATED/VALIDATED) | Grande y muy acoplado a su inventario AST; candidato a feature propia, no a port directo |
| `geas_backlog` (backlog en servidor) | Depende de un servidor externo GEAS; fuera del alcance de la plantilla |
| Packet §1 (`_validar_packet`) | Formato de informe compacto propio de su flujo; útil solo si MeshHarmes adopta ese codec |

## Rust en el arnés: ¿viable?

### Lo que edgebet ya midió (lección transferible)

edgebet migró funciones a extensiones PyO3 (`rust/<crate>`, `cdylib`) y el
resultado fue mixto:

- **Ganó** donde el bucle numérico es puro: `bootstrap_ci` 7.6x,
  `sign_flip_test` 4.5x, `backtest_summary` 164x, `shin devig` 73x.
- **Perdió** contra pandas/numpy vectorizado: `build_features`, `momentum` u
  `opponent` dieron 0.2–0.6x → no se conectaron.

La conclusión de su propia sesión: Rust acelera bucles scalares y aleatorios;
no compite contra código vectorizado nativo.

### Lo que mide MeshHarmes (esta sesión)

Toolchain disponible en la máquina: `rustc 1.99.1` / `cargo 1.99.1`.

Benchmark de los hot paths del arnés (índice real de 1824 fragmentos):

| Operación | Tiempo | % de una búsqueda |
|-----------|--------|------------------|
| `rerank` (50 candidatos) | 4.1 ms | ~0.9% |
| BM25 `puntua` (1824 docs) | 0.225 ms | ~0.05% |
| Búsqueda híbrida completa | ~485 ms | 100% |

El coste dominante es el **embedding de la consulta (onnxruntime)** y la
consulta vectorial a ChromaDB — ambos ya son código nativo (C++/Rust dentro de
sus dependencias). Reescribir BM25 o el rerank en Rust optimizaría ≤1.5% del
tiempo total.

### Veredicto

**Técnicamente viable, no justificado hoy.**

- Viable: hay toolchain, `uv` construye extensiones con maturin, y edgebet
  demuestra el patrón PyO3 con ganancias medidas.
- No justificado: no hay cuello de botella medido que Rust resuelva. Lo lento
  ya es nativo. Añadirlo a la **plantilla** rompería la promesa central
  ("cero dependencias, funciona en un clon recién hecho") salvo como extra
  opcional con fallback en Python puro, y exigiría toolchain Rust a quien
  contribuya.
- `policy_guard` no puede ser Rust: debe correr con `python3 -m` sin bootstrap.

### Si algún día se hace

1. Medir primero (benchmark como `experiments/rust_migration_bench.py` de
   edgebet) sobre un caso real, no especular.
2. Solo si el benchmark muestra una ganancia ≥3x en algo que domine el tiempo
   total.
3. Como extra opcional (`uv sync --extra rust`) con fallback Python puro
   intacto, nunca en el camino crítico del arnés.
4. Candidatos razonables si el proyecto crece mucho: construcción del índice
   BM25 sobre corpus grandes, algoritmos de grafo sobre el grafo de
   conocimiento, simulaciones Monte Carlo (`supervisor compete`, `mutation`).
