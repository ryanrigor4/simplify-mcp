---
name: setup-swe-search
description: Interview a user about software engineering job preferences and create a reusable personal Codex skill that sources openings and checks Simplify for previous applications. Use when setting up a search profile or building a job-finding skill.
---

# Set up a software engineering search

## Interview

Use the details the user has already shared. Ask a small group of related questions at a time, wait for answers, and adapt. A useful opening is “Which engineering roles should I look for, and what would make you pass on an otherwise good fit?”

- Establish target work, titles and seniority. Ask about employment type, start date or graduation window when relevant. A role they would love and one they would skip can clarify the boundary.
- Identify hard filters such as location, remote or hybrid limits, relocation, sponsorship, compensation floor and dealbreakers. Let the user skip questions. Record eligibility requirements without collecting personal documents.
- Learn what to rank higher, such as tech stack, product area, company stage or particular employers. Ask about preferred sources, recency and shortlist size if those affect the search.

Separate requirements from preferences. Resolve material conflicts and leave unspecified criteria open. Recap the profile briefly. If it is clear, proceed to creation. If the user wants to review it first, wait for that review.

## Create the personal skill

Write a concise Markdown profile from the answers, including hard filters, ranking preferences, exclusions and any search or output choices. Include only details useful to the search. Omit credentials, raw interview notes, contact details and application history.

Run `scripts/create_skill.py` relative to this skill's directory with the profile on standard input. Use a quoted heredoc so salary numbers and other text remain literal. The default name is `source-swe-jobs`. Pass an optional different skill name as the first argument for a separate profile.

```sh
python3 scripts/create_skill.py <<'PROFILE'
Replace this line with the personalized profile.
PROFILE
```

The script writes a standalone skill under `$CODEX_HOME/skills` (default `~/.codex/skills`). If the destination already exists, preserve it and use a distinct descriptive name or follow an explicit request to update it. Keep the profile outside the shared repository.

Read the generated file and check the profile against the answers. Tell the user where it lives and give an invocation using its actual name, for example `$source-swe-jobs Find my next five roles.` Explain that searches need web access and Simplify's `has_applied` tool. Run a search only if requested.
