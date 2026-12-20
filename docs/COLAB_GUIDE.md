# 🚀 Guide complet : héberger Qwen 2.5 + BGE-M3 sur Google Colab et le brancher à LitReview AI

**Pourquoi Colab ?** Un GPU gratuit (T4) fait tourner le modèle bien plus vite qu'un PC sans carte graphique, et ton ordinateur reste libre. Le principe : Colab lance **Ollama** (qui sert les modèles), **ngrok** lui donne une URL publique, et LitReview AI (sur ton PC) appelle cette URL.

```
 Ton PC (LitReview AI)  ──HTTPS──►  URL ngrok  ──►  Colab (Ollama + Qwen2.5 + BGE-M3 sur GPU T4)
```

Temps total la première fois : **~10 minutes** (le téléchargement des modèles prend 3-5 min).

---

## Étape 1 — Créer un compte ngrok et récupérer ton authtoken

> Le « token API » dont tu parles s'appelle ici **Authtoken** ngrok. Il est gratuit.

1. Va sur **https://ngrok.com** → **Sign up** (Google, GitHub ou e-mail).
2. Confirme ton e-mail si demandé.
3. Une fois connectée, ouvre **https://dashboard.ngrok.com/get-started/your-authtoken**
   (ou menu de gauche : *Getting Started* → *Your Authtoken*).
4. Clique sur l'icône **Copy** à côté du token (il ressemble à `2abc...XYZ_1234...`).
5. Garde-le sous la main : **ne le colle jamais dans le code, ni sur GitHub, ni dans un chat public**.

> 🔒 Si ton token a fuité : même page → **Reset Authtoken**.

---

## Étape 2 — Ouvrir le notebook dans Colab

**Option A (depuis GitHub, le plus simple)**
1. Ouvre https://colab.research.google.com
2. **Fichier → Ouvrir le notebook → onglet GitHub**
3. Colle l'URL de ton dépôt, choisis `colab/ollama_colab.ipynb`.

**Option B (depuis ton PC)**
1. https://colab.research.google.com → **Fichier → Importer le notebook → Importer**
2. Sélectionne `colab/ollama_colab.ipynb`.

---

## Étape 3 — Activer le GPU

1. Menu **Exécution → Modifier le type d'exécution**
2. **Accélérateur matériel : GPU T4** → **Enregistrer**

> Sans GPU, Qwen 7B sera très lent. Si le T4 est indisponible (quota gratuit atteint), réessaie plus tard ou utilise `qwen2.5:3b`.

---

## Étape 4 — Enregistrer ton token ngrok dans les Secrets Colab (recommandé)

1. Dans Colab, clique sur l'icône **🔑 Secrets** (barre latérale gauche).
2. **+ Ajouter un nouveau secret**
   - **Nom** : `NGROK_TOKEN` (exactement, en majuscules)
   - **Valeur** : colle ton authtoken
3. Active l'interrupteur **« Accès au notebook »**.

> Si tu sautes cette étape, le notebook te demandera le token dans une zone de saisie masquée à chaque lancement. Ça marche aussi.

---

## Étape 5 — Lancer les cellules

Exécute **dans l'ordre** (bouton ▶ de chaque cellule, ou **Exécution → Tout exécuter**) :

| Cellule | Rôle | Durée |
|---|---|---|
| 1 | Installe Ollama et pyngrok | ~1 min |
| 2 | Démarre Ollama, télécharge **Qwen2.5 7B** et **BGE-M3**, crée l'URL publique | 3-5 min |
| 3 | Teste que la génération et les embeddings répondent | ~30 s |

À la fin de la cellule 2, tu verras :

```
✅ URL de votre serveur Ollama : https://xxxx-xx-xx-xx-xx.ngrok-free.app
➡️  Mettez dans .env :  OLLAMA_HOST=https://xxxx-xx-xx-xx-xx.ngrok-free.app
```

**Copie cette URL** (sans `/` à la fin).

Si Colab demande l'accès aux secrets → **Autoriser**.

---

## Étape 6 — Coller l'URL dans le `.env` de LitReview AI

1. Dans le dossier du projet, copie le modèle de configuration :
   - Windows : `copy .env.example .env`
   - Mac/Linux : `cp .env.example .env`
2. Ouvre `.env` avec un éditeur (Bloc-notes, VS Code…).
3. Remplace la ligne `OLLAMA_HOST` par ton URL :

```env
AI_PROVIDER=ollama
OLLAMA_HOST=https://xxxx-xx-xx-xx-xx.ngrok-free.app
OLLAMA_MODEL=qwen2.5:7b
BGE_MODEL=bge-m3
```

Points importants :
- **Pas d'espace** autour du `=`, **pas de guillemets**, **pas de `/` final**.
- `AI_PROVIDER=ollama` force l'utilisation de Colab. Avec `auto`, l'app choisit un moteur disponible parmi ceux configurés.
- Les clés Gemini/Groq peuvent rester vides.

---

## Étape 7 — Vérifier la connexion

Depuis le dossier du projet :

```bash
python tests/test_ollama.py     # doit afficher une réponse du modèle
python tests/test_bge.py        # doit afficher « OK — dimension : 1024 »
```

Puis lance l'application :

```bash
python app.py
```

Dans l'interface, le moteur affiché doit être **Ollama / Qwen (distant)**.

---

## À chaque nouvelle session

L'URL ngrok **change à chaque fois** que tu relances le notebook (version gratuite). Donc :

1. Relance les cellules 2 et 3 dans Colab.
2. Copie la nouvelle URL dans `.env` (`OLLAMA_HOST`).
3. Redémarre `python app.py` (le `.env` est lu au démarrage).

Les modèles sont re-téléchargés à chaque session Colab (le disque est réinitialisé) : compte ~3-5 min.

---

## 🛠️ Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| `ERR_NGROK_4018` / authtoken invalide | Token mal copié ou secret mal nommé | Vérifie que le secret s'appelle exactement `NGROK_TOKEN` et que « Accès au notebook » est activé ; recopie le token |
| « Ollama ne répond pas sur l'adresse configurée » dans l'app | URL périmée (session Colab arrêtée) | Relance le notebook, mets la nouvelle URL dans `.env`, redémarre l'app |
| Réponse HTML au lieu de JSON | Page d'avertissement ngrok | Le code envoie déjà l'en-tête `ngrok-skip-browser-warning` ; vérifie que l'URL est complète (`https://...`) |
| Erreur `403 Forbidden` | Ollama refuse l'en-tête Host de ngrok | Dans le notebook, remplace `ngrok.connect(11434)` par `ngrok.connect(11434, host_header="localhost:11434")` |
| `model not found` | Modèle pas téléchargé | Relance la cellule 2 ; vérifie `OLLAMA_MODEL=qwen2.5:7b` |
| Très lent | Pas de GPU | Exécution → Modifier le type d'exécution → GPU T4 |
| Premier appel très long (20-30 s) | Chargement du modèle en mémoire | Normal, les suivants sont rapides |
| Colab s'arrête tout seul | Inactivité / quota gratuit | Garde l'onglet ouvert ; réessaie plus tard |
| `RESOURCE_EXHAUSTED` / GPU indisponible | Quota T4 épuisé | Attends quelques heures ou passe à `qwen2.5:3b` (change aussi `OLLAMA_MODEL`) |

---

## ⚠️ Sécurité et bonnes pratiques

- L'URL ngrok est **publique** : toute personne qui la connaît peut utiliser ton Ollama. Ne la partage pas et arrête la session Colab quand tu as fini (**Exécution → Se déconnecter et supprimer l'environnement d'exécution**).
- Ne publie jamais ton `.env` ni ton authtoken.
- Respecte les conditions d'utilisation de Google Colab (usage interactif ; éviter de laisser tourner inutilement).

---

## 💻 Alternative : Ollama en local (sans Colab)

Si ton PC a assez de RAM/GPU :

```bash
# 1. Installer Ollama : https://ollama.com/download
ollama pull qwen2.5:7b
ollama pull bge-m3
```
```env
OLLAMA_HOST=http://localhost:11434
```
Pas de ngrok nécessaire dans ce cas.
