#!/bin/zsh
# Run as strathe-agent, after:  su -l strathe-agent   (asks for the agent's password)
#   zsh /Users/Shared/strathe_agent_first_login.sh
# Sets up the agent's own clone and one worktree per agent. Installs nothing.
set -euo pipefail
[[ $(id -un) == strathe-agent ]] || { echo "Run this as strathe-agent."; exit 1; }

# Homebrew's tools (git, gh, python) are readable by every account; only the PATH is missing.
grep -q '/opt/homebrew/bin' ~/.zprofile 2>/dev/null || echo 'export PATH=/opt/homebrew/bin:$PATH' >> ~/.zprofile
export PATH=/opt/homebrew/bin:$PATH
command -v gh >/dev/null || { echo "gh not found on PATH (expected /opt/homebrew/bin)."; exit 1; }
gh auth status >/dev/null 2>&1 || {
  echo "First log in to GitHub with a fine-grained token limited to the strathe repository"
  echo "(Contents: read/write, Pull requests: read/write; nothing else):"
  echo "  gh auth login --with-token     # paste the token yourself"
  exit 1; }

git config --global user.name  "Strathe Agent"
git config --global user.email "strathe-agent@users.noreply.github.com"
gh auth setup-git

[[ -d ~/strathe ]] || gh repo clone AbdoulayeSeydi/strathe ~/strathe
cd ~/strathe && git fetch origin
# The Mac runs one agent: the orchestrator and reviewer (AGENT_ORCHESTRATION.md).
[[ -d ~/strathe-orchestrator ]] || git worktree add --no-track ~/strathe-orchestrator -b agent/orchestrator origin/main
git worktree list
echo
echo "Next: install Claude Code for this account (/Users/Shared/strathe_agent_claude.sh), then"
echo "  cd ~/strathe-orchestrator && claude"
