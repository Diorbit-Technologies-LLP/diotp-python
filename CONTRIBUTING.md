# Contributing

Thanks for helping improve the DiOTP Python SDK.

## Set up

You need Python 3.9 or later.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip   # pip 25.1 or later reads dependency groups
pip install -e . --group dev
```

With [uv](https://docs.astral.sh/uv/): `uv venv && uv pip install -e . --group dev`.

## Checks

Run all of these before opening a pull request. CI runs the same checks on Python 3.9 to 3.13.

```bash
ruff check .
ruff format --check .
mypy --strict src
pytest            # fails below 90% coverage
```

## Guidelines

- Follow the API as documented at https://diotp.diorbit.com/docs. Do not add endpoints, fields or behaviour the
  API does not have.
- Keep `DiOTP` and `AsyncDiOTP` in step: a method added to one is added to the other, with tests for both.
- Never log, print or include the API key in errors or reprs.
- Add a line to `CHANGELOG.md` under an "Unreleased" heading.
- Keep httpx the only runtime dependency.

## Bugs and questions

Open an issue at https://github.com/Diorbit-Technologies-LLP/diotp-python/issues. For security issues, see
[SECURITY.md](SECURITY.md) instead.

## Releasing (maintainers)

1. Update `version` in `pyproject.toml` and `__version__` in `src/diotp/_version.py`, and the changelog.
2. Merge to `main`, then tag: `git tag v1.2.3 && git push origin v1.2.3`.
3. The release workflow checks that the tag matches the version, builds, and publishes to PyPI through Trusted
   Publishing.
