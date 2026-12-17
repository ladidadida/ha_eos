# AGENTS.md

- Design and roadmap: `spec/`. Keep them in sync with design changes.
- EOS reference: `main`, local checkout at `/home/stefan/Projekte/dev/EOS` (docs in `docs/`, API in
  `openapi.json`). EOS changes quickly: verify API assumptions there, not from memory.
- Minimum EOS version v0.4.0, optimizer OHMRAKEL42. Do not build against `POST /v1/optimize` or
  GENETIC.
- Always support multiple devices per category; no single-device assumptions.
- The integration implements no device protocols and no transformations of its own; it only works
  with existing HA entities.
- `eos_client` and `custom_components/ha_eos/domain/` must not import Home Assistant (layers: see
  `spec/design.md`). Until it is on PyPI, HACS installs cannot import it.
- HA APIs change between releases (e.g. `probatio` instead of `voluptuous`, `via_device_id`
  instead of `via_device`). Check against the installed `homeassistant` in `.venv`, not memory.
- Tests use `pytest-homeassistant-custom-component`; its exact `homeassistant` pin sets the HA
  version we test against (and the minimum in `hacs.json`).
- Python, uv, bam. Run `uv run bam ci-checks` before committing. Regenerate
  `.github/workflows/ci.yml` with `uv run bam --ci-output .github/workflows/ci.yml` after changing
  `bam.yaml`. Conventional Commits.
- Everything in English: code, docs, comments.
