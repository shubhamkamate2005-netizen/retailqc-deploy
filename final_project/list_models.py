"""Print the Gemini model names your API key can use.   Run:  python list_models.py"""
import sys

import requests

from config import Config

if not Config.GEMINI_API_KEY:
    sys.exit("GEMINI_API_KEY is empty. Add it to the .env file first.")

r = requests.get(
    "https://generativelanguage.googleapis.com/v1beta/models",
    headers={"x-goog-api-key": Config.GEMINI_API_KEY},
    params={"pageSize": 200},
    timeout=30,
)
if r.status_code != 200:
    sys.exit(f"Error {r.status_code}: {r.text[:300]}")

names = sorted(
    m["name"].split("/", 1)[1]
    for m in r.json().get("models", [])
    if "generateContent" in m.get("supportedGenerationMethods", [])
)
print("Models you can put in GEMINI_MODEL (in .env):\n")
print("\n".join(names))
