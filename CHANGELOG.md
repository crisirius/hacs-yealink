# Changelog / Änderungen

All notable changes to this project, newest first. Both languages describe the
same release.

Alle wesentlichen Änderungen, neueste zuerst. Beide Sprachen beschreiben
dasselbe Release.

## 1.8.0 – 2026-12-31

**English**

- **DND and call forwarding per account:** new switches for do not disturb,
  forward always, forward busy and forward no-answer, target text entities for
  each forward mode and a number entity for the no-answer delay. Entities are
  created only for active (registered) SIP accounts; an account that becomes
  active later gets its entities added
- **Verified phone config:** reads and writes the phone's `FeaturesForward`
  configuration through the existing web API, using phone-mode or custom-mode
  `Account<Field>.<id>` fields as currently configured. The mode is not changed
  automatically; writes are verified by reading the values back
- **Services:** new `yealink_t54w.set_dnd` and
  `yealink_t54w.set_call_forward` services with account selection, forwarding
  mode, target (max. 32 characters) and no-answer delay (0–120 s)
- Tests, translations and bilingual documentation for the new entities and
  services

**Deutsch**

- **Nicht stören und Anrufweiterleitung pro Account:** neue Schalter für Nicht
  stören, Immer weiterleiten, Weiterleiten bei Besetzt und Weiterleiten bei
  keine Antwort, Ziel-Text-Entities je Weiterleitungsmodus und eine
  Number-Entity für die Klingelzeit. Entities werden nur für aktive
  (registrierte) SIP-Accounts angelegt; wird ein Account später aktiv, kommen
  seine Entities automatisch dazu
- **Verifizierte Telefon-Konfiguration:** liest und schreibt die
  `FeaturesForward`-Konfiguration über die bestehende Web-API und nutzt dabei
  je nach aktueller Einstellung die Telefon- oder Custom-Felder
  `Account<Feld>.<id>`. Der Modus wird nicht automatisch umgestellt;
  Schreibvorgänge werden durch Zurücklesen geprüft
- **Services:** neue Services `yealink_t54w.set_dnd` und
  `yealink_t54w.set_call_forward` mit Account-Auswahl, Weiterleitungsmodus,
  Zielnummer (max. 32 Zeichen) und Klingelzeit (0–120 s)
- Tests, Übersetzungen und zweisprachige Dokumentation für die neuen Entities
  und Services

## 1.7.1 – 2026-12-30

**English**

- **Maintenance release:** update the development/test tooling requirements to
  `ruff>=0.17.8` and `mypy>=2.5.0`
- No runtime or integration behavior changes

**Deutsch**

- **Wartungsrelease:** Entwicklungs-/Test-Werkzeuge auf `ruff>=0.17.8` und
  `mypy>=2.5.0` aktualisiert
- Keine Änderungen am Laufzeit- oder Integrationsverhalten

## 1.7.0 – 2026-12-17

**English**

- **Call event entity:** new event entity `event.<phone>_call` ("Call") that
  fires for every call event the phone pushes via Action URLs — `incoming`,
  `outgoing`, `established`, `terminated`, `missed`, `canceled`,
  `busy_to_idle` and `rejected`
- **Caller info:** the provisioned Action URLs now include the caller
  variables (`remote`, `display_remote`, `local`, `call_id`); the webhook
  captures caller number and name, and the call status sensor and the
  `ringing` binary sensor expose them as `caller_number` and `caller_name`
  attributes
- **Last caller persists:** the last call event is kept across coordinator
  polls until the next event arrives, so the caller attributes stay visible
  after the call ends; diagnostics include it as well
- Tests and bilingual documentation for the event entity and caller info

**Deutsch**

- **Anrufereignis-Entity:** neue Event-Entity `event.<phone>_call` („Anruf“),
  die bei jedem per Action-URL gemeldeten Anrufereignis auslöst — `incoming`
  (eingehend), `outgoing` (ausgehend), `established` (verbunden),
  `terminated` (beendet), `missed` (verpasst), `canceled` (abgebrochen),
  `busy_to_idle` (frei geworden) und `rejected` (abgewiesen)
- **Anrufer-Infos:** Die eingetragenen Action-URLs enthalten jetzt die
  Anrufer-Variablen (`remote`, `display_remote`, `local`, `call_id`); der
  Webhook erfasst Nummer und Name des Anrufers, und der Anrufstatus-Sensor
  sowie der Binary Sensor `ringing` („Klingelt“) zeigen sie als Attribute
  `caller_number` und `caller_name`
- **Letzter Anrufer bleibt:** Das letzte Anrufereignis bleibt über Polls hinweg
  erhalten, bis das nächste Ereignis eintrifft; die Anrufer-Attribute sind also
  auch nach dem Anruf noch sichtbar. Die Diagnose enthält es ebenfalls
- Tests und zweisprachige Dokumentation für die Event-Entity und Anrufer-Infos

## 1.6.0 – 2026-12-17

**English**

- **Call log entity:** new `call_log` sensor whose state is the number of
  entries and whose `calls` attribute contains up to 20 recent calls
  (direction, name, number, time, duration, local line). Diagnostics now also
  include the call log
- **Redial service:** new `yealink_t54w.redial` service calls a number from the
  phone's call log, with `direction` (`any`, `dialed`, `received`, `missed`) and
  optional `account`; requires call control to be enabled
- Tests and bilingual documentation for the new sensor and service

**Deutsch**

- **Anruflisten-Entity:** neuer Sensor `call_log` („Anrufliste“), dessen Zustand
  die Anzahl der Einträge ist und dessen Attribut `calls` bis zu 20 aktuelle
  Anrufe enthält (Richtung, Name, Nummer, Zeit, Dauer, lokale Leitung). Die
  Diagnose enthält jetzt ebenfalls die Anrufliste
- **Wahlwiederholungs-Service:** neuer Service `yealink_t54w.redial` ruft eine
  Nummer aus der Anrufliste des Telefons an, mit `direction` (`any`, `dialed`,
  `received`, `missed`) und optionalem `account`; erfordert aktivierte
  Anrufsteuerung
- Tests und zweisprachige Dokumentation für den neuen Sensor und Service

## 1.5.0 – 2026-12-17

**English**

- **Ringing status:** new `ringing` binary sensor and `ringing` call status. The
  integration configures the phone's Action URLs (`AUIncomingCall` and the
  clearing call events) to a Home Assistant webhook, verifies the source by
  phone IP or known MAC, updates the state immediately and restores the
  previous Action URLs on unload. Can be disabled with the `enable_ringing`
  option
- **Reconfigure flow:** change host, username, password and TLS settings of an
  existing entry without removing it
- **TLS certificate pinning:** optional SHA-256 fingerprint of the phone
  certificate in setup and reconfigure, so self-signed phones can be verified
  instead of disabling TLS verification completely
- **Config entry migration:** schema version 2; existing entries are migrated
  automatically (normalises known MACs, adds the webhook ID)
- **Tests:** Home Assistant test harness with config flow, reauth, reconfigure,
  DHCP and migration tests, coordinator tests, setup/unload tests and Action
  URL/ringing push tests
- **Project:** committed `AGENTS.md` and `ToDo.md`, Dependabot for GitHub Actions
  and pip, release consistency tests and tag/manifest check in CI, corrected
  the 1.4.0 changelog date

**Deutsch**

- **Klingel-Status:** neuer Binary Sensor `ringing` („Klingelt“) und
  Anrufstatus `ringing`. Die Integration trägt die Action-URLs des Telefons
  (`AUIncomingCall` und die beendenden Anrufereignisse) auf einen
  Home-Assistant-Webhook ein, prüft die Quelle über Telefon-IP oder bekannte
  MAC, aktualisiert den Status sofort und stellt die vorherigen Action-URLs
  beim Entladen wieder her. Über die Option `enable_ringing` abschaltbar
- **Reconfigure-Flow:** Host, Benutzername, Passwort und TLS-Einstellungen
  eines bestehenden Eintrags ändern, ohne ihn zu entfernen
- **TLS-Zertifikat-Pinning:** optionaler SHA-256-Fingerprint des
  Telefon-Zertifikats bei Einrichtung und Reconfigure, damit selbstsignierte
  Telefone geprüft statt TLS komplett abgeschaltet werden können
- **Konfigurationseintrag-Migration:** Schema-Version 2; bestehende Einträge
  werden automatisch migriert (normalisiert bekannte MACs, ergänzt die
  Webhook-ID)
- **Tests:** Home-Assistant-Test-Harness mit Config-Flow-, Reauth-, Reconfigure-,
  DHCP- und Migrationstests, Coordinator-Tests, Setup/Unload-Tests sowie
  Action-URL-/Klingel-Push-Tests
- **Projekt:** `AGENTS.md` und `ToDo.md` eingecheckt, Dependabot für GitHub
  Actions und pip, Release-Konsistenztests und Tag-/Manifest-Prüfung in der CI,
  Changelog-Datum von 1.4.0 korrigiert

## 1.4.0 – 2026-12-17

**English**

- API hardening: wrap `http.client.HTTPException` as a transport error, include
  the HTTP status in JSON error responses (so 401/403 trigger re-login), reject
  oversized responses, and turn invalid RSA key material into a `YealinkError`
- Tests: cover `dial()`, the Action URI allow list (add/remove/idempotent/`any`)
  and the new API error cases
- Coordinator/diagnostics: remove the misleading `online` snapshot field; online
  state is reported via `last_update_success`
- Code quality: dedupe dynamic account-entity registration, type `pick()` as
  `Mapping`, drop the undeclared `psutil` fallback
- Compatibility: require Home Assistant 2025.1+ and remove 2024.11 config-flow shims
- CI: add `mypy` type checking
- Docs: document the IP-reuse trade-off for DHCP host fallback

**Deutsch**

- API-Härtung: `http.client.HTTPException` als Transportfehler behandeln, den
  HTTP-Status auch bei JSON-Fehlerantworten melden (damit 401/403 einen
  Re-Login auslösen), übergroße Antworten ablehnen und ungültiges RSA-Key-
  Material als `YealinkError` melden
- Tests: `dial()`, die Action-URI-Allowlist (hinzufügen/entfernen/idempotent/
  `any`) und die neuen API-Fehlerfälle abdecken
- Coordinator/Diagnostik: irreführendes `online`-Feld aus dem Snapshot entfernt;
  der Online-Status wird über `last_update_success` gemeldet
- Codequalität: dynamische Account-Entity-Registrierung entdoppelt, `pick()`
  als `Mapping` typisiert, undeklarierten `psutil`-Fallback entfernt
- Kompatibilität: Home Assistant 2025.1+ vorausgesetzt und 2024.11-Config-Flow-
  Shims entfernt
- CI: `mypy`-Typprüfung ergänzt
- Doku: IP-Reuse-Trade-off beim DHCP-Host-Fallback dokumentiert

## 1.3.1 – 2026-12-13

**English**

- DHCP discovery recognises a phone that is already configured even when the
  announcement carries a different interface MAC. The flow matches the entry by
  its known MACs or by its host, remembers the new MAC and aborts instead of
  offering a duplicate
- Troubleshooting: documented why a phone can be discovered again

**Deutsch**

- Die DHCP-Discovery erkennt ein bereits eingerichtetes Telefon auch dann, wenn
  die Ansage eine andere Interface-MAC enthält. Der Flow gleicht über die
  bekannten MACs oder den Host ab, merkt sich die neue MAC und bricht ab, statt
  ein Duplikat anzubieten
- Fehlersuche: dokumentiert, warum ein Telefon erneut erkannt werden kann

## 1.3.0 – 2026-12-13

**English**

- Bump the integration version from 1.2.0 to 1.3.0
- Add an English project description to the README next to the German one
- Release example now uses the `v1.3.0` tag

**Deutsch**

- Integrationsversion von 1.2.0 auf 1.3.0 angehoben
- Englische Projektbeschreibung in der README neben der deutschen ergänzt
- Release-Beispiel verwendet nun den Tag `v1.3.0`

## 1.2.0 – 2026-12-13

**English**

- API: reject non-JSON responses, drop unused endpoints, read the dongle status
  via `GET`, treat 401/403 as authentication errors
- Networking: shared stdlib helpers in `netutil.py` for setup, options and
  discovery
- Mapping: pure response mapping in `model.py` (`PhoneData`, `account_by_id`,
  `new_accounts`) without Home Assistant imports
- Options: clamp stored values to the schema range and reuse one options field
  definition
- Entities: create account entities dynamically, share one base class and
  report an honest dial state
- Diagnostics: redacted diagnostics download for issue reports
- Runtime: `YealinkRuntime` dataclass for setup data
- Quality: ruff bugbear rules enabled, test suite grown from 40 to 75
  stdlib-only tests

**Deutsch**

- API: Nicht-JSON-Antworten ablehnen, ungenutzte Endpunkte entfernen,
  Dongle-Status per `GET` lesen, 401/403 als Authentifizierungsfehler behandeln
- Netzwerk: gemeinsame stdlib-Helfer in `netutil.py` für Setup, Optionen und
  Discovery
- Mapping: reines Response-Mapping in `model.py` (`PhoneData`, `account_by_id`,
  `new_accounts`) ohne Home-Assistant-Importe
- Optionen: gespeicherte Werte auf den Schema-Bereich begrenzen und eine
  gemeinsame Options-Definition nutzen
- Entities: Account-Entities dynamisch anlegen, gemeinsame Basisklasse und
  ehrlicher Wählstatus
- Diagnostics: redigierter Diagnose-Download für Fehlerberichte
- Runtime: `YealinkRuntime`-Dataclass für die Setup-Daten
- Qualität: Ruff-Bugbear-Regeln aktiviert, Tests von 40 auf 75 reine
  stdlib-Tests erweitert

## 1.1.0 – 2026-11-11

**English**

- DHCP discovery: separator-free OUI matchers (`249AD8*`, `44DBD2*`, …) so Home
  Assistant can match Yealink phones; new MAC helpers in `const.py`
- `enable_call_control` now really gates the hangup button, the dial entity and
  the `dial`/`hangup` services; `reboot` stays independent
- Hardening: CSRF-protected `{}` bodies for reboot/logout/restart, defensive
  RSA and Wi-Fi signal parsing, one SSL context per network scan
- Tests and CI: 40 stdlib-only tests, `pyproject.toml`, `requirements_test.txt`
  and a GitHub Actions workflow for Python 3.12 and 3.13

**Deutsch**

- DHCP-Discovery: trennzeichenfreie OUI-Matcher (`249AD8*`, `44DBD2*`, …),
  damit Home Assistant Yealink-Telefone findet; neue MAC-Helfer in `const.py`
- `enable_call_control` steuert jetzt wirklich Hangup-Button, Dial-Entity und die
  Services `dial`/`hangup`; `reboot` bleibt unabhängig
- Härtung: CSRF-geschützte `{}`-Bodies für Reboot/Logout/Restart, defensives
  Parsen von RSA und WLAN-Signal, ein SSL-Kontext pro Netzwerkscan
- Tests und CI: 40 reine stdlib-Tests, `pyproject.toml`, `requirements_test.txt`
  und ein GitHub-Actions-Workflow für Python 3.12 und 3.13

## 1.0.2 – 2026-11-06

**English**

- Scan fallback: ask for the IP address instead of aborting setup

**Deutsch**

- Scan-Fallback: nach der IP-Adresse fragen statt das Setup abzubrechen

## 1.0.1 – 2026-11-06

**English**

- Remove internal IP addresses from documentation and code

**Deutsch**

- Interne IP-Adressen aus Dokumentation und Code entfernt

## 1.0.0 – 2026-11-06

**English**

- Text entity for dialing, syslog source filter, action URI cleanup and lazy SSL
  initialisation
- Stable release for HACS

**Deutsch**

- Text-Entity zum Wählen, Syslog-Quellfilter, Action-URI-Aufräumen und faule
  SSL-Initialisierung
- Stabiles Release für HACS

## 0.x – 2026-11

**English**

- Initial integration with network and DHCP discovery, config flow and options
- Dial entity (number, then text), Yealink DHCP MAC prefixes, syslog hardening

**Deutsch**

- Erste Integration mit Netzwerk- und DHCP-Discovery, Config Flow und Optionen
- Dial-Entity (erst Number, dann Text), Yealink-DHCP-MAC-Präfixe, Syslog-Härtung
