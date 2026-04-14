"""Verify Ollama connection and models."""
import urllib.request
import json

BASE = "http://127.0.0.1:11434"

# 1. List models
req = urllib.request.urlopen(f"{BASE}/api/tags")
data = json.loads(req.read())
models = [m["name"] for m in data.get("models", [])]
print("Available models:")
for m in models:
    print(f"  {m}")

required = ["qwen3-coder:30b", "nomic-embed-text:latest"]
for r in required:
    status = "OK" if r in models else "MISSING"
    print(f"\n[{status}] {r}")

# 2. Quick generation test
print("\nTesting generation (qwen3-coder:30b)...")
payload = json.dumps({
    "model": "qwen3-coder:30b",
    "prompt": "Reply with one word: hello",
    "stream": False,
    "options": {"num_predict": 10}
}).encode()
req = urllib.request.Request(
    f"{BASE}/api/generate",
    data=payload,
    headers={"Content-Type": "application/json"}
)
resp = json.loads(urllib.request.urlopen(req, timeout=60).read())
print(f"Response: {resp.get('response', '').strip()}")

# 3. Quick embedding test
print("\nTesting embedding (nomic-embed-text)...")
payload = json.dumps({
    "model": "nomic-embed-text:latest",
    "prompt": "test embedding"
}).encode()
req = urllib.request.Request(
    f"{BASE}/api/embeddings",
    data=payload,
    headers={"Content-Type": "application/json"}
)
resp = json.loads(urllib.request.urlopen(req, timeout=30).read())
emb = resp.get("embedding", [])
print(f"Embedding dim: {len(emb)}  (first 3: {emb[:3]})")

print("\nAll checks passed!")
