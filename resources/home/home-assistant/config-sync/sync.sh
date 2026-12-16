#!/bin/sh
# One-way snapshot of the Home Assistant config to git. Home Assistant is the source of truth.
set -eu
umask 077
export HOME=/tmp
install -m 0400 /key/id_ed25519 /tmp/key
export GIT_SSH_COMMAND="ssh -i /tmp/key -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/scripts/known_hosts"
git clone -q --depth 1 git@github.com:vmd1-lab/home-assistant.git /tmp/repo
python3 /scripts/snapshot.py /config /tmp/repo
cd /tmp/repo
git add -A
if git diff --cached --quiet; then
  echo "no changes"
  exit 0
fi
git -c user.name="Home Assistant config sync" -c user.email="me@vmd1.homelab" commit -q -m "Config snapshot $(date +%F)"
git push -q origin HEAD:main
git show --stat --oneline HEAD | tail -n 20
