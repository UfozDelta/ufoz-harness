"""The local executor: pi is the transport, a user-started local server is the model.

Two flavors share one backend. The ``llama`` flavor drives a local llama.cpp
``llama-server`` in router mode over its OpenAI-compatible API (with a router
load step); the ``ollama`` flavor drives an Ollama server (which loads models on
first use, so there is no load step). ``LocalExecutor`` itself is the llama
flavor; ``LlamaExecutor``/``OllamaExecutor`` are thin aliases. pi talks to
either server through a custom provider written into a throwaway
PI_CODING_AGENT_DIR, so the global ~/.pi/agent config is never touched.
"""
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from .pi import PiExecutor

DEFAULT_CTX = 32768
MAX_TOKENS = 8192
LOAD_TIMEOUT = 300
READY_STATUSES = ("loaded", "sleeping")

FLAVORS = {
    "llama": {
        "default_url": "http://127.0.0.1:8080",
        "url_env": "HARNESS_LLAMA_URL",
        "model_env": "HARNESS_LLAMA_MODEL",
        "list_path": "/models",
        "probe_path": "/health",
        "provider": "llamacpp",
        "api_key": "local",
        "tmp_prefix": "harness-llama-",
        "no_server": "no llama-server at",
        "hint": "llama-server --models-dir <dir with the GGUF> --jinja --port 8080",
        "id_keys": ("id", "model"),
        "use_meta_ctx": True,
        "load": True,
    },
    "ollama": {
        "default_url": "http://127.0.0.1:11434",
        "url_env": "HARNESS_OLLAMA_URL",
        "model_env": "HARNESS_OLLAMA_MODEL",
        "list_path": "/api/tags",
        "probe_path": "/api/tags",
        "provider": "ollama",
        "api_key": "ollama",
        "tmp_prefix": "harness-ollama-",
        "no_server": "no Ollama server at",
        "hint": "ollama serve   (then `ollama pull <model>`)",
        "id_keys": ("model", "name"),
        "use_meta_ctx": False,
        "load": False,
    },
}


def _http(url, path, body=None, timeout=30):
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data is not None else {}
    request = urllib.request.Request(f"{url}{path}", data=data, headers=headers,
                                     method="GET" if body is None else "POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
    return json.loads(raw) if raw else None


def _entries(payload):
    """`/models` answers a list or an object wrapping it under data/models;
    `/api/tags` answers `{"models": [...]}`; a bare list is accepted too."""
    if isinstance(payload, list):
        return [m for m in payload if isinstance(m, dict)]
    if isinstance(payload, dict):
        for key in ("data", "models"):
            if isinstance(payload.get(key), list):
                return [m for m in payload[key] if isinstance(m, dict)]
    return []


def _model_id(entry, flavor="llama"):
    for key in FLAVORS[flavor]["id_keys"]:
        if entry.get(key):
            return entry.get(key)
    return ""


def _status(entry):
    """The router reports `status: {"value": "loaded", ...}`; older builds a plain string."""
    status = entry.get("status") or entry.get("state") or ""
    if isinstance(status, dict):
        status = status.get("value") or ""
    return str(status).lower()


def _context_window(entry):
    value = (entry.get("meta") or {}).get("n_ctx")
    return value if isinstance(value, int) and value > 0 else DEFAULT_CTX


class LocalExecutor(PiExecutor):
    name = "local"
    flavor = "llama"
    thread_safe = False  # one CPU/GPU slot: a plan may not run tasks in parallel

    def __init__(self, model=None):
        cfg = FLAVORS[self.flavor]
        self.requested = model or os.environ.get(cfg["model_env"]) or None
        self.model = self.requested
        self.url = os.environ.get(cfg["url_env"]) or cfg["default_url"]
        self._config = None
        self.env = None

    def start(self):
        """Point pi at the local server: resolve the model, write a private models.json,
        and for the llama flavor make the router load that model (router mode does not
        autoload --models-dir models; Ollama loads on first use)."""
        cfg = FLAVORS[self.flavor]
        entries = self._list_models()
        wanted = self.requested
        if not wanted:
            ids = [_model_id(m, self.flavor) for m in entries if _model_id(m, self.flavor)]
            if len(ids) == 1:
                wanted = ids[0]
            else:
                sys.exit(f"{self.name}: cannot pick a model on {self.url}: {len(ids)} served "
                         f"({', '.join(ids) or 'none'}). Pass --executor {self.name}:<model> or "
                         f"set {cfg['model_env']}.")
        if cfg["load"]:
            self._load(wanted, entries)
        self.model = f"{cfg['provider']}/{wanted}"
        self._config = tempfile.TemporaryDirectory(prefix=cfg["tmp_prefix"])
        agent_dir = Path(self._config.name)
        (agent_dir / "models.json").write_text(
            json.dumps(self._provider_config(wanted, entries), indent=2) + "\n", encoding="utf-8")
        self.env = {"PI_CODING_AGENT_DIR": str(agent_dir)}

    def stop(self):
        if self._config is not None:
            self._config.cleanup()
            self._config = None
        self.env = None

    def probe(self) -> bool:
        """The server answers the flavor's probe path with 200 while it is up;
        there are no remote rate limits."""
        cfg = FLAVORS[self.flavor]
        try:
            with urllib.request.urlopen(f"{self.url}{cfg['probe_path']}", timeout=10) as response:
                return response.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def _list_models(self):
        cfg = FLAVORS[self.flavor]
        try:
            payload = _http(self.url, cfg["list_path"], timeout=10)
        except (urllib.error.URLError, OSError, ValueError) as e:
            sys.exit(f"{self.name}: {cfg['no_server']} {self.url} ({e}). Start one with:\n"
                     f"  {cfg['hint']}")
        return _entries(payload)

    def _load(self, wanted, entries):
        entry = next((m for m in entries if _model_id(m, self.flavor) == wanted), None)
        if entry is not None and _status(entry) in READY_STATUSES:
            return
        try:
            _http(self.url, "/models/load", {"model": wanted}, timeout=60)
        except (urllib.error.URLError, OSError, ValueError) as e:
            sys.exit(f"{self.name}: {self.url} refused to load model {wanted!r} ({e})")
        deadline = time.monotonic() + LOAD_TIMEOUT
        while True:
            entries = _entries(_http(self.url, "/models", timeout=10))
            entry = next((m for m in entries if _model_id(m, self.flavor) == wanted), None)
            if entry is not None and _status(entry) in READY_STATUSES:
                return
            if time.monotonic() > deadline:
                sys.exit(f"{self.name}: model {wanted!r} was not loaded after {LOAD_TIMEOUT}s "
                         f"on {self.url}")
            time.sleep(0.5)

    def _provider_config(self, wanted, entries):
        cfg = FLAVORS[self.flavor]
        entry = next((m for m in entries if _model_id(m, self.flavor) == wanted), {})
        ctx = _context_window(entry) if cfg["use_meta_ctx"] else DEFAULT_CTX
        return {"providers": {cfg["provider"]: {
            "baseUrl": f"{self.url}/v1",
            "api": "openai-completions",
            "apiKey": cfg["api_key"],
            "models": [{
                "id": wanted,
                "reasoning": False,
                "input": ["text"],
                "contextWindow": ctx,
                "maxTokens": min(MAX_TOKENS, ctx // 2),
                "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
            }],
        }}}


class LlamaExecutor(LocalExecutor):
    name = "llama"; flavor = "llama"


class OllamaExecutor(LocalExecutor):
    name = "ollama"; flavor = "ollama"
