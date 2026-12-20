"""Test manuel : embeddings BGE-M3 via Ollama (local ou Colab/ngrok)."""
import os
import requests
from dotenv import load_dotenv

load_dotenv()
host = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
model = os.getenv("BGE_MODEL", "bge-m3")

r = requests.post(
    f"{host}/api/embed",
    json={"model": model, "input": "Deep learning for automated literature review."},
    headers={"Content-Type": "application/json", "ngrok-skip-browser-warning": "true"},
    timeout=(10, 90),
)
print("Code HTTP :", r.status_code)
try:
    emb = r.json()["embeddings"][0]
    print("OK — dimension :", len(emb))
except Exception:
    print("Erreur :", r.text[:300])
