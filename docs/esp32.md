# ESP32-Gateway: Board, Entwicklungsumgebung, Bibliotheken, Pinbelegung

Zielplattform für die Gateway-Firmware HGW-100. Der Python-Prüfstand in diesem Repository ist die Referenz: Testvektoren, Registermap, Release-Gate-Regeln und die RL-Strategie werden 1:1 auf die Firmware übertragen.

Dateien: [`firmware/esp32/`](../firmware/esp32/) mit `platformio.ini`, `partitions.csv`, `sdkconfig.defaults`, `include/pins.h`.

> Stand der Versionsangaben: November 2026. Vor Projektstart die genannten Versionen prüfen und **fest pinnen** (keine „latest“-Abhängigkeiten in der Firmware).

---

## 1. Boards

| Zweck | Board | Modul / Chip | Flash / PSRAM | USB-Seriell | Netzwerk | Warum |
|---|---|---|---|---|---|---|
| Entwicklung, HIL-Prüfstand | **Espressif ESP32-DevKitC V4** mit **ESP32-WROOM-32E** | ESP32-D0WD-V3 (Chip-Rev. v3.x) | 4 MB (Variante N4) oder 8 MB (N8), kein PSRAM | CP2102N, Micro-USB | WLAN 2,4 GHz | günstig, alle GPIOs auf Stiftleisten, Rev. v3 unterstützt Secure Boot V2 |
| Feldgerät im Gebäude | **Olimex ESP32-POE-ISO** | ESP32-WROOM-32 (Variante mit -E-Modul wählen) | 4 MB | CH340, Micro-USB | **Ethernet 100 Mbit (LAN8720)** + WLAN, **PoE 802.3af** | kabelgebundenes Netz im Technikraum, Versorgung über PoE, **galvanisch getrennt**, Open-Source-Hardware |

**Wichtige Hinweise zur Auswahl**

- **Kein WROVER-Modul** für den DevKitC-Aufbau: bei WROVER sind GPIO16/17 durch PSRAM belegt (kollidiert mit der M-Bus-UART-Belegung unten).
- **Chip-Revision ≥ v3.0** (Modulvarianten mit „-E“) ist Pflicht, wenn Secure Boot V2 genutzt werden soll. Ältere ESP32 (Rev. v1) können nur Secure Boot V1.
- Flash: 4 MB reicht für zwei OTA-Slots à 1,875 MB (siehe `partitions.csv`). Mit TLS, MQTT, Webserver und Ethernet liegt die Firmware typischerweise bei 1,1–1,4 MB. Bei 8 MB bleibt Reserve für Logs im Flash.
- Olimex **ESP32-POE (ohne ISO)**: USB und Ethernet sind dort **nicht** getrennt. USB nie anschließen, solange das Board über PoE versorgt wird. Bei der **ISO-Variante** ist genau das erlaubt, deshalb ist sie für den Feldaufbau gewählt.

### 1.1 Zusatzhardware

| Funktion | Baustein | Hinweise |
|---|---|---|
| **M-Bus-Master** (Pegelwandler) | M-Bus-Master-Modul mit 3,3-V-TTL-UART (z. B. MikroElektronika „M-Bus Master click“ für wenige Zähler). Für den HIL-Prüfstand mit vielen Zählern: industrieller M-Bus-Pegelwandler (RS-232/RS-485-Ausgang) mit 20 bis 250 Unit Loads | Der ESP32 kann den Bus **nicht** direkt treiben: Mark ca. 36 V, Space ≥ 12 V darunter, Slaves antworten mit Stromsprung von 11–20 mA. **TSS721A ist ein Slave-Transceiver** und als Master ungeeignet (häufiger Fehler). Maximale Unit Loads und Kabellänge aus dem Datenblatt des Wandlers übernehmen. |
| **RS-485** (Heizungsregler, Modbus RTU) | Entwicklung: MAX3485 (3,3 V). Feld: **isolierter** Transceiver, z. B. ADM2587E (mit integrierter isolierter Versorgung) oder ISO3082 | 120 Ω Abschluss an beiden Busenden, Bias-Widerstände (z. B. 680 Ω) einmal im Segment. DE und /RE brücken und an `PIN_RS485_DE`. |
| Raumtemperatur (für RL-Zustand) | DS18B20 (1-Wire), ±0,5 °C | 4,7 kΩ Pull-up auf 3,3 V. Kabel ≤ 10 m sternfrei. Für höhere Genauigkeit: Pt1000 + MAX31865 (SPI). |
| Uhrzeit | NTP über Netz. Optional RTC DS3231 (I²C) | Zeitprogramm Komfort/Eco und RL-Tagesabschnitt brauchen die Ortszeit (TZ `CET-1CEST,M3.5.0,M10.5.0/3`). |
| Versorgung DevKitC-Aufbau | 5 V / 1 A über USB oder 5-V-Pin | M-Bus-Pegelwandler hat meist eigene 24–36-V-Versorgung. Massen zusammenführen, nur wenn der Wandler nicht isoliert ist. |

---

## 2. Entwicklungsumgebung

Zwei Wege mit dem gleichen Quellcode-Layout:

| | **A: ESP-IDF (Serie, empfohlen)** | **B: PlatformIO + Arduino (Prototyp)** |
|---|---|---|
| Framework | **ESP-IDF v5.5.x** (aktueller Patch-Stand der 5.5-Reihe). v6.0 (März 2026) ist verfügbar; das Projekt bleibt bei 5.5, weil Arduino-ESP32 3.3.x darauf aufsetzt | **Arduino-ESP32 3.3.x** (basiert auf ESP-IDF 5.5) |
| Werkzeug | ESP-IDF Installation Manager oder `install.sh` / `export.sh`, VS Code mit „ESP-IDF“-Erweiterung | VS Code mit **PlatformIO IDE**. Plattform **pioarduino** (die offizielle PlatformIO-Plattform `espressif32` liefert nur Arduino-Core 2.x) |
| Build / Flash | `idf.py set-target esp32 && idf.py build flash monitor` | `pio run -e devkitc -t upload && pio device monitor` |
| Tests | Unity im `test/`-Ordner, `pytest-embedded` für Tests auf dem Gerät | `pio test -e native` (Codec auf dem PC), `pio test -e devkitc` (auf dem Gerät) |
| Sicherheit | Secure Boot V2, Flash-Verschlüsselung, Anti-Rollback voll nutzbar | eingeschränkt (vorkompilierte IDF-Libs). Nur für Prototypen |

**Gemeinsame Voraussetzungen**

- Python ≥ 3.10 (auch für den Prüfstand in diesem Repo), Git, CMake/Ninja (bringt ESP-IDF mit)
- USB-Treiber: Silicon Labs **CP210x** (DevKitC), WCH **CH340** (Olimex)
- Serieller Monitor 115200 Bd. Bootloader-Ausgaben kommen mit 115200 Bd auf UART0 (GPIO1/3), deshalb ist UART0 für Bus-Schnittstellen tabu
- `esptool.py` (in ESP-IDF und PlatformIO enthalten). Für eFuses `espefuse.py`. **eFuse-Operationen sind irreversibel**, nur auf gekennzeichneten Testgeräten ausprobieren

### 2.1 Projektdateien

- [`platformio.ini`](../firmware/esp32/platformio.ini): Umgebungen `devkitc`, `poe_iso`, `native`
- [`partitions.csv`](../firmware/esp32/partitions.csv): `nvs` 24 KB, `otadata`, `ota_0`/`ota_1` je 0x1E0000 (1,875 MB), `coredump` 64 KB
- [`sdkconfig.defaults`](../firmware/esp32/sdkconfig.defaults): OTA-Rollback, Firmware-Version, vorbereitete Schalter für Anti-Rollback, Secure Boot V2 und Flash-Verschlüsselung
- [`include/pins.h`](../firmware/esp32/include/pins.h): Pinbelegung beider Boards

### 2.2 Abbildung Release-Gate → ESP-IDF

| Release-Gate (`hgtb-release-gate`) | Auf dem Gerät |
|---|---|
| `version` (SemVer) | `CONFIG_APP_PROJECT_VER` → `esp_app_desc_t.version`, vor dem Umschalten mit installierter Version vergleichen (`esp_ota_get_app_description`) |
| `no_downgrade` | Firmware lehnt OTA ab, wenn neue Version ≤ laufende Version |
| `security_version` / `anti_rollback` | `CONFIG_BOOTLOADER_APP_ANTI_ROLLBACK=y`, `CONFIG_BOOTLOADER_APP_SECURE_VERSION=<n>` (eFuse-Zähler, Bootloader verweigert ältere Images) |
| `sha256` | SHA-256 über die `.bin`-Datei vor dem Flashen (mbedTLS). Zusätzlich prüft der Bootloader den im Image angehängten Hash bzw. die Secure-Boot-Signatur |
| `product` | Projektname `esp_app_desc_t.project_name` = `HGW-100` |
| Update-Abbruch | `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`, nach Selbsttest `esp_ota_mark_app_valid_cancel_rollback()`, sonst Rückfall auf das alte Image |

Der CI-Ablauf bleibt: Image bauen → `hgtb-release-gate` muss Exit 0 liefern → erst dann wird das Image signiert und zum OTA-Server hochgeladen.

---

## 3. Bibliotheken

### 3.1 ESP-IDF (Weg A)

| Aufgabe | Komponente | Wichtige APIs / Hinweise |
|---|---|---|
| M-Bus-UART | `esp_driver_uart` (IDF) | `uart_param_config`: 2400 Bd, `UART_DATA_8_BITS`, `UART_PARITY_EVEN`, `UART_STOP_BITS_1`. Antwort-Timeout 200 ms |
| M-Bus-Codec | **eigener C-Port** von `src/hgtb/mbus.py` | Gleiche Testvektoren (z. B. `10 5B 01 5C 16`) als Unity-Tests. Alternative: `libmbus` (rscada, BSD-3), Protokollteil portierbar, Serial-Teil ist POSIX und passt nicht zum ESP32 |
| Modbus RTU Master | **`espressif/esp-modbus` 2.1.x** (Component Registry) | `idf.py add-dependency "espressif/esp-modbus^2.1"`. RS-485 über `uart_set_mode(..., UART_MODE_RS485_HALF_DUPLEX)`, DE am RTS-Pin |
| Ethernet LAN8720 | `esp_eth` (IDF) | `esp_eth_phy_new_lan87xx`, EMAC RMII, Takt-Ausgang GPIO17, PHY-Adresse 0 |
| Netzwerk / WLAN | `esp_netif`, `esp_wifi`, `esp_event` | Ethernet bevorzugt, WLAN als Fallback |
| OTA | `esp_https_ota`, `app_update` (`esp_ota_ops.h`) | Rollback und Versionsprüfung (siehe 2.2) |
| Krypto | `mbedtls` (IDF) | `mbedtls_sha256`, TLS 1.2/1.3 zum Server |
| MQTT | `mqtt` (esp-mqtt, IDF) | QoS 1 für Messwerte, Last Will für Online-Status |
| Konfiguration | `nvs_flash` | Zähleradressen, Abfrageintervall, Modbus-Parameter. Mit Flash-Verschlüsselung NVS-Verschlüsselung aktivieren |
| JSON | cJSON (`json`-Komponente bzw. `espressif/cjson` aus der Registry) | Nachrichtenformat zum Server |
| 1-Wire / DS18B20 | `espressif/onewire_bus`, `espressif/ds18b20` (Registry) | RMT-basiert, blockiert die CPU nicht |
| Zeit | `esp_sntp` / `esp_netif_sntp` | Zeitzone über `setenv("TZ", ...)` |
| Watchdog / Diagnose | `esp_task_wdt`, Core-Dump in Flash | Core-Dump-Partition in `partitions.csv` |

### 3.2 Arduino-ESP32 3.3.x (Weg B)

| Aufgabe | Bibliothek (PlatformIO-ID) |
|---|---|
| Ethernet | `ETH.h` (Core): `ETH.begin(ETH_PHY_LAN8720, 0, 23, 18, 12, ETH_CLOCK_GPIO17_OUT)` |
| M-Bus-UART | `HardwareSerial` (Core): `Serial1.begin(2400, SERIAL_8E1, PIN_MBUS_RX, PIN_MBUS_TX)` |
| Modbus RTU | `emelianov/modbus-esp8266 @ ^4.1.0` (unterstützt ESP32) |
| JSON | `bblanchon/ArduinoJson @ ^7` |
| MQTT | `knolleary/PubSubClient @ ^2.8` |
| DS18B20 | `paulstoffregen/OneWire @ ^2.3.8`, `milesburton/DallasTemperature @ ^3.11.0` |
| OTA | `Update.h` / `HTTPUpdate.h` (Core) |

---

## 4. Pinbelegung

Grundregeln für den ESP32 (gilt für beide Boards):

- **GPIO6–11**: intern am SPI-Flash, nie benutzen
- **Strapping-Pins GPIO0, 2, 5, 12, 15**: Pegel beim Reset beeinflusst den Boot. **GPIO12 high beim Boot stellt die Flash-Spannung auf 1,8 V und das Modul startet nicht.** Keine Lasten mit Pull-up/-down an diese Pins
- **GPIO34–39**: nur Eingang, kein interner Pull-up/-down (für UART-RX geeignet, nicht für TX/DE)
- **GPIO1/3 (UART0)**: Programmierung und Log, nicht für Busse
- Alle Pegel **3,3 V**, nicht 5-V-tolerant

### 4.1 ESP32-DevKitC V4 (WROOM-32E)

| Signal | GPIO | Gegenstelle | Bemerkung |
|---|---|---|---|
| M-Bus TX (UART1) | **17** | M-Bus-Master-Modul RX | 2400 Bd 8E1 |
| M-Bus RX (UART1) | **16** | M-Bus-Master-Modul TX | bei WROVER belegt → WROOM verwenden |
| RS-485 TX (UART2) | **25** | Transceiver DI | |
| RS-485 RX (UART2) | **26** | Transceiver RO | |
| RS-485 DE//RE | **27** | Transceiver DE + /RE gebrückt | im RS485-Halbduplexmodus als RTS |
| I²C SDA | **21** | RTC/Display | 4,7 kΩ Pull-up, falls Modul keine hat |
| I²C SCL | **22** | RTC/Display | |
| 1-Wire (DS18B20) | **4** | DQ | 4,7 kΩ nach 3,3 V |
| Status-LED | **23** | LED + 330 Ω nach GND | |
| Service-Taster | **32** | Taster nach GND | interner Pull-up |
| M-Bus-Fehlermeldung | **34** | Fehlerausgang des Pegelwandlers | nur Eingang, externer Pull-up 10 kΩ |
| 3,3 V / GND | 3V3 / GND | Logikversorgung der Module | max. ca. 500 mA aus dem Board-Regler |

```
 DevKitC                M-Bus-Master-Modul              Wärmemengenzähler
 GPIO17 (TX) ───────►  RX                          ┌──  M-Bus A
 GPIO16 (RX) ◄───────  TX        M-Bus ════════════╡    (verpolsicher)
 3V3 ────────────────  VCC (Logik)                 └──  M-Bus B
 GND ────────────────  GND       24–36 V Versorgung des Wandlers separat

 DevKitC                RS-485-Transceiver               Heizungsregler
 GPIO25 (TX) ───────►  DI                  A ────────── A (D+)
 GPIO26 (RX) ◄───────  RO                  B ────────── B (D−)
 GPIO27 ────────────►  DE + /RE            120 Ω an beiden Busenden
```

### 4.2 Olimex ESP32-POE-ISO

Vom Ethernet fest belegt (nicht verwenden): **GPIO17** (REF_CLK-Ausgang), **GPIO12** (PHY-Versorgung, zugleich Strapping-Pin), **GPIO18** (MDIO), **GPIO19, 21, 22** (RMII TX), **GPIO23** (MDC), **GPIO25, 26, 27** (RMII RX/CRS_DV). PHY-Adresse 0. Die RMII-Datenpins liegen beim ESP32 fest im Silizium, die übrigen folgen der Olimex-Beschaltung.

| Signal | GPIO | Anschluss | Bemerkung |
|---|---|---|---|
| M-Bus TX (UART1) | **4** | UEXT Pin 3 (TXD) | |
| M-Bus RX (UART1) | **36** | UEXT Pin 4 (RXD) | nur Eingang, Pull-up auf Board |
| RS-485 TX (UART2) | **33** | Erweiterungsleiste | |
| RS-485 RX (UART2) | **32** | Erweiterungsleiste | |
| RS-485 DE//RE | **14** | Erweiterungsleiste | **nur ohne microSD** (GPIO14 = SD-CLK). Mit SD-Karte: Transceiver mit automatischer Richtungsumschaltung verwenden |
| I²C SDA | **13** | UEXT Pin 6 | 2,2 kΩ Pull-up auf Board |
| I²C SCL | **16** | UEXT Pin 5 | Pull-up auf Board |
| 1-Wire (DS18B20) | **15** | Erweiterungsleiste | nur ohne microSD (GPIO15 = SD-CMD), Strapping-Pin |
| Service-Taster | **34** | BUT1 auf dem Board | nur Eingang |

> **Vor dem Layout prüfen:** Die Belegung der Erweiterungsleiste und der UEXT-Pins ist hier aus der Olimex-Dokumentation und Forenangaben zusammengestellt. Für die konkrete Board-Revision mit der offiziellen GPIO-Tabelle und dem Schaltplan von Olimex abgleichen (Revisionen unterscheiden sich, z. B. bei der Batterie-/Versorgungsmessung an GPIO35/39).

---

## 5. RL-Strategie auf dem ESP32

Der Q-Learning-Agent (`hgtb.rl`) wird am PC trainiert. Auf dem ESP32 läuft nur die fertige **Tabelle (210 Byte)**, ohne ML-Bibliothek:

```bash
hgtb-rl-train --episodes 4000 --out build/rl   # erzeugt build/rl/rl_policy.h
cp build/rl/rl_policy.h firmware/esp32/include/
```

```c
#include "rl_policy.h"
static uint8_t bin_f(float v, const float *edges, int n) { int i = 0; while (i < n && v >= edges[i]) i++; return i; }
// stündlich: Zustand bilden, Versatz nachschlagen, in Regler-Register 105 (flow_offset, 0,1 K) schreiben
uint8_t e = bin_f(room_c - room_setpoint_c, RL_ERR_EDGES, RL_ERR_BINS - 1);
uint8_t o = bin_f(outdoor_c, RL_OUTDOOR_EDGES, RL_OUTDOOR_BINS - 1);
uint8_t h = 0; while (h < RL_HOUR_BINS - 1 && local_hour >= RL_HOUR_EDGES[h]) h++;
float offset_k = RL_ACTION_OFFSET_K[RL_POLICY[(e * RL_OUTDOOR_BINS + o) * RL_HOUR_BINS + h]];
modbus_write_register(105, (int16_t)lroundf(offset_k * 10.0f));
```

Sicherheitsrahmen: Der Regler begrenzt den Vorlauf weiterhin auf `max_flow_temp` und nie unter das Raumsoll. Fällt Raumfühler, Uhrzeit oder Netzwerk aus, schreibt die Firmware `flow_offset = 0` (reine Heizkurve).
