#!/bin/zsh
# Run this yourself, from your own account:  zsh setup/create_agent_user.sh
# It asks for YOUR admin password (sudo), then for a NEW password for strathe-agent.
# Decision #23: agents run as this standard (non-admin) user, so they never see your
# Google Cloud login, your GitHub login or your home folder.
set -euo pipefail
ME=$(id -un)
[[ $ME == strathe-agent ]] && { echo "Run this from your own account, not strathe-agent."; exit 1; }

if dscl . -read /Users/strathe-agent >/dev/null 2>&1; then
  echo "strathe-agent already exists."
else
  # Standard user (no -admin). '-password -' prompts for the new account's password.
  sudo sysadminctl -addUser strathe-agent -fullName "Strathe Agent" -password -
fi

# The agent can't read your home folder after the next step, so hand it its setup script here.
cp "${0:A:h}/agent_first_login.sh" /Users/Shared/strathe_agent_first_login.sh
chmod 755 /Users/Shared/strathe_agent_first_login.sh

# Close your home folder to other accounts. Today it is drwxr-xr-x, so any account
# on this Mac can read your repo checkouts and the ~/strathe_* links to the drive.
chmod 700 "/Users/$ME"

echo
echo "Check:"
dscl . -read /Users/strathe-agent UniqueID NFSHomeDirectory UserShell
dseditgroup -o checkmember -m strathe-agent admin || true   # should say NOT a member
ls -ld "/Users/$ME"                                          # should start drwx------
echo
echo "Note: the drive still has ownership disabled, so strathe-agent can read it until"
echo "Phase 0 step 2. Eject it, or don't run agent sessions, until then."
