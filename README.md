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

If Simplify rejects the saved pair, sign back in, repeat the cookie setup above, and restart the MCP server. Simplify can revoke the saved session before the cookies' advertised expiration.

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

1. **If you have the exact posting**, pass the UUID from the matching `simplify.jobs/p/<UUID>/...` page as `posting_id`. Only that ID can match, even if another role has the same title. An ATS requisition ID or tracker row ID is a different identifier.
2. **If you only have the employer website**, pass the employer's own hostname as `company_domain` (such as `example.com`). It must match a verified Simplify company website after removing `www.`. The company must also match the employer name, its verified ATS alias or the complete brand in the host (such as `Example` for `example.com`). Avoid shared hiring platforms.
3. **If neither is available**, use the employer name or verified ATS alias. All lookups without a posting ID require the full title. Matching ignores case and treats whitespace, commas, dashes and parentheses as separators. It preserves C++ versus C# and Engineer versus Senior Engineer.

Active, archived and known later-stage applications count. Saved-only jobs do not. If a saved entry and an application share a company and title, supply the posting ID to tell them apart. Without it the tool returns `false` for that ambiguous pair. A new opening with the same title as an old application may still look identical without an ID. Applications outside Simplify are invisible.

## Build a personal SWE search skill

Open this checkout in Codex with the Simplify server configured. Start the [interview skill](.agents/skills/setup-swe-search/SKILL.md) with a prompt like this one.

> $setup-swe-search Interview me about my next software engineering role and create my search skill.

The interview separates requirements from preferences, including seniority, work location, employer constraints and what makes a role interesting. It creates a standalone skill in `$CODEX_HOME/skills/source-swe-jobs/SKILL.md` (by default `~/.codex/skills/source-swe-jobs/SKILL.md`). The generator refuses to overwrite an existing skill. Your answers stay out of this repository.

In a new Codex session with web access and Simplify connected, try the generated skill.

> $source-swe-jobs Find five open roles that fit my preferences and that I haven't applied to.

The skill verifies listings on company or hiring platform pages, checks the final candidates with `has_applied`, and links to roles with a confirmed negative result. It withholds unchecked roles and leaves applications and tracker records untouched.

## How it works

`server.py` registers the stdio tool. [Session handling](simplify/session.py) manages cookies. The [tracker client](simplify/tracker.py) reads Simplify's `GET /v2/candidate/me/tracker/` in pages of up to 500 records on each call. It includes active and archived records and checks pagination for completeness. [Application matching](simplify/applications.py) runs locally. The tool never returns your history.

Run the offline tests with `uv run --locked python -m unittest`. They use synthetic tracker responses and a temporary skill directory. No Simplify session is needed.
