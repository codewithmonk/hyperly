# Build and test pipeline

One command does everything: lint, `cargo test`, build the wheel, install it into a fresh virtual environment, run the packaging, unit and integration tests against the *installed* wheel.

```bash
uv sync --group dev          # once: pytest, ruff, mypy, maturin, ...
cargo install cargo-deny --locked   # once
python scripts/pipeline.py   # or: uv run python scripts/pipeline.py
```
Each step prints PASS/FAIL with its duration and the run stops at the first failure. `PIPELINE_PYTHON=3.14t python scripts/pipeline.py` builds and tests for another interpreter; `PIPELINE_INJECT_FAILURE=<step>` forces a failure (`lint` fails every lint step); `--only <prefix>` runs matching steps only.

## Prerequisites per platform
- Rust ≥ 1.85 (`rust-toolchain.toml` pins stable with rustfmt and clippy), Python ≥ 3.13, `uv`.
- Linux: a C compiler. Minimal images (Alpine): also `ca-certificates`.
- macOS: Xcode command line tools.
- Windows x86_64: `AWS_LC_SYS_PREBUILT_NASM=1` (or install NASM). Windows arm64: the Visual Studio "C++ Clang Compiler for Windows" component.

## Troubleshooting
- `no such command: deny` → install cargo-deny (above).
- `HTTPS` test skipped → it needs Linux (`SSL_CERT_FILE`).
- Heartbeat tests flaky on a busy machine → raise `HEARTBEAT_MAX_GAP_MS` (default 50).
- Python 3.12 refusal test skipped → `uv python install 3.12`.

## Verification status
Commands above were run on Linux x86_64 only. macOS and Windows are covered by `.github/workflows/ci.yml` but have not been run. Timed walkthrough by a newcomer (SC-007): not yet done.
