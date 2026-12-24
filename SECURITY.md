# Security Policy

## Reporting a Vulnerability

If you discover a security issue (such as exposed credentials, workflow privilege escalation, or unintended data disclosure), please report it privately via GitHub's **Security Advisories** ("Report a vulnerability" on the repository Security tab) rather than opening a public issue.

## Secret & Credential Handling

- API keys (`TAOSTATS_API_KEY`, `DUNE_API_KEY`, `VALIDATOR_API_KEY`) are never committed to this repository. Local runs load them from a git-ignored `.env` file (see `.env.example`); CI runs read them from GitHub Actions Secrets.
- Cloud Storage uploads in `.github/workflows/sync.yml` authenticate via keyless Google Cloud Workload Identity Federation (`id-token: write`) restricted to `refs/heads/main`, using a create/read-only service account (`--no-clobber`).
- GitHub Actions workflows follow least-privilege permissions per job and disable persisted git credentials on checkout.

## Data Privacy Scope

- This pipeline processes only **public on-chain data** and **public/aggregated off-chain metrics**.
- Per-trader positions and P&L from `/miner-positions` are never persisted to raw storage (`RAW_SKIP`), DuckDB, or Dune; only network-wide aggregates (`total_traders`, `funded_traders`, `volume_30d_usd`) are published.
- Individual Hyperliquid vault depositor counts and personal identities are never stored or published.
