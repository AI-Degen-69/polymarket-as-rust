# Stage 8 — Live Rollout: `8a` Canary (`<= $25`) -> `8b` Kelly Scale (`>= $500`) (`HARD-GATED`)

- **Status:** Hard-gated (requires Stage 7 completion + explicit operator sign-off).
- **Subfolders:**
  - `8a-canary/`: Track A Non-Kelly (`VMax <= $25`), `DEFAULTS.json` sync, runtime exposure limits in `exec_cmd.rs`, and live fill/merge verification.
  - `8b-scale/`: Track B Kelly (`Bankroll >= $500`), gated on Stage 8a live parity and explicit capital-tier authorization.
