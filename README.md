# Tokenshare 2.0

Tokenshare is a localhost workspace for planning and running coding tasks across trusted Git projects. A Git tasklist connects contributors and providers. A separate optional HTTPS endpoint shares inference.

## Start the workspace

Use Python 3.11–3.14, Node 22.12+ with npm, Git and an OS credential store. Install and sign into the coding CLIs you want to use. Configure Git identity and remote access first.

**Windows** — Run these commands from the checkout in PowerShell. Skip installation if the virtual environment and frontend build already exist.

```powershell
.\install.ps1
.\tokenshare.cmd
```

**Linux or macOS** — Run `bash install.sh`, then `~/.local/bin/tokenshare`. The installer builds in this checkout, creates launchers in ~/.local/bin and installs the local Tokenshare skill. Keep the checkout in place.

**Manual setup** — Create and activate a virtual environment, then run the following.

```sh
python -m pip install -r requirements.txt
npm ci
npm run build
python -B scripts/tokenshare-controller.py --web
```

The default address is 127.0.0.1:8765. The private link printed at startup grants access to a local shell. Keep it private. Use `--port` to change ports or `--no-browser` to suppress browser launch. Each restart issues a new link. Only the local service owns terminals. A browser refresh reconnects while the service is running.

## First task

1. **Connect repository** clones into ~/tokenshare-dev. Paste a URL without embedded secrets or choose a configured URL. The GUI does not clone every entry on startup. Only connect projects you trust.
2. Open **Task queue**. Use an existing root tokenshare_tasklist.md or explicitly create one. Automatic creation checks branch protection using an authenticated gh or glab CLI on supported hosts. When protection is unknown, it tries the default branch. Choose the dedicated tokenshare branch for protected repos. A denied push never creates another queue.
3. **Models** configures Fast and Smart separately. For OpenRouter, save an API key and leave the model blank to select a zero-price :free model. Load list picks a candidate by structured output support and context size. You can type a specific model ID. Rate limits and availability depend on your provider.
4. In **Planner**, attach individual tracked files from the target branch and describe your idea. Review the destination before sending. Changing slots retains the conversation in this pane. Draft tasks produces editable proposals. Publish each selected task. Per-repo automatic publishing skips individual draft review.
5. In **Permissions**, select a coding CLI, set a required test command such as `python -m unittest discover -s tests`, choose the concurrency limit and explicitly trust the project. Commands are argument lists. Use an explicit interpreter for shell scripts.
6. Expand a pending task and choose **Approve & run**. Watch the Sessions list and Activity pane. Ctrl K opens a terminal picker. Drag tabs or split groups and use Settings to reset the layout. Terminal state is inferred from activity and process exit. Silence from a managed agent shows as unknown.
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

### Inference

- **Compare free OpenRouter models** runs an optional synthetic task against up to three free candidates. It measures latency and checks task structure, tests and empty-result coverage. Apply the suggestions and save to pin the fastest and highest-scoring models. This small sample does not predict performance on every repo.
- **Sign approval for providers** publishes a signed Git commit for the pending revision you reviewed. Use it after editing a task or when a hand-written submission needs authorization. Providers must trust your signing fingerprint and the repository.
- Configure Ollama or LM Studio on their default local ports, start the model server and use **Load list**. For other compatible endpoints enter the base URL including /v1. Use Responses or Chat Completions to match the server. API keys use the OS keyring. OpenAI, Anthropic and Gemini use personal API credentials. CLI options use local sign-ins.
- Auto starts with Fast and can ask to escalate long prompts, file reviews and task drafts. The Smart request limit starts at zero. Paid Auto is opt-in for priced OpenRouter slots. It reserves the full input window and up to 4,096 output tokens at catalog prices against the selected slot's daily ceiling. Both slots share the running total. Reservations persist for the local day even after errors. Manual selections and coding CLI charges are outside this estimate. Use provider-side billing limits as well.
- Optional Smart repair sends code and test context to the authorized free or local Smart slot. A changed Smart destination requires reconfirmation. Repairs are bounded and retested. A failed patch stays blocked.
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
