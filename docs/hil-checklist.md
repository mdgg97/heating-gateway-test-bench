# HIL-Prüfstand – Checkliste

Prüfstand für das reale Gateway HGW-100 mit echter M-Bus-Physik und Heizungsregler. Jeder Punkt wird mit Datum, Name und Ergebnis (✔ / ✘ / n. a.) abgezeichnet.

Prüfstand-ID: ______  Firmware-Stand Prüfling: ______  Prüfer: ______  Datum: ______

## A. Aufbau und Sicherheit

- [ ] Netzteil des Gateways und des M-Bus-Pegelwandlers geerdet, Absicherung geprüft
- [ ] Not-Aus für hydraulischen Teil (falls Wasserkreis vorhanden) funktionsfähig
- [ ] Prüfstand ist beschriftet (Prüfling, Firmware, Zuständiger)
- [ ] ESD-Schutz am Arbeitsplatz (Armband, Matte)

## B. M-Bus-Physik (EN 13757-2)

- [ ] Busspannung Mark-Pegel im Leerlauf gemessen: ____ V (Soll typ. 36 V, Bereich 24–42 V)
- [ ] Space-Pegel ≥ 12 V unter Mark-Pegel
- [ ] Ruhestrom je Slave ≤ 1,5 mA (1 UL) gemessen
- [ ] Antwortstrom Slave 11–20 mA über Ruhestrom
- [ ] Maximale Buslast geprüft (Anzahl Zähler/Unit Loads: ____), Pegelwandler nicht überlastet
- [ ] Kabellänge und -typ dokumentiert (z. B. J-Y(St)Y 2×2×0,8, ____ m)
- [ ] Baudrate 2400 Bd (zusätzlich 300 / 9600 Bd, falls Zähler unterstützen)
- [ ] Verpolung der Busleitung: Kommunikation weiterhin möglich (M-Bus ist verpolsicher)
- [ ] Kurzschluss der Busleitung: Pegelwandler schaltet ab, Gateway meldet Busfehler, Erholung nach Beseitigung

## C. Zähler und Regler

- [ ] Mindestens zwei reale Wärmemengenzähler verschiedener Hersteller angeschlossen (Hersteller/Typ: ____ / ____)
- [ ] Primäradressen eindeutig vergeben und dokumentiert
- [ ] Sekundäradressierung (Seriennummer) getestet
- [ ] Heizungsregler über RS-485 (Modbus RTU) angeschlossen, Abschlusswiderstand 120 Ω an beiden Enden
- [ ] Registermap des Reglers mit `REGISTER_MAP` aus `hgtb/controller.py` abgeglichen
- [ ] Temperaturfühler (Pt1000) des Zählers mit Referenzthermometer abgeglichen, Abweichung ≤ 0,1 K

## D. Fehlerinjektion auf Hardware

| Nr. | Fehler | Methode am Prüfstand | Erwartet | Ergebnis |
|---|---|---|---|---|
| D1 | keine Antwort | Zähler vom Bus trennen (Relais) | 3 Versuche, Alarm `no_response` ≤ 1 Abfragezyklus | |
| D2 | falsche Prüfsumme | Fehlerinjektor zwischen Pegelwandler und Bus (Bitkipper/Emulator) | Wiederholung, bei dauerhaftem Fehler Alarm `checksum_error` | |
| D3 | gestörte Physik | Störspannung/Burst nach EN 61000-4-4 auf Busleitung | keine falschen Messwerte, nur Wiederholungen/Alarme | |
| D4 | eingefrorener Zähler | Zähleremulator mit konstantem Energiewert bei Durchfluss | Alarm `frozen_counter` nach 3 Abfragen | |
| D5 | vertauschte Fühler | Vor-/Rücklauffühler physisch tauschen | Alarm `swapped_sensors`, Regler Fehlercode 17 | |
| D6 | Adresskonflikt | zwei Zähler auf gleiche Primäradresse | keine falschen Werte, Alarm | |
| D7 | Regler-Timeout | RS-485 trennen | Timeout erkannt, kein Schreibversuch mit Altwerten | |
| D8 | Spannungseinbruch | Versorgung Gateway 100 ms unterbrechen | Neustart, keine verlorenen Zählerstände, Alarme persistent | |

## E. Regler-Schreibzugriffe

- [ ] Schreiben auf Nur-Lese-Register wird mit Ausnahme 0x02 abgelehnt
- [ ] Werte außerhalb der Grenzen werden mit Ausnahme 0x03 abgelehnt, Regler behält alten Wert
- [ ] Heizkurve am realen Regler bei drei Außentemperaturen (−10 / 0 / +10 °C, simuliert per Widerstandsdekade) mit Sollwert aus Simulator verglichen, Abweichung ≤ 1 K
- [ ] Frostschutz in Betriebsart „Aus“ bei Außentemperatur < 3 °C aktiv

## F. Firmware-Update und Release-Gate

- [ ] Release-Gate (`hgtb-release-gate`) mit dem freizugebenden Image ausgeführt: Exit-Code 0, Bericht archiviert
- [ ] SHA-256 des geflashten Images auf dem Gerät nachgelesen und mit Manifest verglichen
- [ ] Manipuliertes Image (1 Byte geändert) wird vom Gerät abgelehnt
- [ ] Downgrade auf Vorversion wird vom Gerät abgelehnt
- [ ] Image mit niedrigerer Security-Version wird abgelehnt (Anti-Rollback)
- [ ] Stromausfall während des Updates: Gerät startet mit alter Firmware (A/B-Partition) oder bleibt im Bootloader, kein „Brick“
- [ ] Konfiguration und Zählerstände nach Update erhalten

## F2. ESP32-Hardware und RL-Strategie

- [ ] Board und Modul laut [docs/esp32.md](esp32.md) (Chip-Rev. ≥ v3.0 bei Secure Boot V2): ______
- [ ] Pinbelegung gegen `firmware/esp32/include/pins.h` und den Board-Schaltplan geprüft, keine Strapping-Pins mit Last beim Boot
- [ ] M-Bus-UART 2400 Bd 8E1 mit Logikanalysator geprüft (Parität gerade, Antwortzeit < 187,5 ms)
- [ ] RS-485: DE-Umschaltung sauber (kein abgeschnittenes letztes Byte), Abschluss 120 Ω beidseitig
- [ ] `rl_policy.h` aus demselben Commit wie die getestete Python-Strategie (Hash notieren: ______)
- [ ] RL-Versatz wird stündlich in Register 105 geschrieben; bei Ausfall von Raumfühler/Zeit/Netz fällt die Firmware auf `flow_offset = 0` zurück

## G. Dauerlauf

- [ ] 72-h-Dauerlauf mit Abfrageintervall 60 s, alle Zähler
- [ ] Ausfallquote der Abfragen < 0,1 %, keine Alarme ohne injizierten Fehler
- [ ] Energiewerte im Gateway stimmen mit Zählerdisplay überein (Stichprobe Anfang/Ende)
- [ ] Speicher- und CPU-Auslastung des Gateways ohne steigenden Trend (kein Leck)

## H. Abschluss

- [ ] Alle Punkte bestanden oder Abweichungen dokumentiert und bewertet (Fehlerklasse A/B/C laut [Testplan](testplan.md))
- [ ] JUnit-Bericht der SIL-Stufe (GitHub Actions) beigefügt
- [ ] Freigabe

Unterschrift Prüfer: ____________________  Unterschrift Freigabe: ____________________
