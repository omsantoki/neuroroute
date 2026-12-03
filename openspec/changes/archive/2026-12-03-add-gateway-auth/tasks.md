## 1. Gateway key

- [x] 1.1 `gateway_api_key` setting and the auth middleware; verify in `tests/test_auth.py`
- [x] 1.2 Dashboard, MCP server and scripts send the key; compose passes it on; verify in `tests/test_auth.py`
- [x] 1.3 Document the setting in `.env.example` and the README

## 2. Verify and record

- [x] 2.1 Fix the archived cache-change task note that names the replaced benchmark run
- [x] 2.2 Run `uv run pytest -q`, `uv run ruff check . --fix`, `uv run ruff format .`; all pass
- [x] 2.3 Run the API with a key: 401 without it, 200 with it, `/health` open, OpenAI SDK works with the key (live: health 200, no/wrong key 401, `/v1` 401 `invalid_api_key`, SDK answered with the key and raised AuthenticationError without it; key absent from the log)
- [x] 2.4 Run `graphify update .` and confirm with `graphify explain "auth.py"`
