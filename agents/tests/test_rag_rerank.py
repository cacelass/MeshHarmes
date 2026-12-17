"""Tests del reranking léxico del RAG (agents/tools/rag_rerank.py)."""

from __future__ import annotations

from agents.tools.rag_rerank import normalize, rerank, tokenize


def _c(text: str, score: float = 0.0) -> dict:
    return {"text": text, "source": "x.md", "score": score}


def test_normalize_quita_acentos_y_mayusculas():
    assert normalize("Cómo SE usa el DRIFT") == "como se usa el drift"


def test_tokenize_quita_stopwords_y_terminos_cortos():
    assert tokenize("cómo se usa el drift de features") == ["usa", "drift", "features"]


def test_query_vacia_no_cambia_el_orden():
    cands = [_c("b", 0.1), _c("a", 0.9)]
    out = rerank("", cands)
    assert [c["text"] for c in out] == ["b", "a"]


def test_frase_exacta_sube():
    cands = [
        _c("el modelo de calibración por temperatura", 0.90),
        _c("otros textos de calibración y de temperatura por modelo", 0.10),
        _c("calibración: temperatura del modelo", 0.50),
    ]
    out = rerank("temperatura del modelo", cands)
    assert out[0]["text"] == "calibración: temperatura del modelo"
    assert out[0]["rerank_parts"]["phrase"] == 1.0
    assert out[1]["rerank_parts"]["phrase"] == 0.0


def test_cobertura_idf_pesa_los_terminos_raros():
    # "drift" aparece solo en un documento; "modelo" en todos.
    cands = [
        _c("modelo modelo modelo", 0.5),
        _c("modelo drift", 0.0),
        _c("modelo scan", 0.0),
    ]
    out = rerank("modelo drift", cands)
    assert out[0]["text"] == "modelo drift"


def test_proximidad_premia_terminos_juntos():
    candos = [
        _c("alpha " + "relleno " * 40 + "beta"),
        _c("alpha beta"),
    ]
    out = rerank("alpha beta", candos)
    assert out[0]["text"] == "alpha beta"
    assert out[0]["rerank_parts"]["proximity"] > out[1]["rerank_parts"]["proximity"]


def test_empate_respeta_el_orden_original_y_es_determinista():
    cands = [_c("mismo texto", 0.1), _c("mismo texto", 0.1)]
    out1 = rerank("texto", cands)
    out2 = rerank("texto", cands)
    assert [c["score"] for c in out1] == [0.1, 0.1]
    assert [(c["rerank_score"], c["text"]) for c in out1] == [(c["rerank_score"], c["text"]) for c in out2]


def test_top_k_corta_despues_de_reordenar():
    cands = [_c("irrelevante uno", 0.9), _c("drift"), _c("drift de features")]
    out = rerank("drift features", cands, top_k=1)
    assert len(out) == 1
    assert "drift" in out[0]["text"]


def test_candidato_sin_texto_no_revienta():
    cands = [{"source": "x"}, _c("drift")]
    out = rerank("drift", cands)
    assert out[0]["text"] == "drift"


def test_keep_original_false_elimina_el_score_previo():
    out = rerank("drift", [_c("drift", 0.7)], keep_original=False)
    assert "score" not in out[0]
    assert out[0]["rerank_score"] > 0
