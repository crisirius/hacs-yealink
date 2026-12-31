# Yealink T5x Phone für Home Assistant

**English** – Local Home Assistant integration for Yealink T5x phones (tested
with the **T54W**, firmware `96.87.0.15` and `96.87.0.28`). It talks directly
to the phone's unofficial web API: no cloud, no MQTT broker and no separate
monitor process. It provides online, talking and ringing state, firmware/MAC/IP
data, Wi-Fi, SIP line registration, the latest call, call events with caller
info, DND and call forwarding per active SIP account, optional Bluetooth headset
detection over syslog, and call control (dial, hang up, reboot) through
buttons, services and a text entity.

**Deutsch** – Lokale Home-Assistant-Integration für Yealink-T5x-Telefone
(getestet mit dem **T54W**, Firmware `96.87.0.15` und `96.87.0.28`). Sie
spricht die inoffizielle Web-API des Telefons direkt an: ohne Cloud, ohne
MQTT-Broker und ohne zusätzlichen Monitor-Prozess. Sie liefert Online-, Gesprächs-
und Klingelstatus, Firmware-/MAC-/IP-Daten, WLAN, SIP-Leitungsregistrierung,
den letzten Anruf, Anrufereignisse mit Anrufer-Infos, Nicht stören und
Anrufweiterleitung pro aktivem SIP-Account, optionale
Bluetooth-Headset-Erkennung per Syslog sowie
Anrufsteuerung (wählen, auflegen, neustarten) über Buttons, Services und eine
Text-Entity.

## Funktionen

- **Einrichtung:** IP-Adresse manuell eingeben oder das lokale Netzwerk
  automatisch durchsuchen; zusätzlich DHCP-Erkennung
- **Status:** online/offline, im Gespräch, klingelt, Anrufstatus
- **Gerät:** Firmware, Hardware, MAC, IP-Adresse
- **WLAN:** SSID und Signalstärke
- **SIP-Leitungen:** Registrierungsstatus und Nummer je konfiguriertem Account
- **Anrufliste:** letzter Anruf inkl. Richtung, Nummer, Zeit und Dauer sowie
  die letzten 20 Anrufe als Historie
- **Anrufereignisse:** Event-Entity `Anruf` mit Anrufer-Nummer und -Name für
  jedes per Action-URL gemeldete Anrufereignis (Ereignisse nur mit der
  Klingel-Option, da das Telefon sonst nicht pusht)
- **Weiterleitung & DND:** pro aktivem SIP-Account Schalter für Nicht stören,
  Immer weiterleiten, Weiterleiten bei Besetzt und Weiterleiten bei keine
  Antwort sowie Zielnummern und Klingelzeit
- **Headset:** verbunden, Modell und MAC (per Syslog, optional)
- **Anrufsteuerung:** Auflegen-Button, Neustart-Button, Dial-Service, Anrufnummer-Entity
- **Automatischer Re-Login:** nach einem Telefon-Neustart meldet sich die
  Integration mit den gespeicherten Zugangsdaten selbst wieder an
- **Reauth-Flow:** bei falschem/geändertem Passwort fragt Home Assistant nach
- **Reconfigure-Flow:** Host, Zugangsdaten und TLS-Einstellungen eines
  bestehenden Eintrags ändern, ohne ihn zu entfernen
- **Klingel-Erkennung:** Das Telefon meldet eingehende Anrufe per Action-URL an
  Home Assistant (abschaltbar)

## Voraussetzungen

- Home Assistant **2025.1** oder neuer / Home Assistant **2025.1** or newer
- Yealink T5x mit aktiviertem Webinterface (HTTPS)
- Ein Web-Benutzer mit Administratorrechten
- Telefon und Home Assistant im selben Netz (oder routingfähig)

## Installation über HACS

1. HACS öffnen → **Integrationen** → Drei-Punkte-Menü → **Benutzerdefinierte
   Repositories**.
2. `https://github.com/crisirius/hacs-yealink` eintragen, Kategorie
   **Integration**.
3. Die Integration installieren und Home Assistant neu starten.
4. **Einstellungen → Geräte & Dienste → Integration hinzufügen →
   Yealink T5x Phone**.

### Manuelle Installation

Den Ordner `custom_components/yealink_t54w/` nach
`<HA-Konfiguration>/custom_components/yealink_t54w/` kopieren und Home
Assistant neu starten.

## Einrichtung

Beim Hinzufügen der Integration stehen zwei Wege zur Auswahl:

1. **IP-Adresse manuell eingeben** – Host, Benutzername und Passwort eintragen.
2. **Lokales Netzwerk durchsuchen** – die Integration sucht Yealink-Telefone
   im lokalen Netz und zeigt die Treffer zur Auswahl an. Wird nichts gefunden,
   fragt sie stattdessen die IP-Adresse ab; danach nur noch die Zugangsdaten.

Zusätzlich erkennt Home Assistant ein Telefon automatisch per DHCP, sobald es
mit einer der hinterlegten Yealink-OUIs im Netz erscheint (u. a. `24:9A:D8`,
`44:DB:D2`, `80:5E:0C`, `80:5E:C0`, `C4:FC:22`). Dann erscheint das Gerät als
neuer Fund unter **Einstellungen → Geräte & Dienste** und muss nur noch
bestätigt werden.

| Feld | Bedeutung |
|---|---|
| Host oder IP-Adresse | nur bei manueller Einrichtung, z. B. `PHONE_HOST` |
| Benutzername | meist `admin` |
| Passwort | Web-Passwort des Telefons |
| TLS-Zertifikat prüfen | standardmäßig aus (Yealink nutzt ein selbstsigniertes Zertifikat) |
| TLS-Zertifikat-Fingerprint | optionaler SHA-256-Fingerprint zum Pinning des selbstsignierten Zertifikats (Alternative zur Prüfung) |
| Abfrageintervall | Standard 30 s, erlaubt 10–600 s |
| Anrufsteuerung | Dial-/Hangup-Services, Buttons und Dial-Entity (deaktiviert diese vollständig) |
| Headset per Syslog | UDP-Listener für die Bluetooth-Erkennung |
| Syslog-UDP-Port | Standard `5514` |
| Telefon-Syslog umstellen | trägt die HA-IP automatisch im Telefon ein |
| Klingeln per Action-URL | trägt die Action-URLs des Telefons auf den HA-Webhook ein (Standard an) |

Nach dem Speichern wird das Gerät samt Entities angelegt. Die Zugangsdaten
liegen in der HA-Konfigurationsdatenbank (`.storage/core.config_entries`),
nicht in einer Klartextdatei im Repo.

### Automatische Netzwerksuche

Die Suche prüft HTTPS (Port 443) auf allen Hosts der privaten `/24`-Netze, die
Home Assistant an seinen physischen Netzwerkadaptern sieht (maximal vier
Netze). Ein Treffer wird über den Seitentitel des Webinterface erkannt
(`Yealink T54W Phone`), es werden keine Zugangsdaten benötigt.

- Virtuelle Adapter (Docker-Bridge, `veth`, `virbr`, `vmnet`, `utun`, …)
  werden übersprungen.
- Bei größeren Subnetzen (`/16`–`/23`) werden höchstens vier `/24`-Netze
  geprüft; bei sehr großen Netzen nur das `/24` der eigenen Adresse.
- **Home Assistant Container/Docker:** Die Suche funktioniert nur mit
  Host-Netzwerk (`network_mode: host`). Mit Bridge-Netzwerk ist das LAN des
  Telefons nicht erreichbar – dann die IP-Adresse manuell eintragen.
- Wird nichts gefunden, fragt der Dialog stattdessen die IP-Adresse ab; die
  manuelle Einrichtung bleibt verfügbar.

### Optionen ändern

**Einstellungen → Geräte & Dienste → Yealink T5x Phone → Konfigurieren**.
Änderungen laden den Eintrag automatisch neu.

## Entities

Die Namen sind übersetzt (Deutsch/Englisch); die Entity-IDs werden aus dem
Gerätenamen abgeleitet, z. B. `sensor.yealink_t54w_firmware`.

| Entity | Typ | Beschreibung |
|---|---|---|
| Anrufstatus | Sensor | `Bereit` / `Klingelt` / `Im Gespräch`; Attribute `caller_number`/`caller_name` |
| Im Gespräch | Binary Sensor | aktuell aktiver Anruf |
| Klingelt | Binary Sensor | eingehender Anruf läutet (per Action-URL-Push); Attribute `caller_number`/`caller_name` |
| Anruf | Event | löst bei jedem Action-URL-Anrufereignis aus (`incoming`, `outgoing`, `established`, `terminated`, `missed`, `canceled`, `busy_to_idle`, `rejected`); Attribut `event` plus `number`, `name`, `local`, `call_id` |
| Online | Binary Sensor | letzter Poll erfolgreich |
| Firmware, IP-Adresse | Sensor (diagnostic) | Gerätedaten |
| WLAN-SSID, WLAN-Signal | Sensor | WLAN-Status |
| Letzter Anruf | Sensor | Name/Nummer, Details als Attribute |
| Anrufliste | Sensor | Anzahl der Einträge; Attribut `calls` mit bis zu 20 Anrufen (Richtung, Name, Nummer, Zeit, Dauer, lokale Leitung) |
| Letzte Abfrage | Sensor (timestamp, standardmäßig deaktiviert) | Poll-Zeitpunkt |
| Leitung *n* Status | Sensor | Registrierungsstatus |
| Leitung *n* Nummer | Sensor (diagnostic) | SIP-Benutzername |
| Leitung *n* registriert | Binary Sensor | Registrierung |
| Leitung *n* Nicht stören | Switch | DND für diesen Account; Attribut `mode` (`phone`/`custom`) |
| Leitung *n* Immer weiterleiten | Switch | Weiterleitung immer; Attribute `target`, `mode` |
| Leitung *n* Weiterleiten bei Besetzt | Switch | Weiterleitung bei besetzt; Attribute `target`, `mode` |
| Leitung *n* Weiterleiten bei keine Antwort | Switch | Weiterleitung bei keine Antwort; Attribute `target`, `delay`, `mode` |
| Leitung *n* Ziel für … | Text | Zielnummer je Weiterleitungsmodus (max. 32 Zeichen) |
| Leitung *n* Klingelzeit bis Weiterleitung | Number | Sekunden bis zur Weiterleitung bei keine Antwort (0–120 s) |
| Headset | Sensor | Modellname (nur mit Syslog) |
| Headset-MAC-Adresse | Sensor (diagnostic) | Bluetooth-MAC (nur mit Syslog) |
| Headset verbunden | Binary Sensor | Verbindungsstatus (nur mit Syslog) |
| Auflegen | Button | beendet das Gespräch |
| Neustart | Button | startet das Telefon neu (**standardmäßig deaktiviert**) |
| Anrufnummer | Text | Rufnummer zum Anruf – **Setzen löst automatisch einen Anruf aus** (z. B. `+491701234567`, führende Nullen möglich) |

Die Leitungs-Entities werden beim Einrichten aus den aktuell konfigurierten
Accounts erzeugt. Kommt später ein Account hinzu, legt die Integration die
zugehörigen Entities beim nächsten Poll selbst an – ein Neuladen ist nicht
nötig.

Die neuen DND- und Weiterleitungs-Entities werden nur für **aktive**
(registrierte) SIP-Accounts angelegt. Wird ein Account später aktiv, kommen
seine Entities automatisch dazu; bei einem kurzen Registrierungsverlust bleiben
sie bestehen. Die Integration liest die aktuelle Einstellung des Telefons
(`mode`: `phone` oder `custom`) und schreibt passend in die Telefon- oder
Account-Felder, ohne den Modus automatisch umzustellen.

## Services

### `yealink_t54w.dial`

```yaml
service: yealink_t54w.dial
data:
  number: "+491701234567"
  account: Auto        # oder z. B. "1"
```

### `yealink_t54w.redial`

Wählt eine Nummer aus der Anrufliste des Telefons (Wahlwiederholung/Rückruf).
`direction` ist `any` (neuester Anruf, Standard), `dialed` (zuletzt gewählt),
`received` (zuletzt angenommen) oder `missed` (zuletzt verpasst).

```yaml
service: yealink_t54w.redial
data:
  direction: missed   # any | dialed | received | missed
  account: Auto        # oder z. B. "1"
```

### `yealink_t54w.hangup`

```yaml
service: yealink_t54w.hangup
```

### `yealink_t54w.reboot`

```yaml
service: yealink_t54w.reboot
```

### `yealink_t54w.set_dnd`

Schaltet Nicht stören für einen SIP-Account ein oder aus. `account` ist die
Account-ID (z. B. `"1"`) und kann weggelassen werden, wenn nur ein aktiver
Account existiert.

```yaml
service: yealink_t54w.set_dnd
data:
  account: "1"
  enabled: true
```

### `yealink_t54w.set_call_forward`

Konfiguriert eine Weiterleitung für einen SIP-Account. `mode` ist `always`,
`busy` oder `no_answer`; mindestens eines von `enabled`, `target` oder `delay`
muss angegeben werden. `target` darf maximal 32 Zeichen lang sein, `delay` gilt
nur für `no_answer` und reicht von 0 bis 120 Sekunden. Beim Einschalten muss
eine Zielnummer gesetzt sein.

```yaml
service: yealink_t54w.set_call_forward
data:
  account: "1"
  mode: no_answer          # always | busy | no_answer
  enabled: true
  target: "+491701234567"
  delay: 24
```

Bei mehreren Telefonen jeweils `entry_id` mitgeben. Die `entry_id` findet man
unter **Einstellungen → Geräte & Dienste → Integration → Gerät** oder über die
Entwicklerwerkzeuge.

## Headset-Erkennung

Die Web-API liefert den Bluetooth-Headset-Status **nicht** direkt. Die
Integration fragt deshalb regelmäßig `donglestatus?type=2` ab; das Telefon
schreibt daraufhin eine Syslog-Zeile:

```text
control bt dongle[1][Yealink T54W][...] dev[Jabra Evolve 65 SE][50:C2:75:12:7A:85] connect[1]
```

Der integrierte UDP-Listener wertet diese Zeile aus.

- Standardport **5514** (Ports < 1024 brauchen root).
- **Mehrere Telefone:** Jedes Telefon braucht einen eigenen UDP-Port
  (`5514`, `5515`, …). Ist ein Port bereits belegt, bleibt die
  Headset-Erkennung des zweiten Telefons aus (Warnung im Log); die übrigen
  Entities funktionieren weiter.
- Mit **Telefon-Syslog umstellen** trägt die Integration die LAN-IP von Home
  Assistant und den Port unter **Diagnosis → Settings → Syslog** ein. Beim
  Entladen/Entfernen des Eintrags werden die vorherigen Werte
  wiederhergestellt.
- **Home Assistant Container/Docker:** UDP-Port `5514` veröffentlichen
  (`-p 5514:5514/udp`), sonst kommt kein Syslog an. Bei HA OS ist das nicht
  nötig.
- Nicht gleichzeitig den Syslog-Empfänger von `monitor.py` auf demselben Port
  betreiben.
- Ohne Syslog werden keine Headset-Entities angelegt; alles andere
  funktioniert weiter.

## Klingel-Erkennung (Action URL)

Die Web-API des Telefons kennt keinen „klingelt“-Zustand. Stattdessen trägt
die Integration – wenn **Klingeln per Action-URL** aktiviert ist (Standard) –
die Action-URLs des Telefons unter **Features → Action URL** für die
Anrufereignisse ein:

| Telefon-Einstellung | Ereignis |
|---|---|
| `AUIncomingCall` | eingehender Anruf (setzt `ringing`) |
| `AUCallOut`, `AUEstablished`, `AUTerminated`, `AUMissedCall`, `AUCallRemoteCanceled`, `AUBusyToIdle`, `AURejectIncomingCall` | beendet den Klingelzustand |

Die URLs zeigen auf
`http://<HA-LAN-IP>:<HA-Port>/api/webhook/<webhook_id>?event=…` und enthalten
jetzt zusätzlich die Anrufer-Variablen des Telefons
(`remote=$remote&display_remote=$display_remote&local=$local&call_id=$call_id`),
damit Nummer, Anzeigename, lokale Leitung und Anruf-ID mitgemeldet werden.
Die Integration prüft die Quelle über die konfigurierte Telefon-IP oder die
bekannte Telefon-MAC aus dem User-Agent. Vorherige Action-URLs werden gemerkt
und beim Entladen wiederhergestellt. Ein Klingelzustand, dessen Beenden-
Ereignis verloren geht, verfällt nach 180 Sekunden automatisch; der nächste
Poll setzt den Status dann zurück.

Das Ereignis landet außerdem in der Event-Entity **Anruf**
(`event.<gerätename>_call`); die Home-Assistant-Automatisierung sieht dort das
Ereignis mit den Attributen `event`, `number`, `name`, `local` und `call_id`.
Der zuletzt gemeldete Anrufer bleibt im Anrufstatus und im Binary Sensor
**Klingelt** als `caller_number`/`caller_name` erhalten, bis das nächste
Anrufereignis eintrifft.

- **Voraussetzung:** Das Telefon muss die Home-Assistant-Weboberfläche per
  HTTP auf dem konfigurierten Port erreichen (im selben LAN normalerweise
  automatisch). Bei Docker-Bridge-Netzwerk den HA-Port veröffentlichen bzw.
  die Integration mit Host-Netzwerk betreiben.
- Wer die Action-URLs des Telefons anderweitig nutzt, kann die Option
  **Klingeln per Action-URL** in den Optionen deaktivieren; dann bleiben die
  eigenen URLs unverändert.
- Der Binary Sensor **Klingelt** wird nur bei aktivierter Option angelegt;
  der Anrufstatus zeigt `Klingelt` ebenfalls nur mit aktiviertem Push.
- Die Event-Entity **Anruf** wird immer angelegt, löst aber nur aus, wenn das
  Telefon über die Action-URLs pusht (also bei aktivierter Option).

## Anrufsteuerung und Action-URI-Allowlist

Web-Wählen und Auflegen sind im Telefon **Action URIs**. Das Telefon führt sie
nur aus, wenn die IP des Aufrufers in
**Features → Remote Control → Action URI Allow IP List** steht. Ist die Liste
leer (Werkszustand), antwortet `/api/contacts/dial` mit `ret: failed`, obwohl
Session und CSRF-Token gültig sind.

Bei aktivierter Anrufsteuerung trägt die Integration die eigene LAN-IP
automatisch ein (sofern die Liste nicht bereits `any` enthält). Alternativ die
IP manuell im Telefon-Webinterface eintragen.

## Sicherheit

- **TLS-Prüfung:** standardmäßig aus, weil das Telefon ein selbstsigniertes
  Zertifikat nutzt. Wer dem Zertifikat vertraut, aktiviert die Prüfung bei der
  Einrichtung. Alternativ kann ein **SHA-256-Fingerprint** des Telefon-
  Zertifikats hinterlegt werden (Einrichtung/Reconfigure), der genau dieses
  Zertifikat pinnt. Ohne Prüfung oder Pinning ist ein LAN-MITM beim
  RSA-Schlüssel und damit beim Admin-Passwort möglich.
- **Passwort:** wird nur im Config-Entry gespeichert (HA-Standard,
  `.storage/core.config_entries`) und nie geloggt. Es ist das
  Telefon-**Admin**-Passwort, also voller Zugriff auf das Webinterface.
- **Syslog:** Der UDP-Listener akzeptiert nur Pakete der konfigurierten
  Telefon-IP, damit benachbarte Geräte keinen Headset-Status melden. Da
  UDP-Quelladressen im LAN fälschbar sind, ist das eine Plausibilitätsprüfung,
  keine kryptografische Authentifizierung. Syslog ist unverschlüsselt (UDP).
- **Klingel-Webhook:** Jeder Eintrag nutzt eine zufällige, 64-stellige
  Webhook-ID; eingehende Aufrufe werden zusätzlich auf die Telefon-IP oder,
  nach einem IP-Wechsel, auf die bekannte Telefon-MAC im User-Agent geprüft.
  Der Webhook antwortet immer mit HTTP 200 und ändert nur den Klingelstatus.
- **Action-URI-Allowlist:** Die HA-IP wird beim Einrichten eingetragen und beim
  Entladen wieder entfernt. Eine vorhandene `any`-Regel bleibt unberührt.
- **Angriffsfläche:** Wer Home Assistant übernimmt, hat auch das
  Telefon-Passwort. HA sollte deshalb nicht ungeschützt aus dem Internet
  erreichbar sein (Cloudflared/Reverse Proxy nur mit Auth).
- Die Integration ändert Telefon-Einstellungen nur dort, wo es muss
  (Syslog-Ziel, Action-URI-Allowlist, Action-URLs für Klingeln) und stellt
  Syslog-Ziel und Action-URLs beim Entladen wieder her.

## Bekannte Einschränkungen

- Status wird gepollt; das Intervall bestimmt die Verzögerung. Nur das
  Klingel-Ereignis kommt zusätzlich per Action-URL-Push (Webhook) sofort an.
- Getestet mit T54W / `96.87.0.15` und `96.87.0.28`; andere T5x-Modelle können
  abweichen.
- Headset-Erkennung benötigt Syslog (UDP, unverschlüsselt).
- Die Anrufliste wird nur als „letzter Anruf“ exportiert (v0.1).
- Die Netzwerksuche erreicht nur direkt angeschlossene private Netze; sie
  durchsucht keine fremden Subnetze und keine öffentlichen Adressen.
- Die Integration unterstützt ausschließlich **IPv4**. IPv6-Adressen werden
  weder bei der Einrichtung noch bei der Netzwerksuche oder beim Syslog-Bind
  verwendet.
- Der Sensor **IP-Adresse** zeigt den konfigurierten Host, nicht zwingend die
  vom Telefon gemeldete Adresse. Bei einem Hostnamen-Eintrag steht dort also
  der Hostname.
- Das Telefon nutzt standardmäßig ein selbstsigniertes TLS-Zertifikat.
  Zertifikatsprüfung daher nur aktivieren, wenn das Zertifikat bekannt ist.
- Nach einem Werksreset oder Passwortwechsel meldet sich die Integration über
  den Reauth-Flow.

## Das frühere Monitor-Toolset

Die Integration ersetzt das alte Standalone-Toolset (`monitor.py` mit
Dashboard, MQTT-Discovery und eigenem Syslog-Listener) vollständig. Der Monitor
wird **nicht mehr benötigt** und läuft nicht mehr.

- Alte MQTT-Discovery-Entities und das MQTT-Gerät „Yealink T54W" wurden entfernt;
  es existieren keine `yealink/t54w`-Topics mehr.
- Nur **ein** Syslog-Empfänger darf auf dem konfigurierten UDP-Port lauschen.
- Wer die alte API-Reimplementierung zum Debuggen braucht: siehe `legacy/` im
  Toolset-Ordner (`yealink.py`, `probe.py`).

## Fehlersuche

| Problem | Ursache / Lösung |
|---|---|
| `invalid_auth` | Benutzername/Passwort falsch oder Web-Login deaktiviert |
| `cannot_connect` | IP/Port prüfen, HTTPS am Telefon aktiv, LAN erreichbar |
| Netzwerksuche findet nichts | anderes Subnetz, Docker-Bridge oder Firewall; IP manuell eintragen |
| Telefon wird nicht per DHCP erkannt | DHCP-Integration aktiv? MAC im Router sichtbar? Sonst Telefon manuell hinzufügen |
| Telefon wird trotz Eintrag erneut als neu erkannt | Das Telefon meldet pro Schnittstelle eine andere MAC (z. B. LAN und WLAN). Die Integration erkennt es über die bereits bekannten MACs oder die IP wieder; die Meldung lässt sich gefahrlos ignorieren |
| Gleiches gilt nach IP-Wechsel / Same after IP change | Beim ersten Abgleich über die alte IP wird die neue MAC gelernt; danach greift der MAC-Abgleich auch bei neuer IP. Wird dieselbe IP später von einem *anderen* Telefon belegt (bevor dessen MAC bekannt ist), kann die Zuordnung einmalig falsch greifen. / The new MAC is learned on the first host match; afterwards MAC matching works after IP changes. If a different phone later reuses the same IP before its MAC is known, the match can be wrong once. |
| Dial endet mit `ret: failed` | Action-URI-Allowlist prüfen (siehe oben) |
| Klingelt-Entities fehlen | Option **Klingeln per Action-URL** aktiviert? |
| Klingelt bleibt aus | Erreicht das Telefon die HA-IP auf dem HTTP-Port? Action-URLs unter **Features → Action URL** prüfen; Firewall/Docker-Port |
| Eigene Action-URLs überschrieben | Integration stellt sie beim Entladen wieder her; Option **Klingeln per Action-URL** deaktivieren und Eintrag neu laden |
| Headset-Entities fehlen | Syslog deaktiviert, Port belegt oder UDP blockiert |
| Headset bleibt „unbekannt“ | Telefon sendet kein Syslog an HA; Port/Firewall prüfen |
| Nach Telefon-Neustart kurz `offline` | normal; die Integration loggt sich selbst wieder ein |
| Log: `check passwd err` | darf nicht mehr auftreten; die Integration fragt nur `wui.device` und `wui.common.token` ab |

Debug-Logging:

```yaml
logger:
  logs:
    custom_components.yealink_t54w: debug
```

## Entwicklung

```text
custom_components/yealink_t54w/
├── __init__.py        Setup, Services, Syslog-/Action-URL-Konfiguration, Webhook
├── api.py             Web-API-Client (nur Standardbibliothek)
├── binary_sensor.py   Online, Im Gespräch, Klingelt, Leitung, Headset
├── brand/             Icon für Home Assistant
├── button.py          Auflegen, Neustart
├── config_flow.py     Einrichtung, Reauth, Reconfigure, Optionen, Migration
├── const.py           Konstanten
├── coordinator.py     Polling + automatischer Re-Login
├── discovery.py       Netzwerksuche nach Yealink-Telefonen
├── diagnostics.py     redigierte Diagnoseausgabe
├── entity.py          gemeinsame Gerätezuordnung
├── event.py           Anrufereignis-Entity (Action-URL-Push)
├── manifest.json
├── model.py           reine Antwort-Abbildung, Weiterleitungs-/DND-Felder und Klingel-Statelogik (ohne Home Assistant)
├── netutil.py         Netzwerk-Helfer (ohne Home Assistant)
├── number.py          Klingelzeit für Weiterleitung bei keine Antwort
├── runtime.py         Laufzeitobjekte eines Eintrags
├── sensor.py          Status (inkl. Klingelt), Gerät, WLAN, Anrufliste, Headset
├── services.yaml
├── strings.json
├── switch.py          DND- und Weiterleitungs-Schalter pro SIP-Account
├── syslog.py          UDP-Listener für die Headset-Erkennung
├── text.py            Anrufnummer (Setzen löst Anruf aus) und Weiterleitungsziele
└── translations/      de.json, en.json
```

Syntaxprüfung:

```bash
python3 -m compileall custom_components/yealink_t54w
```

Tests und Lint (Python 3.13 für die Home-Assistant-Testumgebung):

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/ruff check custom_components tests
.venv/bin/python -m mypy
.venv/bin/python -m pytest
```

Die GitHub-Workflows prüfen bei jedem Push mit **hassfest**, der
**HACS Action** sowie **ruff**, **mypy** und **pytest** (Standardbibliothek-
Tests und Home-Assistant-Tests für Config-Flow, Coordinator und Setup/Unload).

### Release

HACS erkennt Updates über GitHub-Releases. Vor dem Push die Version in
`custom_components/yealink_t54w/manifest.json` erhöhen, committen, Tag setzen
und ein Release anlegen:

```bash
git tag v1.8.0
git push origin main --tags
```

## Changelog

Die Versionshistorie steht in [CHANGELOG.md](CHANGELOG.md) und in den
[GitHub-Releases](https://github.com/crisirius/hacs-yealink/releases).

## Lizenz

MIT – siehe [LICENSE](LICENSE).

Dieses Projekt ist nicht mit Yealink verbunden. Die Web-API ist nicht
offiziell dokumentiert und kann sich mit Firmware-Updates ändern.
