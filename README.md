# heating-gateway-test-bench

Simulierter Prüfstand für ein Gebäude-Energie-Gateway in Python.

* **M-Bus-Codec** nach EN 13757-2/-3: Kurz-/Langrahmen, ACK, Prüfsummenprüfung, BCD, Herstellerkennung, variable Datenstruktur (CI 0x72) mit DIF/VIF für Energie, Volumen, Leistung, Durchfluss, Temperaturen
* **Simulatoren**: Wärmemengenzähler (physikalische Energieintegration) und Heizungsregler mit Modbus-artiger Registermap, Heizkurve, Heizgrenze und Frostschutz
* **Fehlerinjektion**: keine Antwort, falsche Prüfsumme, eingefrorener Zähler, vertauschte Fühler – dauerhaft oder für N Antworten
* **Gateway-Logik** (Prüfling): Polling mit Wiederholungen und FCB-Handling, Plausibilitätsprüfungen, Alarme
* **Release-Gate** für Firmware-Images: SHA-256, Produkt, Größe, SemVer, Downgrade-Schutz, Update-Pfad, Anti-Rollback (CLI mit Exit-Codes)
* **Reinforcement Learning**: Q-Learning-Agent korrigiert die Heizkurve (Register 105 `flow_offset`) auf einem thermischen Gebäudemodell; Export der Strategie als C-Header für den ESP32
* **192 pytest-Tests** auf Six-Sigma-Black-Belt-Niveau, automatisch in GitHub Actions (Python 3.10–3.13, ruff, JUnit-Berichte):
  Funktionstests, Grenzwertanalyse, 19 Property-based Tests (Hypothesis, je 200 generierte Fälle), DOE (2^4 vollfaktoriell + 4×2×3), Statistik (Binomialmodell, gepaarter t-Test, Sigma-Niveau), Black-Box-Tests der CLIs, Rückverfolgbarkeit Testplan ↔ FMEA ↔ Code
* **Mutationstest** (`tools/mutation_smoke.py`): 16 eingebaute Fehler, alle werden gefunden
* **FMEA** mit RPZ und Testzuordnung ([docs/fmea.md](docs/fmea.md))
* **ESP32-Firmware-Grundlage**: Boards, Entwicklungsumgebung, Bibliotheken, Pinbelegung ([docs/esp32.md](docs/esp32.md), [firmware/esp32/](firmware/esp32/))
* **Dokumentation**: [Testplan](docs/testplan.md), [HIL-Prüfstand-Checkliste](docs/hil-checklist.md), [FMEA](docs/fmea.md), [Hata raporu / Fehlerbericht](docs/hata-raporu.md)

## Schnellstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                      # 192 Tests (HYPOTHESIS_PROFILE=deep: 5000 Fälle je Eigenschaft)
python tools/mutation_smoke.py  # Mutationstest, ca. 1–2 min
hgtb-bench                  # Demo-Szenario mit vier Zählern und injizierten Fehlern
hgtb-rl-train --out build/rl  # RL-Agent trainieren, mit Heizkurve vergleichen, rl_policy.h erzeugen
python examples/make_sample_image.py build/
hgtb-release-gate --image build/fw.bin --manifest build/fw.json \
    --product HGW-100 --installed 1.4.2 --security-version 3
```

## Aufbau

```
src/hgtb/
  mbus.py          M-Bus-Codec (EN 13757-2/-3)
  heat_meter.py    Wärmemengenzähler-Simulator
  controller.py    Heizungsregler-Simulator mit Registermap
  faults.py        Fehlerinjektion
  bus.py           simulierter M-Bus (inkl. Kollision bei Adresskonflikt)
  gateway.py       Gateway-Logik: Polling, Wiederholung, Plausibilität, Alarme
  release_gate.py  Firmware-Release-Gate + CLI
  clock.py         Simulationsuhr (gemeinsame Zeitbasis)
  stats.py         Cpk, Wilson-Intervall, gepaarter t-Test, DPMO/Sigma-Niveau
  bench.py         Demo-Szenario
  rl/              Reinforcement Learning: Gebäudemodell, Umgebung, Q-Learning, Training/Export
tests/             192 pytest-Tests (Zuordnung zu Testfall-IDs im Testplan, geprüft durch test_traceability.py)
tools/             mutation_smoke.py (Mutationstest)
firmware/esp32/    platformio.ini, partitions.csv, sdkconfig.defaults, include/pins.h
docs/              Testplan, FMEA, HIL-Checkliste, ESP32, Fehlerbericht
```

## Beispiel

```python
from hgtb import FaultType, Gateway, HeatMeterSim, SimulatedBus

meter = HeatMeterSim(address=1, serial=12345678)
gw = Gateway(SimulatedBus([meter]))
gw.initialize(1)                                      # SND_NKE

meter.faults.inject(FaultType.BAD_CHECKSUM, count=1)  # ein gestörter Rahmen
meter.advance(600)                                    # 10 min Betrieb
result = gw.poll(1)
print(result.ok, result.attempts, result.reading.energy_wh)  # True 2 1937.0
```

## Manifest-Format (Release-Gate)

```json
{
  "product": "HGW-100",
  "version": "1.5.0",
  "sha256": "<64 Hex-Zeichen>",
  "size": 6660,
  "security_version": 3,
  "min_installed_version": "1.2.0"
}
```

Pflichtfelder: `product`, `version`, `sha256`. Unbekannte Felder werden abgelehnt.

## Reinforcement Learning

Umgebung `hgtb.rl.HeatingEnv` (Gymnasium-ähnliche API, ohne Abhängigkeiten): 1R1C-Gebäudemodell, Außentemperatur mit Tagesgang und Zufallsweg, Zeitprogramm Komfort 06–22 Uhr / Eco. Der Agent wählt stündlich einen Versatz von −8 bis +8 K auf die Heizkurve und schreibt ihn wie im Feld in Register 105 des Reglers. Belohnung = −Wärmekosten (0,12 €/kWh) − 2 €/Kh Komfortdefizit.

Ergebnis (`hgtb-rl-train`, 4000 Trainingsepisoden, 30 unbekannte Wetterverläufe, Mittel je 3 Tage):

| Strategie | Wärme | Komfortdefizit | Belohnung |
|---|---|---|---|
| Heizkurve (Steilheit 1,2) | 227,8 kWh | 4,97 Kh | −37,28 |
| Q-Learning | 223,7 kWh | 0,46 Kh | −27,76 |

Der Agent lernt vor allem, morgens vor der Komfortzeit vorzuheizen und tagsüber die zu steile Kurve abzusenken: etwa 2 % weniger Wärme bei rund 90 % weniger Komfortdefizit. Die Strategie ist eine 210-Byte-Tabelle und läuft ohne ML-Bibliothek auf dem ESP32 ([docs/esp32.md](docs/esp32.md#5-rl-strategie-auf-dem-esp32)).

## Grenzen

Kein wireless M-Bus, keine Verschlüsselung, keine DIFE/VIFE-Erweiterungen (werden bewusst mit Fehler abgelehnt). Der Reglersimulator bildet Modbus auf Registerebene ab, nicht das RTU-Framing.

---

### Türkçe özet

Bina enerji gateway'i için Python ile simüle edilmiş bir test tezgâhı: EN 13757-3 M-Bus codec'i (checksum kontrolü), ısı sayacı ve ısıtma kontrolcüsü simülatörleri, hata enjeksiyonu (yanıt yok, hatalı checksum, donmuş sayaç, yer değiştirmiş sensörler) ve firmware imajları için release gate (SHA-256, sürüm, downgrade koruması). Q-Learning ile ısıtma eğrisini düzelten bir pekiştirmeli öğrenme ajanı ve ESP32 için kart, ortam, kütüphane ve pin bilgileri de var. Six Sigma Black Belt yaklaşımıyla 192 pytest testi (sınır değer, property-based, DOE, istatistik, black-box, izlenebilirlik) ve mutasyon testi GitHub Actions'ta çalışır; test planı, FMEA, HIL checklist'i ve hata raporu `docs/` klasöründedir.
