# city-tests-when-needed

Owner 2026-12-23 12:12: "then for the city testing please when nesscary only run it, because most of the case it will not touh this module too"

## Change
- A general repo fact: a test group that runs only when its paths change (e.g. `test_group_city=<test files> : <paths>` in agent_repo.conf; exact key by the builder, documented in rules/setup.md).
- This repo sets it for the city tests (the city test files) with the paths: bin/agent_city.py, bin/agent-city.sh, bin/agent-city-hook.sh, bin/agent-city.html, bin/agent-city-assets/, bin/agent-city-shim, skills/city, agents/interior-designer.md, hooks/hooks.json.
- When the diff touches none of those paths, the group is left out of a task's related tests, the nightly and the release bar. When it touches one, the group runs as today.

## Examples
- A diff of bin/agent-file.sh only: no city test file is selected.
- A diff of bin/agent_city.py: the city tests are selected.
- A diff of hooks/hooks.json: the city tests are selected.
- A repo with no such fact: selection as today.
