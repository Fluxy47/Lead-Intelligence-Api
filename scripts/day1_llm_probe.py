"""Day 1 probe: one raw LLM call, printing everything we get back."""

import json
import os
import time
from pathlib import Path
from dotenv import load_dotenv

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

API_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"
MAX_COMPLETION_TOKENS = 1024
TIMEOUT_SECONDS = 30.0


def main() -> None:
    """Send one raw request and print everything that comes back."""
    api_key = os.environ["GROQ_API_KEY"]

    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": "You are a concise assistant."},
            {"role": "user", "content": "In one sentence, what is a sales lead?"},
        ],
        "temperature": 0,
        "max_completion_tokens": MAX_COMPLETION_TOKENS,
    }
    headers = {"Authorization": f"Bearer {api_key}"}

    start = time.perf_counter()
    response = httpx.post(API_URL, json=payload, headers=headers, timeout=TIMEOUT_SECONDS)
    elapsed = time.perf_counter() - start

    print(f"HTTP {response.status_code} in {elapsed:.2f}s")
    if response.status_code == 200:
        print(json.dumps(response.json(), indent=2))
    else:
        print(response.text)


if __name__ == "__main__":
    main()