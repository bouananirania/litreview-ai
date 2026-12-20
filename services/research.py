from concurrent.futures import ThreadPoolExecutor, as_completed
import os, re, html, math, time, datetime, logging
import requests, xml.etree.ElementTree as ET
from dotenv import load_dotenv
load_dotenv()

HEADERS = {"User-Agent": "LitReviewAI/1.0 (academic literature review tool; mailto:contact@example.com)"}
THIS_YEAR = datetime.date.today().year
log = logging.getLogger("litreview.research")


class SourceError(Exception):
    """Erreur remontée par une source (au lieu d'être avalée en silence),
    pour que l'interface puisse expliquer à l'utilisateur ce qui s'est passé."""
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def _http_problem(source, exc):
    """Traduit une exception réseau/HTTP en message compréhensible par un humain."""
    if isinstance(exc, requests.exceptions.Timeout):
        return SourceError(f"{source} : délai dépassé (le service n'a pas répondu à temps).")
    if isinstance(exc, requests.exceptions.ConnectionError):
        return SourceError(f"{source} : connexion impossible (réseau indisponible ou service hors ligne).")
    if isinstance(exc, requests.exceptions.HTTPError):
        code = exc.response.status_code if exc.response is not None else None
        if code == 429:
            retry = exc.response.headers.get("Retry-After") if exc.response is not None else None
            hint = f" Réessayez dans {retry}s." if retry else " Réessayez dans quelques minutes, ou ajoutez une clé API dans .env pour un quota dédié."
            return SourceError(f"{source} : trop de requêtes (quota public dépassé).{hint}", code)
        if code in (401, 403):
            return SourceError(f"{source} : clé API manquante, invalide ou refusée (code {code}).", code)
        if code and 500 <= code < 600:
            return SourceError(f"{source} : service temporairement indisponible (code {code}).", code)
        return SourceError(f"{source} : erreur HTTP {code}.", code)
    return SourceError(f"{source} : {type(exc).__name__} — {str(exc)[:160]}")


# ---------------------------------------------------------------- OpenAlex
def _authors(items):
    return ", ".join([x.get("author", {}).get("display_name", "") for x in items[:8] if x.get("author", {}).get("display_name")])

def search_openalex(query, limit=15, year_min=None):
    try:
        params = {"search": query, "per-page": limit}
        if year_min:
            params["filter"] = f"from_publication_date:{int(year_min)}-01-01"
        r = requests.get("https://api.openalex.org/works", params=params, headers=HEADERS, timeout=25)
        r.raise_for_status()
        out = []
        for x in r.json().get("results", []):
            inv = x.get("abstract_inverted_index") or {}
            words = [""] * (max((max(v) for v in inv.values() if v), default=-1) + 1)
            for w, positions in inv.items():
                for p in positions:
                    words[p] = w
            loc = x.get("primary_location") or {}
            out.append({
                "title": x.get("title"),
                "authors": _authors(x.get("authorships", [])),
                "year": x.get("publication_year"),
                "doi": (x.get("doi") or "").replace("https://doi.org/", ""),
                "abstract": " ".join(words).strip(),
                "url": loc.get("landing_page_url"),
                "pdf_url": (x.get("open_access") or {}).get("oa_url"),
                "journal": ((loc.get("source") or {}).get("display_name")),
                "citations": x.get("cited_by_count"),
                "source": "OpenAlex",
            })
        return out
    except Exception as e:
        log.warning("OpenAlex a échoué pour %r : %s", query, e)
        raise _http_problem("OpenAlex", e) from e


# ---------------------------------------------------------------- Crossref
def search_crossref(query, limit=15, year_min=None):
    try:
        params = {"query": query, "rows": limit}
        if year_min:
            params["filter"] = f"from-pub-date:{int(year_min)}"
        r = requests.get("https://api.crossref.org/works", params=params, headers=HEADERS, timeout=25)
        r.raise_for_status()
        out = []
        for x in r.json()["message"]["items"]:
            title = (x.get("title") or [""])[0]
            authors = ", ".join(" ".join(filter(None, [a.get("given"), a.get("family")])) for a in x.get("author", [])[:8])
            dp = (x.get("issued") or x.get("published") or {}).get("date-parts") or [[None]]
            out.append({
                "title": title, "authors": authors, "year": dp[0][0] or "",
                "doi": x.get("DOI"),
                "abstract": re.sub("<[^>]+>", "", html.unescape(x.get("abstract", "")))[:4000],
                "url": x.get("URL"),
                "journal": (x.get("container-title") or [""])[0],
                "publisher": x.get("publisher"),
                "citations": x.get("is-referenced-by-count"),
                "source": "Crossref",
            })
        return out
    except Exception as e:
        log.warning("Crossref a échoué pour %r : %s", query, e)
        raise _http_problem("Crossref", e) from e


# ---------------------------------------------------------------- arXiv
def search_arxiv(query, limit=15, year_min=None):
    try:
        r = requests.get("https://export.arxiv.org/api/query",
                         params={"search_query": f"all:{query}", "start": 0, "max_results": limit,
                                 "sortBy": "relevance", "sortOrder": "descending"},
                         headers=HEADERS, timeout=30)
        r.raise_for_status()
        ns = {"a": "http://www.w3.org/2005/Atom"}
        root = ET.fromstring(r.text)
        out = []
        for e in root.findall("a:entry", ns):
            year = e.findtext("a:published", default="", namespaces=ns)[:4]
            if year_min and year.isdigit() and int(year) < int(year_min):
                continue
            out.append({
                "title": " ".join(e.findtext("a:title", default="", namespaces=ns).split()),
                "authors": ", ".join(x.text for x in e.findall("a:author/a:name", ns)),
                "year": year, "doi": None,
                "abstract": " ".join(e.findtext("a:summary", default="", namespaces=ns).split()),
                "url": e.findtext("a:id", default="", namespaces=ns),
                "pdf_url": (e.findtext("a:id", default="", namespaces=ns) or "").replace("/abs/", "/pdf/"),
                "source": "arXiv",
            })
        return out
    except Exception as e:
        log.warning("arXiv a échoué pour %r : %s", query, e)
        raise _http_problem("arXiv", e) from e


# ---------------------------------------------------------------- Semantic Scholar
def search_semantic_scholar(query, limit=15, year_min=None):
    """Utilise SEMANTIC_SCHOLAR_API_KEY (fichier .env) si disponible.

    Le pool non authentifié de l'API Semantic Scholar est partagé par TOUS les
    utilisateurs non authentifiés dans le monde et se fait régulièrement
    rate-limiter (HTTP 429) — c'est la cause la plus fréquente d'un résultat
    vide quand cette source est interrogée seule : sans clé, environ 1
    requête/seconde est autorisée pour l'ensemble des appelants. On respecte
    ici l'en-tête Retry-After, on augmente le nombre de tentatives avec un
    backoff exponentiel, et surtout on NE RENVOIE PLUS silencieusement une
    liste vide : l'erreur réelle remonte jusqu'à l'interface.
    """
    key = os.getenv("SEMANTIC_SCHOLAR_API_KEY")
    headers = dict(HEADERS)
    if key:
        headers["x-api-key"] = key
    params = {"query": query, "limit": min(limit, 100),
              "fields": "title,authors,year,abstract,externalIds,url,openAccessPdf,citationCount,venue,publicationDate"}
    if year_min:
        params["year"] = f"{int(year_min)}-"
    last_exc = None
    attempts = 5 if key else 3   # avec une clé, on peut se permettre d'insister un peu plus
    for attempt in range(attempts):
        try:
            r = requests.get("https://api.semanticscholar.org/graph/v1/paper/search",
                             params=params, headers=headers, timeout=30)
            if r.status_code == 429:
                if attempt == attempts - 1:
                    r.raise_for_status()  # dernière tentative : on laisse l'erreur 429 remonter telle quelle
                wait = r.headers.get("Retry-After")
                time.sleep(float(wait) if wait else min(20, 1.5 * (2 ** attempt)))
                continue
            r.raise_for_status()
            out = []
            for x in r.json().get("data", []):
                ext = x.get("externalIds") or {}
                out.append({
                    "title": x.get("title"),
                    "authors": ", ".join(a.get("name", "") for a in (x.get("authors") or [])[:8]),
                    "year": x.get("year"),
                    "doi": ext.get("DOI"),
                    "abstract": x.get("abstract") or "",
                    "url": x.get("url"),
                    "pdf_url": (x.get("openAccessPdf") or {}).get("url"),
                    "journal": x.get("venue"),
                    "citations": x.get("citationCount"),
                    "source": "Semantic Scholar",
                })
            return out
        except requests.exceptions.HTTPError as e:
            last_exc = e
            break
        except Exception as e:
            last_exc = e
            time.sleep(1)
    log.warning("Semantic Scholar a échoué pour %r : %s", query, last_exc)
    raise _http_problem("Semantic Scholar", last_exc)




# ---------------------------------------------------------------- PubMed (NCBI E-utilities, accès public sans clé pour usage modéré)
def search_pubmed(query, limit=15, year_min=None):
    try:
        params={"db":"pubmed","term":query,"retmax":min(limit,100),"retmode":"json","sort":"relevance"}
        if year_min: params["mindate"]=f"{int(year_min)}/01/01"; params["datetype"]="pdat"
        r=requests.get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",params=params,headers=HEADERS,timeout=25)
        r.raise_for_status()
        ids=(r.json().get("esearchresult") or {}).get("idlist") or []
        if not ids: return []
        f=requests.get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
                       params={"db":"pubmed","id":",".join(ids),"retmode":"xml"},
                       headers=HEADERS,timeout=30)
        f.raise_for_status()
        root=ET.fromstring(f.text); out=[]
        for article in root.findall(".//PubmedArticle"):
            title=" ".join("".join(article.find(".//ArticleTitle").itertext()).split()) if article.find(".//ArticleTitle") is not None else ""
            abstract=" ".join(" ".join("".join(x.itertext()).split()) for x in article.findall(".//Abstract/AbstractText"))
            authors=[]
            for au in article.findall(".//AuthorList/Author")[:8]:
                name=" ".join(filter(None,[au.findtext("ForeName"),au.findtext("LastName")]))
                if name: authors.append(name)
            year=article.findtext(".//PubDate/Year") or article.findtext(".//PubDate/MedlineDate") or ""
            year=str(year)[:4]
            doi=""
            for aid in article.findall(".//ArticleId"):
                if aid.attrib.get("IdType")=="doi": doi=aid.text or ""; break
            pmid=article.findtext(".//PMID")
            journal=article.findtext(".//Journal/Title") or ""
            out.append({"title":title,"authors":", ".join(authors),"year":year,"doi":doi or None,
                        "abstract":abstract[:5000],"url":f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
                        "journal":journal,"source":"PubMed"})
        return out
    except Exception as e:
        log.warning("PubMed a échoué pour %r : %s",query,e)
        raise _http_problem("PubMed",e) from e


# ---------------------------------------------------------------- Europe PMC (API REST publique)
def search_europe_pmc(query, limit=15, year_min=None):
    try:
        q=f"({query})"
        if year_min: q += f" AND FIRST_PDATE:[{int(year_min)}-01-01 TO 9999-12-31]"
        r=requests.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                       params={"query":q,"format":"json","pageSize":min(limit,100),"resultType":"core"},
                       headers=HEADERS,timeout=30)
        r.raise_for_status(); out=[]
        for x in (r.json().get("resultList") or {}).get("result",[]):
            pmcid=x.get("pmcid"); pmid=x.get("pmid")
            url=(f"https://europepmc.org/articles/{pmcid}" if pmcid else
                 (f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else x.get("doi") and "https://doi.org/"+x["doi"]))
            out.append({"title":x.get("title"),"authors":x.get("authorString") or "",
                        "year":(x.get("firstPublicationDate") or "")[:4],"doi":x.get("doi"),
                        "abstract":x.get("abstractText") or "","url":url or "",
                        "pdf_url":(f"https://europepmc.org/articles/{pmcid}?pdf=render" if pmcid else None),
                        "journal":x.get("journalTitle") or "","citations":x.get("citedByCount"),
                        "source":"Europe PMC"})
        return out
    except Exception as e:
        log.warning("Europe PMC a échoué pour %r : %s",query,e)
        raise _http_problem("Europe PMC",e) from e


# ---------------------------------------------------------------- HAL (archives ouvertes françaises, API publique)
def search_hal(query, limit=15, year_min=None):
    try:
        params={"q":query,"wt":"json","rows":min(limit,100),
                "fl":"title_s,authFullName_s,producedDateY_i,doiId_s,abstract_s,uri_s,journalTitle_s"}
        if year_min: params["fq"]=f"producedDateY_i:[{int(year_min)} TO *]"
        r=requests.get("https://api.archives-ouvertes.fr/search/",params=params,headers=HEADERS,timeout=30)
        r.raise_for_status(); out=[]
        for x in (r.json().get("response") or {}).get("docs",[]):
            title=x.get("title_s") or ""
            if isinstance(title,list): title=title[0] if title else ""
            abstract=x.get("abstract_s") or ""
            if isinstance(abstract,list): abstract=" ".join(abstract)
            authors=x.get("authFullName_s") or []
            if not isinstance(authors,list): authors=[authors]
            doi=x.get("doiId_s") or ""
            if isinstance(doi,list): doi=doi[0] if doi else ""
            uri=x.get("uri_s") or ""
            if isinstance(uri,list): uri=uri[0] if uri else ""
            journal=x.get("journalTitle_s") or ""
            if isinstance(journal,list): journal=journal[0] if journal else ""
            out.append({"title":title,"authors":", ".join(authors[:8]),
                        "year":x.get("producedDateY_i") or "","doi":doi or None,
                        "abstract":abstract[:5000],"url":uri,"journal":journal,"source":"HAL"})
        return out
    except Exception as e:
        log.warning("HAL a échoué pour %r : %s",query,e)
        raise _http_problem("HAL",e) from e




# ---------------------------------------------------------------- DOAJ (API publique des revues en accès ouvert)
def search_doaj(query, limit=15, year_min=None):
    try:
        r=requests.get("https://doaj.org/api/search/articles/"+requests.utils.quote(query,safe=""),
                       params={"page":1,"pageSize":min(limit,100)},headers=HEADERS,timeout=30)
        r.raise_for_status(); out=[]
        for hit in (r.json().get("results") or []):
            b=hit.get("bibjson") or {}
            year=str(b.get("year") or "")
            if year_min and year.isdigit() and int(year)<int(year_min): continue
            authors=", ".join(a.get("name","") for a in (b.get("author") or [])[:8] if a.get("name"))
            doi=next((i.get("id") for i in (b.get("identifier") or []) if i.get("type")=="doi"),None)
            links=b.get("link") or []
            url=next((x.get("url") for x in links if x.get("type") in ("fulltext","full text")),None)
            if not url: url=next((x.get("url") for x in links if x.get("url")),None)
            journal=(b.get("journal") or {}).get("title") or ""
            out.append({"title":b.get("title"),"authors":authors,"year":year,"doi":doi,
                        "abstract":b.get("abstract") or "","url":url or (("https://doi.org/"+doi) if doi else ""),
                        "journal":journal,"source":"DOAJ"})
        return out
    except Exception as e:
        log.warning("DOAJ a échoué pour %r : %s",query,e)
        raise _http_problem("DOAJ",e) from e


# ---------------------------------------------------------------- Fusion + classement
_STOP = set("the of and for in on a an to with using use de la le les des du et en pour par sur un une dans".split())

def _tokens(text):
    return [t for t in re.findall(r"[a-zà-ÿ0-9]+", (text or "").lower()) if len(t) > 2 and t not in _STOP]

def _norm_title(t):
    return re.sub(r"\W+", "", (t or "").lower())

def merge_results(lists):
    """Déduplique (DOI ou titre normalisé) en fusionnant les champs manquants ; garde la trace des sources."""
    merged = {}
    for items in lists:
        for rank, x in enumerate(items):
            if not x.get("title"):
                continue
            key = (x.get("doi") or "").lower().strip() or _norm_title(x["title"])
            if key not in merged:
                y = dict(x); y["_ranks"] = [rank]; y["_sources"] = [x["source"]]
                merged[key] = y
            else:
                y = merged[key]
                y["_ranks"].append(rank); y["_sources"].append(x["source"])
                for k, v in x.items():
                    if k not in ("source",) and not y.get(k) and v:
                        y[k] = v
                if (x.get("citations") or 0) > (y.get("citations") or 0):
                    y["citations"] = x["citations"]
    return list(merged.values())

def rank_results(query, items, recency_weight=0.25, abstract_query="", ranking_mode="balanced"):
    """Classement configurable : relevance, influence ou balanced.
    Les indicateurs de revue/auteur ne sont pas inventés : la disponibilité des
    métadonnées de revue sert uniquement de signal de complétude, pas de prestige.
    """
    q = set(_tokens(query)) | set(_tokens(abstract_query))
    title_query = set(_tokens(query))
    mode = ranking_mode if ranking_mode in ("relevance", "influence", "balanced") else "balanced"
    scored = []
    for x in items:
        title_t, abs_t = set(_tokens(x.get("title"))), set(_tokens(x.get("abstract")))
        text_rel = 0.0
        if q:
            title_rel = (len(title_query & title_t) / max(1, len(title_query))) if title_query else 0.0
            all_rel = (2 * len(q & title_t) + len(q & abs_t)) / (2 * len(q))
            text_rel = min(1.0, 0.55 * title_rel + 0.45 * all_rel) if title_query else min(1.0, all_rel)
        rrf = sum(1.0 / (10 + r) for r in x.get("_ranks", [0])) / 0.1
        try:
            age = max(0, THIS_YEAR - int(x.get("year")))
        except (TypeError, ValueError):
            age = 10
        recency = math.exp(-age / 4.0)
        cites = min(1.0, math.log1p(max(0, int(x.get("citations") or 0))) / math.log1p(500))
        source_score = min(rrf, 1.0)
        venue_metadata = 1.0 if (x.get("journal") or x.get("venue")) else 0.0
        author_metadata = 1.0 if (x.get("authors") or "").strip() else 0.0
        x["relevance_score"] = round(text_rel, 4)
        x["citation_score"] = round(cites, 4)
        x["source_score"] = round(source_score, 4)
        x["recency_score"] = round(recency, 4)
        x["venue_metadata_score"] = round(venue_metadata, 4)
        x["author_metadata_score"] = round(author_metadata, 4)
        if mode == "relevance":
            score = 0.82 * text_rel + 0.18 * source_score
        elif mode == "influence":
            # Citations are the only cross-source influence measure consistently available.
            # Venue/author presence is metadata completeness, not a quality/prestige score.
            score = 0.48 * text_rel + 0.34 * cites + 0.10 * source_score + 0.04 * venue_metadata + 0.04 * author_metadata
        else:
            rw = max(0.0, min(1.0, float(recency_weight)))
            recency_component = 0.02 + 0.18 * rw
            relevance_component = 0.68 - recency_component
            score = relevance_component * text_rel + 0.20 * cites + 0.12 * source_score + recency_component * recency
        x["score"] = round(score, 4)
        x["ranking_mode"] = mode
        scored.append(x)
    return sorted(scored, key=lambda z: z["score"], reverse=True)

def diversify_balanced(items):
    """Réordonne le mode équilibré pour éviter que les méthodes identiques dominent."""
    if len(items) < 3:
        return items
    groups = {
        "transformer": ("transformer", "attention", "bert", "vit"),
        "cnn": ("cnn", "convolution", "resnet", "unet"),
        "classical_ml": ("svm", "random forest", "xgboost", "knn", "decision tree"),
        "graph": ("graph neural", "gnn", "graph convolution"),
        "reinforcement": ("reinforcement learning", "q-learning", "policy gradient"),
        "multimodal": ("multimodal", "multi-modal", "fusion", "cross-modal"),
        "federated": ("federated", "distributed learning"),
        "other": ()
    }
    def signature(a):
        text=((a.get("title") or "")+" "+(a.get("abstract") or "")).lower()
        for key, terms in groups.items():
            if terms and any(t in text for t in terms): return key
        return "other"
    remaining=list(items); chosen=[]; counts={}
    while remaining:
        best=None; best_score=-1e9
        for item in remaining:
            sig=signature(item); penalty=0.12*counts.get(sig,0)
            adjusted=float(item.get("score") or 0)-penalty
            if adjusted>best_score: best,best_score=item,adjusted
        remaining.remove(best); chosen.append(best)
        sig=signature(best); counts[sig]=counts.get(sig,0)+1
        best["diversity_adjusted_score"]=round(max(0.0,best_score),4)
        best["score"]=best["diversity_adjusted_score"]
    return chosen

def search_all(query, sources, limit=15, year_min=None, recency_weight=0.25, abstract_query="", search_query=None, ranking_mode="balanced"):
    """Interroge chaque source demandée indépendamment : l'échec d'une source
    n'empêche plus les autres de répondre, et chaque source rapporte son
    propre statut (ok / nombre de résultats / message d'erreur lisible) dans
    `status`, que l'interface peut afficher au lieu d'un silence suspect."""
    funcs = {"OpenAlex": search_openalex, "Semantic Scholar": search_semantic_scholar,
             "Crossref": search_crossref, "arXiv": search_arxiv,
             "PubMed": search_pubmed, "Europe PMC": search_europe_pmc, "HAL": search_hal, "DOAJ": search_doaj}
    lists = []
    status = {}
    def fetch(name):
        fn = funcs.get(name)
        if not fn: return name, [], {"ok": False, "count": 0, "error": "Source inconnue"}
        try:
            items = fn(search_query or query, limit, year_min)
            return name, items, {"ok": True, "count": len(items), "error": None}
        except SourceError as e:
            return name, [], {"ok": False, "count": 0, "error": str(e)}
        except Exception as e:
            return name, [], {"ok": False, "count": 0, "error": f"{name} : {type(e).__name__} — {str(e)[:160]}"}
    selected = [name for name in sources if name in funcs]
    with ThreadPoolExecutor(max_workers=max(1, min(7, len(selected)))) as pool:
        futures = [pool.submit(fetch, name) for name in selected]
        for future in as_completed(futures):
            name, items, st = future.result()
            status[name] = st
            if items: lists.append(items)
    ranked = rank_results(query, merge_results(lists), recency_weight, abstract_query, ranking_mode)
    return ranked[:max(1, int(limit))], status