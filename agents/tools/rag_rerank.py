"""Reordenación léxica de candidatos del RAG local (opt-in, sin dependencias).

La fusión RRF de ``rag_tool`` decide QUÉ se recupera; este módulo decide en qué
ORDEN se entrega. Es el paso de reranking que recomienda la guía de Anthropic
(Contextual Retrieval): primero se recupera de más (top-N candidatos de la
fusión) y después se reordena con una señal más cara pero más precisa.

La señal es puramente léxica y explicable, sin modelos externos:

- **cobertura IDF**: qué términos únicos de la consulta aparecen en el
  documento, pesando más los raros (un ``drift`` vale más que un ``de``).
- **frase exacta**: la consulta normalizada aparece tal cual.
- **proximidad**: ventana mínima que contiene todos los términos casados; más
  junta = más probable que hablen de lo mismo.
- **score previo**: el RRF de la fusión, normalizado, como desempate suave.

No cambia el conjunto recuperado (recall), solo el orden (MRR y precisión@k).
Se conecta detrás de un flag hasta que ``make eval-rag`` demuestre que mejora.
"""

from __future__ import annotations

import math
import re
import unicodedata

__all__ = ["normalize", "tokenize", "rerank"]

_TOKEN_RE = re.compile(r"[a-z0-9_]+")

#: Palabras vacías del español y del inglés: no distinguen un documento de otro.
_STOPWORDS = frozenset(
    "de la el los las un una unos unas y o u en del al que qué con por para como es son ser "
    "lo le se su sus mi tu te nos no si ya mas más pero sin sobre entre hasta desde donde cuando "
    "the a an and or of to in on for with is are be it this that at by from as".split()
)


def normalize(text: str) -> str:
    """Minúsculas y sin acentos: ``cómo`` y ``como`` son la misma palabra."""
    desc = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(c for c in desc if not unicodedata.combining(c)).lower()


def tokenize(text: str) -> list[str]:
    """Términos normalizados, sin palabras vacías ni términos de un carácter."""
    tokens = _TOKEN_RE.findall(normalize(text))
    return [t for t in tokens if len(t) > 1 and t not in _STOPWORDS]


def _doc_text(candidate: dict) -> str:
    for key in ("text", "document", "content", "snippet"):
        value = candidate.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _idf(documents: list[list[str]]) -> dict[str, float]:
    """IDF suavizado por término: log(1 + N / (1 + df))."""
    n = len(documents)
    df: dict[str, int] = {}
    for doc in documents:
        for term in set(doc):
            df[term] = df.get(term, 0) + 1
    return {term: math.log(1.0 + n / (1.0 + freq)) for term, freq in df.items()}


def _proximity(query_terms: list[str], doc_terms: list[str]) -> float:
    """1/(1+ventana mínima) que cubre todos los términos de la consulta.

    ``0.0`` si no están todos. Una ventana de 5 términos seguidos puntúa mucho
    más que los mismos términos repartidos por todo el documento.
    """
    need = set(query_terms)
    if not need:
        return 0.0
    best = math.inf
    for i, term in enumerate(doc_terms):
        if term not in need:
            continue
        seen: set[str] = set()
        for j in range(i, len(doc_terms)):
            if doc_terms[j] in need:
                seen.add(doc_terms[j])
                if seen == need:
                    best = min(best, j - i + 1)
                    break
    return 1.0 / (1.0 + best) if best != math.inf else 0.0


def _score(
    query: str,
    query_terms: list[str],
    doc_text: str,
    doc_terms: list[str],
    idf: dict[str, float],
    prior: float,
) -> tuple[float, dict[str, float]]:
    """Puntuación del candidato y sus componentes (explicable)."""
    doc_set = set(doc_terms)
    matched = [t for t in dict.fromkeys(query_terms) if t in doc_set]
    total_idf = sum(idf.get(t, 1.0) for t in dict.fromkeys(query_terms)) or 1.0
    coverage = sum(idf.get(t, 1.0) for t in matched) / total_idf
    q_norm = normalize(query).strip()
    phrase = 1.0 if q_norm and q_norm in normalize(doc_text) else 0.0
    proximity = _proximity(query_terms, doc_terms)
    parts = {
        "coverage": coverage,
        "phrase": phrase,
        "proximity": proximity,
        "prior": prior,
    }
    return 0.6 * coverage + 0.2 * phrase + 0.15 * proximity + 0.05 * prior, parts


def rerank(
    query: str,
    candidates: list[dict],
    *,
    top_k: int | None = None,
    keep_original: bool = True,
) -> list[dict]:
    """Reordena ``candidates`` por relevancia léxica explicable.

    ``candidates`` son los dicts que devuelve la búsqueda híbrida (con ``score``
    de la fusión). Devuelve copias con ``rerank_score`` y ``rerank_parts``
    añadidos; el orden de empate respeta el ranking original, así que con una
    consulta vacía la salida es idéntica a la entrada.

    ``top_k`` corta al final; ``keep_original`` conserva ``score`` intacto.
    """
    docs = [_doc_text(c) for c in candidates]
    doc_terms = [tokenize(d) for d in docs]
    q_terms = tokenize(query)
    if not q_terms or not candidates:
        out = [dict(c) for c in candidates]
        if top_k is not None:
            out = out[: max(int(top_k), 0)]
        return out

    idf = _idf(doc_terms)
    scores = [float(c.get("score") or 0.0) for c in candidates]
    lo, hi = min(scores), max(scores)
    span = (hi - lo) or 1.0

    ranked: list[tuple[float, int, dict]] = []
    for i, (candidate, terms, score) in enumerate(zip(candidates, doc_terms, scores)):
        prior = (score - lo) / span
        value, parts = _score(query, q_terms, docs[i], terms, idf, prior)
        enriched = dict(candidate)
        if not keep_original:
            enriched.pop("score", None)
        enriched["rerank_score"] = round(value, 6)
        enriched["rerank_parts"] = {k: round(v, 6) for k, v in parts.items()}
        ranked.append((-value, i, enriched))

    ranked.sort(key=lambda x: (x[0], x[1]))
    out = [item for _, _, item in ranked]
    return out[: max(int(top_k), 0)] if top_k is not None else out
