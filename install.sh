#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bin_dir="${HOME}/.local/bin"

mkdir -p "$bin_dir" "$HOME/.config/tokenshare"
python3 -m venv "$repo_dir/.venv"
"$repo_dir/.venv/bin/python" -m pip install -r "$repo_dir/requirements.txt"
(cd "$repo_dir" && npm ci && npm run build)
printf '#!/usr/bin/env bash\nexec %q %q "$@"\n' "$repo_dir/.venv/bin/python" "$repo_dir/scripts/tokenshare-controller.py" > "$bin_dir/tokenshare-controller"
printf '#!/usr/bin/env bash\nexec %q --web "$@"\n' "$bin_dir/tokenshare-controller" > "$bin_dir/tokenshare"
chmod +x "$bin_dir/tokenshare-controller" "$bin_dir/tokenshare"

if [[ ! -e "$HOME/.config/tokenshare/task_repos.md" ]]; then
  cp "$repo_dir/config/task_repos.md" "$HOME/.config/tokenshare/task_repos.md"
fi

printf 'Installed controller to %s\n' "$bin_dir/tokenshare-controller"
printf 'Configure repositories in %s\n' "$HOME/.config/tokenshare/task_repos.md"
