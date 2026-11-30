#!/bin/sh
# Startet den Server, falls er nicht schon laeuft. Fuer cron (@reboot und alle 5 min als Waechter).
cd "$(dirname "$0")" || exit 1
if pgrep -f "^python3 -I -B .*/main.py" >/dev/null 2>&1; then
  exit 0
fi
mkdir -p data
nohup python3 -I -B "$(pwd)/main.py" >> data/server.out 2>&1 &
