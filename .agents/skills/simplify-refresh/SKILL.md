---
name: simplify-refresh
description: Refresh the local Simplify MCP session when requested or when has_applied reports SIMPLIFY_AUTH_REQUIRED. Guide the user through browser cookies and verify the connection.
---

# Refresh Simplify

1. Pause job checks. A failed lookup leaves application status unknown. If the user only wants instructions, walk them through the steps. Update credentials only with their permission.
2. Find the Simplify server's working directory and `--env-file` in the active client's MCP settings. Use the configured checkout. The helper writes only its `.env`. For other files or secret stores, walk the user through updating both entries in the configured location instead.
3. Open [Simplify Tracker](https://simplify.jobs/tracker) in the user's chosen browser profile. Let them handle login and MFA. In Developer Tools, select **Network**, reload, and open a successful GET to `https://api.simplify.jobs/v2/candidate/me/tracker/`. Under **Cookies → Request Cookies**, locate `refresh` and `csrf` on that same request.
4. From the server directory, run `uv run --locked python .agents/skills/simplify-refresh/scripts/refresh.py --gui`. Substitute the absolute path to [the helper](scripts/refresh.py) if needed. Without Tk or a desktop, omit `--gui` in a private terminal. Check the displayed `.env` path.
5. Use computer control for navigation. Transfer values only when they can stay out of screenshots, chat, commands and logs. Otherwise guide the user through the two pastes privately. Copy each raw value, preserving percent encoding. Paste `refresh` into `SIMPLIFY_REFRESH` and `csrf` into `SIMPLIFY_CSRF`. Never request a cookie header, HAR, or access token. Clear copied secrets after use.
6. After validation succeeds, reconnect the Simplify server or start a fresh client and retry the interrupted `has_applied` call. Either boolean confirms access. If validation fails, keep checks paused and explain the failure.
