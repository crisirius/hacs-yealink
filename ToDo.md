# ToDo – hacs-yealink

Stand: 2026-12-31

## Offene Punkte

- [x] Audit-Follow-ups (v1.3.0–v1.4.0) umgesetzt und veröffentlicht.
- [x] DHCP-Discovery: bereits konfiguriertes Telefon über bekannte MACs/Host erkennen.
- [x] v1.5.0: Klingel-Status (Action-URL-Webhook), Reconfigure-Flow, TLS-Fingerprint, Config-Entry-Migration, HA-Tests, mypy.
- [x] v1.6.0: Anruflisten-Sensor (`call_log`) und Redial-Service (`redial`) eingebaut.
- [x] v1.7.0: Call-Event-Entity (`event.<phone>_call`, 8 Ereignistypen) und Anrufer-Infos (Action-URL-Variablen, `caller_number`/`caller_name`, letzter Anrufer bleibt erhalten).
- [x] v1.7.1: Wartungsrelease (Entwicklungs-/Test-Werkzeuge `ruff>=0.17.8`, `mypy>=2.5.0`; keine Laufzeitänderungen).
- [x] v1.8.0: DND und Anrufweiterleitung (Immer/Besetzt/Keine Antwort) pro aktivem SIP-Account mit Schaltern, Ziel-Text-/Klingelzeit-Number-Entities und Services (`set_dnd`, `set_call_forward`).
- [ ] Offene Ideen: Issue-Templates, CONTRIBUTING/SECURITY, HACS-Default-Liste.

## Immer prüfen (bei Arbeit in diesem Projekt)

- [ ] Lokales Git-Repo: Commits im Projektordner machen.
- [ ] Tests/Lint vor Änderungen/PR: `python3.13 -m venv .venv`, `.venv/bin/pip install -r requirements_test.txt`, `.venv/bin/ruff check custom_components tests`, `.venv/bin/python -m mypy`, `.venv/bin/python -m pytest`.
- [ ] Bei API-/Auth-relevanten Änderungen gegen echte T54W-/Home-Assistant-Instanz prüfen.

## Standard für neue Projekte (immer beachten)

- [ ] `AGENTS.md`, `README.md` und `ToDo.md` anlegen.
- [ ] Secrets trennen (`.env`/Credentials nie committen, `.gitignore` prüfen).
- [ ] Backup-/Restore-Weg festlegen und testen.
- [ ] Prüfweg (Typecheck/Tests/Smoke-Test) festlegen und dokumentieren.
- [ ] Daten-/Produktionspfade klar markieren; kein Test gegen Produktionsdaten.
- [ ] Web-Apps ohne Auth nur lokal/VPN/Access List betreiben.
- [ ] Vor Deploy/Live-Änderung: Sicherung, Plan, Verifikation, Rollback.