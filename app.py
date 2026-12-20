"""LitReview AI — application Python autonome (sans Streamlit).

Serveur HTTP local (bibliothèque standard) + interface web servie depuis ui/index.html.
Dépendances : uniquement celles déjà utilisées par vos services (requests, python-dotenv, PyMuPDF, reportlab).
Lancement :  python app.py
"""
import os, sys, re, json, secrets, threading, webbrowser, socket
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from services.db import (init_db, create_user, authenticate, create_project, list_projects, create_folder,
                         list_folders, save_article, list_articles, save_chat, get_chat_history, delete_article,
                         list_article_notes, save_article_note, delete_article_note, update_article_analysis, conn, DATA_DIR, find_duplicate_article, record_screening_candidates, set_screening_status, screening_summary, latest_analyses, analysis_history)
from services.ai import GeminiService
from services.research import search_all
from services.knowledge import corpus_stats, corpus_insights, corpus_signature, retrieve_passages, build_corpus_knowledge, compact_article
from services.workflow import run_workflow
from services.exports import make_markdown, make_bibtex, make_pdf, make_bibliographic_pdf, make_scientific_pdf, make_ris, make_latex

MAX_UPLOAD = int(os.getenv("LITREVIEW_MAX_UPLOAD_MB", "200")) * 1024 * 1024
ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
KINDS = {"axes", "boolean_queries", "ingestion", "contradictions", "gaps", "ontology", "so_what", "state_of_art", "comparison", "quality_assessment", "research_proposals", "prisma", "trends"}


class Session:
    def __init__(self, user):
        self.user = user
        self.ai = None
        self.pull = {"running": False, "status": "", "frac": None, "error": None, "done": False}
        self.lock = threading.Lock()


SESSIONS = {}
AI_LOCK = threading.Lock()


def get_ai(S):
    with AI_LOCK:
        if S.ai is None:
            S.ai = GeminiService()
        return S.ai


def engine_info(S):
    svc = get_ai(S)
    return {
        "provider": svc.provider, 
        "label": svc.engine_label, 
        "notes": list(svc.notes),
        "ollama_missing": getattr(svc, "ollama_missing", None), 
        "ollama_up": getattr(svc, "ollama_up", None),
        "available_providers": [
            {"id": "auto", "name": "Automatique"},
            {"id": "ollama", "name": "Ollama / Qwen"},
            {"id": "gemini", "name": "Gemini"},
            {"id": "grok", "name": "Grok"},
            {"id": "hybrid", "name": "Hybride (sélection de plusieurs modèles)"},
            {"id": "local", "name": "Sans IA (Local)"}
        ]
    }


def own_project(S, pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    return next((p for p in list_projects(S.user["id"]) if p["id"] == pid), None)


def brief(a):
    keep = ("id", "title", "authors", "year", "doi", "journal", "citations", "abstract", "folder_id", "folder_name", "filename", "source", "url", "pdf_url")
    d = {k: a.get(k) for k in keep}
    d["has_text"] = bool(a.get("full_text"))
    d["has_pdf"] = bool(a.get("pdf_path") and os.path.exists(a["pdf_path"]))
    d["evidence_level"] = "texte intégral extrait" if d["has_text"] else ("abstract uniquement" if a.get("abstract") else "métadonnées uniquement")
    return d


def latest_analysis(pid, kind):
    with conn() as c:
        row = c.execute("SELECT result_json,created_at FROM analyses WHERE project_id=? AND kind=? ORDER BY id DESC LIMIT 1", (pid, kind)).fetchone()
    if not row:
        return None, None
    try:
        return json.loads(row["result_json"]), row["created_at"]
    except Exception:
        return None, row["created_at"]

def corpus_knowledge_context(pid, articles=None):
    saved, created = latest_analysis(pid, "corpus_knowledge")
    current = articles if articles is not None else list_articles(pid)
    if saved and saved.get("corpus_signature") != corpus_signature(current):
        return "", created, None
    return (saved or {}).get("summary", ""), created, saved

def retrieve_corpus_evidence(S, articles, query, top_k=14):
    """Hybrid lexical + optional existing BGE-M3 reranking over the whole corpus."""
    candidates = retrieve_passages(articles, query, top_k=max(30, top_k * 3), max_chars=3200)
    if not candidates:
        return []
    try:
        vectors = get_ai(S).get_embeddings([query[:6000]] + [(a.get("title") or "") + "\n" + (a.get("text") or "") for a in candidates])
        if len(vectors) >= 2 and vectors[0]:
            qv = vectors[0]
            def cosine(v):
                if not v or len(v) != len(qv): return 0.0
                dot = sum(x*y for x,y in zip(qv,v)); na = sum(x*x for x in qv) ** .5; nb = sum(y*y for y in v) ** .5
                return dot/(na*nb) if na and nb else 0.0
            sem = [max(0.0, cosine(v)) for v in vectors[1:]]
            max_lex = max((x.get("relevance_score") or 0) for x in candidates) or 1
            for item, score in zip(candidates, sem):
                lex = (item.get("relevance_score") or 0) / max_lex
                item["semantic_score"] = round(score, 4)
                item["hybrid_retrieval_score"] = round(.58 * lex + .42 * score, 4)
            candidates.sort(key=lambda x: x.get("hybrid_retrieval_score", 0), reverse=True)
    except Exception:
        pass  # lexical retrieval remains available when the local embedding endpoint is absent
    return candidates[:top_k]


class Err(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg); self.code = code


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "LitReviewAI"

    def log_message(self, *a):  # silence
        pass

    # ---------- utilitaires
    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200, headers=None):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str), headers=headers)

    def _session(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "lr_session" and v in SESSIONS:
                return SESSIONS[v]
        return None

    def _read(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_UPLOAD:
            self.close_connection = True
            raise Err("Fichier trop volumineux.", 413)
        self._raw = self.rfile.read(n) if n else b""

    def _body(self, raw=False):
        data = getattr(self, "_raw", b"")
        if raw:
            return data
        try:
            return json.loads(data.decode("utf-8")) if data else {}
        except ValueError:
            raise Err("Requête invalide.")

    def _host_ok(self):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0] if not (self.headers.get("Host") or "").startswith("[") else "[::1]"
        return host in ALLOWED_HOSTS

    def _dispatch(self, method):
        try:
            self._raw = b""
            if method == "POST":
                self._read()
            if not self._host_ok():
                return self._send(403, "Hôte non autorisé", "text/plain; charset=utf-8")
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            path = u.path
            if method == "GET" and path in ("/", "/index.html"):
                return self._send(200, (ROOT / "ui" / "index.html").read_bytes(), "text/html; charset=utf-8")
            if method == "POST" and path in ("/api/login", "/api/register"):
                return self._auth(path)
            S = self._session()
            if not path.startswith("/api/"):
                return self._send(404, "Introuvable", "text/plain; charset=utf-8")
            if path == "/api/me":
                return self._json({"user": S.user if S else None})
            if S is None:
                return self._json({"error": "Session expirée.", "auth": True}, 401)
            if method == "POST" and self.headers.get("Origin"):
                if urlparse(self.headers["Origin"]).hostname not in ("127.0.0.1", "localhost", "::1"):
                    raise Err("Origine refusée.", 403)
            fn = getattr(self, ("get_" if method == "GET" else "post_") + path[5:].replace("/", "_").strip("_"), None)
            if fn is None:
                m = re.match(r"^/api/(pdf|article)/(\d+)(?:/(text))?$", path)
                if method == "GET" and m:
                    return self.get_pdf(S, int(m.group(2))) if m.group(1) == "pdf" else self.get_article_text(S, int(m.group(2)))
                raise Err("Route inconnue.", 404)
            return fn(S, q)
        except Err as e:
            self._json({"error": str(e)}, e.code)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # jamais de plantage serveur
            try:
                self._json({"error": f"{type(e).__name__}: {str(e)[:300]}"}, 500)
            except Exception:
                pass

    def do_GET(self): self._dispatch("GET")
    def do_POST(self): self._dispatch("POST")

    # ---------- authentification
    def _auth(self, path):
        d = self._body()
        if path == "/api/login":
            user = authenticate(d.get("username", ""), d.get("password", ""))
            if not user:
                raise Err("Identifiants invalides.", 401)
            tok = secrets.token_urlsafe(32)
            SESSIONS[tok] = Session(user)
            return self._json({"user": user}, headers={"Set-Cookie": f"lr_session={tok}; HttpOnly; SameSite=Strict; Path=/"})
        nu, np_, np2 = (d.get("username") or ""), (d.get("password") or ""), (d.get("password2") or "")
        if not nu.strip() or len(np_) < 8:
            raise Err("Choisissez un identifiant et un mot de passe d'au moins 8 caractères.")
        if np_ != np2:
            raise Err("Les mots de passe ne correspondent pas.")
        try:
            create_user(nu.strip(), np_)
        except Exception:
            raise Err("Cet identifiant est déjà utilisé.")
        self._json({"ok": True, "message": "Compte créé. Connectez-vous."})

    def post_logout(self, S, q):
        for k, v in list(SESSIONS.items()):
            if v is S:
                del SESSIONS[k]
        self._json({"ok": True}, headers={"Set-Cookie": "lr_session=; Max-Age=0; Path=/"})

    # ---------- état global
    def get_state(self, S, q):
        uid = S.user["id"]
        projects = list_projects(uid)
        pid = None
        if projects:
            ids = {p["id"] for p in projects}
            try:
                pid = int(q.get("pid", ""))
            except ValueError:
                pid = None
            if pid not in ids:
                pid = projects[0]["id"]
        out = {"user": S.user, "projects": projects, "pid": pid, "engine": engine_info(S),
               "folders": [], "articles": [], "chat_count": 0}
        if pid:
            full_articles = list_articles(pid)
            out["folders"] = list_folders(pid)
            out["articles"] = [brief(a) for a in full_articles]
            out["corpus_stats"] = corpus_stats(full_articles)
            out["corpus_insights"] = corpus_insights(full_articles)
            _, knowledge_created, knowledge_obj = corpus_knowledge_context(pid, full_articles)
            out["knowledge"] = {"built": bool(knowledge_obj), "created_at": knowledge_created,
                                "article_count": (knowledge_obj or {}).get("article_count", 0)}
            out["chat_count"] = len(get_chat_history(uid, pid))
            saved = latest_analyses(pid, uid)
            out["saved_results"] = saved
            out["search_history"] = analysis_history(pid, uid, "search_results", 30)
            out["idea_history"] = analysis_history(pid, uid, "idea_generate", 30)
        self._json(out)

    def post_project_create(self, S, q):
        d = self._body()
        if not (d.get("name") or "").strip():
            raise Err("Nom requis.")
        create_project(S.user["id"], d["name"].strip(), d.get("description") or "")
        self._json({"ok": True})

    def post_folder_create(self, S, q):
        d = self._body()
        if not own_project(S, d.get("pid")) or not (d.get("name") or "").strip():
            raise Err("Projet ou nom invalide.")
        create_folder(S.user["id"], int(d["pid"]), d["name"].strip(), d.get("theme") or "")
        self._json({"ok": True})

    # ---------- moteur IA
    def post_ai_redetect(self, S, q):
        with AI_LOCK:
            S.ai = None
        self._json(engine_info(S))

    def post_ai_set_provider(self, S, q):
        """Permet de changer manuellement de fournisseur d'IA à chaud."""
        d = self._body()
        provider = d.get("provider")
        providers = d.get("providers") or []
        if provider == "hybrid":
            if not isinstance(providers, list) or len(providers) < 2:
                raise Err("Sélectionnez au moins deux modèles pour le mode hybride.")
            choice = providers[:4]
        else:
            if not provider:
                raise Err("Fournisseur requis.")
            choice = provider
        with AI_LOCK:
            if S.ai is None:
                S.ai = GeminiService(forced_provider=choice)
            else:
                S.ai.set_provider(choice)
        self._json(engine_info(S))

    def post_ai_pull(self, S, q):
        svc = get_ai(S)
        name = getattr(svc, "ollama_missing", None)
        if not name:
            raise Err("Aucun modèle à télécharger.")
        with S.lock:
            if S.pull["running"]:
                return self._json({"ok": True})
            S.pull.update(running=True, status="Démarrage…", frac=0.0, error=None, done=False)

        def work():
            try:
                for status, frac in svc.pull_model(name):
                    S.pull["status"] = status
                    if frac is not None:
                        S.pull["frac"] = min(1.0, float(frac))
                with AI_LOCK:
                    S.ai = None
                S.pull["done"] = True
            except Exception as e:
                S.pull["error"] = str(e)[:300]
            finally:
                S.pull["running"] = False
        threading.Thread(target=work, daemon=True).start()
        self._json({"ok": True})

    def get_ai_pull(self, S, q):
        self._json(S.pull)

    def post_ai_task(self, S, q):
        d = self._body()
        kind = d.get("kind")
        if kind not in {"axes", "boolean_queries", "triage", "validation"}:
            raise Err("Tâche inconnue.")
        subject = d.get("subject") or ""
        payload = {"subject": subject}
        if kind in ("triage", "validation"):
            payload["articles"] = (d.get("articles") or [])[:40]
        if kind == "validation":
            payload["target_mix"] = {"pioneers": 0.20, "reviews": 0.20, "recent_state_of_art": 0.60}
        result = get_ai(S).structured_task(kind, payload)
        p = own_project(S, d.get("pid")) if d.get("pid") else None
        if p and kind in ("axes", "boolean_queries"):
            update_article_analysis(S.user["id"], p["id"], "quick_" + kind, {"subject": subject, "result": result})
        self._json({"result": result, "engine": engine_info(S)})

    # ---------- mémoire scientifique globale du corpus
    def get_knowledge(self, S, q):
        p = own_project(S, q.get("pid"))
        if not p: raise Err("Projet invalide.")
        arts = list_articles(p["id"])
        summary, created, saved = corpus_knowledge_context(p["id"], arts)
        self._json({"stats": corpus_stats(arts), "built": bool(saved), "created_at": created,
                    "article_count": (saved or {}).get("article_count", 0),
                    "summary": summary,
                    "method": (saved or {}).get("method", "")})

    def post_knowledge_build(self, S, q):
        d = self._body(); p = own_project(S, d.get("pid"))
        if not p: raise Err("Projet invalide.")
        arts = list_articles(p["id"])
        if not arts: raise Err("Ajoutez d'abord des articles au corpus.")
        service = get_ai(S)
        if service.provider == "local": raise Err("Aucun moteur génératif actif. Activez Qwen/Ollama, Gemini ou un fournisseur déjà configuré avant de construire la mémoire IA.")
        # Each article is processed in a batch; hierarchical reduction produces one corpus-wide memory.
        result = build_corpus_knowledge(service, arts)
        update_article_analysis(S.user["id"], p["id"], "corpus_knowledge", result)
        self._json({"ok": True, "article_count": result.get("article_count"),
                    "batches": result.get("batches"), "summary": result.get("summary"),
                    "stats": result.get("stats")})

    # ---------- recherche & corpus
    def post_search(self, S, q):
        d = self._body()
        query = (d.get("q") or "").strip()
        abstract_query = (d.get("abstract") or "").strip()
        if not query and not abstract_query:
            raise Err("Saisissez un titre/sujet ou un abstract.")
        sources = [s for s in (d.get("sources") or []) if s in ("OpenAlex", "Semantic Scholar", "Crossref", "arXiv", "PubMed", "Europe PMC", "HAL", "DOAJ")]
        limit = max(1, min(100, int(d.get("limit") or 30)))
        # Les sources interrogées sont bornées pour limiter latence et appels réseau.
        abstract_terms = re.findall(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9-]{2,}", abstract_query.lower())
        stop = set("the and for with from that this these those into using use based about their they them have has are was were dans avec pour par sur une des les du une qui que est sont aux".split())
        freq = {}
        for term in abstract_terms:
            if term not in stop: freq[term] = freq.get(term, 0) + 1
        abstract_keywords = [t for t, _ in sorted(freq.items(), key=lambda x: (-x[1], x[0]))[:8]]
        discovery_query = " ".join(([query] if query else []) + abstract_keywords) or abstract_query[:180]
        found, sources_status = search_all(query or " ".join(abstract_keywords), sources, limit,
                                           int(d.get("year_min") or 0) or None,
                                           float(d.get("recency") or 0), abstract_query,
                                           search_query=discovery_query, ranking_mode=d.get("ranking_mode") or "balanced")
        semantic_status = "non utilisé"
        if found and abstract_query:
            try:
                # BGE-M3 compare l'idée complète à chaque titre + abstract en batch.
                texts = [(query + "\n" + abstract_query)[:6000]]
                texts.extend(((a.get("title") or "") + "\\n" + (a.get("abstract") or ""))[:4000] for a in found[:min(limit, 40)])
                vectors = get_ai(S).get_embeddings(texts)
                if len(vectors) >= 2 and vectors[0]:
                    qv = vectors[0]
                    def cosine(v):
                        if not v or len(v) != len(qv): return 0.0
                        dot = sum(x*y for x,y in zip(qv,v))
                        na = sum(x*x for x in qv) ** 0.5
                        nb = sum(y*y for y in v) ** 0.5
                        return dot/(na*nb) if na and nb else 0.0
                    for i, article in enumerate(found[:len(vectors)-1]):
                        sem = max(0.0, cosine(vectors[i+1]))
                        article["semantic_score"] = round(sem,4)
                        blend = 0.65 if (d.get("ranking_mode") or "balanced") in ("relevance", "balanced") else 0.82
                        article["score"] = round(blend*(article.get("score") or 0) + (1.0-blend)*sem,4)
                    found.sort(key=lambda a:a.get("score",0), reverse=True)
                    semantic_status = "BGE-M3 activé"
            except Exception as e:
                semantic_status = "BGE indisponible : classement lexical/statistique conservé"
        if (d.get("ranking_mode") or "balanced") == "balanced":
            from services.research import diversify_balanced
            found = diversify_balanced(found)
        if d.get("pid") and own_project(S, d.get("pid")):
            record_screening_candidates(S.user["id"], int(d["pid"]), found)
        self._json({"found": found, "sources_status": sources_status, "total": len(found),
                    "semantic_status": semantic_status})

    def post_search_add_top(self, S, q):
        d = self._body()
        if not own_project(S, d.get("pid")): raise Err("Projet invalide.")
        items = d.get("articles") or []
        k = max(1, min(100, int(d.get("k") or 10)))
        added = 0; duplicates = []; examined = 0; added_titles = []
        # K signifie K nouveaux articles : on parcourt le classement au-delà des
        # articles déjà présents au lieu de s'arrêter aux K premiers résultats.
        for article in items:
            if added >= k: break
            examined += 1
            x = dict(article); x.pop("pdf_bytes", None)
            duplicate = find_duplicate_article(int(d["pid"]), x)
            if duplicate:
                duplicates.append({"title": x.get("title"), "existing_id": duplicate.get("id")})
                continue
            save_article(S.user["id"], int(d["pid"]), None, x)
            set_screening_status(S.user["id"], int(d["pid"]), x, "included")
            added += 1; added_titles.append(x.get("title") or "Sans titre")
        self._json({"ok": True, "added": added, "duplicates": len(duplicates),
                    "duplicate_items": duplicates, "requested": k, "selected": examined,
                    "added_titles": added_titles, "remaining_needed": max(0,k-added),
                    "message": f"{added} nouvel(aux) article(s) ajouté(s), {len(duplicates)} doublon(s) ignoré(s)."})

    def post_article_add(self, S, q):
        d = self._body()
        if not own_project(S, d.get("pid")):
            raise Err("Projet invalide.")
        x = dict(d.get("article") or {})
        x.pop("pdf_bytes", None)
        duplicate = find_duplicate_article(int(d["pid"]), x)
        if duplicate:
            set_screening_status(S.user["id"], int(d["pid"]), x, "included")
            self._json({"ok": True, "added": False, "duplicate": True, "existing_id": duplicate.get("id"), "message": "Article déjà présent dans le corpus."})
            return
        save_article(S.user["id"], int(d["pid"]), None, x)
        set_screening_status(S.user["id"], int(d["pid"]), x, "included")
        self._json({"ok": True, "added": True, "duplicate": False})

    def post_pdf_upload(self, S, q):
        pid = q.get("pid")
        if not own_project(S, pid):
            raise Err("Projet invalide.")
        fid = q.get("fid")
        folder = None
        if fid:
            folder = next((f for f in list_folders(int(pid)) if str(f["id"]) == fid), None)
            if not folder:
                raise Err("Dossier invalide.")
        name = unquote(q.get("name") or "article.pdf")
        data = self._body(raw=True)
        if not data.startswith(b"%PDF"):
            raise Err(f"{name} : ce n'est pas un PDF valide.")
        try:
            from services.pdf_tools import extract_pdf
            ex = extract_pdf(data)
        except ImportError:
            raise Err("PyMuPDF (fitz) n'est pas installé : extraction PDF impossible.")
        meta = {"title": ex["title"] or name.rsplit(".", 1)[0], "authors": ex["authors"], "year": ex["year"],
                "doi": ex["doi"], "abstract": ex["abstract"], "full_text": ex["text"], "filename": name,
                "pdf_bytes": data, "source": "PDF importé"}
        duplicate = find_duplicate_article(int(pid), meta)
        if duplicate:
            self._json({"ok": True, "added": False, "duplicate": True, "message": "Ce PDF correspond à un article déjà présent."}); return
        save_article(S.user["id"], int(pid), folder["id"] if folder else None, meta)
        set_screening_status(S.user["id"], int(pid), meta, "included")
        self._json({"ok": True, "added": True, "duplicate": False})

    def _own_article(self, S, aid):
        with conn() as c:
            row = c.execute("SELECT * FROM articles WHERE id=? AND user_id=?", (aid, S.user["id"])).fetchone()
        if not row:
            raise Err("Article introuvable.", 404)
        return dict(row)

    def get_article_text(self, S, aid):
        a = self._own_article(S, aid)
        full_text = a.get("full_text") or ""
        self._json({"text": full_text[:100000], "abstract": a.get("abstract") or "", "title": a.get("title"), "has_pdf": bool(a.get("pdf_path")), "truncated": len(full_text) > 100000})

    def get_article_notes(self, S, q):
        try: aid = int(q.get("aid"))
        except (TypeError, ValueError): raise Err("Identifiant d'article invalide.")
        a = self._own_article(S, aid)
        self._json({"notes": list_article_notes(S.user["id"], a["project_id"], aid)})

    def post_article_note(self, S, q):
        d = self._body()
        try: aid = int(d.get("article_id"))
        except (TypeError, ValueError): raise Err("Identifiant d'article invalide.")
        a = self._own_article(S, aid); note = (d.get("note") or "").strip()
        if not note: raise Err("La note est vide.")
        if len(note) > 12000: raise Err("La note dépasse 12 000 caractères.")
        note_id = save_article_note(S.user["id"], a["project_id"], aid, note)
        self._json({"ok": True, "note_id": note_id, "notes": list_article_notes(S.user["id"], a["project_id"], aid)})

    def post_article_note_delete(self, S, q):
        d = self._body()
        try: aid, note_id = int(d.get("article_id")), int(d.get("note_id"))
        except (TypeError, ValueError): raise Err("Identifiant invalide.")
        a = self._own_article(S, aid)
        if not delete_article_note(S.user["id"], a["project_id"], aid, note_id): raise Err("Note introuvable.",404)
        self._json({"ok": True, "notes": list_article_notes(S.user["id"], a["project_id"], aid)})

    def get_pdf(self, S, aid):
        a = self._own_article(S, aid)
        p = a.get("pdf_path")
        if not p or not os.path.exists(p) or DATA_DIR.resolve() not in Path(p).resolve().parents:
            raise Err("PDF introuvable.", 404)
        dl = "attachment" if "dl=1" in self.path else "inline"
        fname = re.sub(r'[^\w.\- ]', "_", a.get("filename") or "article.pdf")
        self._send(200, Path(p).read_bytes(), "application/pdf", {"Content-Disposition": f'{dl}; filename="{fname}"'})

    def post_article_delete(self, S, q):
        d = self._body()
        p = own_project(S, d.get("pid"))
        if not p: raise Err("Projet invalide.")
        try: aid = int(d.get("article_id"))
        except (TypeError, ValueError): raise Err("Identifiant d'article invalide.")
        removed = delete_article(S.user["id"], p["id"], aid)
        if not removed: raise Err("Article introuvable dans ce projet.", 404)
        self._json({"ok": True, "deleted": aid, "title": removed.get("title")})

    # ---------- analyses & chat
    def post_analysis(self, S, q):
        d = self._body()
        p = own_project(S, d.get("pid"))
        kind = d.get("kind")
        if not p or kind not in KINDS:
            raise Err("Requête invalide.")
        arts = list_articles(p["id"])
        knowledge_summary, knowledge_created, knowledge_obj = corpus_knowledge_context(p["id"], arts)
        query_for_analysis = {"state_of_art": "état de l'art méthodes résultats limites tendances",
                              "comparison": "comparaison méthodes datasets résultats métriques",
                              "quality_assessment": "qualité méthodologique biais validation limites",
                              "research_proposals": "limitations future work open questions research gaps",
                              "gaps": "limitations future work research gaps questions ouvertes",
                              "contradictions": "contradictions divergences résultats comparaisons"}.get(kind, kind)
        evidence = [] if kind in ("prisma", "trends") else retrieve_corpus_evidence(S, arts, query_for_analysis, top_k=8)
        if not evidence and kind not in ("prisma", "trends"):
            evidence = [compact_article(a, 1800, 1400) for a in arts[:8]]
        payload = {"articles": evidence, "corpus_knowledge": knowledge_summary,
                   "corpus_article_count": len(arts), "knowledge_built_at": knowledge_created,
                   "coverage": corpus_stats(arts)}
        if kind == "prisma":
            with conn() as c:
                total = c.execute("SELECT COUNT(*) FROM articles WHERE project_id=?", (p["id"],)).fetchone()[0]
                doi_count = c.execute("SELECT COUNT(*) FROM articles WHERE project_id=? AND doi IS NOT NULL AND trim(doi)!=''", (p["id"],)).fetchone()[0]
                pdf_count = c.execute("SELECT COUNT(*) FROM articles WHERE project_id=? AND pdf_path IS NOT NULL", (p["id"],)).fetchone()[0]
            screening=screening_summary(p["id"])
            result = {"identified_in_searches": screening.get("total",0)+screening.get("duplicates",0), "unique_records":screening.get("total",0), "duplicates_removed":screening.get("duplicates",0), "screened":screening.get("included",0)+screening.get("excluded",0), "currently_included": screening.get("included",total), "excluded":screening.get("excluded",0), "awaiting_screening":screening.get("awaiting",0), "with_doi": doi_count, "fulltext_pdf": pdf_count, "warning": "Les résultats historiques ne sont comptabilisés qu'à partir du moment où cette version enregistre les recherches et décisions. Les résultats antérieurs ne peuvent pas être reconstruits."}
        elif kind == "trends":
            years = {}; author_counts = {}; venues = {}
            for a in arts:
                year = str(a.get("year") or "Non renseigné")[:4]; years[year] = years.get(year, 0) + 1
                venue=(a.get("journal") or "Non renseigné").strip(); venues[venue]=venues.get(venue,0)+1
                for author in (a.get("authors") or "").split(",")[:8]:
                    author = author.strip()
                    if author: author_counts[author] = author_counts.get(author, 0) + 1
            top_cited=sorted([{"title":a.get("title"),"year":a.get("year"),"citations":int(a.get("citations") or 0),"doi":a.get("doi")} for a in arts],key=lambda x:-x["citations"])[:15]
            result = {"years": sorted([{"year":k,"count":v} for k,v in years.items()], key=lambda x:x["year"]), "authors": sorted([{"author":k,"count":v} for k,v in author_counts.items()], key=lambda x:-x["count"])[:20], "venues":sorted([{"venue":k,"count":v} for k,v in venues.items()],key=lambda x:-x["count"])[:15],"top_cited":top_cited,"total":len(arts)}
        elif kind in ("state_of_art", "comparison", "quality_assessment", "research_proposals"):
            instructions = {
                "state_of_art": "Rédige un état de l'art scientifique complet, critique, organisé par thèmes et chronologie",
                "comparison": "Construis une comparaison transversale détaillée des articles",
                "quality_assessment": "Réalise une évaluation critique de la qualité méthodologique article par article. N'attribue pas de score chiffré sans critère explicite ; indique les informations absentes",
                "research_proposals": "Génère au moins 3 propositions de recherche distinctes et réellement exploitables, uniquement à partir des lacunes étayées par le corpus. Pour CHAQUE proposition, fournis obligatoirement : (1) titre scientifique précis ; (2) contexte et problème scientifique ; (3) gap identifié avec les articles/preuves du corpus ; (4) question de recherche ; (5) hypothèse falsifiable ; (6) objectifs ; (7) contribution originale attendue et différence avec les travaux existants ; (8) méthodologie détaillée étape par étape ; (9) architectures/modèles et baselines à comparer ; (10) datasets nécessaires avec liens uniquement s'ils sont connus, sinon indique à rechercher/constituer ; (11) protocole expérimental, séparation des données et validation ; (12) métriques adaptées et justification ; (13) résultats attendus formulés comme hypothèses, jamais comme faits ; (14) risques, limites, biais et aspects éthiques ; (15) faisabilité, ressources et calendrier indicatif ; (16) références du corpus qui motivent la proposition. Termine par une matrice comparative des propositions selon originalité, faisabilité, données disponibles, difficulté et risques. Ne prétends jamais qu'une idée est absolument inédite sans recherche de nouveauté dédiée ; signale les éléments à vérifier."
            }
            instruction = instructions[kind]
            if knowledge_summary:
                instruction += "\n\nMÉMOIRE HIÉRARCHIQUE DE TOUT LE CORPUS (construite à partir de chaque article) :\n" + knowledge_summary[:18000]
            else:
                instruction += "\n\nNOTE DE COUVERTURE : aucune mémoire globale n'a encore été construite. Les passages fournis sont récupérés dans l'ensemble du corpus; ne généralise pas au-delà des preuves disponibles."
            result = get_ai(S).longform_task(instruction, payload)
        else:
            result = run_workflow(get_ai(S), kind, payload)
        update_article_analysis(S.user["id"], p["id"], kind, result)
        self._json({"result": result})

    def post_screening_decision(self, S, q):
        d=self._body(); p=own_project(S,d.get("pid"))
        if not p: raise Err("Projet invalide.")
        status=d.get("status")
        if status not in ("included","excluded","identified"): raise Err("Décision invalide.")
        article=d.get("article") or {}
        if not article.get("title") and not article.get("doi"): raise Err("Article invalide.")
        set_screening_status(S.user["id"],p["id"],article,status,(d.get("reason") or "")[:1000])
        self._json({"ok":True,"status":status})

    def get_prisma(self, S, q):
        p = own_project(S, q.get("pid"))
        if not p: raise Err("Projet invalide.")
        arts = list_articles(p["id"])
        with conn() as c:
            total = c.execute("SELECT COUNT(*) FROM articles WHERE project_id=?", (p["id"],)).fetchone()[0]
            with_doi = c.execute("SELECT COUNT(*) FROM articles WHERE project_id=? AND doi IS NOT NULL AND trim(doi)!=''", (p["id"],)).fetchone()[0]
            with_pdf = c.execute("SELECT COUNT(*) FROM articles WHERE project_id=? AND pdf_path IS NOT NULL", (p["id"],)).fetchone()[0]
        self._json({"identified_in_current_corpus": total, "included_currently": total, "with_doi": with_doi, "with_fulltext_pdf": with_pdf, "duplicates_removed": "non traçé historiquement", "excluded": "non traçé historiquement", "warning": "Ce tableau décrit l'état actuel du corpus. Pour un diagramme PRISMA 2020 complet, les nombres d'identification, doublons et exclusions doivent être enregistrés au moment du screening."})

    def get_trends(self, S, q):
        p = own_project(S, q.get("pid"))
        if not p: raise Err("Projet invalide.")
        arts = list_articles(p["id"]); years = {}; authors = {}; methods = {}
        for a in arts:
            y=str(a.get("year") or "Non renseigné")[:4]; years[y]=years.get(y,0)+1
            for author in (a.get("authors") or "").split(",")[:8]:
                author=author.strip()
                if author: authors[author]=authors.get(author,0)+1
        self._json({"years": sorted([{"year":k,"count":v} for k,v in years.items()], key=lambda x:x["year"]), "authors": sorted([{"author":k,"count":v} for k,v in authors.items()],key=lambda x:-x["count"])[:20], "articles":len(arts)})

    def get_chat(self, S, q):
        p = own_project(S, q.get("pid"))
        if not p:
            raise Err("Projet invalide.")
        h = get_chat_history(S.user["id"], p["id"])
        self._json({"history": [{"role": m["role"], "content": m["content"]} for m in h]})

    def post_chat(self, S, q):
        d = self._body()
        p = own_project(S, d.get("pid"))
        prompt = (d.get("prompt") or "").strip()
        if not p or not prompt:
            raise Err("Requête invalide.")
        uid, pid = S.user["id"], p["id"]
        arts = list_articles(pid)
        if not arts: raise Err("Le corpus est vide. Ajoutez des articles avant de poser une question.")
        knowledge_summary, knowledge_created, _ = corpus_knowledge_context(pid, arts)
        evidence = retrieve_corpus_evidence(S, arts, prompt, top_k=8)
        if not evidence:
            evidence = [compact_article(a, 1600, 1200) for a in arts[:10]]
        history = get_chat_history(uid, pid)
        hist = [{"role": m["role"], "content": m["content"]} for m in history[-8:]]
        save_chat(uid, pid, "user", prompt)
        instruction = (
            "Réponds à la question de l'utilisateur comme un assistant de recherche scientifique senior. "
            "Le périmètre est TOUT le corpus du projet : " + str(len(arts)) + " articles. "
            "Les passages ci-joints ont été récupérés dans l'ensemble des articles, pas seulement dans les premiers enregistrements. "
            "Utilise la mémoire hiérarchique du corpus pour les tendances globales, et les extraits comme preuves primaires. "
            "Cite les articles par titre, année et DOI quand disponibles. Pour chaque preuve, indique si elle vient du texte intégral extrait ou de l'abstract. "
            "Ne prétends pas qu'un article a été lu intégralement si seul son abstract est disponible. "
            "Sépare faits, interprétations et hypothèses; indique les désaccords et les limites. "
            "Si les preuves sont insuffisantes, dis-le et propose les termes à rechercher. "
            "Question : " + prompt + "\n\nHistorique récent : " + json.dumps(hist, ensure_ascii=False) +
            ("\n\nMémoire globale du corpus (créée le " + str(knowledge_created) + ") :\n" + knowledge_summary[:17000] if knowledge_summary else "\n\nAucune mémoire hiérarchique n'a encore été construite; fonde-toi sur les extraits retrouvés et signale cette limite.")
        )
        service = get_ai(S)
        if service.provider == "local":
            answer = service.chat(prompt, evidence, hist) + "\n\n*Mode local : extraits retrouvés dans le corpus, sans synthèse générative.*"
        else:
            answer = service.longform_task(instruction, {"articles": evidence, "corpus_article_count": len(arts)})
        save_chat(uid, pid, "assistant", answer)
        self._json({"answer": answer, "evidence_count": len(evidence), "corpus_count": len(arts),
                    "knowledge_ready": bool(knowledge_summary)})

    def post_idea_test(self, S, q):
        d = self._body(); p = own_project(S, d.get("pid")); idea = (d.get("idea") or "").strip()
        if not p or len(idea) < 20: raise Err("Décrivez votre idée en au moins 20 caractères.")
        arts = list_articles(p["id"]); summary, created, _ = corpus_knowledge_context(p["id"], arts)
        if not summary: raise Err("Construisez d'abord la mémoire globale du corpus depuis le tableau de bord : le test d'idée doit comparer votre proposition à tous les articles, pas seulement aux premiers résultats.")
        if get_ai(S).provider == "local": raise Err("Le test d'idée nécessite un moteur génératif actif (Qwen/Ollama, Gemini ou autre fournisseur déjà configuré).")
        evidence = retrieve_corpus_evidence(S, arts, idea, top_k=8)
        instruction = (
            "Évalue cette idée de recherche de manière critique, sans flatter l'utilisateur ni promettre une nouveauté absolue. "
            "Fournis : reformulation scientifique; composants de l'idée; travaux les plus proches; tableau de similarité qualitative; "
            "ce qui existe déjà; ce qui semble distinct; risques de redécouverte; lacunes étayées; données et méthodes nécessaires; "
            "tests de nouveauté supplémentaires à mener; verdict prudent (déjà largement étudié / extension possible / gap plausible / preuves insuffisantes). "
            "Pour chaque affirmation, cite titre/année/DOI et niveau de preuve (texte intégral ou abstract). "
            "Si aucun article proche n'est retrouvé, ne conclus pas que l'idée est nouvelle : diagnostique vocabulaire, couverture, combinaison ou manque de preuves. "
            "IDÉE À TESTER : " + idea +
            ("\n\nMÉMOIRE DE TOUT LE CORPUS :\n" + summary[:16000] if summary else "\n\nAucune mémoire globale pré-calculée; les passages fournis ont été recherchés dans tous les articles du corpus.")
        )
        result = get_ai(S).longform_task(instruction, {"articles": evidence or [compact_article(a, 1200, 1000) for a in arts[:8]], "corpus_article_count": len(arts)})
        update_article_analysis(S.user["id"], p["id"], "idea_test", {"idea": idea, "result": result})
        self._json({"result": result, "matched_evidence": len(evidence), "corpus_count": len(arts), "knowledge_ready": bool(summary)})

    def post_idea_generate(self, S, q):
        d = self._body(); p = own_project(S, d.get("pid"))
        if not p: raise Err("Projet invalide.")
        arts = list_articles(p["id"]); summary, created, _ = corpus_knowledge_context(p["id"], arts)
        if not summary: raise Err("Construisez d'abord la mémoire globale du corpus depuis le tableau de bord pour générer des idées réellement fondées sur tous les articles.")
        if get_ai(S).provider == "local": raise Err("La génération d'idées nécessite un moteur génératif actif (Qwen/Ollama, Gemini ou autre fournisseur déjà configuré).")
        focus = (d.get("focus") or "proposer des idées originales et faisables à partir des gaps du corpus").strip()
        evidence = retrieve_corpus_evidence(S, arts, "limitations future work open research questions unresolved gaps dataset generalization", top_k=8)
        instruction = (
            "À partir des lacunes réellement documentées dans le corpus, génère 5 idées de recherche distinctes, précises et faisables. "
            "Pour chacune : titre; problème; preuves et articles qui révèlent le gap; question; hypothèse falsifiable; "
            "contribution originale potentielle et différence par rapport aux travaux proches; méthode détaillée; architectures et baselines; "
            "datasets existants à rechercher ou données à constituer; protocole expérimental; métriques; risques/biais/éthique; faisabilité; "
            "plan de travail; recherches de nouveauté supplémentaires. Classe les idées selon originalité potentielle, faisabilité et solidité des preuves. "
            "Ne présente jamais l'originalité comme prouvée. Distingue gap explicite des auteurs et gap inféré par comparaison. "
            "FOCUS : " + focus +
            ("\n\nMÉMOIRE GLOBALE DE TOUT LE CORPUS :\n" + summary[:16000] if summary else "\n\nPas de mémoire globale pré-calculée : utiliser les extraits récupérés sur l'ensemble du corpus et signaler la couverture.")
        )
        result = get_ai(S).longform_task(instruction, {"articles": evidence or [compact_article(a, 1200, 1000) for a in arts[:8]], "corpus_article_count": len(arts)})
        update_article_analysis(S.user["id"], p["id"], "idea_generate", {"focus": focus, "result": result})
        self._json({"result": result, "evidence_count": len(evidence), "corpus_count": len(arts), "knowledge_ready": bool(summary)})

    # ---------- exports
    def get_export(self, S, q):
        p = own_project(S, q.get("pid"))
        if not p:
            raise Err("Projet invalide.")
        arts = list_articles(p["id"])
        with conn() as c:
            analysis_rows = c.execute("SELECT kind,result_json,created_at FROM analyses WHERE project_id=? ORDER BY id DESC", (p["id"],)).fetchall()
        latest_analyses = {}
        for row in analysis_rows:
            if row["kind"] not in latest_analyses:
                try: latest_analyses[row["kind"]] = json.loads(row["result_json"])
                except Exception: pass
        fmt = q.get("fmt")
        dl = q.get("dl") == "1"
        if fmt == "md":
            body, ct, fn = make_markdown(p["name"], arts), "text/markdown; charset=utf-8", "revue_litterature.md"
        elif fmt == "bib":
            body, ct, fn = make_bibtex(arts), "application/x-bibtex; charset=utf-8", "references.bib"
        elif fmt == "pdf":
            body, ct, fn = make_pdf(p["name"], arts, latest_analyses), "application/pdf", "rapport_revue.pdf"
        elif fmt == "pdf_bibliographic":
            body, ct, fn = make_bibliographic_pdf(p["name"], arts), "application/pdf", "rapport_bibliographique.pdf"
        elif fmt == "pdf_scientific":
            body, ct, fn = make_scientific_pdf(p["name"], arts, latest_analyses), "application/pdf", "rapport_scientifique_complet.pdf"
        elif fmt == "ris":
            body, ct, fn = make_ris(arts), "application/x-research-info-systems; charset=utf-8", "references.ris"
        elif fmt == "tex":
            body, ct, fn = make_latex(p["name"], arts), "application/x-tex; charset=utf-8", "revue_litterature.tex"
        else:
            raise Err("Format inconnu.")
        self._send(200, body, ct, {"Content-Disposition": f'{"attachment" if dl else "inline"}; filename="{fn}"'} if dl else None)


def free_port(start):
    for port in range(start, start + 30):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start


def main():
    init_db()
    port = free_port(int(os.getenv("LITREVIEW_PORT", "8501")))
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    url = f"http://localhost:{port}"
    print(f"\n  📚 LitReview AI démarré : {url}\n  (Ctrl+C pour arrêter)\n")
    if os.getenv("LITREVIEW_NO_BROWSER") != "1":
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt.")
    finally:
    
        srv.server_close()


if __name__ == "__main__":
    main()