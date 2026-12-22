## Summary

<!-- Briefly describe what this PR changes and why. -->

## Verification Checklist

- [ ] `pytest -v` passes with regression tests
- [ ] `ruff check src tests examples` and `ruff format --check src tests examples` pass
- [ ] `mypy src` passes in strict mode
- [ ] `skygate benchmark --min-accuracy 1.0` passes
- [ ] Core dependencies remain `pydantic` only
