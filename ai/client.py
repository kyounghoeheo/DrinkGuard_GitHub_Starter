"""Only send credentials and images to the project's HTTPS endpoint."""
import os
from pathlib import Path
from time import sleep

import requests

MODEL = "furiosa-ai/gemma-4-31B-it-FP8-block"
EXAONE = "furiosa-ai/EXAONE-4.5-33B-FP8"
MODELS = {"gemma": MODEL, "exaone": EXAONE}
BASE = "https://endpoint.access.furiosa.dev/v1"
KEYFILE = Path(__file__).resolve().parents[1] / "furiosa_api_key_DONOTCOMMIT.txt"


class Failure(Exception):
    pass


def credential():
    key = os.getenv("FURIOSA_API_KEY", "").strip()
    if not key:
        try:
            key = KEYFILE.read_text(encoding="utf-8-sig").strip()
        except (OSError, UnicodeError):
            raise Failure("missing_key") from None
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise Failure("invalid_key")
    return key


def request(path, body=None):
    if path not in ("/models", "/chat/completions"):
        raise Failure("bad_path")
    headers = {"Authorization": "Bearer " + credential()}
    for attempt in range(2):
        try:
            r = requests.request("GET" if body is None else "POST", BASE + path,
                                 headers=headers, json=body, timeout=(5, 90 if body and body.get("model") == EXAONE else 40),
                                 allow_redirects=False)
            if r.status_code == 200:
                try:
                    return r.json()
                except ValueError:
                    raise Failure("invalid_response") from None
            reason = f"http_{r.status_code}"
            if r.status_code not in (408, 429, 500, 502, 503, 504):
                raise Failure(reason)
        except requests.RequestException:
            reason = "connection_error"
        if attempt:
            raise Failure(reason)
        sleep(1)


def chat(prompt, images=(), tokens=512, *, model=MODEL, thinking=False):
    if model not in MODELS.values():
        raise Failure("invalid_model")
    if model == EXAONE:
        tokens = max(tokens, 4096)
    parts = [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + im}}
             for im in images]
    parts.append({"type": "text", "text": prompt})
    body = dict(
        model=model, temperature=0, max_tokens=tokens,
        messages=[{"role": "user", "content": parts}])
    if model == EXAONE and not thinking:
        body["chat_template_kwargs"] = {"enable_thinking": False}
    response = request("/chat/completions", body)
    try:
        choice = response["choices"][0]
        if choice.get("finish_reason") == "length":
            raise Failure("token_limit")
        result = choice["message"]["content"]
        # Some servers also place a thinking prefix in content. Never persist it.
        if isinstance(result, str):
            result = result.rsplit("</think>", 1)[-1]
            if "<think>" in result:
                raise Failure("incomplete_response")
        if not isinstance(result, str) or not result.strip():
            raise Failure("empty_response")
        return result.strip()
    except (KeyError, TypeError, IndexError):
        raise Failure("invalid_response") from None

