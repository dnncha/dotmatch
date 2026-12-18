# Agent notes

Feedback net, inner loop (`make inner`) and gate (`make gate`): see [NET.md](NET.md); run `make hooks` once per checkout.
CI static checks (`static-checks` in `.github/workflows/ci.yml`): run `make lint-c`, `make strict`, `make dev-env`, `make lint`, and `mypy`.
GitHub Actions workflow changes (`.github/workflows/`): run `make repository-ready` locally to verify workflow permissions, PR concurrency cancellation, job timeouts, and dependency caching match CI.
