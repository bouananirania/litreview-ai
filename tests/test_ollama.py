"""Test manuel : génération via Ollama (local ou Colab/ngrok).
Usage : OLLAMA_HOST=https://xxxx.ngrok-free.app python tests/test_ollama.py
"""
import os
import requests
from dotenv import load_dotenv

load_dotenv()
host = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
model = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")

r = requests.post(
    f"{host}/api/generate",
    json={"model": model, "prompt": "Explique le deep learning en trois phrases.", "stream": False},
    headers={"ngrok-skip-browser-warning": "true"},
    timeout=120,
)
print("Code HTTP :", r.status_code)
try:
    print(r.json().get("response", r.text[:300]))
except Exception:
    print("Réponse non-JSON :", r.text[:300])
