"""Check the LiteLLM proxy.

    python3 scripts/check-litellm.py http://127.0.0.1:4000              # the alias is served
    python3 scripts/check-litellm.py http://127.0.0.1:4000 --completion # also call the model

Reads LITELLM_MASTER_KEY from the environment. The completion check needs
LITELLM_PROVIDER_API_KEY to be set for the proxy in .env.
"""

import argparse
import json
import os
from urllib.request import Request, urlopen

ALIAS = "listings-llm"


def call(url, key, path, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    with urlopen(Request(f"{url}{path}", data=data, headers=headers), timeout=60) as response:
        return json.load(response)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--completion", action="store_true")
    args = parser.parse_args()
    url, key = args.url.rstrip("/"), os.environ["LITELLM_MASTER_KEY"]

    models = [model["id"] for model in call(url, key, "/v1/models")["data"]]
    assert models == [ALIAS], models
    print(f"LiteLLM serves the {ALIAS} alias.")

    if args.completion:
        reply = call(
            url,
            key,
            "/v1/chat/completions",
            {
                "model": ALIAS,
                "max_tokens": 20,
                "messages": [{"role": "user", "content": "Reply with the single word: ready"}],
            },
        )
        print("Model replied:", reply["choices"][0]["message"]["content"].strip())
