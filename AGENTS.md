# AGENTS.md – hacs-yealink

## Projekt

Lokale Home-Assistant-Integration für Yealink-T5x-SIP-Telefone (getestet mit
T54W, Firmware `96.87.0.15` und `96.87.0.28`). Die Integration spricht die
inoffizielle Web-API des Telefons direkt an; keine Cloud, kein MQTT.

## Arbeitsweise

- Commits und Commit-Beschreibungen sind zweisprachig (English + Deutsch).
- Git-Repo ist der Projektordner; Änderungen auf `main` committen und pushen.
- Testdesign: Standardbibliothek wo möglich (`tests/component_loader.py`), dazu
  Home-Assistant-Tests mit `pytest-homeassistant-custom-component` (Python 3.13).
  TDD: fehlschlagenden Test zuerst schreiben.
- `ToDo.md` pflegen; offene Punkte dort ergänzen.

## Prüfkommandos

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/ruff check custom_components tests
.venv/bin/python -m mypy
.venv/bin/python -m pytest
.venv/bin/python -m compileall -q custom_components/yealink_t54w
```

## Regeln

- Keine Secrets (Passwörter, Tokens, Zugangsdaten) committen; `.gitignore` prüfen.
- Bei API-/Auth-relevanten Änderungen gegen echte T54W-/Home-Assistant-Instanz
  prüfen.
- Keine Test gegen Produktionsdaten; vor Live-Änderungen Sicherung, Plan,
  Verifikation und Rollback bedenken.
- Home Assistant wird über HACS aktualisiert; danach Neustart.
