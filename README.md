# Tokenshare 2.0

Tokenshare is a localhost workspace for planning and running coding tasks across trusted Git projects. A Git tasklist connects contributors and providers. A separate optional HTTPS endpoint shares inference.

## Start the workspace

Use Python 3.11–3.14, Node 22.19+ with npm, Git and an OS credential store. Install and sign into the coding CLIs you want to use. Configure Git identity and remote access first.

**Windows** — Run these commands from the checkout in PowerShell. Skip installation if the virtual environment and frontend build already exist.

```powershell
.\install.ps1
.\tokenshare.cmd
```

**Linux or macOS** — Run `bash install.sh`, then `~/.local/bin/tokenshare`. The installer builds in this checkout and creates launchers in ~/.local/bin. Keep the checkout in place.

**Manual setup** — Create and activate a virtual environment, then run the following.

```sh
python -m pip install -r requirements.txt
npm ci
npm run build
python -B scripts/tokenshare-controller.py --web
```

The default address is 127.0.0.1:8765. The private link printed at startup grants access to a local shell. Keep it private. Use `--port` to change ports or `--no-browser` to suppress browser launch. Each restart issues a new link. Only the local service owns terminals. A browser refresh reconnects while the service is running.

## Git accounts

In **Connect repository**, paste an HTTPS URL and choose **Sign in & connect** for GitHub, GitLab or Bitbucket Cloud. Complete authorization in the controller computer’s browser. Tokenshare retries the connection automatically. For a private project, the authorized account must already have access and may need organization approval. SSH remotes still use your SSH setup.

Install [Git Credential Manager](https://github.com/git-ecosystem/git-credential-manager/blob/main/docs/install.md) on the controller computer. Tokenshare configures the helper for the selected host in its own processes. Linux defaults to an eight-hour in-memory Git cache unless you supply a credential store. A saved login does not guarantee access to every repository. Tokenshare stores the enabled host preference separately from credentials.

**Settings → Git accounts** also lets you set a commit name and email for the selected repository. These values identify the author of commits. They do not grant access to private repositories.

## First task

1. **Connect repository** clones into ~/tokenshare-dev. Paste a URL without embedded secrets or choose a configured URL. The GUI does not clone every entry on startup. Only connect projects you trust.
2. Open **Task queue**. Use an existing root tokenshare_tasklist.md or explicitly create one. Automatic creation checks branch protection using an authenticated gh or glab CLI on supported hosts. When protection is unknown, it tries the default branch. Choose the dedicated tokenshare branch for protected repos. A denied push never creates another queue.
3. Open **Agents**. Choose Codex, OpenCode, Claude Code or Pi. Install a missing CLI and its skill, then start the agent’s own sign-in flow. Refresh to check the setup. **Test** sends a short prompt with no attached repository and uses the provider’s allowance. A saved account alone does not guarantee access.
4. Start a session and ask for a plan. Say “queue those tasks” to publish them. The shared [skill](skills/tokenshare/SKILL.md) tells agents to submit only on an explicit request. You can also ask for direct changes. The controller treats the agent’s completion signal as a request for verification.
5. Open **Permissions**. Choose the queue implementer, optional model ID, reviewer and test command. Review detected commands and enable trust only for repositories you trust. Commands are argument lists. For shell scripts use an explicit interpreter. Reviewers may read code, requirements and test output. Choose only authorized providers.
6. Expand a pending task and choose **Approve & run**. Watch the Sessions list and Activity pane. Ctrl K opens a terminal picker. Drag tabs or split groups and use Settings to reset the layout. Right-click workspace tabs or session rows to rename or close them. Choose **Detach** on a terminal tab to keep the process running. The × button closes the session and asks before ending live work. Terminal state is inferred from activity and process exit. Silence from a managed agent shows as unknown.
7. The controller tests a combined commit before pushing. A rejected target push can produce a review branch and a PR or MR via authenticated gh or glab. Required reviews still apply.

### Native execution and unattended access

**Agents, tests and shells run as your OS user.** Worktrees separate file changes but do not sandbox execution. A repository test can read local files or credentials. Use only trusted code and contributors. Approval to publish a task is separate from authorization to run it.

The provider stores one privileged group per repo in the local GUI. Put one profile label and full OpenPGP signing key fingerprint on each line, separated by a space. Verify ownership independently before enrolling someone. The fingerprint is the authority. A profile name alone is insufficient. Enable background monitoring only after reviewing the group and test command.

Submitters need Git commit signing enabled (commit.gpgSign) and providers need the corresponding public keys available to Git. Use the same origin URL string on each machine. The GUI creates an approval commit whose subject binds the origin and exact task revision. Unsigned submissions, changed instructions and unverified or revoked keys fall back to manual review. Existing handwritten tasks can be approved in the GUI. Git metadata, secrets, profile grants and chat history have different scopes. Keep credentials out of task instructions and repository URLs.

### Task contract and recovery

```markdown
# Tokenshare Tasklist
## Pending Tasks
### <task> [Pending] Add a search endpoint
- Implement keyword search and cover empty results with tests.
### </task>
## WIP Tasks
## Completed Tasks
```

Keep generated HTML identity comments. The controller handles Pending → WIP → Done, unique claim IDs and docs/status_<claim>.md. It still reads a legacy docs/ tasklist. Keep only one authoritative queue. To migrate, pause providers, resolve active claims, move the file through normal review and set the same branch override on every provider. Existing queues are never automatically moved.

If a task blocks, check its event, status file and retained .ts-<claim> worktree beside the clone. Verify the original process has stopped before intervening. Never blindly rerun a WIP task. On refresh the originating controller can reconcile its tested commit if it reached the target before Done was written. Squash or rebase merges change commit identity and need manual verification. For abandoned work, preserve useful changes, then return the task to Pending in Git with a fresh ID and authorization. Never delete another provider's active claim.

### Native agent setup and upgrades

Agents replaces Planner. Old Planner tabs migrate on reload. Existing terminal tabs, manual queue editing, permissions and inference settings remain. Copy any unsaved conversation before upgrading. Older services must be restarted to load the new controller routes. A detached process still belongs to the running controller.

**Install** uses npm with a user prefix under `TOKENSHARE_HOME/tools`. On Windows, OpenCode opens its official download page for native installation. Install Node and Git first. Sign-in runs in a separate local terminal. On Linux this requires a terminal emulator. Use the native provider’s login, for example **Sign in with ChatGPT** in Codex or OpenCode. Pi uses `/login`. Model selection for interactive work stays in the CLI.

**Install skill** copies one versioned file to `~/.agents/skills/tokenshare` or `~/.claude/skills/tokenshare`. Existing Codex-only installations are updated in the configured Codex home. The installer backs up changed copies before replacement. Restart the agent and ask it to check session status. A current file does not guarantee discovery if local CLI settings disable skills.

### Interactive sessions and verification

The first agent uses the chosen checkout. Additional agents start from its latest committed revision in separate sibling worktrees. Changes left uncommitted in the original checkout are absent from these new sessions. Keep the working branch selected. Use a single controller per workspace.

The session helper accepts `queue list`, `queue submit`, `session status` and `session complete`. It is bound to the session and registered repository. See the skill for the JSON input format. Reusing an ID on retry avoids duplicate tasks. A user’s natural-language intent is enforced by the skill. Native agents still have normal Git access and can bypass controller checks.

On completion, the controller checks the submitted commit and the proposed combined revision in temporary clean worktrees. Make sure your test command can run in a fresh checkout. Test discovery covers common npm, Python, Go and Rust layouts. If no single suitable command exists, configure one. Commit only intended work. Direct edits are visible immediately. Unrelated changes stay in place. If a destination is dirty, has conflicts or changes during review, resolve the blocker and retry.

The independent reviewer must return evidence for every criterion. Codex and OpenCode can use an alternate model when the original model and a compatible catalog are available. Otherwise the CLI runs a fresh review with its configured model. Explicitly set a reviewer model for other providers. Failed checks return to the implementer with no fixed iteration cap. Each attempt can consume provider usage. Stop interactive reviews from the session menu or stop a managed job in Sessions. An inaccessible reviewer, missing evidence, timeout or provider limit blocks publication. Review Activity for details.

**Automatic push** starts off for every interactive session. Right-click a session to enable it. A successful verification can then publish all pending commits on that branch, including other agents’ commits. A rejected push leaves the result local. Distributed jobs retain their existing approval and delivery rules. Use `--reviewer-command` for a custom headless reviewer. It must read the request from stdin and return an ordered JSON array with one-based `index`, `result` (pass, fail or blocked) and `evidence` for each criterion.

**Recovery** and **Settings → Prune old worktrees** show closed isolated sessions. Reopen an archived checkout to continue work in a new session. Recovery preserves files and branches, not a running process. Prune selects clean merged trees. Force deletion can permanently remove files, ignored artifacts and unmerged commits. Review the preview before confirming. Original checkouts, active or detached processes and unrelated trees are excluded.

### Inference

- **Compare free OpenRouter models** runs an optional synthetic task against up to three free candidates. It measures latency and checks task structure, tests and empty-result coverage. Apply the suggestions and save to pin the fastest and highest-scoring models. This small sample does not predict performance on every repo.
- **Sign approval for providers** publishes a signed Git commit for the pending revision you reviewed. Use it after editing a task or when a hand-written submission needs authorization. Providers must trust your signing fingerprint and the repository.
- Configure Ollama or LM Studio on their default local ports, start the model server and use **Load list**. For other compatible endpoints enter the base URL including /v1. Use Responses or Chat Completions to match the server. API keys use the OS keyring. OpenAI, Anthropic and Gemini use personal API credentials. CLI options use local sign-ins.
- Optional queue conflict repair sends code and conflict context to the authorized free or local Smart slot. A changed Smart destination requires reconfirmation. Repairs are bounded and retested. A failed patch stays blocked.
- **Inference** serves one explicitly selected local or authorized Chat Completions model. Supply a TLS certificate, private key path, bind address, port and concurrency limit. The default address permits local clients only. Give trusted borrowers the one-time displayed token privately. They select Borrowed, enter https://hostname:port/v1, the model ID and the token. The certificate must be trusted and cover the hostname. Stop sharing to revoke access. The endpoint has no Git or terminal routes.

## CLI and upgrades

Use `python -B scripts/tokenshare-controller.py --help`. The CLI reads ~/.config/tokenshare/task_repos.md if present, otherwise config/task_repos.md. Review the sample URLs first. Environment overrides remain TOKENSHARE_CONFIG, TOKENSHARE_WORKSPACE, TOKENSHARE_AGENT_COMMAND and TOKENSHARE_POLL_SECONDS. TOKENSHARE_HOME defaults to ~/.tokenshare for SQLite state. TOKENSHARE_TEST_COMMAND supplies the test gate.

**Behavior change** — the CLI requires verified permission and a test command. For a reviewed snapshot, `--once --approve-current --test-command "python -m unittest discover -s tests"` authorizes every pending revision in the configured projects for that pass. The flag is never implied by --once. CLI agent prompts arrive on stdin. Agents should leave publication to the controller.

## Verification

```sh
npm run build
python -B -m unittest discover -s tests
python -m pip install playwright
python -B tests/browser_smoke.py
```

The browser test uses installed Chrome and temporary local Git repositories. The relay test needs OpenSSL. Fixtures do not call commercial model services. Real provider accounts, signing setup, hosted repository policies, OS-specific shells and CLI permissions need a smoke test in each deployment.
