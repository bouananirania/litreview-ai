# 📚 LitReview AI

Espace de travail local de **revue de littérature scientifique** assisté par IA : recherche multi-bases (OpenAlex, Crossref, arXiv, Semantic Scholar, PubMed, Europe PMC, HAL, DOAJ), import de PDF, assistant RAG limité à votre corpus, analyse des gaps, PRISMA descriptif, exports (PDF, Markdown, BibTeX, RIS, LaTeX).

Python (stdlib `http.server`) + SQLite + interface HTML/JS. **Tout tourne en local**, vos données restent sur votre machine.

## Dépôt public et exécution

Dépôt source : https://github.com/bouananirania/litreview-ai

> Le dépôt GitHub publie le **code source**. Il ne met pas automatiquement l'application en ligne : LitReview AI est conçue pour fonctionner localement sur la machine de chaque utilisateur.

## ⚡ Démarrage rapide

```bash
git clone https://github.com/bouananirania/litreview-ai.git
cd litreview-ai
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # Windows : copy .env.example .env
python app.py
```
L'application s'ouvre sur http://127.0.0.1:8501.

## 🤖 Choisir son moteur IA (au moins un)

| Option | Coût | Mise en place |
|---|---|---|
| **Ollama sur Google Colab** (recommandé, rapide, sans GPU local) | Gratuit | Ouvrez `colab/ollama_colab.ipynb` dans Colab (GPU T4), exécutez, copiez l'URL ngrok dans `OLLAMA_HOST` |
| **Ollama en local** | Gratuit | Installez [Ollama](https://ollama.com), `ollama pull qwen2.5:7b && ollama pull bge-m3`, `OLLAMA_HOST=http://localhost:11434` |
| Gemini / Groq / Grok / Mistral / OpenRouter | Selon quotas | Renseignez la clé du fournisseur choisi dans `.env` |
| Mode local sans LLM | — | Extraction/récupération de passages uniquement |

📖 **Guide pas à pas (ngrok, Colab, `.env`, dépannage) : [docs/COLAB_GUIDE.md](docs/COLAB_GUIDE.md)**

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/bouananirania/litreview-ai/blob/main/colab/ollama_colab.ipynb)

Test rapide de votre connexion : `python tests/test_ollama.py` et `python tests/test_bge.py`.

## 🔐 Sécurité
- Ne commitez **jamais** votre `.env` (déjà dans `.gitignore`).
- Le serveur n'écoute que sur `127.0.0.1`. Si vous exposez Ollama via ngrok, l'URL est publique : arrêtez la session Colab quand vous avez fini.

## 🤝 Contribuer
Issues et pull requests bienvenues. Licence : [MIT](LICENSE).

---

## Moteurs IA — intégrations conservées
Les implémentations existantes de `services/ai.py` ont été conservées sans modification : Gemini, Grok/Groq, Ollama/Qwen, BGE-M3 et mode hybride. Les URLs, payloads, paramètres, mécanismes de sélection et appels de Qwen/Ollama n'ont pas été modifiés dans cette version.

- Qwen/Ollama : `OLLAMA_HOST` et `OLLAMA_MODEL`.
- Gemini : `GEMINI_API_KEY` et `GEMINI_MODEL`.
- Groq/Grok : `GROQ_API_KEY` / `GROK_API_KEY` et modèles associés.
- Mistral/OpenRouter : `MISTRAL_API_KEY` / `OPENROUTER_API_KEY` et modèles associés.
- BGE-M3 : endpoint d'embeddings Ollama déjà présent dans le projet. Le reclassement sémantique est facultatif ; si l'endpoint est indisponible, la recherche lexicale reste utilisée.
- Mode local : extraction/récupération de passages, sans génération LLM. Les fonctions de test et de génération d'idées exigent un moteur génératif actif.

## Mémoire globale du corpus et assistant RAG
Le tableau de bord présente les métriques de couverture et permet de construire/actualiser une mémoire scientifique hiérarchique. La construction traite **tous les articles du projet**, par lots, en utilisant leurs métadonnées et abstracts, puis fusionne les synthèses intermédiaires.

Les textes intégraux PDF extraits sont parcourus localement à la demande et les passages pertinents sont récupérés dans l'ensemble du corpus. La récupération combine le classement lexical local et, lorsque l'endpoint BGE-M3 existant répond, un reclassement sémantique. L'assistant reçoit la mémoire globale et les passages pertinents, avec le titre/DOI et le niveau de preuve.

Important : construire la mémoire globale peut déclencher plusieurs appels au moteur IA selon la taille du corpus. Les abstracts et métadonnées constituent la mémoire générale ; le texte intégral est consulté à la demande. La mémoire est marquée obsolète automatiquement dès que le corpus change et doit alors être reconstruite. Un abstract ne remplace pas une lecture complète. Les réponses doivent distinguer texte intégral extrait, abstract uniquement et métadonnées uniquement.

## Recherche scientifique
Les sources interrogées automatiquement sont OpenAlex, Crossref, arXiv, Semantic Scholar, PubMed (NCBI E-utilities), Europe PMC, HAL et DOAJ (API publiques). Les résultats sont fusionnés et dédupliqués par DOI ou titre normalisé, puis classés ensemble. La page Découverte conserve aussi les liens directs vers Google Scholar, CORE, IEEE Xplore, ACM Digital Library, SpringerLink, ScienceDirect, Wiley et DOAJ.

Limites d'accès : Google Scholar ne propose pas d'API officielle publique stable ; CORE, IEEE Xplore, Springer et ScienceDirect peuvent exiger une clé, une authentification ou un accès institutionnel pour une intégration automatisée complète. Les résultats disponibles dans OpenAlex/Crossref/Semantic Scholar peuvent inclure des publications de ces éditeurs, mais cela ne signifie pas que leurs sites sont interrogés directement. Aucune nouvelle clé API n'est demandée et aucune protection de site n'est contournée. Les quotas, paywalls, licences et conditions d'accès restent applicables.

`Add Best K` signifie K nouveaux articles : les doublons déjà présents sont sautés et le parcours continue dans les résultats récupérés. Import PDF direct sans dossier obligatoire, recherche dans le corpus, suppression manuelle, lecture du texte extrait/abstract, notes de lecture persistantes par article et ouverture du PDF original sont disponibles.

## Persistance des résultats
Les recherches effectuées avec un projet actif, les analyses du corpus, les axes/requêtes rapides, les tests d'idées et les idées générées sont enregistrés dans SQLite. Le dernier résultat est rechargé à la reconnexion et l'historique des recherches et des idées générées reste consultable dans l'interface. Les discussions IA sont enregistrées dans SQLite et leur historique complet est rechargé. Les analyses ne sont pas recalculées au changement d'onglet ou à la reconnexion : elles ne sont recalculées qu'après un clic explicite sur le bouton correspondant. Les données persistent tant que le fichier `data/litreview.sqlite3` et le dossier `data/users` sont conservés.

## Research Studio
- **Tester une idée** : décompose l'idée, récupère les travaux proches dans tout le corpus, analyse les recouvrements et signale les limites de couverture. Il ne prétend jamais prouver une nouveauté absolue.
- **Générer des idées depuis les gaps** : propose cinq pistes avec problème, preuves, question, hypothèse falsifiable, contribution potentielle, méthode, baselines, datasets, protocole, métriques, risques et faisabilité.
- Les résultats doivent être confrontés à une recherche bibliographique externe plus large avant toute revendication de nouveauté.

## Analyse, exploration et exports
Les modules existants couvrent l'état de l'art, comparaison, ingestion/fiches de lecture, contradictions, gaps, qualité méthodologique, propositions, PRISMA descriptif et tendances. Le tableau de bord propose aussi une exploration lexicale indicative des mentions de méthodes/datasets, une chronologie et les publications les plus citées selon les métadonnées disponibles.

Exports : PDF bibliographique, PDF scientifique, Markdown, BibTeX, RIS et source LaTeX. Les exports Word ne sont pas générés pour éviter l'ajout d'une nouvelle dépendance.

## Limites à connaître
- Les liens externes ouvrent des pages de recherche, ils ne garantissent ni l'accès à tous les articles ni l'import automatique des résultats.
- La couverture du corpus dépend des bases existantes, des mots-clés, des filtres et des articles réellement ajoutés.
- L'exploration dataset/méthodes par mots-clés est indicative et doit être vérifiée dans les articles.
- Les nombres de citations ne constituent pas une mesure de qualité ; le projet ne reconstruit pas un graphe de citations exhaustif lorsque les références entrantes/sortantes ne sont pas disponibles.
- Les PDF scannés peuvent bénéficier d'un OCR optionnel si une installation locale de Tesseract est disponible. Sans Tesseract, seul le texte extractible nativement par PyMuPDF sera lu.
- L'application est locale : la collaboration synchronisée multi-utilisateurs et les alertes automatiques planifiées ne sont pas incluses ; les recherches suivies sont locales au navigateur.

## Sécurité et reproductibilité
Ne partagez pas votre `.env`. Vérifiez les DOI, les métadonnées, les licences des PDF et les passages sources avant d'utiliser une synthèse dans un article scientifique. Toute proposition de recherche est une hypothèse à tester, pas une preuve d'originalité.
