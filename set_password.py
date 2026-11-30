#!/usr/bin/env python3
"""Setzt das Passwort fuer den Zugang von aussen (z. B. ueber einen Cloudflare-Tunnel).

    python3 set_password.py

Das Passwort wird verdeckt abgefragt und nur als PBKDF2-Hash in data/ui_auth.json gespeichert.
Danach sind alle alten Anmeldungen ungueltig. Im Heimnetz braucht man kein Passwort.
"""
import getpass
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tb import config  # noqa: E402
from tb.auth import hash_password  # noqa: E402


def main():
    pw = getpass.getpass("Neues Passwort fuer den Zugang von aussen: ")
    if len(pw) < 10:
        print("Bitte mindestens 10 Zeichen.")
        return 1
    if getpass.getpass("Nochmal: ") != pw:
        print("Stimmt nicht ueberein.")
        return 1
    os.makedirs(config.DATA_DIR, exist_ok=True)
    path = os.path.join(config.DATA_DIR, "ui_auth.json")
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(hash_password(pw), f)
    os.replace(path + ".tmp", path)
    print("Passwort gespeichert. Zugang von aussen ist jetzt mit diesem Passwort moeglich.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
