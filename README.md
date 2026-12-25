# Simplify MCP

**Simplify MCP helps a job-search agent answer “Have I already applied to this opening?”** It runs on your computer and gives the agent read-only access to one question about your [Simplify tracker](https://simplify.jobs/tracker).

Imagine your agent finds two “Software Engineer” openings at the same company. You applied to one last week and saved the other for later. Filtering by title could hide a job you still want. With a direct posting link, the agent can check each opening separately and keep the saved one on your shortlist.

The server exposes one tool, `has_applied`, through the Model Context Protocol (MCP). It reads your tracker from Simplify, compares records locally and returns a small answer. Your full application history stays out of the agent’s conversation. The tool can’t submit applications or change your tracker.

## How the agent uses the answer

| Tool result | What it means | How the agent can use it |
| --- | --- | --- |
| `{"applied": true}` | Simplify has a matching application, even if it’s archived. | Mark the opening as already applied. |
| `{"applied": false}` | The tracker couldn’t confirm a match. This includes saved jobs and ambiguous matches. | Keep the opening for review. Applications outside Simplify won’t show up. |
| Tool error | The check didn’t finish. | Leave the opening unchecked. If the session expired, pause checks until it’s restored. |

Each lookup reads the tracker again. That keeps results fresh, but checking a long shortlist means reading the same pages multiple times. The server checks that it received every page before returning an answer so a partial read can’t quietly turn into a missed application.

## Run it locally

### 1. Try the matching logic offline

You’ll need [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer. From the repository root, install the locked dependencies and run the tests.

```sh
uv sync --locked
uv run --locked python -m unittest
```

The tests use synthetic tracker responses and need no Simplify account. Some deliberately trigger tool errors. Look for `OK` at the end of the output.

### 2. Connect your Simplify account

1. Open the Simplify tracker while signed in. Open DevTools, select **Network**, and reload the page. [Simplify tracker](https://simplify.jobs/tracker)
2. Open a successful GET to `https://api.simplify.jobs/v2/candidate/me/tracker/`. In the request's **Cookies** tab, copy the full values for `refresh` and `csrf`.
3. Run the helper below from the repository root. Paste each value into its masked prompt. Both must come from the same session. The helper verifies them with Simplify before creating or updating your local, gitignored `.env`.

```sh
uv run --locked python .agents/skills/simplify-refresh/scripts/refresh.py
```

Keep these cookies private. Don’t paste them into chat or your MCP client configuration. For desktop prompts, add `--gui` if Python has Tk. For manual setup, copy `.env.example` to `.env` if it doesn’t already exist and set `SIMPLIFY_REFRESH` and `SIMPLIFY_CSRF`.

### 3. Connect an agent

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

### 4. Verify the connection

Restart your MCP client and look for `simplify` in its tool list. If you’re upgrading, `has_applied` replaces `list_applications` and uses the same launch command.

Pick a job you know you applied to in Simplify. Replace the example details below with the real company, full title and posting link, then ask your agent to check it.

> Use Simplify to check whether I applied to Software Engineer, Platform at Example Labs. The posting is https://job-boards.greenhouse.io/examplelabs/jobs/12345.

For a tracked application with that posting ID, expect `{"applied": true}`. If the result is `false`, check whether the tracker has the same posting identifier. If you see `SIMPLIFY_AUTH_REQUIRED`, [renew your session](#session-renewal).

## How to call `has_applied`

Call `has_applied` with both the employer and the full posted title.

```json
{"company": "Example Labs", "position": "Software Engineer, Platform"}
```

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

## Session renewal

Simplify issues a short-lived `authorization` cookie when the tracker accepts the saved `refresh` and `csrf` pair. The server caches the access cookie in memory and reuses it across tool calls. It uses the saved pair on the first request and once more if Simplify returns HTTP 401 for the cached access cookie.

If the saved pair is missing or Simplify rejects it with HTTP 401, `has_applied` returns an MCP tool error containing `SIMPLIFY_AUTH_REQUIRED`. Application status is unknown. Agents should stop further checks, tell the user how to refresh, and retry unverified jobs only after the session is restored.

Repeat [step 2](#2-connect-your-simplify-account) in the directory your client launches, then restart the Simplify MCP server.

For a guided refresh, open this repo and invoke `$simplify-refresh` in [Codex](https://developers.openai.com/codex/skills/) or `/simplify-refresh` in [Claude Code](https://code.claude.com/docs/en/skills). The [shared skill](.agents/skills/simplify-refresh/SKILL.md) can navigate DevTools with computer use or walk you through it manually. Both clients use the same file via a relative symlink.

## Where to start in the code

Follow a lookup from the agent to the tracker and back.

1. [server.py](server.py) registers the tool with the [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk), validates the inputs and returns the result over stdio.
2. [postings.py](simplify/postings.py) extracts identifiers from supported job links without visiting them.
3. [session.py](simplify/session.py) handles authentication. [tracker.py](simplify/tracker.py) reads active and archived records from `GET /v2/candidate/me/tracker/` in pages of up to 500 and checks for missing records.
4. [applications.py](simplify/applications.py) decides whether the records confirm an application. Start with [test_lookup.py](test_lookup.py) for matching examples or [test_session.py](test_session.py) for session renewal and failure cases.
