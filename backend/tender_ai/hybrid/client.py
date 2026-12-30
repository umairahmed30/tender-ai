"""Call an OpenAI-compatible chat model and keep every answer on disk.

Settings: TENDER_LLM_API_KEY, TENDER_LLM_MODEL and TENDER_LLM_BASE_URL. The key is
only sent as a header. It is never written to the cache, the audit files or the log.
"""

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

from tender_ai.core.config import DATA_DIR

logger = logging.getLogger(__name__)
DEFAULT_URL = "https://api.openai.com/v1"
TIMEOUT = 180
TRIES = 4
FORMATS = ("json_schema", "json_object", None)


class LLMError(RuntimeError):
    """The model gave no usable answer."""


def configured():
    return bool(os.getenv("TENDER_LLM_API_KEY") and os.getenv("TENDER_LLM_MODEL"))


class Client:
    """Talk to an LLM service that understands the OpenAI format. Its answers are cached on disk."""

    def __init__(self, *, post=None, cache=None, sleep=time.sleep):
        self.model = os.getenv("TENDER_LLM_MODEL", "")
        self.url = os.getenv("TENDER_LLM_BASE_URL", DEFAULT_URL).rstrip("/")
        self.cache = Path(cache or DATA_DIR / "hybrid" / "answers")
        self._post, self._sleep = post, sleep
        self._format, self._temperature = 0, True

    def _send(self, body):
        """Send one request. Short problems are tried again, with a longer pause each time."""
        import requests

        post = self._post or requests.post
        headers = {
            "Authorization": f"Bearer {os.getenv('TENDER_LLM_API_KEY')}",
            "Content-Type": "application/json",
        }
        for attempt in range(TRIES):
            last = attempt == TRIES - 1
            try:
                response = post(f"{self.url}/chat/completions", headers=headers, json=body, timeout=TIMEOUT)
            except requests.RequestException as exc:
                if last:
                    raise LLMError(f"No connection to the model ({type(exc).__name__}).") from exc
                self._sleep(2**attempt)
                continue
            if response.status_code in (408, 409, 429) or response.status_code >= 500:
                if last:
                    raise LLMError(f"The model service answered {response.status_code}.")
                wait = str(response.headers.get("Retry-After", ""))
                self._sleep(min(int(wait), 60) if wait.isdigit() else 2 ** (attempt + 1))
                continue
            return response
        raise AssertionError  # pragma: no cover

    def _body(self, system, user, schema):
        """Build the request. Services differ in how strictly they can be told the form of the answer."""
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if self._temperature:
            body["temperature"] = 0
        kind = FORMATS[self._format]
        if kind == "json_schema":
            body["response_format"] = {
                "type": kind,
                "json_schema": {"name": "tender_facts", "strict": True, "schema": schema},
            }
        elif kind:
            body["response_format"] = {"type": kind}
        return body

    def ask(self, system, user, schema):
        """Return {content, usage, model, cached, request}. The same question is only paid for once."""
        question = json.dumps(
            [self.url, self.model, system, user, schema], sort_keys=True, ensure_ascii=False
        )
        name = hashlib.sha256(question.encode()).hexdigest()
        file = self.cache / f"{name}.json"
        if file.is_file():
            return {**json.loads(file.read_text(encoding="utf-8")), "cached": True}
        while True:
            response = self._send(self._body(system, user, schema))
            if response.status_code == 400:
                # Not every service knows a fixed schema or a temperature. Try the next simpler request.
                message = response.text.lower()
                if self._temperature and "temperature" in message:
                    self._temperature = False
                    continue
                if self._format < len(FORMATS) - 1 and ("response_format" in message or "schema" in message):
                    self._format += 1
                    continue
            if response.status_code != 200:
                # The text can repeat parts of the request, so only the status is shown.
                hint = " Check the key." if response.status_code in (401, 403) else ""
                raise LLMError(f"The model service answered {response.status_code}.{hint}")
            break
        try:
            data = response.json()
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("The model service sent an unknown answer.") from exc
        if not content or choice.get("finish_reason") == "length":
            raise LLMError("The answer of the model is empty or cut off.")
        read_items(content)  # An unreadable answer is not kept, so the next run asks again.
        result = dict(
            request=name,
            model=data.get("model") or self.model,
            content=content,
            usage=data.get("usage") or {},
            settings=dict(format=FORMATS[self._format], temperature=0 if self._temperature else None),
        )
        self.cache.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", dir=self.cache, encoding="utf-8", delete=False) as temporary:
            json.dump(result, temporary, ensure_ascii=False, indent=2)
        Path(temporary.name).replace(file)
        return {**result, "cached": False}


def read_items(content):
    """Read the list of answers. Some models wrap JSON in a code block."""
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    try:
        items = json.loads(text)["items"]
    except (ValueError, KeyError, TypeError) as exc:
        raise LLMError("The answer of the model is not the expected JSON.") from exc
    if not isinstance(items, list):
        raise LLMError("The answer of the model is not the expected JSON.")
    return items
