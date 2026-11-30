"""Passwortschutz fuer den Zugang von aussen (z. B. ueber einen Cloudflare-Tunnel).

Regel:
  * Anfragen OHNE Cloudflare-Kopfzeilen kommen direkt aus dem Heimnetz -> kein Login noetig.
  * Anfragen MIT Cloudflare-Kopfzeilen (Cf-Connecting-Ip / Cf-Ray) kommen aus dem Internet ->
    nur mit gueltiger Sitzung. Ist kein Passwort gesetzt, bleibt der Zugang von aussen gesperrt.
Das Passwort setzt der Besitzer selbst mit `python3 set_password.py` (PBKDF2-Hash in data/ui_auth.json).
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

COOKIE = "isio_session"
SESSION_DAYS = 30
ITERATIONS = 200_000
MAX_FAILS = 8          # pro IP ...
FAIL_WINDOW = 15 * 60  # ... innerhalb von 15 Minuten


def hash_password(password, salt=None, iterations=ITERATIONS):
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return {"salt": base64.b64encode(salt).decode(), "hash": base64.b64encode(dk).decode(),
            "iterations": iterations}


def is_external(headers):
    return bool(headers.get("Cf-Connecting-Ip") or headers.get("Cf-Ray"))


def client_ip(headers, fallback):
    return headers.get("Cf-Connecting-Ip") or fallback


class Auth:
    def __init__(self, data_dir):
        self.auth_file = os.path.join(data_dir, "ui_auth.json")
        self.secret_file = os.path.join(data_dir, "ui_secret")
        self._lock = threading.Lock()
        self._fails = {}

    # --- Passwort --------------------------------------------------------
    def password_set(self):
        return os.path.exists(self.auth_file)

    def _record(self):
        try:
            with open(self.auth_file, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def check_password(self, password):
        rec = self._record()
        if not rec or not isinstance(password, str):
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), base64.b64decode(rec["salt"]),
                                 int(rec["iterations"]))
        return hmac.compare_digest(base64.b64encode(dk).decode(), rec["hash"])

    # --- Sitzungen -------------------------------------------------------
    def _secret(self):
        with self._lock:
            if not os.path.exists(self.secret_file):
                os.makedirs(os.path.dirname(self.secret_file), exist_ok=True)
                fd = os.open(self.secret_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write(secrets.token_hex(32))
            with open(self.secret_file) as f:
                return f.read().strip().encode()

    def _pw_marker(self):
        # Sitzungen werden ungueltig, sobald das Passwort geaendert wird
        rec = self._record() or {}
        return (rec.get("hash") or "")[:16]

    def make_session(self, now=None):
        exp = int((now or time.time()) + SESSION_DAYS * 86400)
        payload = f"{exp}.{self._pw_marker()}"
        sig = hmac.new(self._secret(), payload.encode(), hashlib.sha256).hexdigest()
        return f"{exp}.{sig}"

    def valid_session(self, token, now=None):
        if not token or "." not in token:
            return False
        exp, sig = token.split(".", 1)
        if not exp.isdigit() or int(exp) < (now or time.time()):
            return False
        payload = f"{exp}.{self._pw_marker()}"
        good = hmac.new(self._secret(), payload.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(good, sig)

    # --- Schutz gegen Raten ----------------------------------------------
    def blocked(self, ip, now=None):
        now = now or time.time()
        with self._lock:
            fails = [t for t in self._fails.get(ip, []) if now - t < FAIL_WINDOW]
            self._fails[ip] = fails
            return len(fails) >= MAX_FAILS

    def fail(self, ip, now=None):
        with self._lock:
            self._fails.setdefault(ip, []).append(now or time.time())

    # --- Entscheidung ----------------------------------------------------
    def allowed(self, headers, cookie_header):
        """True, wenn die Anfrage ohne Login durchgehen darf."""
        if not is_external(headers):
            return True
        return self.valid_session(read_cookie(cookie_header, COOKIE))


def read_cookie(header, name):
    for part in (header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == name:
            return v
    return None
