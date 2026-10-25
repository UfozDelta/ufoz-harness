import copy
import json
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".harness"))
from runner.executors.local import LlamaExecutor, LocalExecutor, OllamaExecutor  # noqa: E402

CASES = {
    "llama": {
        "cls": LlamaExecutor,
        "model_env": "HARNESS_LLAMA_MODEL",
        "provider": "llamacpp",
        "hint": "llama-server --models-dir",
        "single": [{"id": "qwen3", "status": "loaded", "meta": {"n_ctx": 4096}}],
        "pair": [{"id": "a", "status": "loaded"}, {"id": "b", "status": "loaded"}],
        "ctx": 4096,
        "max": 2048,
    },
    "ollama": {
        "cls": OllamaExecutor,
        "model_env": "HARNESS_OLLAMA_MODEL",
        "provider": "ollama",
        "hint": "ollama serve",
        "single": [{"name": "qwen3", "model": "qwen3"}],
        "pair": [{"name": "a", "model": "a"}, {"name": "b", "model": "b"}],
        "ctx": 32768,
        "max": 8192,
    },
}
FLAVORS = ["llama", "ollama"]


class _Server:
    """A stand-in for either local backend: the llama router routes (/models,
    /models/load, /health) and the Ollama routes (/api/tags)."""

    def __init__(self, models, health=200, tags=200, load_ok=True):
        self.models = copy.deepcopy(models)  # list of dicts, mutated by /models/load
        self.health = health
        self.tags = tags
        self.load_ok = load_ok
        self.loaded = []
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body=b""):
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def do_GET(self):
                if self.path == "/health":
                    self._send(outer.health)
                elif self.path == "/models":
                    self._send(200, json.dumps({"data": outer.models}).encode("utf-8"))
                elif self.path == "/api/tags":
                    self._send(outer.tags, json.dumps({"models": outer.models}).encode("utf-8"))
                else:
                    self._send(404, b"{}")

            def do_POST(self):
                if self.path != "/models/load":
                    self._send(404, b"{}")
                    return
                if not outer.load_ok:
                    self._send(500, b"{}")
                    return
                length = int(self.headers.get("Content-Length") or 0)
                wanted = json.loads(self.rfile.read(length) or b"{}").get("model")
                outer.loaded.append(wanted)
                for entry in outer.models:
                    if entry.get("id") == wanted or entry.get("model") == wanted:
                        entry["status"] = "loaded"
                self._send(200, b"{}")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(5)


def _executor(flavor, server, model=None):
    executor = CASES[flavor]["cls"](model)
    executor.url = server.url
    return executor


def _models_json(executor):
    return json.loads((Path(executor.env["PI_CODING_AGENT_DIR"]) / "models.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("flavor", FLAVORS)
def test_start_writes_provider_for_the_only_served_model(monkeypatch, flavor):
    cfg = CASES[flavor]
    monkeypatch.delenv(cfg["model_env"], raising=False)
    with _Server(cfg["single"]) as server:
        executor = _executor(flavor, server)
        executor.start()
        try:
            assert executor.model == f"{cfg['provider']}/qwen3"
            if flavor == "llama":
                assert server.loaded == []
            else:
                assert server.loaded == []
            config = _models_json(executor)["providers"][cfg["provider"]]
            assert config["baseUrl"] == f"{server.url}/v1"
            assert config["api"] == "openai-completions"
            model = config["models"][0]
            assert model["id"] == "qwen3"
            assert model["contextWindow"] == cfg["ctx"]
            assert model["maxTokens"] == cfg["max"]
            assert model["reasoning"] is False
        finally:
            executor.stop()


def test_start_writes_provider_and_loads_unloaded_model(monkeypatch):
    # llama-only: the router needs an explicit load step with wait behaviour
    monkeypatch.delenv("HARNESS_LLAMA_MODEL", raising=False)
    with _Server([{"id": "qwen3", "status": "not-loaded", "meta": {"n_ctx": 4096}}]) as server:
        executor = LlamaExecutor()
        executor.url = server.url
        executor.start()
        try:
            assert executor.model == "llamacpp/qwen3"
            assert server.loaded == ["qwen3"]
            config = _models_json(executor)["providers"]["llamacpp"]
            assert config["baseUrl"] == f"{server.url}/v1"
            assert config["api"] == "openai-completions"
            model = config["models"][0]
            assert model["id"] == "qwen3"
            assert model["contextWindow"] == 4096
            assert model["maxTokens"] == 2048
            assert model["reasoning"] is False
        finally:
            executor.stop()


def test_start_does_not_load_an_already_loaded_model(monkeypatch):
    # llama-only: no load call when the router already reports the model loaded
    monkeypatch.delenv("HARNESS_LLAMA_MODEL", raising=False)
    with _Server([{"id": "qwen3", "status": "loaded"}]) as server:
        executor = LlamaExecutor()
        executor.url = server.url
        executor.start()
        try:
            assert server.loaded == []
            assert _models_json(executor)["providers"]["llamacpp"]["models"][0]["contextWindow"] == 32768
        finally:
            executor.stop()


@pytest.mark.parametrize("flavor", FLAVORS)
def test_explicit_model_is_used_over_the_served_one(monkeypatch, flavor):
    cfg = CASES[flavor]
    monkeypatch.setenv(cfg["model_env"], "from-env")
    with _Server(cfg["pair"]) as server:
        executor = _executor(flavor, server, model="b")
        executor.start()
        try:
            assert executor.model == f"{cfg['provider']}/b"
        finally:
            executor.stop()


@pytest.mark.parametrize("flavor", FLAVORS)
def test_ambiguous_models_exit_listing_ids(monkeypatch, flavor):
    cfg = CASES[flavor]
    monkeypatch.delenv(cfg["model_env"], raising=False)
    with _Server(cfg["pair"]) as server:
        with pytest.raises(SystemExit) as e:
            _executor(flavor, server).start()
        assert "a" in str(e.value) and "b" in str(e.value)


@pytest.mark.parametrize("flavor", FLAVORS)
def test_no_models_exit(monkeypatch, flavor):
    cfg = CASES[flavor]
    monkeypatch.delenv(cfg["model_env"], raising=False)
    with _Server([]) as server:
        with pytest.raises(SystemExit):
            _executor(flavor, server).start()


@pytest.mark.parametrize("flavor", FLAVORS)
def test_dead_url_exits_with_the_start_command(monkeypatch, flavor):
    cfg = CASES[flavor]
    monkeypatch.delenv(cfg["model_env"], raising=False)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        dead_port = sock.getsockname()[1]
    executor = cfg["cls"]()
    executor.url = f"http://127.0.0.1:{dead_port}"
    with pytest.raises(SystemExit) as e:
        executor.start()
    message = str(e.value)
    assert executor.url in message
    assert cfg["hint"] in message


@pytest.mark.parametrize("flavor", FLAVORS)
def test_probe_true_and_false(monkeypatch, flavor):
    cfg = CASES[flavor]
    with _Server(cfg["single"], health=200, tags=200) as server:
        assert _executor(flavor, server).probe() is True
    with _Server(cfg["single"], health=503, tags=503) as server:
        assert _executor(flavor, server).probe() is False
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        dead_port = sock.getsockname()[1]
    dead = cfg["cls"]()
    dead.url = f"http://127.0.0.1:{dead_port}"
    assert dead.probe() is False


@pytest.mark.parametrize("flavor", FLAVORS)
def test_stop_removes_the_agent_dir(monkeypatch, flavor):
    cfg = CASES[flavor]
    monkeypatch.delenv(cfg["model_env"], raising=False)
    with _Server(cfg["single"]) as server:
        executor = _executor(flavor, server)
        executor.start()
        agent_dir = Path(executor.env["PI_CODING_AGENT_DIR"])
        assert agent_dir.is_dir()
        executor.stop()
        assert not agent_dir.exists()
        assert executor.env is None


@pytest.mark.parametrize("flavor", FLAVORS)
def test_run_forwards_env_to_run_pi(monkeypatch, flavor):
    cfg = CASES[flavor]
    monkeypatch.delenv(cfg["model_env"], raising=False)
    seen = {}

    def fake_run_pi(brief, log, timeout, feedback=None, session=None, raw_prompt=None, rules=None,
                    model=None, env=None):
        seen.update(model=model, env=env)
        return 0, {"input": 1}, "sid"

    # LocalExecutor inherits PiExecutor.run, which calls run_pi in the pi module's namespace
    monkeypatch.setattr("runner.executors.pi.run_pi", fake_run_pi)
    with _Server(cfg["single"]) as server:
        executor = _executor(flavor, server)
        executor.start()
        try:
            result = executor.run("brief.md", "log.txt", 60)
        finally:
            executor.stop()
    assert result.session == "sid"
    assert seen["model"] == f"{cfg['provider']}/qwen3"
    assert "PI_CODING_AGENT_DIR" in seen["env"]


def test_aliases_resolve_to_local():
    from runner.executors import REGISTRY, get
    assert REGISTRY["local"] is LocalExecutor
    assert REGISTRY["llama"] is LlamaExecutor
    assert REGISTRY["ollama"] is OllamaExecutor
    assert issubclass(LlamaExecutor, LocalExecutor)
    assert issubclass(OllamaExecutor, LocalExecutor)
    assert LocalExecutor.flavor == "llama"
    assert LlamaExecutor.flavor == "llama"
    assert OllamaExecutor.flavor == "ollama"
    assert get("local").flavor == "llama"
    assert get("llama").name == "llama"
    assert get("ollama").name == "ollama"
    assert REGISTRY["local"].thread_safe is False
