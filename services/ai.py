import os, re, json, math, time, datetime
from collections import Counter, defaultdict

# Préférence IPv4 : reproduit le contournement réseau du script de test validé.
try:
    import socket
    import urllib3.util.connection as urllib3_cn
    def allowed_gai_family():
        return socket.AF_INET
    urllib3_cn.allowed_gai_family = allowed_gai_family
except Exception:
    pass
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

THIS_YEAR = datetime.date.today().year

SCHEMAS={
"axes":{"type":"object","properties":{"axes":{"type":"array","items":{"type":"object","properties":{"name":{"type":"string"},"description":{"type":"string"},"keywords_fr":{"type":"array","items":{"type":"string"}},"keywords_en":{"type":"array","items":{"type":"string"}},"pioneer_authors":{"type":"array","items":{"type":"string"}}},"required":["name","description","keywords_fr","keywords_en","pioneer_authors"]}}},"required":["axes"]},
"boolean_queries":{"type":"object","properties":{"queries":{"type":"array","items":{"type":"object","properties":{"label":{"type":"string"},"query":{"type":"string"},"purpose":{"type":"string"}},"required":["label","query","purpose"]}}},"required":["queries"]},
"triage":{"type":"object","properties":{"items":{"type":"array","items":{"type":"object","properties":{"title":{"type":"string"},"category":{"type":"string"},"reason":{"type":"string"}},"required":["title","category","reason"]}}},"required":["items"]},
"validation":{"type":"object","properties":{"selected_corpus":{"type":"array","items":{"type":"object","properties":{"title":{"type":"string"},"role":{"type":"string"},"category":{"type":"string"},"reason":{"type":"string"}},"required":["title","role","category","reason"]}},"balance_assessment":{"type":"string"},"blind_spots":{"type":"array","items":{"type":"string"}}},"required":["selected_corpus","balance_assessment","blind_spots"]},
"ingestion":{"type":"object","properties":{"papers":{"type":"array","items":{"type":"object","properties":{"title":{"type":"string"},"thesis":{"type":"string"},"family":{"type":"string"},"methodology":{"type":"string"},"evidence":{"type":"array","items":{"type":"string"}}},"required":["title","thesis","family","methodology","evidence"]}}},"required":["papers"]},
"contradictions":{"type":"object","properties":{"matrix":{"type":"array","items":{"type":"object","properties":{"claim_a":{"type":"string"},"source_a":{"type":"string"},"claim_b":{"type":"string"},"source_b":{"type":"string"},"nature":{"type":"string"},"evidence":{"type":"string"},"confidence":{"type":"string"}},"required":["claim_a","source_a","claim_b","source_b","nature","evidence","confidence"]}}},"required":["matrix"]},
"concepts":{"type":"object","properties":{"nodes":{"type":"array","items":{"type":"object","properties":{"id":{"type":"string"},"label":{"type":"string"},"period":{"type":"string"},"description":{"type":"string"}},"required":["id","label","period","description"]}},"edges":{"type":"array","items":{"type":"object","properties":{"source":{"type":"string"},"target":{"type":"string"},"label":{"type":"string"},"evidence":{"type":"string"}},"required":["source","target","label","evidence"]}}},"required":["nodes","edges"]},
"gaps":{"type":"object","properties":{"gaps":{"type":"array","items":{"type":"object","properties":{"question":{"type":"string"},"why_unresolved":{"type":"string"},"evidence":{"type":"string"},"methodology":{"type":"string"}},"required":["question","why_unresolved","evidence","methodology"]}}},"required":["gaps"]},
"ontology":{"type":"object","properties":{"central_claim":{"type":"string"},"pillars":{"type":"array","items":{"type":"string"}},"controversies":{"type":"array","items":{"type":"string"}},"boundary_questions":{"type":"array","items":{"type":"string"}},"starter_papers":{"type":"array","items":{"type":"string"}}},"required":["central_claim","pillars","controversies","boundary_questions","starter_papers"]},
"so_what":{"type":"object","properties":{"key_finding":{"type":"string"},"humility":{"type":"string"},"real_world_impact":{"type":"string"},"plain_language_explanation":{"type":"string"}},"required":["key_finding","humility","real_world_impact","plain_language_explanation"]}
}


# =====================================================================
#  MOTEUR LOCAL (sans aucune API) : TF-IDF, mots-clés, extraction de phrases
# =====================================================================
_STOP = set("""a about above after again all also am an and any are as at be because been before being below between both but by can could did do does doing down during each few for from further had has have having he her here hers him his how i if in into is it its itself just me more most my no nor not now of off on once only or other our ours out over own same she should so some such than that the their them then there these they this those through to too under until up very was we were what when where which while who whom why will with would you your paper study results result approach using use used based propose proposed present presents developed show shows shown novel new however thus therefore may one two three first et al via within without among across well many much
le la les un une des du de et en pour par sur dans avec sans sous entre vers chez est sont été être avoir ont au aux ce ces cet cette ses son sa leur leurs qui que quoi dont où ou mais donc or ni car ne pas plus moins très aussi comme si il elle ils elles nous vous je tu on se y article étude résultats approche utilisant basé propose proposé""".split())

_THESIS = ("we propose","we present","we show","we introduce","this paper","this study","this work","this article","we develop","we demonstrate","we find","we investigate","our results","results show","nous proposons","nous présentons","cet article","cette étude")
_METHODS = {
 "apprentissage profond": ["deep learning","neural network","cnn","lstm","transformer","convolutional"],
 "apprentissage par renforcement": ["reinforcement learning","drl","q-learning","policy gradient","dqn","ppo"],
 "apprentissage automatique": ["machine learning","random forest","svm","xgboost","classifier","support vector"],
 "revue / méta-analyse": ["systematic review","meta-analysis","prisma","scoping review","survey","literature review"],
 "simulation": ["simulation","simulated","monte carlo","ns-3","matlab"],
 "étude expérimentale": ["experiment","randomized","randomised","controlled trial","testbed","prototype"],
 "étude de cas / qualitative": ["case study","interview","qualitative","questionnaire"],
 "modélisation / optimisation": ["mathematical model","optimization","optimisation","analytical","theoretical","fuzzy"],
 "analyse statistique": ["regression","statistical","correlation","anova","dataset"],
}
_EVID = re.compile(r"\d+(?:[.,]\d+)?\s?%|outperform|accuracy|significant|p\s?<\s?0|improv|increas|reduc|\bf1\b|\bauc\b|precision|recall|latency|throughput", re.I)
_POS = ("improve","outperform","increase","effective","enhance","superior","better","benefit","higher","gain","amélior","augment","efficace","supérieur")
_NEG = ("fail","no significant","not significant","does not","do not","did not","cannot","decrease","limited","worse","not effective","degrade","lower","inferior","no improvement","no effect","insufficient","ne permet pas","pas d'amélioration","limité","moins")
_LIMIT = ("future work","future research","limitation","remains unclear","remain unclear","further research","further investigation","not yet","open question","open problem","remains a challenge","unexplored","lack of","few studies","travaux futurs","perspectives","reste à","manque de")
_IMPACT = ("application","deploy","clinical","industry","real-world","real world","practical","patients","healthcare","education","society","cost","energy","safety","déploiement","pratique","industrie")
_GLOSS = {"method":"méthode","methods":"méthodes","algorithm":"algorithme","framework":"cadre","model":"modèle","evaluation":"évaluation","benchmark":"référentiel d'évaluation","dataset":"jeu de données","application":"application","applications":"applications","survey":"état de l'art","review":"revue","learning":"apprentissage","network":"réseau","networks":"réseaux","prediction":"prédiction","detection":"détection","classification":"classification","optimization":"optimisation","performance":"performance","quality":"qualité","education":"éducation","energy":"énergie","wireless":"sans fil","deep":"profond","reinforcement":"renforcement","artificial":"artificiel","intelligence":"intelligence","challenge":"défi","challenges":"défis","limitation":"limite","limitations":"limites","ethics":"éthique","definition":"définition","concept":"concept","taxonomy":"taxonomie","architecture":"architecture","metrics":"métriques","recycling":"recyclage","solar":"solaire","antibiotic":"antibiotique","resistance":"résistance","clinical":"clinique","patient":"patient","patients":"patients","data":"données","system":"système","systems":"systèmes"}

def _stem(w):
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w

def _year(a):
    try: return int(str(a.get("year") or "")[:4])
    except ValueError: return None

def _cit(a):
    try: return int(a.get("citations") or 0)
    except (TypeError, ValueError): return 0

def _sentences(text):
    text = re.sub(r"\s+", " ", text or "").strip()
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý0-9])", text) if 40 <= len(s.strip()) <= 420]

def _toks(text):
    return [_stem(w) for w in re.findall(r"[a-zà-ÿ][a-zà-ÿ0-9\-]*", (text or "").lower()) if len(w) >= 3 and w not in _STOP]

def _cite(a):
    first = (a.get("authors") or "").split(",")[0].strip()
    bits = [x for x in (first, str(a.get("year") or "").strip()) if x]
    doi = f", DOI {a['doi']}" if a.get("doi") else ""
    return f"*{a.get('title') or 'Sans titre'}* ({', '.join(bits)}{doi})"

def _ref(a):
    return f"{a.get('title') or 'Sans titre'} ({a.get('year') or 'n.d.'})" + (f" — DOI {a['doi']}" if a.get("doi") else "")

def _polarity(s):
    s = s.lower()
    if any(k in s for k in ("no significant","not significant","no improvement","no effect","not effective")): return -1
    p = sum(k in s for k in _POS); n = sum(k in s for k in _NEG)
    return 1 if p > n else (-1 if n > p else 0)

class _Corpus:
    def __init__(self, items):
        self.items = items
        self.surface = defaultdict(Counter)
        self.tf = []
        for a in items:
            c = Counter()
            for _ in range(3): self._add(c, a.get("title") or "")
            self._add(c, a.get("abstract") or "")
            self._add(c, (a.get("text") or a.get("full_text") or "")[:6000])
            self.tf.append(c)
        self.N = len(items)
        self.df = Counter(); self.postings = defaultdict(set)
        for i, c in enumerate(self.tf):
            for t in c: self.df[t] += 1; self.postings[t].add(i)
    def _add(self, c, text):
        for seg in re.split(r"[.;:!?()\[\],\n]+", text.lower()):
            raw = re.findall(r"[a-zà-ÿ][a-zà-ÿ0-9\-]*", seg)
            ok = [(len(w) >= 3 and w not in _STOP) for w in raw]
            for i, w in enumerate(raw):
                if not ok[i]: continue
                u = _stem(w); c[u] += 1; self.surface[u][w] += 1
                if i + 1 < len(raw) and ok[i + 1]:
                    b = u + " " + _stem(raw[i + 1]); c[b] += 1; self.surface[b][w + " " + raw[i + 1]] += 1
    def idf(self, t): return math.log((self.N + 1) / (self.df.get(t, 0) + 1)) + 1
    def disp(self, t): return self.surface[t].most_common(1)[0][0] if self.surface.get(t) else t
    def keyphrases(self, k=20):
        min_df = 2 if self.N >= 4 else 1
        sc = [(t, self.df[t] * self.idf(t) * (1.3 if " " in t else 1.0)) for t in self.df if self.df[t] >= min_df and len(t) > 3]
        sc.sort(key=lambda x: -x[1])
        out = []
        for t, s in sc:
            if " " not in t and any(t in o.split() for o, _ in out if " " in o): continue
            out.append((t, s))
            if len(out) >= k: break
        return out
    @staticmethod
    def jac(a, b): return len(a & b) / len(a | b) if (a | b) else 0.0
    def cluster(self, k=5, n=40):
        terms = [t for t, _ in self.keyphrases(n)]
        if not terms: return []
        seeds = []
        for t in terms:
            if len(seeds) >= k: break
            if all(self.jac(self.postings[t], self.postings[s]) < 0.5 for s in seeds): seeds.append(t)
        cl = {s: [s] for s in seeds}
        for t in terms:
            if t in seeds: continue
            best = max(seeds, key=lambda s: self.jac(self.postings[t], self.postings[s]))
            if self.jac(self.postings[t], self.postings[best]) >= 0.2: cl[best].append(t)
        return [{"seed": s, "terms": cl[s], "docs": set(self.postings[s])} for s in seeds]
    def vec(self, i): return {t: c * self.idf(t) for t, c in self.tf[i].items()}
    def cos(self, i, j):
        a, b = self.vec(i), self.vec(j)
        num = sum(v * b.get(t, 0) for t, v in a.items())
        den = math.sqrt(sum(v*v for v in a.values())) * math.sqrt(sum(v*v for v in b.values()))
        return num / den if den else 0.0
    def sents(self, i, limit=3500):
        a = self.items[i]
        base = a.get("abstract") or ""
        txt = (a.get("text") or a.get("full_text") or "")[:limit]
        return _sentences(base) + _sentences(txt if not base else txt)

class _Local:
    def __init__(self, explore=None): self.explore = explore
    def run(self, kind, p):
        fn = getattr(self, "t_" + kind, None)
        if not fn: return {"raw_response": f"Module inconnu : {kind}"}
        try: out = fn(p)
        except Exception as e: out = {"raw_response": f"Erreur du moteur local ({kind}) : {e}"}
        out["_moteur"] = "local (sans API) : résultats heuristiques à vérifier"
        return out

    def _subject_terms(self, subject):
        out = []
        for t in re.findall(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9\-]*", subject or ""):
            if t.lower() in _STOP or (len(t) < 3 and not t.isupper()): continue
            if t.lower() not in [o.lower() for o in out]: out.append(t)
        return out
    def _rel(self, a, terms):
        s = {_stem(t.lower()) for t in terms}
        if not s: return 1.0
        ti, ab = set(_toks(a.get("title"))), set(_toks(a.get("abstract")))
        return min(1.0, (2 * len(s & ti) + len(s & ab)) / (2 * len(s)))
    def _categorize(self, a, terms):
        yr, cit = _year(a), _cit(a); age = THIS_YEAR - yr if yr else None
        blob = ((a.get("title") or "") + " " + (a.get("abstract") or "")[:400]).lower()
        rel = self._rel(a, terms)
        if terms and rel < 0.25: return "Hors sujet probable", f"Peu de termes du sujet dans le titre/résumé (pertinence {rel:.2f})."
        if re.search(r"\b(survey|review|state[- ]of[- ]the[- ]art|systematic|meta-analysis|overview|tutorial|revue|état de l'art)\b", blob):
            return "Revue / survey", "Titre ou résumé indiquant une revue / un état de l'art."
        if age is not None and age >= 7 and cit >= 50: return "Pionnier (fondateur)", f"Publié en {yr} et cité {cit} fois : référence ancienne et influente."
        if age is not None and age <= 3: return "État de l'art récent", f"Publié en {yr} (≤ 3 ans)."
        return "Complémentaire", f"Année {yr or 'inconnue'}, {cit} citations : utile en contexte."

    def _explore(self, subject):
        if not self.explore or not subject: return []
        try: return self.explore(subject) or []
        except Exception: return []

    def t_axes(self, p):
        subject = p.get("subject", ""); terms = self._subject_terms(subject)
        docs = self._explore(subject)
        axes = []
        if len(docs) >= 5:
            c = _Corpus(docs)
            for cl in c.cluster(5):
                members = sorted(cl["docs"], key=lambda i: -_cit(docs[i]))
                auth = []
                for i in members[:4]:
                    f = (docs[i].get("authors") or "").split(",")[0].strip()
                    if f and f not in auth: auth.append(f)
                kws = [c.disp(t) for t in cl["terms"][:8]]
                axes.append({"name": c.disp(cl["seed"]).title(),
                             "description": f"Axe déduit de {len(cl['docs'])} articles de l'échantillon exploré ; termes associés : {', '.join(kws[1:5]) or 'n/a'}.",
                             "keywords_en": kws, "keywords_fr": [_GLOSS.get(k, k) for k in kws], "pioneer_authors": auth[:3]})
        if not axes:
            facets = [("Fondements et définitions", ["definition","concept","foundations","taxonomy"]),
                      ("Méthodes et algorithmes", ["method","algorithm","framework","architecture"]),
                      ("Applications et cas d'usage", ["application","case study","deployment"]),
                      ("Évaluation et benchmarks", ["evaluation","benchmark","metrics","dataset"]),
                      ("Limites, éthique et perspectives", ["limitations","challenges","ethics","future directions"])]
            for name, fw in facets:
                axes.append({"name": name, "description": f"Facette « {name.lower()} » appliquée au sujet : {subject}.",
                             "keywords_en": terms + fw, "keywords_fr": terms + [_GLOSS.get(w, w) for w in fw], "pioneer_authors": []})
        return {"axes": axes}

    def t_boolean_queries(self, p):
        subject = p.get("subject", ""); terms = self._subject_terms(subject) or [subject.strip() or "topic"]
        core = " AND ".join(terms[:5])
        strict = f'"{" ".join(terms)}"' if 2 <= len(terms) <= 4 else core
        extra = []
        docs = self._explore(subject)
        if len(docs) >= 5:
            c = _Corpus(docs); extra = [c.disp(t) for t, _ in c.keyphrases(8) if c.disp(t).lower() not in [x.lower() for x in terms]][:4]
        syn = " OR ".join((f'"{x}"' if " " in x else x) for x in (terms[:2] + extra)) or core
        rest = " AND ".join(terms[2:5])
        broad = f"({syn})" + (f" AND ({rest})" if rest else "")
        q = [("Requête stricte", strict, "Précision maximale : le sujet exact (ou tous ses termes) doit apparaître."),
             ("Requête large (termes voisins)", broad, "Rappel élargi avec les termes les plus fréquents dans la littérature trouvée." if extra else "Rappel élargi sur les premiers termes du sujet."),
             ("État de l'art récent", f'({core}) AND (survey OR review OR "state of the art" OR "recent advances")', "Repérer les revues et synthèses récentes."),
             ("Méthodes", f'({core}) AND (method OR approach OR framework OR algorithm OR architecture)', "Identifier les méthodes proposées."),
             ("Évaluation et limites", f'({core}) AND (evaluation OR benchmark OR metrics OR limitation OR challenge)', "Trouver les protocoles d'évaluation et les limites connues.")]
        return {"queries": [{"label": a, "query": b, "purpose": c} for a, b, c in q]}

    def t_triage(self, p):
        terms = self._subject_terms(p.get("subject", ""))
        order = {"Revue / survey": 0, "Pionnier (fondateur)": 1, "État de l'art récent": 2, "Complémentaire": 3, "Hors sujet probable": 4}
        items = []
        for a in p.get("articles", []):
            cat, why = self._categorize(a, terms)
            items.append({"title": a.get("title") or "Sans titre", "category": cat, "reason": why})
        items.sort(key=lambda x: order[x["category"]])
        return {"items": items}

    def t_validation(self, p):
        terms = self._subject_terms(p.get("subject", "")); arts = p.get("articles", [])
        mix = p.get("target_mix") or {}; mp, mr = mix.get("pioneers", .2), mix.get("reviews", .2)
        cat = [(a,) + self._categorize(a, terms) for a in arts]
        pool = [x for x in cat if x[1] != "Hors sujet probable"]; n = min(40, len(pool))
        quota = {"Pionnier (fondateur)": round(n * mp), "Revue / survey": round(n * mr)}
        quota["État de l'art récent"] = max(0, n - sum(quota.values()))
        key = {"Pionnier (fondateur)": lambda x: (_cit(x[0]),),
               "Revue / survey": lambda x: (self._rel(x[0], terms), _cit(x[0])),
               "État de l'art récent": lambda x: (x[0].get("score") or 0, self._rel(x[0], terms), _year(x[0]) or 0)}
        chosen = []
        for c, q in quota.items():
            chosen += sorted([x for x in pool if x[1] == c], key=key[c], reverse=True)[:q]
        rest = sorted([x for x in pool if x not in chosen], key=lambda x: (x[0].get("score") or 0, self._rel(x[0], terms), _cit(x[0])), reverse=True)
        chosen += rest[:max(0, n - len(chosen))]
        role = {"Pionnier (fondateur)": "pionnier", "Revue / survey": "revue", "État de l'art récent": "état de l'art récent", "Complémentaire": "complémentaire"}
        sel = [{"title": x[0].get("title") or "Sans titre", "role": role[x[1]], "category": x[1], "reason": x[2]} for x in chosen]
        cnt = Counter(x[1] for x in chosen); tot = max(1, len(chosen)); rec = cnt["État de l'art récent"]
        assess = (f"Sélection de {len(chosen)} articles : pionniers {cnt['Pionnier (fondateur)']/tot:.0%} (cible {mp:.0%}), "
                  f"revues {cnt['Revue / survey']/tot:.0%} (cible {mr:.0%}), récents {rec/tot:.0%} (cible {1-mp-mr:.0%}), "
                  f"complémentaires {cnt['Complémentaire']/tot:.0%}.")
        spots = []
        for c in ("Pionnier (fondateur)", "Revue / survey", "État de l'art récent"):
            if not any(x[1] == c for x in pool): spots.append(f"Aucun article « {c} » parmi les résultats : élargir ou reformuler la recherche.")
        if cnt["Pionnier (fondateur)"] < quota["Pionnier (fondateur)"]: spots.append("Pas assez d'articles fondateurs : relancer avec une année de départ plus ancienne et un tri par citations.")
        srcs = Counter(x[0].get("source") for x in pool if x[0].get("source"))
        if srcs and srcs.most_common(1)[0][1] / max(1, len(pool)) > 0.7: spots.append(f"Corpus dominé par {srcs.most_common(1)[0][0]} : croiser davantage de sources.")
        nab = sum(1 for x in pool if not x[0].get("abstract"))
        if nab > 0.3 * max(1, len(pool)): spots.append(f"{nab} articles sans résumé : classification moins fiable.")
        off = len(cat) - len(pool)
        if off: spots.append(f"{off} articles écartés comme hors sujet probable (à vérifier manuellement).")
        return {"selected_corpus": sel, "balance_assessment": assess, "blind_spots": spots or ["Aucun angle mort évident détecté automatiquement."]}

    def _thesis(self, c, i):
        a = c.items[i]; ss = _sentences(a.get("abstract") or "") or _sentences((a.get("text") or "")[:2500])
        if not ss: return None
        kp = {c.disp(t).lower() for t, _ in c.keyphrases(15)}
        def sc(s): l = s.lower(); return 3 * any(k in l for k in _THESIS) + sum(k in l for k in kp) + (1 if re.search(r"\d", s) else 0)
        return max(ss, key=sc)

    def t_ingestion(self, p):
        arts = p.get("articles", []); c = _Corpus(arts); cl = c.cluster(min(5, max(1, c.N // 3)))
        papers = []
        for i, a in enumerate(arts):
            th = self._thesis(c, i); blob = ((a.get("abstract") or "") + " " + (a.get("text") or "")).lower()
            if not th: papers.append({"title": a.get("title") or "Sans titre", "thesis": "Preuves insuffisantes : ni résumé ni texte exploitable.", "family": "Non classé", "methodology": "Non précisée", "evidence": []}); continue
            fam = max(cl, key=lambda k: sum(c.tf[i].get(t, 0) for t in k["terms"])) if cl else None
            labels = [l for l, kws in _METHODS.items() if any(re.search(r"\b" + re.escape(k) + r"\b", blob) for k in kws)][:2]
            ms = next((s for s in _sentences(a.get("abstract") or "") if re.search(r"\b(we use|using|based on|method|approach|dataset|experiment)", s, re.I)), "")
            meth = "; ".join(labels) + (f" — « {ms[:200]} »" if ms else "")
            ev = [s[:260] for s in c.sents(i) if _EVID.search(s)][:3]
            papers.append({"title": a.get("title") or "Sans titre", "thesis": th[:400],
                           "family": f"Famille « {c.disp(fam['seed'])} »" if fam else "Non classé",
                           "methodology": meth or "Non précisée dans les extraits fournis", "evidence": ev or ["Aucune preuve chiffrée repérée dans les extraits."]})
        return {"papers": papers}

    def t_contradictions(self, p):
        arts = p.get("articles", []); c = _Corpus(arts); rows = []
        claims = []
        for i in range(c.N): claims.append([(s, _polarity(s)) for s in c.sents(i) if _polarity(s) != 0])
        for i in range(c.N):
            for j in range(i + 1, c.N):
                cs = c.cos(i, j)
                if cs < 0.12 or not claims[i] or not claims[j]: continue
                shared = sorted(set(c.tf[i]) & set(c.tf[j]), key=lambda t: -(c.tf[i][t] * c.tf[j][t] * c.idf(t)))[:6]
                sh = {t for t in shared if " " not in t}
                def best(k, pol): 
                    cand = [(sum(t in set(_toks(s)) for t in sh), s) for s, pl in claims[k] if pl == pol]
                    return max(cand, default=(0, ""))
                for pol in (1, -1):
                    sa, ta = best(i, pol); sb, tb = best(j, -pol)
                    if sa >= 1 and sb >= 1:
                        rows.append((cs, {"claim_a": ta[:300], "source_a": _ref(arts[i]), "claim_b": tb[:300], "source_b": _ref(arts[j]),
                                          "nature": "Résultats de sens opposé sur un sujet proche (repéré par mots-indices)",
                                          "evidence": f"Termes communs : {', '.join(c.disp(t) for t in shared[:5])} ; similarité thématique {cs:.2f}",
                                          "confidence": "moyenne" if cs >= 0.3 and sa + sb >= 4 else "faible"}))
                        break
        rows.sort(key=lambda x: -x[0])
        out = {"matrix": [r for _, r in rows[:8]]}
        if not out["matrix"]: out["note"] = "Aucune contradiction détectée automatiquement : cela ne prouve pas qu'il n'y en a pas (le moteur local ne lit que des mots-indices)."
        return out

    def _concepts(self, arts, n=12):
        c = _Corpus(arts); terms = [t for t, _ in c.keyphrases(n)]
        return c, terms

    def t_concepts(self, p):
        arts = p.get("articles", []); c, terms = self._concepts(arts)
        yrs = {t: sorted(y for y in (_year(arts[i]) for i in c.postings[t]) if y) for t in terms}
        nodes = []
        for t in terms:
            y = yrs[t]; per = f"{y[0]}–{y[-1]}" if y else "n.d."
            ex = arts[min(c.postings[t], key=lambda i: _year(arts[i]) or 9999)].get("title") or ""
            nodes.append({"id": re.sub(r"\W+", "_", c.disp(t)).strip("_").lower(), "label": c.disp(t), "period": per,
                          "description": f"Présent dans {c.df[t]}/{c.N} articles ; premier repère : « {ex[:90]} »."})
        mid = {t: (yrs[t][len(yrs[t]) // 2] if yrs[t] else 0) for t in terms}; nid = {n["label"]: n["id"] for n in nodes}
        edges = []
        for ai in range(len(terms)):
            for bi in range(ai + 1, len(terms)):
                a, b = terms[ai], terms[bi]; co = c.postings[a] & c.postings[b]
                if len(co) >= (2 if c.N >= 5 else 1) and not (a in b.split() or b in a.split()):
                    s, t_ = (a, b) if (mid[a], -c.df[a]) <= (mid[b], -c.df[b]) else (b, a)
                    edges.append((len(co), {"source": nid[c.disp(s)], "target": nid[c.disp(t_)], "label": f"co-occurrence ({len(co)} articles)",
                                            "evidence": " ; ".join((arts[i].get("title") or "")[:70] for i in list(co)[:2])}))
        edges.sort(key=lambda x: -x[0])
        return {"nodes": nodes, "edges": [e for _, e in edges[:20]]}

    def t_gaps(self, p):
        arts = p.get("articles", []); c, terms = self._concepts(arts, 10); gaps = []
        for i in range(c.N):
            for s in c.sents(i, 6000):
                if any(k in s.lower() for k in _LIMIT):
                    blob = ((arts[i].get("abstract") or "") + " " + (arts[i].get("text") or "")).lower()
                    lab = next((l for l, kws in _METHODS.items() if any(k in blob for k in kws)), None)
                    gaps.append({"question": f"Question ouverte signalée par les auteurs : « {s[:230]} »", "why_unresolved": "Limite ou travail futur explicitement mentionné dans l'article.",
                                 "evidence": _ref(arts[i]), "methodology": f"Étude de validation externe ({lab})." if lab else "Étude comparative avec jeu de données ouvert et validation externe."})
                    break
        gaps = gaps[:6]
        done = 0
        for ai in range(len(terms)):
            for bi in range(ai + 1, len(terms)):
                a, b = terms[ai], terms[bi]
                if done < 4 and c.df[a] >= 2 and c.df[b] >= 2 and not (c.postings[a] & c.postings[b]) and not (a in b.split() or b in a.split()):
                    gaps.append({"question": f"Que donne la combinaison « {c.disp(a)} » × « {c.disp(b)} » ? Aucun article du corpus ne les traite ensemble.",
                                 "why_unresolved": f"Aucune co-occurrence dans les {c.N} articles (« {c.disp(a)} » : {c.df[a]}, « {c.disp(b)} » : {c.df[b]}).",
                                 "evidence": "Calcul de co-occurrence sur le corpus : à confirmer par une recherche ciblée.",
                                 "methodology": f'Requête "{c.disp(a)}" AND "{c.disp(b)}", puis étude comparative des deux approches.'}); done += 1
        out = {"gaps": gaps}
        if not gaps: out["note"] = "Aucune lacune détectée automatiquement : ajoutez des articles ou du texte intégral."
        return out

    def _central(self, c):
        sc = [(sum(c.cos(i, j) for j in range(c.N) if j != i) / max(1, c.N - 1) + 0.05 * math.log1p(_cit(c.items[i])), i) for i in range(c.N)]
        return [i for _, i in sorted(sc, reverse=True)]

    def t_ontology(self, p):
        arts = p.get("articles", []); c = _Corpus(arts); order = self._central(c); cl = c.cluster(5)
        th = self._thesis(c, order[0]) if order else None
        kp = [c.disp(t) for t, _ in c.keyphrases(4)]
        contr = self.t_contradictions(p).get("matrix", [])[:3]; gaps = self.t_gaps(p).get("gaps", [])[:3]
        return {"central_claim": (f"Thèse la plus représentative du corpus : {th}" if th else f"Le corpus ({c.N} articles) tourne autour de : {', '.join(kp)}."),
                "pillars": [f"{c.disp(k['seed'])} ({len(k['docs'])} articles ; voisins : {', '.join(c.disp(t) for t in k['terms'][1:3]) or '—'})" for k in cl] or kp,
                "controversies": [f"« {r['claim_a'][:110]} » ↔ « {r['claim_b'][:110]} »" for r in contr] or ["Aucune controverse détectée automatiquement : à confirmer à la lecture."],
                "boundary_questions": [g["question"][:260] for g in gaps] or ["Non déterminé automatiquement."],
                "starter_papers": [_ref(arts[i]) for i in order[:5]]}

    def t_so_what(self, p):
        arts = p.get("articles", []); c = _Corpus(arts); order = self._central(c); top = order[0] if order else 0
        th = self._thesis(c, top) if order else None; kp = [c.disp(t) for t, _ in c.keyphrases(3)]
        ya = [y for y in (_year(a) for a in arts) if y]; nab = sum(bool(a.get("abstract")) for a in arts); nft = sum(bool(a.get("text")) for a in arts)
        imp = next((s for i in ([top] + order[1:] if order else []) for s in c.sents(i) if any(k in s.lower() for k in _IMPACT)), None)
        return {"key_finding": th or "Pas assez de texte pour dégager un résultat central.",
                "humility": f"Analyse automatique de {c.N} articles ({min(ya) if ya else '?'}–{max(ya) if ya else '?'}) : {nab} avec résumé, {nft} avec texte étendu. Aucune lecture critique : à vérifier dans les articles.",
                "real_world_impact": imp[:300] if imp else "Impact concret non explicité dans les extraits fournis.",
                "plain_language_explanation": f"En bref : les articles étudiés portent surtout sur {', '.join(kp) or 'des sujets variés'}. L'idée qui revient le plus : « {(th or '')[:220]} ». Ce résumé vient d'un tri automatique des textes ; relisez les articles cités avant de vous y fier."}

    def longform_task(self, instruction, payload):
        data = self._shrink(payload, 26000, 900, 1800)
        prompt = f"""Tu es un chercheur senior et rédacteur scientifique. Rédige en français un texte académique substantiel, critique et structuré.
{instruction}.
Organise le texte avec des titres Markdown : introduction et périmètre, évolution chronologique, familles d'approches, comparaison des méthodes, résultats et métriques rapportés, limites méthodologiques, controverses/contradictions, tendances récentes, synthèse critique, lacunes et perspectives.
Chaque affirmation doit être reliée aux métadonnées, abstracts et extraits de texte intégral réellement fournis (titre, auteurs, année, DOI). Distingue explicitement les résultats issus du full text de ceux déduits seulement de l’abstract. N’invente ni résultat, ni métrique, ni référence. Si les informations sont insuffisantes, indique explicitement « non documenté dans le corpus ».
Termine par une section « Gaps scientifiques exploitables » avec pour chaque gap : question de recherche, preuve/indice dans le corpus, pourquoi le problème reste ouvert, hypothèse testable, méthode expérimentale possible, données nécessaires, métriques et risque.
Ajoute une comparaison finale sous forme de tableau Markdown : article, année, objectif, méthode, données, résultats rapportés, limites, contribution.
Données du corpus : {data}"""
        if self.provider == "hybrid":
            answers = []
            for child in self._hybrid_services:
                try:
                    if child.provider == "gemini": ans = child._gemini(prompt)
                    elif child.provider == "ollama": ans = child._ollama(prompt)
                    else: ans = child._openai(prompt, False)
                    if ans.strip(): answers.append((child, ans))
                except Exception as e: answers.append((child, "Indisponible: " + str(e)[:160]))
            valid = [(c, a) for c, a in answers if not a.startswith("Indisponible:")]
            if not valid: return self._local.chat(instruction, payload.get("articles", []), [])
            if len(valid) == 1: return valid[0][1]
            primary = valid[0][0]
            arbitration = ("Tu es l'arbitre scientifique. Compare les états de l'art produits indépendamment. Rédige une synthèse unifiée, critique et détaillée, supprime les répétitions, conserve les désaccords non résolus et les références. N'ajoute aucun résultat absent des réponses. Signale les informations non documentées.\n\n"
                           + "\n\n".join("MODELE " + c.engine_label + "\n" + a[:10000] for c,a in valid))
            try:
                if primary.provider == "gemini": return primary._gemini(arbitration)
                if primary.provider == "ollama": return primary._ollama(arbitration)
                return primary._openai(arbitration, False)
            except Exception:
                return "# Synthèse multi-modèles (arbitrage indisponible)\n\n" + "\n\n---\n\n".join("## " + c.engine_label + "\n" + a for c,a in valid)
        if self.provider == "local":
            return self._local.chat(instruction, payload.get("articles", []), [])
        try:
            if self.provider == "gemini": return self._gemini(prompt)
            if self.provider == "ollama": return self._ollama(prompt)
            return self._openai(prompt, False)
        except Exception as e:
            return self._local.chat(instruction, payload.get("articles", []), []) + f"\n\nNote : moteur distant indisponible ({str(e)[:160]})."

    def chat(self, question, articles, history):
        if not articles: return "Le périmètre choisi ne contient aucun article : ajoutez-en depuis « Sélection & collecte » ou « Bibliothèque PDF »."
        ql = question.lower(); arts = articles
        if re.search(r"combien", ql) and re.search(r"article|pdf|papier|document", ql):
            ya = [y for y in (_year(a) for a in arts) if y]
            return f"Le corpus contient **{len(arts)} articles** ({min(ya) if ya else '?'}–{max(ya) if ya else '?'}), dont {sum(bool(a.get('abstract')) for a in arts)} avec résumé et {sum(bool(a.get('text')) for a in arts)} avec texte étendu."
        if re.search(r"lacune|gap|manque|non résolu", ql):
            g = self.t_gaps({"articles": arts}); return "**Lacunes repérées automatiquement :**\n\n" + ("\n".join(f"- {x['question']}\n  - *{x['why_unresolved']}* — {x['evidence']}" for x in g["gaps"]) or g.get("note", ""))
        if re.search(r"contradict|diverg|désaccord|opposé", ql):
            r = self.t_contradictions({"articles": arts}); return "**Divergences repérées (mots-indices) :**\n\n" + ("\n".join(f"- {x['source_a']} ↔ {x['source_b']}\n  - {x['evidence']} (confiance {x['confidence']})" for x in r["matrix"]) or r.get("note", ""))
        if re.search(r"résum|synthès|en bref|so what", ql):
            s = self.t_so_what({"articles": arts}); return f"**Résultat central :** {s['key_finding']}\n\n**Impact :** {s['real_world_impact']}\n\n**Prudence :** {s['humility']}"
        if re.search(r"thème|concept|mots[- ]clés|axes|sujets principaux", ql):
            c = _Corpus(arts); return "**Termes dominants du corpus :** " + ", ".join(c.disp(t) for t, _ in c.keyphrases(12))
        if not _toks(question) and not history: return "Pouvez-vous reformuler avec quelques mots-clés précis ?"
        picked = self.retrieve(question, arts, history, 4, 2)
        if not picked:
            c = _Corpus(arts); return "Le corpus fourni ne permet pas de répondre à cette question (aucun passage ne contient assez de ses termes). Essayez avec des termes présents dans vos articles, par ex. : " + ", ".join(c.disp(t) for t, _ in c.keyphrases(6)) + "."
        lines = [f"{n}. « {txt[:420]} » — {_cite(arts[i])}" for n, (i, txt) in enumerate(picked, 1)]
        return "**Passages les plus pertinents du corpus** *(moteur local : extraction de passages, sans génération de texte)*\n\n" + "\n\n".join(lines) + "\n\n*Ces extraits sont repris tels quels des articles ; ils ne constituent pas une synthèse.*"

    def retrieve(self, question, arts, history, k=4, per_art=2):
        q = _toks(question)
        if len(q) <= 2 and history:
            prev = [m["content"] for m in history if m.get("role") == "user"]
            if prev: q = _toks(prev[-1]) + q
        if not q: return []
        passages = []
        for i, a in enumerate(arts):
            ss = _sentences(a.get("abstract") or "") + _sentences((a.get("text") or "")[:9000])
            for j in range(0, len(ss), 2): passages.append((i, " ".join(ss[j:j + 2])))
        if not passages: return []
        ptoks = [Counter(_toks(t)) for _, t in passages]; N = len(passages); avg = sum(sum(c.values()) for c in ptoks) / N
        df = Counter(t for c in ptoks for t in c); qs = set(q); scored = []
        for (i, txt), c in zip(passages, ptoks):
            L = sum(c.values()); sc = 0.0
            for t in qs:
                f = c.get(t, 0)
                if f: sc += math.log(1 + (N - df[t] + .5) / (df[t] + .5)) * f * 2.5 / (f + 1.5 * (0.25 + 0.75 * L / avg))
            if qs & set(_toks(arts[i].get("title"))): sc += 1.0
            scored.append((sc, i, txt, len(qs & set(c))))
        scored.sort(key=lambda x: -x[0]); need = max(1, math.ceil(0.4 * len(qs)))
        picked, per = [], Counter()
        for sc, i, txt, m in scored:
            if sc > 0 and m >= need and per[i] < per_art and len(picked) < k: picked.append((i, txt)); per[i] += 1
        return picked


PROVIDERS = {
    "grok": ("https://api.x.ai/v1", "GROK_API_KEY", "GROK_MODEL", "grok-3-mini"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "GROQ_MODEL", "llama-3.3-70b-versatile"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free"),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL_API_KEY", "MISTRAL_MODEL", "mistral-small-latest"),
}

class GeminiService:
    def __init__(self, forced_provider=None):
        self._explore_cache = {}
        self._local = _Local(self._explore)
        self.set_provider(forced_provider)

    def set_provider(self, forced_provider=None):
        self.provider = "local"
        self.engine_label = "Sans IA (Local)"
        self.notes = []
        self.ollama_up = None
        self.ollama_missing = None
        if isinstance(forced_provider, (list, tuple)):
            providers = [str(x).lower() for x in forced_provider if x]
            self._hybrid_services = []
            for p in providers:
                child = GeminiService(p)
                if child.provider != "local":
                    self._hybrid_services.append(child)
            if self._hybrid_services:
                self.provider = "hybrid"
                self.engine_label = "Hybride : " + " + ".join(x.engine_label for x in self._hybrid_services)
                self.notes = [n for x in self._hybrid_services for n in x.notes]
                return
            self.notes.append("Aucun des modèles sélectionnés n'est disponible.")
            return
        pref = (forced_provider or os.getenv("AI_PROVIDER") or "auto").strip().lower()
        if pref in ("local", "none", "off"):
            return
        order = ["ollama", "gemini", "grok", "groq", "openrouter", "mistral"] if pref == "auto" else [pref]
        for p in order:
            if self._setup(p):
                break

    def _setup(self, p):
        if p == "gemini":
            key = os.getenv("GEMINI_API_KEY")
            if not key: self.notes.append("GEMINI_API_KEY absente"); return False
            self.api_key = key; self.model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash"); self.provider = "gemini"; self.engine_label = f"Gemini ({self.model})"; return True
        if p == "ollama":
            self.ollama_url = (os.getenv("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
            if not self.ollama_url.startswith("http"): self.ollama_url = "http://" + self.ollama_url
            try: names = self._ollama_tags()
            except Exception: self.ollama_up = False; self.notes.append("Ollama non détecté (vérifiez le lien Ngrok ou le service Colab)"); return False
            self.ollama_up = True
            want = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
            hit = [n for n in names if n == want or n == want + ":latest" or n.split(":")[0] == want]
            if not hit:
                if not names: self.ollama_missing = want; self.notes.append(f"Ollama actif mais aucun modèle : {want} à télécharger"); return False
                self.notes.append(f"Modèle {want} absent, utilisation de {names[0]}"); hit = [names[0]]
            self.model = hit[0]; self.provider = "ollama"
            loc = "distant" if "ngrok" in self.ollama_url or "localhost" not in self.ollama_url else "local"
            self.engine_label = f"Ollama {loc} ({self.model})"
            return True
        if p in PROVIDERS:
            base, env_key, env_model, default_model = PROVIDERS[p]
            key = os.getenv(env_key)
            if not key: self.notes.append(f"{env_key} absente"); return False
            self.base_url = os.getenv(f"{p.upper()}_BASE_URL", os.getenv("LLM_BASE_URL", base))
            self.api_key = key
            self.model = os.getenv(env_model, os.getenv("LLM_MODEL", default_model))
            self.provider = p
            self.engine_label = f"{p.capitalize()} ({self.model})"
            return True
        self.notes.append(f"Fournisseur inconnu : {p}"); return False

    def _explore(self, subject):
        if subject not in self._explore_cache:
            try:
                try: from services.research import search_all
                except ImportError: from .research import search_all
                self._explore_cache[subject] = search_all(subject, ["OpenAlex", "Semantic Scholar"], 25, None, 0.2)
            except Exception: self._explore_cache[subject] = []
        return self._explore_cache[subject]

    @staticmethod
    def _gschema(x):
        if isinstance(x, dict):
            return {k: (v.upper() if k == "type" and isinstance(v, str) else GeminiService._gschema(v)) for k, v in x.items() if k != "additionalProperties"}
        if isinstance(x, list): return [GeminiService._gschema(i) for i in x]
        return x

    def _gemini(self, prompt, schema=None):
        """Appel Gemini REST selon le script testé : clé dans l'URL, candidats successifs, timeout connect/read."""
        import requests
        candidates = []
        for name in ("gemini-2.5-flash-lite", "gemini-flash-latest", "gemini-flash-lite-latest"):
            if name not in candidates: candidates.append(name)
        last_error = None
        body = {"contents": [{"parts": [{"text": prompt}]}]}
        if schema:
            # Le modèle reçoit le schéma dans le prompt : compatible avec le flux REST minimal testé.
            body["contents"][0]["parts"][0]["text"] += "\nRéponds en JSON conforme à ce schéma : " + json.dumps(schema, ensure_ascii=False)
        for model in candidates:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={self.api_key}"
            try:
                res = requests.post(url, json=body, timeout=(5, 15))
                if res.status_code == 200:
                    data = res.json()
                    cands = data.get("candidates") or []
                    parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
                    reply = "".join(part.get("text", "") for part in parts).strip()
                    if reply:
                        self.model = model
                        self.engine_label = f"Gemini ({model})"
                        return reply
                    last_error = f"{model}: réponse vide"
                else:
                    last_error = f"{model} -> HTTP {res.status_code}: {res.text[:180]}"
            except Exception as exc:
                last_error = f"{model} -> erreur réseau: {exc}"
        raise RuntimeError("Tous les modèles Gemini testés ont échoué. " + str(last_error or ""))

    def _ollama_tags(self):
        import requests
        headers = {"ngrok-skip-browser-warning": "true"}
        r = requests.get(self.ollama_url + "/api/tags", headers=headers, timeout=5)
        r.raise_for_status()
        return [m.get("name", "") for m in r.json().get("models", [])]

    def pull_model(self, name=None):
        import requests
        name = name or os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
        url = getattr(self, "ollama_url", None) or (os.getenv("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
        if not url.startswith("http"): url = "http://" + url
        headers = {"Content-Type": "application/json", "ngrok-skip-browser-warning": "true"}
        with requests.post(url + "/api/pull", json={"model": name, "name": name, "stream": True}, headers=headers, stream=True, timeout=3600) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line: continue
                d = json.loads(line)
                if d.get("error"): raise RuntimeError(d["error"])
                tot, done = d.get("total"), d.get("completed")
                yield d.get("status", ""), (done / tot if tot and done else None)

    def _ollama(self, prompt, schema=None):
        import requests
        headers = {"Content-Type": "application/json", "ngrok-skip-browser-warning": "true"}
        body = {"model": self.model, "messages": [{"role": "user", "content": prompt}], "stream": False, "keep_alive": "30m",
                "options": {"num_ctx": int(os.getenv("LITREVIEW_NUM_CTX", "8192")), "temperature": 0.2}}
        if schema is not None: body["format"] = schema
        r = requests.post(f"{self.ollama_url}/api/chat", json=body, headers=headers, timeout=int(os.getenv("OLLAMA_TIMEOUT", "900")))
        r.raise_for_status()
        return (r.json().get("message") or {}).get("content", "")

    def get_embeddings(self, texts):
        """Calcule les embeddings BGE-M3 en une seule requête (plus rapide qu'un appel par article)."""
        import requests
        url = getattr(self, "ollama_url", None) or (os.getenv("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
        if not url.startswith("http"): url = "http://" + url
        headers = {"Content-Type": "application/json", "ngrok-skip-browser-warning": "true"}
        payload = {"model": os.getenv("BGE_MODEL", "bge-m3"), "input": texts}
        r = requests.post(f"{url}/api/embed", json=payload, headers=headers, timeout=(10, 120))
        r.raise_for_status()
        data = r.json()
        if "embeddings" in data: return data.get("embeddings") or []
        return [data.get("embedding", [])]

    def get_embedding(self, text):
        vectors = self.get_embeddings([text])
        return vectors[0] if vectors else []

    def _openai(self, prompt, json_mode):
        """REST compatible OpenAI. Pour Groq, découvre d'abord un modèle texte disponible comme dans le script validé."""
        import requests
        h = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        if self.provider == "groq":
            models = requests.get("https://api.groq.com/openai/v1/models", headers=h, timeout=10)
            models.raise_for_status()
            valid = [m.get("id") for m in models.json().get("data", []) if m.get("id") and not any(x in m.get("id", "").lower() for x in ("whisper", "guard", "tts", "playai"))]
            if not valid: raise RuntimeError("Aucun modèle texte Groq disponible")
            # Préférer le modèle explicitement configuré s'il est présent, sinon le premier modèle texte renvoyé.
            self.model = valid[0]
            self.engine_label = f"Groq ({self.model})"
            url = "https://api.groq.com/openai/v1/chat/completions"
            timeout = (5, 15)
        else:
            url = self.base_url.rstrip("/") + "/chat/completions"
            timeout = (5, 120)
        body = {"model": self.model, "messages": [{"role": "user", "content": prompt}]}
        if self.provider != "groq": body["temperature"] = 0.2
        if json_mode: body["response_format"] = {"type": "json_object"}
        r = requests.post(url, headers=h, json=body, timeout=timeout)
        if r.status_code == 400 and json_mode:
            body.pop("response_format", None)
            r = requests.post(url, headers=h, json=body, timeout=timeout)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"] or ""

    @staticmethod
    def _parse(text):
        t = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
        try: return json.loads(t)
        except json.JSONDecodeError:
            a, b = t.find("{"), t.rfind("}")
            if a >= 0 and b > a: return json.loads(t[a:b + 1])
            raise

    @staticmethod
    def _shrink(payload, limit=22000, tl=500, al=900):
        s = json.dumps(payload, ensure_ascii=False)
        if len(s) <= limit or not isinstance(payload, dict) or not payload.get("articles"): return s
        p = json.loads(s)
        for a in p["articles"]: a["text"] = (a.get("text") or "")[:tl]; a["abstract"] = (a.get("abstract") or "")[:al]
        s = json.dumps(p, ensure_ascii=False)
        while len(s) > limit and len(p["articles"]) > 8:
            p["articles"] = p["articles"][:-3]; s = json.dumps(p, ensure_ascii=False)
        return s

    def structured_task(self, kind, payload):
        if self.provider == "hybrid":
            outputs = []
            for child in self._hybrid_services:
                try: outputs.append((child.engine_label, child.structured_task(kind, payload)))
                except Exception as e: outputs.append((child.engine_label, {"error": str(e)[:180]}))
            valid = [(n, x) for n, x in outputs if isinstance(x, dict) and "error" not in x and "_note" not in x]
            if not valid: return self._local.run(kind, payload)
            # Arbitrage par le premier moteur disponible : comparaison des sorties, sans prétendre qu'une réponse longue est meilleure.
            primary = next((c for c in self._hybrid_services if any(c.engine_label == n for n, _ in valid)), self._hybrid_services[0])
            prompt = ("Compare les sorties structurées des modèles. Retourne un JSON conforme au schéma demandé, fusionne uniquement les éléments compatibles, conserve les désaccords dans les champs appropriés et n'invente aucune preuve.\n"
                      + json.dumps({"task": kind, "outputs": [{"model": n, "result": x} for n, x in valid]}, ensure_ascii=False))
            try:
                raw = primary._gemini(prompt, SCHEMAS.get(kind)) if primary.provider == "gemini" else (primary._ollama(prompt, SCHEMAS.get(kind)) if primary.provider == "ollama" else primary._openai(prompt + "\nJSON uniquement.", True))
                chosen = self._parse(raw)
                if not isinstance(chosen, dict): raise ValueError("arbitrage non structuré")
            except Exception:
                chosen = dict(valid[0][1])
                chosen["_arbitrage_note"] = "Arbitrage indisponible : sorties individuelles conservées."
            chosen["_hybrid_models"] = [n for n, _ in valid]
            chosen["_hybrid_outputs"] = [{"model": n, "result": x} for n, x in valid]
            return chosen
        if self.provider == "local": return self._local.run(kind, payload)
        schema = SCHEMAS.get(kind)
        if self.provider == "gemini": data = json.dumps(payload, ensure_ascii=False)
        elif self.provider == "ollama": data = self._shrink(payload, 12000, 200, 600)
        else: data = self._shrink(payload)
        prompt = f"""Tu es un chercheur senior spécialisé en revue systématique. Réponds en français, avec rigueur.
N'invente jamais une référence, une page, un DOI ou un résultat. Si les preuves manquent, signale-le explicitement.
Pour chaque affirmation issue du corpus, donne une trace vers le titre/DOI fourni. Sépare faits, interprétations et hypothèses.
Tâche : {kind}
Données : {data}
Retourne uniquement l'objet conforme au schéma."""
        try:
            if self.provider == "gemini": res = self._parse(self._gemini(prompt, schema))
            elif self.provider == "ollama": res = self._parse(self._ollama(prompt, schema))
            else: res = self._parse(self._openai(prompt + "\nSchéma JSON à respecter strictement : " + json.dumps(schema, ensure_ascii=False), True))
            if schema and isinstance(res, dict) and not all(k in res for k in schema.get("required", [])): raise ValueError("réponse non conforme au schéma")
            return res
        except Exception as e:
            out = self._local.run(kind, payload)
            out["_note"] = f"{self.engine_label} indisponible ({str(e)[:140]}) : moteur local utilisé à la place."
            return out

    def longform_task(self, instruction, payload):
        data = self._shrink(payload, 26000, 900, 1800)
        prompt = f"""Tu es un chercheur senior et rédacteur scientifique. Rédige en français un texte académique substantiel, critique et structuré.
{instruction}.
Organise le texte avec des titres Markdown : introduction et périmètre, évolution chronologique, familles d'approches, comparaison des méthodes, résultats et métriques rapportés, limites méthodologiques, controverses/contradictions, tendances récentes, synthèse critique, lacunes et perspectives.
Chaque affirmation doit être reliée aux métadonnées, abstracts et extraits de texte intégral réellement fournis (titre, auteurs, année, DOI). Distingue explicitement les résultats issus du full text de ceux déduits seulement de l’abstract. N’invente ni résultat, ni métrique, ni référence. Si les informations sont insuffisantes, indique explicitement « non documenté dans le corpus ».
Termine par une section « Gaps scientifiques exploitables » avec pour chaque gap : question de recherche, preuve/indice dans le corpus, pourquoi le problème reste ouvert, hypothèse testable, méthode expérimentale possible, données nécessaires, métriques et risque.
Ajoute une comparaison finale sous forme de tableau Markdown : article, année, objectif, méthode, données, résultats rapportés, limites, contribution.
Données du corpus : {data}"""
        if self.provider == "hybrid":
            answers = []
            for child in self._hybrid_services:
                try:
                    if child.provider == "gemini": ans = child._gemini(prompt)
                    elif child.provider == "ollama": ans = child._ollama(prompt)
                    else: ans = child._openai(prompt, False)
                    if ans.strip(): answers.append((child, ans))
                except Exception as e: answers.append((child, "Indisponible: " + str(e)[:160]))
            valid = [(c, a) for c, a in answers if not a.startswith("Indisponible:")]
            if not valid: return self._local.chat(instruction, payload.get("articles", []), [])
            if len(valid) == 1: return valid[0][1]
            primary = valid[0][0]
            arbitration = ("Tu es l'arbitre scientifique. Compare les états de l'art produits indépendamment. Rédige une synthèse unifiée, critique et détaillée, supprime les répétitions, conserve les désaccords non résolus et les références. N'ajoute aucun résultat absent des réponses. Signale les informations non documentées.\n\n"
                           + "\n\n".join("MODELE " + c.engine_label + "\n" + a[:10000] for c,a in valid))
            try:
                if primary.provider == "gemini": return primary._gemini(arbitration)
                if primary.provider == "ollama": return primary._ollama(arbitration)
                return primary._openai(arbitration, False)
            except Exception:
                return "# Synthèse multi-modèles (arbitrage indisponible)\n\n" + "\n\n---\n\n".join("## " + c.engine_label + "\n" + a for c,a in valid)
        if self.provider == "local":
            return self._local.chat(instruction, payload.get("articles", []), [])
        try:
            if self.provider == "gemini": return self._gemini(prompt)
            if self.provider == "ollama": return self._ollama(prompt)
            return self._openai(prompt, False)
        except Exception as e:
            return self._local.chat(instruction, payload.get("articles", []), []) + f"\n\nNote : moteur distant indisponible ({str(e)[:160]})."

    def chat(self, question, articles, history):
        if self.provider == "hybrid":
            answers = []
            for child in self._hybrid_services:
                try:
                    answer = child.chat(question, articles, history)
                    if answer: answers.append((child.engine_label, answer))
                except Exception as e:
                    answers.append((child.engine_label, "Erreur : " + str(e)[:160]))
            if not answers: return self._local.chat(question, articles, history)
            if len(answers) == 1: return answers[0][1]
            # Le premier modèle disponible effectue la synthèse croisée des réponses.
            primary = self._hybrid_services[0]
            prompt = ("Compare les réponses de plusieurs modèles à la même question. "
                      "Produis une réponse finale en français, plus fiable et nuancée, en conservant les références et en signalant les désaccords. "
                      "N'ajoute aucun fait absent des réponses.\\n\\nQUESTION : " + question + "\\n\\n" +
                      "\\n\\n".join("MODELE " + n + " :\\n" + ans[:5000] for n, ans in answers))
            try:
                if primary.provider == "gemini": final = primary._gemini(prompt)
                elif primary.provider == "ollama": final = primary._ollama(prompt)
                else: final = primary._openai(prompt, False)
                return final.strip() or answers[0][1]
            except Exception:
                return "\\n\\n---\\n\\n".join("**" + n + "**\\n" + ans for n, ans in answers)
        if self.provider == "local": return self._local.chat(question, articles, history)
        if self.provider == "ollama":
            picked = self._local.retrieve(question, articles, history, 6, 2)
            if not picked: return self._local.chat(question, articles, history)
            order = list(dict.fromkeys(i for i, _ in picked))
            ctx = "\n\n".join("[%d] %s\n%s" % (n, _ref(articles[i]), " ".join(t[:600] for j, t in picked if j == i)) for n, i in enumerate(order, 1))
            hist = "\n".join("%s : %s" % (m.get("role"), str(m.get("content"))[:300]) for m in (history or [])[-4:])
            prompt = f"""Tu es le copilote scientifique du projet. Réponds en français, en quelques phrases claires.
Appuie-toi UNIQUEMENT sur les EXTRAITS numérotés ci-dessous et cite les numéros entre crochets, par exemple [1].
Si les extraits ne suffisent pas pour répondre, dis-le franchement. N'invente aucun fait, chiffre, DOI ni référence.
HISTORIQUE RÉCENT :
{hist}
EXTRAITS :
{ctx}
QUESTION : {question}"""
            try:
                text = self._ollama(prompt)
                if not text.strip(): raise ValueError("réponse vide")
                src = "\n".join("- [%d] %s" % (n, _ref(articles[i])) for n, i in enumerate(order, 1))
                return text.strip() + "\n\n**Sources :**\n" + src
            except Exception as e:
                return f"*({self.engine_label} indisponible : {str(e)[:140]} : réponse du moteur local)*\n\n" + self._local.chat(question, articles, history)
        # RAG léger pour éviter d'envoyer l'intégralité de 20 PDF à chaque message.
        picked = self._local.retrieve(question, articles, history, 7, 2)
        if picked:
            selected_indices = list(dict.fromkeys(i for i, _ in picked))
            compact = []
            for i in selected_indices:
                a = dict(articles[i])
                passages = [txt for j, txt in picked if j == i]
                a["text"] = "\n".join(passages)[:2400]
                a["abstract"] = (a.get("abstract") or "")[:1200]
                compact.append(a)
            corpus = self._shrink({"articles": compact}, 22000, 700, 1100)
        else:
            corpus = self._shrink({"articles": articles[:8]}, 18000, 250, 900)
        prompt = f"""Tu es le copilote scientifique du projet de l'utilisateur. Réponds en français, clairement et précisément.
Tu peux utiliser le corpus fourni et l'historique récent. Si le corpus ne permet pas de conclure, dis-le.
N'invente pas de citations, pages, DOI ni contenu d'article. Pour les affirmations scientifiques, indique le titre, auteur/année/DOI si disponibles. Distingue explicitement les éléments documentés des inférences.
HISTORIQUE : {json.dumps(history, ensure_ascii=False)}
CORPUS : {corpus}
QUESTION : {question}"""
        try:
            text = self._gemini(prompt) if self.provider == "gemini" else self._openai(prompt, False)
            if not text.strip(): raise ValueError("réponse vide")
            return text
        except Exception as e:
            return f"*({self.engine_label} indisponible : {str(e)[:140]} : réponse du moteur local)*\n\n" + self._local.chat(question, articles, history)