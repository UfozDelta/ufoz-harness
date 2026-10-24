# Plan: local-executor
## Goal
Merge executors llama.py + ollama.py into one `local.py`. `--executor local[:model]`; `llama`/`ollama` stay as aliases. Net fewer lines.

## Decisions
- New `.harness/runner/executors/local.py`: `class LocalExecutor(PiExecutor)`, `name="local"`, `thread_safe=False`, class attr `flavor="llama"`. Shared `_http(url, path, body=None, timeout=30)`, `_entries`, `_model_id`, one `start/stop/probe/_list_models/_provider_config`. Keep PiExecutor interface, `self.requested/model/url/_config/env`.
- `FLAVORS` dict keyed `llama`/`ollama` holds the differences, copied verbatim from old modules: default URL, URL env, MODEL env, list path (`/models` vs `/api/tags`), probe path (`/health` vs `/api/tags`), provider id (`llamacpp` vs `ollama`), apiKey (`local` vs `ollama`), tempdir prefix, start hint text, `_model_id` key order, ctx from `meta.n_ctx` (llama) vs DEFAULT_CTX (ollama), router load step (llama only: `_status`, `_load`, `READY_STATUSES`, `LOAD_TIMEOUT`; skip for ollama).
- `class LlamaExecutor(LocalExecutor): name="llama"; flavor="llama"` and `OllamaExecutor` likewise (alias; 2 lines each). `LocalExecutor` itself = llama flavor. REGISTRY gets `"local"`, keeps `"llama"`, `"ollama"`.
- Env vars unchanged: HARNESS_LLAMA_URL/MODEL, HARNESS_OLLAMA_URL/MODEL. No new env var. Error message prefixes use `self.name`; model-pick hint names `--executor <name>:<model>` and the flavor's MODEL env.
- Delete `llama.py`, `ollama.py`, `tests/test_llama_executor.py`, `tests/test_ollama_executor.py`. New `tests/test_local_executor.py` keeps every old test case, parametrized over flavor (shared fake server, one per flavor). Name the new alias test `test_aliases_resolve_to_local`.
Verified: `get(name, **opts)` and `REGISTRY[x].thread_safe` used by cli.py:233,277 (`grep REGISTRY .harness/runner/cli.py`)
Verified: tests/test_harness_suite.py uses names `llama`/`ollama` and env URLs only
Unverified: bench/suite LOCAL_URLS needs no change (aliases keep working)
Later: add `local` to watch.py EXECUTORS; HARNESS.md/MAIN.md wording; docs/ARCHITECTURE.md rewrite

## interfaces
- `from runner.executors import get, REGISTRY`; `get("local"|"llama"|"ollama", model=None)`.
- `from runner.executors.local import LocalExecutor, LlamaExecutor, OllamaExecutor`.

## T1 local backend
FILES: .harness/runner/executors/local.py, .harness/runner/executors/__init__.py
MUST:
- local.py as in Decisions; `__init__` imports from `.local`, no longer from `.llama`/`.ollama`; REGISTRY has local, llama, ollama.
- llama flavor keeps load/wait behaviour; ollama flavor never calls `/models/load`.
- no server -> `sys.exit` with start hint; several/no models -> exit listing ids.
TEST: python -c "import sys; sys.path.insert(0,'.harness'); from runner.executors import REGISTRY as R; assert R['llama'].flavor=='llama' and R['ollama'].flavor=='ollama' and R['local'].thread_safe is False and R['ollama']().name=='ollama'"

## T2 merge tests
FILES: tests/test_local_executor.py, tests/test_llama_executor.py, tests/test_ollama_executor.py
MUST:
- one file, old cases parametrized over both flavors; llama-only cases (load, already loaded) stay llama-only.
- add `test_aliases_resolve_to_local`.
- delete the two old test files.
TEST: python -m pytest tests/test_local_executor.py -q -k "aliases_resolve_to_local"

## T3 drop old modules
FILES: .harness/runner/executors/llama.py, .harness/runner/executors/ollama.py
MUST: delete both files; nothing imports them.
TEST: python -c "import sys,pathlib; sys.path.insert(0,'.harness'); assert not pathlib.Path('.harness/runner/executors/llama.py').exists() and not pathlib.Path('.harness/runner/executors/ollama.py').exists(); import runner.executors"

## T4 cli help and selftest
FILES: .harness/runner/cli.py, .harness/selftest.py
MUST:
- cli.py `--executor` help (~76-83): backends list `local` (pi driving a local llama.cpp router or Ollama server; `local:<model>`), note `llama`/`ollama` are aliases; env var names kept. Shorter than now.
- selftest note loop: one `local` note when neither `llama-server` nor `ollama` is on PATH.
TEST: python -c "import sys; sys.path.insert(0,'.harness'); import ast; [ast.parse(open(f,encoding='utf-8').read()) for f in ('.harness/runner/cli.py','.harness/selftest.py')]" && python .harness/run_plan.py --help

## T5 docs
FILES: README.md
MUST:
- executor list, Executors details, env table and Requirements: merge llama + ollama sections into one `local` section (flavors, aliases, env vars unchanged). Fewer lines.
TEST: python -c "t=open('README.md',encoding='utf-8').read(); assert '--executor local' in t and t.count('<summary>ollama details</summary>')==0"

## T6 write summary
FILES: .harness/plans/local-executor/SUMMARY.md
MUST: write <= 600 chars covering what was made, which files, and how it was wired; run the build if any and add a line `BUILD: pass` or `BUILD: fail <first error line>` to SUMMARY.md. The build result never fails the task.
TEST: python -c "from pathlib import Path; p=Path('.harness/plans/local-executor/SUMMARY.md'); assert p.exists() and len(p.read_text(encoding='utf-8')) <= 600"
