def run_workflow(ai, kind, articles):
    # Accept either a plain list (legacy callers) or a prepared corpus payload.
    if isinstance(articles, dict):
        payload = dict(articles)
        payload.setdefault("instruction", "Analyse le corpus disponible. Cite les articles par titre et DOI quand fournis. N'invente aucune page. Signale les preuves insuffisantes.")
    else:
        payload = {"articles": articles, "instruction": "Analyse le corpus disponible. Cite les articles par titre et DOI quand fournis. N'invente aucune page. Signale les preuves insuffisantes."}
    return ai.structured_task(kind, payload)
