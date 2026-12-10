---
name: commit-messages
description: Draft commit subjects and pull request titles from the changes included in each.
---

# Commit messages

Read the staged diff for a commit. For a PR title, review the complete diff against the intended base. Keep each commit focused on one outcome that can be reviewed and reverted independently. Preserve unrelated staged work.

Use `<type>(<optional-scope>): <imperative summary>`, omitting the parentheses when there is no scope. Choose among `feat`, `fix`, `docs`, `infra`, `chore`, `refactor`, `test`, and `ci` by intent. Use a short lowercase scope when it identifies the affected component. Start the summary with a lowercase verb and keep it within 72 characters.

Examples include `fix(runtime): wait for model readiness before accepting traffic` and `test(api): cover client disconnects during streaming`. Use the body to explain a compatibility change, operational consequence, or reason that the diff alone cannot convey.
