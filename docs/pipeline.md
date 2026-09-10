# Build and test pipeline

One command does everything: lint, `cargo test`, build the wheel, install it into a fresh virtual environment, run the packaging, unit and integration tests against the *installed* wheel.

```bash
uv sync --group dev          # once: pytest, ruff, mypy, maturin, ...
cargo install cargo-deny --locked   # once
uv run python scripts/pipeline.py
```
Each step prints PASS/FAIL with its duration and the run stops at the first failure. `PIPELINE_PYTHON=3.14t uv run python scripts/pipeline.py` builds and tests for another interpreter; `PIPELINE_INJECT_FAILURE=<step>` forces a failure (`lint` fails every lint step); `--only <prefix>` runs matching steps only.

## Prerequisites per platform
- Rust ≥ 1.85 (`rust-toolchain.toml` pins stable with rustfmt and clippy), Python ≥ 3.13, `uv`.
- Linux: a C compiler. Minimal images (Alpine): also `ca-certificates` and `patchelf`. `scripts/musl.sh` does the whole Alpine run: `docker run --rm -v "$PWD:/src" -w /src rust:1-alpine sh scripts/musl.sh` (it leaves root-owned build files in the checkout, so use a fresh clone).
- macOS: Xcode command line tools.
- Windows x86_64: `AWS_LC_SYS_PREBUILT_NASM=1` (or install NASM). Windows arm64: the Visual Studio "C++ Clang Compiler for Windows" component.

## Troubleshooting
- `no such command: deny` → install cargo-deny (above).
- `HTTPS` test skipped → it needs Linux (`SSL_CERT_FILE`).
- Heartbeat tests flaky on a busy machine → raise `HEARTBEAT_MAX_GAP_MS` (default 50).
- Python 3.12 refusal test skipped → `uv python install 3.12`.

## Verification status
Commands above were run on Linux x86_64 (the Alpine one too). macOS, Windows and Linux arm64 (glibc) passed in [CI run 48409502063](https://github.com/codewithmonk/hyperly/actions/runs/48409502063). Both musl jobs passed in a later run. Timed walkthrough by a newcomer (SC-007): deferred, not yet done.
