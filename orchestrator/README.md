# Light orchestrator (rewrite stage 1)

Stdlib-only Python core for low-RAM hardware (target: Lenovo G480, 4 GiB).
No UI yet. One account, one running task at a time; later stages add the
remote parallel workers, MCP/REST, and the Tauri controller.

Features: employee files (`IDENTITY.md`, `SOUL.md`, `MEMORY.md`, `skills/`),
SQLite WAL task queue, idempotent `request_id`, worker lease with crash
recovery (expired lease requeues, never duplicates).

```bash
python3 -m orchestrator employee researcher
python3 -m orchestrator assign researcher "summarize X" --request-id job-1
python3 -m orchestrator list
python3 -m orchestrator status
python3 -m orchestrator claim            # worker side
python3 -m orchestrator finish T-0001 --result "done"
```

State lives in `$MUSE4AI_HOME` (default `~/.local/share/muse4ai-light`),
override with `--home`. Session credentials never belong in this repo.

Tests: `python3 -m unittest discover -s tests -v`
