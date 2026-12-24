# Simplify MCP

Check whether you already applied to a role without filling your agent's context with your application history. This local, read-only MCP server returns one boolean per company and position. It runs over stdio using the [official Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk).

## Setup

Install uv and run these commands in the repository. [uv documentation](https://docs.astral.sh/uv/)

```sh
uv sync --locked
(umask 077; cp -n .env.example .env)
```

1. Open the Simplify tracker while signed in. Open DevTools, select **Network**, and reload the page. [Simplify tracker](https://simplify.jobs/tracker)
2. Open a successful GET to `https://api.simplify.jobs/v2/candidate/me/tracker/`. In the request's **Cookies** tab, copy the full values for `refresh` and `csrf`.
3. Set `SIMPLIFY_REFRESH` and `SIMPLIFY_CSRF` in the local `.env`. Use the two values from the same browser session. Git ignores this file.

### Session renewal

Simplify issues a short-lived `authorization` cookie when the tracker accepts the saved `refresh` and `csrf` pair. The server caches the access cookie in memory and reuses it across tool calls. It uses the saved pair on the first request and once more if Simplify returns HTTP 401 for the cached access cookie.

If the saved pair is missing or Simplify rejects it with HTTP 401, `has_applied` returns an MCP tool error containing `SIMPLIFY_AUTH_REQUIRED`. Application status is unknown. Agents should stop further checks, tell the user how to refresh, and retry unverified jobs only after the session is restored.

To refresh, sign in to Simplify, update both `SIMPLIFY_REFRESH` and `SIMPLIFY_CSRF` in the running server's local `.env` using the setup steps above, then restart the Simplify MCP server. Keep cookie values out of chat.

For a guided refresh, open this repo and invoke `$simplify-refresh` in [Codex](https://developers.openai.com/codex/skills/) or `/simplify-refresh` in [Claude Code](https://code.claude.com/docs/en/skills). The [shared skill](.agents/skills/simplify-refresh/SKILL.md) can navigate DevTools with computer use or walk you through it manually. Both clients use the same file via a relative symlink.

You can also run the helper from the server directory. It masks the two prompts, verifies the pair with Simplify, and updates only those entries in `.env` on success. Add `--gui` for desktop dialogs if Python has Tk.

```sh
uv run --locked python .agents/skills/simplify-refresh/scripts/refresh.py
```

## Connect an agent

Configure your MCP client to launch the server over stdio. For clients with an `mcpServers` config, use this entry with your absolute repository path. Use the absolute path to `uv` if your client cannot find it on its PATH.

```json
{
  "mcpServers": {
    "simplify": {
      "command": "uv",
      "args": [
        "--directory", "/absolute/path/to/simplify-mcp",
        "run", "--locked", "--env-file", ".env", "python", "server.py"
      ]
    }
  }
}
```

## Check a job

Restart your MCP client after upgrading so it discovers `has_applied`. This replaces `list_applications`. The launch command is unchanged.

Call `has_applied` with both the employer and the full posted title.

```json
{"company": "Example Labs", "position": "Software Engineer, Platform"}
```

A confirmed match returns `{"applied": true}`. A `false` result means Simplify cannot confirm an application. Tracker errors and incomplete reads fail the call.

Supply the strongest identifier available. Keep `company` and `position` in every call.

1. **Simplify link** — Pass the UUID from the matching `simplify.jobs/p/<UUID>/...` page as `posting_id`. Employer requisition IDs and tracker row IDs are separate identifiers.
2. **Employer posting** — Pass a direct Greenhouse, Ashby or Lever link as `posting_url`. The server extracts the hiring platform, employer board and job ID locally. It never visits the URL. Unsupported links produce a tool error.
3. **Employer website** — Pass the employer's own hostname as `company_domain` (such as `example.com`). It must match a verified Simplify company website after removing `www.`. The company must also match the employer name, its verified ATS alias or the complete brand in the host (such as `Example` for `example.com`). Avoid shared hiring platforms.
4. **Company and position** — Use the employer name or verified ATS alias and full title. Matching ignores case and treats whitespace, commas, dashes and parentheses as separators. It preserves C++ versus C# and Engineer versus Senior Engineer.

For example, this call can match a renamed posting.

```json
{"company": "Example Labs", "position": "Software Engineer, Platform", "posting_url": "https://job-boards.greenhouse.io/examplelabs/jobs/12345"}
```

Use at most one of `posting_id` and `posting_url`. Both identify a specific opening, even after its title changes. If the corresponding identifier is absent from the tracker, the check returns `false` without falling back to the title. Providing `company_domain` with `posting_url` also requires a matching verified domain.

Active, archived and known later-stage applications count. Saved-only jobs do not. If a saved entry and an application share a company and title, supply the posting ID to tell them apart. Without it the tool returns `false` for that ambiguous pair. A new opening with the same title as an old application may still look identical without an ID. Applications outside Simplify are invisible.

## How it works

`server.py` registers the stdio tool. [Session handling](simplify/session.py) manages cookies. The [tracker client](simplify/tracker.py) reads Simplify's `GET /v2/candidate/me/tracker/` in pages of up to 500 records on each call. It includes active and archived records and checks pagination for completeness. [Application matching](simplify/applications.py) runs locally. The tool never returns your history.

Run the offline tests with `uv run --locked python -m unittest`. They use synthetic tracker responses. No Simplify session is needed.
