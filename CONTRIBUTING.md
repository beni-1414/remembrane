# Contributing

Thanks for your interest. Remembrane is a research prototype maintained by one person, so the most useful
contributions right now are issues: bugs, unclear docs, results that don't reproduce, and ideas about the design.
Pull requests are welcome too; for anything larger than a small fix, open an issue first so we can agree on the
approach before you spend time on it.

## Setting up

```sh
uv sync                    # the server and its tests
uv run pytest -q           # runs offline, no API key needed
uv run python -m remembrane.portal --demo --reset   # the portal with the synthetic demo account
```

The evaluation needs `uv sync --extra eval` and model keys, and costs money to run (docs/RESULTS.md, "Reproducing").

## How changes are judged

- **The specs come first.** docs/ONTOLOGY.md, CAPTURE.md, CONTEXT.md and POLICIES.md describe what the code does. A
  change in behaviour updates the spec in the same pull request; a change to the ontology adds a line to its
  changelog.
- **Tests pass, and new behaviour has a test.** Tests must run offline (RxNav answers come from tests/fixtures).
- **Say what a change does to the results.** A change to capture, status or context can move the numbers in
  docs/RESULTS.md. Say in the pull request whether it does; if it might, show it on the evaluation worlds, or say
  that you couldn't.
- **Keep the server small.** New dependencies for the server need a good reason; evaluation-only ones go in the
  `eval` extra.
- **Match the code around you**: plain names, short functions, comments that say why.

## Never use real health information

Not in issues, tests, examples or pull requests. Use the synthetic patients under eval/world_v4/ or make data up.

## License

By contributing you agree that your contribution is licensed under the project's license, AGPL-3.0 (LICENSE).
