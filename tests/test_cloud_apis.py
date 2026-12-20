from dotenv import load_dotenv
load_dotenv()
import os
import socket
import requests
import urllib3.util.connection as urllib3_cn


def allowed_gai_family():
    return socket.AF_INET


urllib3_cn.allowed_gai_family = allowed_gai_family

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
if not GEMINI_API_KEY or not GROQ_API_KEY:
    raise SystemExit("Configurez GEMINI_API_KEY et GROQ_API_KEY dans .env avant le test.")

print("=== 1. Test de l'API Gemini ===", flush=True)

# On cible directement les modèles textuels et récents (on évite 'tts')
gemini_candidates = [
    "gemini-2.5-flash-lite",
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
]

success_gemini = False
for model in gemini_candidates:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
    try:
        res = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": "Dis bonjour en une phrase."}]}]
            },
            timeout=(5, 15),  # 15 secondes pour laisser le temps de répondre
        )
        if res.status_code == 200:
            reply = res.json()["candidates"][0]["content"]["parts"][0]["text"]
            print(f"✅ Succès Gemini ({model}) :", reply.strip(), flush=True)
            success_gemini = True
            break
        else:
            print(f"⚠️ {model} -> Code {res.status_code}", flush=True)
    except Exception as e:
        print(f"⚠️ {model} -> Erreur réseau : {e}", flush=True)

if not success_gemini:
    print("❌ Tous les modèles Gemini testés ont échoué.")

print("\n" + "=" * 40 + "\n", flush=True)

print("=== 2. Test de l'API Groq ===", flush=True)
groq_headers = {
    "Authorization": f"Bearer {GROQ_API_KEY}",
    "Content-Type": "application/json",
}

try:
    list_groq = requests.get(
        "https://api.groq.com/openai/v1/models", headers=groq_headers, timeout=10
    )
    if list_groq.status_code == 200:
        valid_groq = [
            m["id"]
            for m in list_groq.json().get("data", [])
            if not any(
                x in m["id"].lower()
                for x in ["whisper", "guard", "tts", "playai"]
            )
        ]
        if valid_groq:
            chosen = valid_groq[0]
            res = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers=groq_headers,
                json={
                    "model": chosen,
                    "messages": [
                        {"role": "user", "content": "Dis bonjour en une phrase."}
                    ],
                },
                timeout=(5, 15),
            )
            if res.status_code == 200:
                reply = res.json()["choices"][0]["message"]["content"]
                print(f"✅ Succès Groq ({chosen}) :", reply.strip(), flush=True)
            else:
                print(f"❌ Erreur Groq ({res.status_code}) :", res.text, flush=True)
    else:
        print(f"❌ Erreur clé Groq ({list_groq.status_code})", flush=True)
except Exception as e:
    print(f"❌ Erreur réseau Groq : {e}", flush=True)