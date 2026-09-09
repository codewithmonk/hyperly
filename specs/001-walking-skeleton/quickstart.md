# Quickstart: validating the walking skeleton

Prerequisites: Rust ≥ 1.85, Python ≥ 3.13, `uv`, `maturin` 1.16. On Windows x86_64 also set `AWS_LC_SYS_PREBUILT_NASM=1` (or install NASM); on Windows arm64 install the Visual Studio "C++ Clang Compiler for Windows" component. On minimal Linux images install `ca-certificates`.

## 1. Full pipeline (maintainer; Stories 1, 6)
```bash
python scripts/pipeline.py
```
Builds the wheel, installs it into a fresh virtual environment, runs lint, type checks and the whole suite against the installed wheel. Expect: every step reports pass; running it twice gives the same result. Break a test on purpose: the run fails and names the step.

## 2. First request from a built wheel (Stories 1-3; SC-001)
```bash
maturin build --release && uv venv /tmp/qs && uv pip install --python /tmp/qs target/wheels/hyperly-*.whl
/tmp/qs/bin/python - <<'PY'
import asyncio, hyperly
print(hyperly.__version__)
with hyperly.Client() as c:
    r = c.get("http://127.0.0.1:8000/hello")      # any local test endpoint
    print(r.status_code, r.headers["content-type"], r.content)
async def main():
    async with hyperly.AsyncClient() as c:
        print((await c.get("http://127.0.0.1:8000/hello")).status_code)
asyncio.run(main())
PY
```
Expect: version printed, then identical status/headers/body from the sync and async calls. No compiler is needed in the venv.

## 3. Failure surface (Stories 4 and 5)
Against the local test endpoint, each of these raises the named `hyperly` exception, sync and async: unresolvable host → `DnsError`; closed port → `ConnectError`; silent server with `timeout=0.5` → `TimeoutError`; `"ftp://x"` → `InvalidRequestError` with no network traffic; 100 MiB body with the default limit → `BodyTooLargeError`; server closing mid-body → `TransportError`. `except hyperly.HyperlyError` catches all.

## 4. Event loop stays live (Story 6; SC-004)
Run the heartbeat test (`pytest tests/integration/test_event_loop.py`): a 10 ms ticker alongside a 1 s slow response must never show a gap above 50 ms.

## 5. Resource cleanup (Story 8; SC-005)
`pytest tests/integration/test_cleanup.py`: 1,000 mixed successful and failed requests, then open sockets, tasks and threads equal the baseline and the interpreter exits within 2 s.

## 6. Python/ABI matrix check (Story 1)
In CI, install the produced wheel on 3.13, 3.14, 3.14t and 3.15/3.15t as available, and on a 3.12 interpreter confirm installation is refused. On free-threaded builds confirm `sys._is_gil_enabled()` stays `False` after `import hyperly` (the module must not re-enable the GIL).
