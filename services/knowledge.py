"""Corpus-wide retrieval and hierarchical knowledge synthesis.

This module deliberately uses local processing only. It does not introduce a
new external API or change any existing LLM/Qwen transport implementation.
"""
from __future__ import annotations
import re, math, json, hashlib
from collections import Counter

_STOP = set("the and for with from that this these those into using use based about their they them have has are was were dans avec pour par sur une des les du qui que est sont aux the of and for in on a an to de la le les et en un une".split())


def _tokens(value):
    return [x for x in re.findall(r"[a-zà-ÿ0-9][a-zà-ÿ0-9_-]{2,}", (value or "").lower()) if x not in _STOP]


def _sentences(value):
    parts = re.split(r"(?<=[.!?])\s+|\n{2,}", value or "")
    return [re.sub(r"\s+", " ", x).strip() for x in parts if len(x.strip()) > 45]


def corpus_signature(articles):
    rows=[]
    for a in articles or []:
        rows.append((a.get("id"), a.get("doi"), a.get("title"), a.get("created_at"),
                     len(a.get("abstract") or ""), len(a.get("full_text") or a.get("text") or "")))
    raw=json.dumps(rows, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def corpus_stats(articles):
    arts = list(articles or [])
    years = [str(a.get("year") or "")[:4] for a in arts if str(a.get("year") or "")[:4].isdigit()]
    return {
        "total": len(arts),
        "with_abstract": sum(bool(a.get("abstract")) for a in arts),
        "with_full_text": sum(bool(a.get("full_text") or a.get("text")) for a in arts),
        "with_pdf": sum(bool(a.get("pdf_path")) for a in arts),
        "with_doi": sum(bool(a.get("doi")) for a in arts),
        "years": {"from": min(years) if years else None, "to": max(years) if years else None},
        "sources": dict(Counter((a.get("source") or "Non renseigné") for a in arts)),
        "coverage_note": "Les articles sans texte intégral restent représentés par leurs métadonnées et leur abstract. Le niveau de preuve doit être vérifié article par article."
    }


def retrieve_passages(articles, query, top_k=14, max_chars=2600):
    """Retrieve relevant text snippets from every article in the corpus."""
    q = Counter(_tokens(query))
    if not q:
        return []
    docs = []
    for idx, a in enumerate(articles or []):
        title = a.get("title") or "Sans titre"
        abstract = a.get("abstract") or ""
        full = a.get("full_text") or a.get("text") or ""
        source_text = full if full.strip() else abstract
        level = "texte intégral extrait" if full.strip() else ("abstract uniquement" if abstract.strip() else "métadonnées uniquement")
        chunks = _sentences(source_text)
        if not chunks and source_text.strip(): chunks = [source_text.strip()]
        if not chunks:
            chunks = [title + " " + (a.get("authors") or "")]
        # Keep overlapping groups of 3 sentences to preserve local context.
        for start in range(0, len(chunks), 2):
            body = " ".join(chunks[start:start+3]).strip()
            if body:
                docs.append((idx, title, body[:max_chars], level, a))
    if not docs:
        return []
    qset = set(q)
    tf_docs = [Counter(_tokens(title + " " + body)) for _, title, body, _, _ in docs]
    df = Counter(t for d in tf_docs for t in d)
    n = len(docs)
    avg_len = sum(sum(d.values()) for d in tf_docs) / max(1, n)
    scored = []
    for entry, tf in zip(docs, tf_docs):
        idx, title, body, level, article = entry
        length = sum(tf.values()) or 1
        score = 0.0
        for term, qf in q.items():
            f = tf.get(term, 0)
            if f:
                idf = math.log(1 + (n - df[term] + .5) / (df[term] + .5))
                score += idf * (f * 2.2 / (f + 1.2 * (.25 + .75 * length / max(1, avg_len)))) * qf
        title_tokens = set(_tokens(title))
        score += 1.8 * len(qset & title_tokens)
        if score > 0:
            scored.append((score, entry))
    scored.sort(key=lambda x: x[0], reverse=True)
    selected, seen = [], set()
    per_article = Counter()
    for score, (idx, title, body, level, article) in scored:
        identity = article.get("doi") or article.get("id") or title
        if identity in seen or per_article[idx] >= 2: continue
        seen.add(identity); per_article[idx] += 1
        selected.append({
            "article_id": article.get("id"), "title": title, "authors": article.get("authors"), "year": article.get("year"),
            "doi": article.get("doi"), "journal": article.get("journal"),
            "abstract": article.get("abstract") or "", "text": body,
            "evidence_level": level, "relevance_score": round(score, 4),
            "url": article.get("url"), "source": article.get("source")
        })
        if len(selected) >= top_k: break
    return selected


def compact_article(a, text_limit=5200, abstract_limit=2400):
    full = a.get("full_text") or a.get("text") or ""
    return {
        "title": a.get("title") or "Sans titre", "authors": a.get("authors") or "",
        "year": a.get("year") or "", "doi": a.get("doi") or "",
        "journal": a.get("journal") or "", "citations": a.get("citations"),
        "source": a.get("source") or "", "abstract": (a.get("abstract") or "")[:abstract_limit],
        "text": full[:text_limit],
        "evidence_level": "texte intégral extrait" if full else ("abstract uniquement" if a.get("abstract") else "métadonnées uniquement")
    }


def build_corpus_knowledge(ai, articles):
    """Hierarchical LLM synthesis so every corpus record is represented in a batch.

    The caller explicitly initiates this potentially expensive operation. Existing
    Gemini/Grok/Qwen API methods are used as-is through GeminiService.longform_task.
    """
    arts = list(articles or [])
    if not arts:
        return {"summary": "Le corpus est vide.", "batches": 0, "article_count": 0, "stats": corpus_stats(arts)}
    batch_size = 5
    digests = []
    for start in range(0, len(arts), batch_size):
        batch = []
        for article in arts[start:start+batch_size]:
            record = compact_article(article, 0, 4000)
            record["text"] = ""
            record["full_text_available_for_live_retrieval"] = bool(article.get("full_text"))
            batch.append(record)
        instruction = (
            "Construis une fiche de connaissance compacte pour ce lot d'articles à partir des métadonnées et abstracts fournis. "
            "Pour chaque article, conserve son titre/DOI comme référence et relève seulement ce que les sources permettent : "
            "question, méthode, données, résultats rapportés, limites et contribution. Si un texte intégral est signalé disponible, "
            "ne prétends pas l'avoir analysé ici : il sera récupéré à la demande par recherche de passages dans tout le corpus. "
            "Termine par les thèmes communs et divergences de ce lot. Maximum 900 mots. "
            "N'invente aucune information; écris 'non documenté' si nécessaire."
        )
        digests.append(ai.longform_task(instruction, {"articles": batch}))
    level = 1
    while len(digests) > 1:
        reduced = []
        for start in range(0, len(digests), 5):
            group = digests[start:start+5]
            packed = [{"title": f"Synthèse du lot {start+i+1}", "authors": "", "year": "", "doi": "", "abstract": d[:5000], "text": d[:5000], "evidence_level": "synthèse intermédiaire issue des articles du corpus"} for i, d in enumerate(group)]
            instruction = (
                "Fusionne ces synthèses intermédiaires en une synthèse de connaissance du corpus. "
                "Préserve les références exactes présentes, les désaccords, les méthodes, datasets, "
                "résultats et limites. Ne transforme jamais une absence d'information en preuve. "
                "Signale les thèmes récurrents, les résultats robustes, les contradictions et les gaps "
                "potentiels. Maximum 1400 mots."
            )
            reduced.append(ai.longform_task(instruction, {"articles": packed}))
        digests = reduced; level += 1
    return {
        "summary": digests[0], "batches": math.ceil(len(arts)/batch_size),
        "reduction_levels": level, "article_count": len(arts), "stats": corpus_stats(arts),
        "corpus_signature": corpus_signature(arts),
        "method": "Synthèse hiérarchique des métadonnées et abstracts de chaque article; les textes intégraux disponibles sont indexés localement et récupérés à la demande dans l'ensemble du corpus.",
        "built_from": [{"id": a.get("id"), "title": a.get("title"), "doi": a.get("doi"),
                        "evidence_level": "texte intégral extrait" if (a.get("full_text") or a.get("text")) else ("abstract uniquement" if a.get("abstract") else "métadonnées uniquement")} for a in arts]
    }


def corpus_insights(articles):
    """Descriptive dataset/method/model signals; always labelled as text-derived hints."""
    arts = list(articles or [])
    dataset_terms = ["dataset", "data set", "corpus", "benchmark", "database", "cohort", "public dataset"]
    method_terms = ["transformer", "cnn", "convolutional", "lstm", "gru", "random forest", "xgboost", "svm", "catboost", "attention", "federated learning", "self-supervised", "contrastive learning", "transfer learning", "multimodal", "deep learning", "machine learning", "regression", "classification", "segmentation"]
    dataset_hits, method_hits = Counter(), Counter()
    top_cited = []
    year_counts = Counter()
    for a in arts:
        text = " ".join([str(a.get("title") or ""), str(a.get("abstract") or ""), str(a.get("full_text") or "")[:16000]]).lower()
        for term in dataset_terms:
            if term in text: dataset_hits[term] += 1
        for term in method_terms:
            if term in text: method_hits[term] += 1
        year = str(a.get("year") or "")[:4]
        if year.isdigit(): year_counts[year] += 1
        try: citations = int(a.get("citations") or 0)
        except (TypeError, ValueError): citations = 0
        if citations:
            top_cited.append({"title": a.get("title") or "Sans titre", "year": year, "citations": citations, "doi": a.get("doi"), "url": a.get("url")})
    return {
        "timeline": [{"year": y, "count": year_counts[y]} for y in sorted(year_counts)],
        "datasets_signals": [{"term": k, "articles": v} for k, v in dataset_hits.most_common(10)],
        "methods_signals": [{"term": k, "articles": v} for k, v in method_hits.most_common(12)],
        "top_cited": sorted(top_cited, key=lambda x: x["citations"], reverse=True)[:8],
        "warning": "Exploration lexicale indicative, pas une extraction sémantique validée. Les mentions de datasets et méthodes doivent être vérifiées dans les articles. Les citations disponibles ne suffisent pas à reconstruire un vrai graphe de citations."
    }
