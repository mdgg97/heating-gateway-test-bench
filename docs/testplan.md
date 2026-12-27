# Testplan – Gebäude-Energie-Gateway

| Feld | Inhalt |
|---|---|
| Prüfling | Gateway-Firmware HGW-100 (Auslesen von M-Bus-Wärmemengenzählern, Anbindung Heizungsregler, Firmware-Update) |
| Dokumentversion | 0.1 (2026-11-28) |
| Teststufen | SIL (Software-in-the-Loop, dieses Repository) → HIL (Hardware-in-the-Loop, siehe [HIL-Checkliste](hil-checklist.md)) |
| Normbezug | EN 13757-2 (M-Bus Link Layer), EN 13757-3 (Anwendungsschicht), Modbus Application Protocol V1.1b3 (Registerzugriffe, Ausnahmecodes) |

## 1. Ziel und Umfang

Nachweisen, dass das Gateway

1. M-Bus-Rahmen normgerecht kodiert und dekodiert und gestörte Rahmen sicher verwirft,
2. Zählerdaten zuverlässig erfasst, auch bei Kommunikationsstörungen (Wiederholung, Alarmierung),
3. physikalisch unplausible Messwerte erkennt (eingefrorener Zähler, vertauschte Fühler, Rücklauf des Zählwerks),
4. den Heizungsregler nur über gültige Register und innerhalb der zulässigen Wertebereiche beschreibt,
5. ausschließlich unveränderte, zum Gerät passende und neuere Firmware-Images installiert.

**Nicht im Umfang:** wireless M-Bus (EN 13757-4), Verschlüsselung (Modus 5/7), Cloud-Anbindung, elektrische Sicherheit (separate Prüfung nach EN 62368-1).

## 2. Testumgebung

| Stufe | Aufbau | Ausführung |
|---|---|---|
| SIL | `hgtb`-Simulatoren: `HeatMeterSim`, `HeatingControllerSim`, `SimulatedBus`, `FaultInjector` | `pytest`, automatisch in GitHub Actions bei jedem Push/PR (Python 3.10–3.13) |
| HIL | reales Gateway, M-Bus-Pegelwandler, echte bzw. emulierte Zähler, Regler über RS-485 | manuell/halbautomatisch nach [HIL-Checkliste](hil-checklist.md) |

## 3. Testfälle

Die IDs sind den automatisierten Tests zugeordnet (Datei::Testfunktion). Alle Tests müssen grün sein (Anzahl siehe README). Seit Version 0.2 enthalten mehrere Tests zusätzlich Regressionsprüfungen für die im [Fehlerbericht](fehlerbericht.md) beschriebenen Fehler.

### 3.1 M-Bus-Codec (`tests/test_mbus.py`)

| ID | Testfall | Erwartetes Ergebnis | Test |
|---|---|---|---|
| MB-01 | Prüfsumme | Summe über C/A/CI/Daten mod 256 | `test_checksum_is_sum_mod_256` |
| MB-02 | Kurzrahmen REQ_UD2 an Adresse 1 | Bytes `10 5B 01 5C 16`, Rundlauf verlustfrei | `test_short_frame_matches_reference_bytes_and_roundtrips` |
| MB-03 | Langrahmen | L-Felder identisch, Rundlauf verlustfrei | `test_long_frame_roundtrip` |
| MB-04 | Einzelzeichen ACK (0xE5) | als ACK erkannt | `test_single_character_ack` |
| MB-05 | Prüfsumme verfälscht | `ChecksumError` | `test_corrupted_checksum_raises_checksum_error` |
| MB-06 | Stoppzeichen/Länge/Start falsch, abgeschnitten, leer | `FrameError` | `test_structural_errors_raise_frame_error` |
| MB-07 | BCD-Kodierung | LSB zuerst, ungültige Ziffer → Fehler | `test_bcd_roundtrip_and_invalid_digit` |
| MB-08 | Herstellerkennung | „KAM“ = 0x2C2D | `test_manufacturer_code_roundtrip` |
| MB-09 | Variable Datenstruktur (CI 0x72) | Header + Datensätze inkl. negativer Temperatur und Füllbytes korrekt | `test_variable_data_structure_roundtrip_with_signed_values` |

### 3.2 Wärmemengenzähler-Simulator (`tests/test_heat_meter.py`)

| ID | Testfall | Erwartetes Ergebnis | Test |
|---|---|---|---|
| WMZ-01 | SND_NKE | ACK | `test_snd_nke_is_acknowledged` |
| WMZ-02 | REQ_UD2 | RSP_UD mit Seriennummer, Energie, Volumen, Temperaturen | `test_req_ud2_returns_valid_rsp_ud` |
| WMZ-03 | Fremde Adresse, gestörte Anfrage | keine Antwort | `test_other_address_and_corrupted_request_get_no_answer` |
| WMZ-04 | Energieintegration | P = V̇·ρ·c_p·ΔT (500 l/h, 20 K → 11,63 kW) | `test_energy_integration_matches_thermodynamics` |
| WMZ-05 | Zugriffszähler | +1 je Antwort, Überlauf 255 → 0 | `test_access_number_increments_per_response` |

### 3.3 Heizungsregler und Registermap (`tests/test_controller.py`)

| ID | Testfall | Erwartetes Ergebnis | Test |
|---|---|---|---|
| HR-01 | Registermap lesen | eindeutige Adressen, int16-Zweierkomplement | `test_register_map_is_unique_and_readable` |
| HR-02 | Schreibbares Register | Wert übernommen | `test_write_writable_register` |
| HR-03 | Nur-Lese-Register schreiben | Ausnahme 0x02 | `test_write_read_only_register_is_rejected` |
| HR-04 | Wert außerhalb Grenzen | Ausnahme 0x03, alter Wert bleibt | `test_write_out_of_range_is_rejected_and_value_kept` |
| HR-05 | Nicht vorhandene Adresse / Lücke | Ausnahme 0x02 | `test_illegal_address_is_rejected` |
| HR-06 | Heizkurve, Heizgrenze, Frostschutz | Sollwert nach Kurve, Begrenzung auf Max., Pumpe aus über Heizgrenze, Frostschutz in „Aus“ | `test_heating_curve_limits_and_modes` |

### 3.4 Fehlerinjektion und Gateway-Reaktion (`tests/test_faults_gateway.py`)

| ID | Fehler | Erwartete Reaktion des Gateways | Test |
|---|---|---|---|
| GW-01 | keiner | Messwerte ohne Alarm, FCB toggelt | `test_healthy_meter_polls_without_alarms_and_toggles_fcb` |
| GW-02 | keine Antwort | 1 + 2 Wiederholungen, dann Alarm `no_response` | `test_no_response_retries_then_raises_alarm` |
| GW-03 | einmalig falsche Prüfsumme | Wiederholung mit gleichem FCB, Messwert ohne Alarm | `test_single_bad_checksum_is_recovered_by_retry` |
| GW-04 | dauerhaft falsche Prüfsumme | Alarm `checksum_error`, Erholung nach Beseitigung | `test_persistent_bad_checksum_raises_alarm` |
| GW-05 | eingefrorener Zähler | Alarm `frozen_counter` nach 3 Abfragen ohne Energiezuwachs bei P ≥ 100 W | `test_frozen_counter_detected_after_configured_polls` |
| GW-06 | vertauschte Fühler am Zähler | Alarm `swapped_sensors` (VL < RL − 0,5 K bei Durchfluss) | `test_swapped_sensors_on_meter_detected` |
| GW-07 | vertauschte Fühler / Timeout am Regler | Fehlercode 17, `DeviceTimeout` | `test_controller_faults_swapped_sensors_and_timeout` |

### 3.5 Release-Gate Firmware (`tests/test_release_gate.py`)

| ID | Testfall | Erwartetes Ergebnis | Test |
|---|---|---|---|
| RG-01 | gültiges Image | alle Prüfungen bestanden | `test_valid_image_passes_all_checks` |
| RG-02 | manipuliertes Image, falsche Größe, ungültiger Hash, falsches Produkt, leer | abgelehnt | `test_integrity_checks_hash_size_and_product` |
| RG-03 | gleiche/ältere Version, kleinere Security-Version, Update-Pfad nicht erfüllt | abgelehnt (Downgrade-/Rollback-Schutz) | `test_downgrade_and_rollback_protection` |
| RG-04 | ungültiges SemVer, Vorabversion | abgelehnt, Vorabversion nur mit Freigabeschalter | `test_version_format_and_prerelease_policy` |
| RG-05 | CLI | Exit 0 freigegeben, 1 abgelehnt, 2 Eingabefehler | `test_cli_exit_codes` |

### 3.6 Reinforcement Learning (`tests/test_rl.py`)

| ID | Testfall | Erwartetes Ergebnis | Test |
|---|---|---|---|
| RL-01 | Gebäudemodell | ohne Heizung → Außentemperatur, mit 46 °C Vorlauf → 23 °C Gleichgewicht | `test_building_model_physics` |
| RL-02 | Umgebungs-API | deterministisch je Seed, 72 Schritte je Episode, ungültige Aktion abgelehnt | `test_env_api_is_deterministic_and_truncates` |
| RL-03 | Belohnung | kälter = weniger Energie und mehr Komfortdefizit, wärmer umgekehrt | `test_reward_trades_energy_against_comfort` |
| RL-04 | Gelernte Strategie | auf unbekannten Wetterverläufen höhere Belohnung, weniger Komfortdefizit und höchstens 2 % mehr Energie als die Heizkurve. JSON-Rundlauf und C-Export | `test_q_learning_beats_heating_curve_and_exports` |

### 3.7 Grenzwertanalyse und Äquivalenzklassen (`tests/test_boundaries.py`)

Für jede Grenze: Grenzwert selbst und ± 1 LSB außerhalb.

| ID | Testfall | Test |
|---|---|---|
| BV-01 | Alle schreibbaren Register: Minimum und Maximum werden angenommen | `test_register_limits_accept_boundary` |
| BV-02 | Alle schreibbaren Register: Minimum − 1 LSB / Maximum + 1 LSB abgelehnt, alter Wert bleibt | `test_register_limits_reject_one_lsb_outside` |
| BV-03 | Registerwort −1 / 0x10000 | `test_register_word_outside_16_bit_rejected` |
| BV-04 | Anzahl Register je Lesezugriff 0 / 1 / 6 / 7 / 126 | `test_read_count_boundaries` |
| BV-05 | Langrahmen: 0 und 252 Nutzbytes, 253 abgelehnt | `test_long_frame_length_boundaries` |
| BV-06 | L-Feld 2 abgelehnt, 3 angenommen | `test_minimum_l_field` |
| BV-07 | BCD8: −1, 0, 99 999 999, 10^8 | `test_bcd8_boundaries` |
| BV-08 | int8/int16/int32-Datensätze an den Grenzen | `test_signed_integer_record_boundaries` |
| BV-09 | Fühlertausch-Hysterese genau 0,5 K / 0,6 K | `test_swapped_sensor_hysteresis_boundary` |
| BV-10 | Wiederholungen 0–3 | `test_retry_count_boundaries` |
| BV-11 | 2 gestörte Antworten überbrückt, 3 nicht | `test_transient_fault_vs_retry_budget` |
| BV-12 | Heizgrenze 19,9 / 20,0 °C | `test_heating_limit_boundary` |
| BV-13 | Frostschutz 2,9 / 3,0 °C | `test_frost_protection_boundary` |
| BV-14 | Kurzrahmen: Stoppzeichen, 4 und 6 Bytes | `test_short_frame_structure_errors` |

### 3.8 Property-based Tests (`tests/test_properties.py`, Hypothesis)

Jede Eigenschaft wird mit 200 generierten Eingaben geprüft (Profil `ci`, reproduzierbar). Mit `HYPOTHESIS_PROFILE=deep` sind es 5000.

| ID | Eigenschaft (gilt für alle Eingaben) | Test |
|---|---|---|
| PB-01 | Kurzrahmen: kodieren → dekodieren = Identität | `test_prop_short_frame_roundtrip` |
| PB-02 | Langrahmen: Identität | `test_prop_long_frame_roundtrip` |
| PB-03 | Jeder Einzelbytefehler an jeder Position wird erkannt | `test_prop_every_single_byte_error_is_detected` |
| PB-04 | Beliebige Bytes: nur `MBusError`, nie ein Absturz | `test_prop_decoder_never_crashes_on_garbage` |
| PB-05 | BCD 1–6 Bytes: Identität | `test_prop_bcd_roundtrip` |
| PB-06 | Herstellerkennung: Identität | `test_prop_manufacturer_roundtrip` |
| PB-07 | Ganzzahl-Datensätze: Wert = Rohwert · 10^Exponent | `test_prop_integer_record_roundtrip` |
| PB-08 | RSP_UD mit beliebigem Header und bis zu 10 Datensätzen | `test_prop_rsp_ud_roundtrip` |
| PB-09 | SemVer: `parse(str(v)) == v` | `test_prop_version_parse_str_roundtrip` |
| PB-10 | Versionsordnung total und transitiv | `test_prop_version_order_is_total_and_transitive` |
| PB-11 | Vorabversion < Release | `test_prop_prerelease_sorts_before_release` |
| PB-12 | Jeder Einzelbitfehler im Image wird abgelehnt (nur `sha256` schlägt fehl) | `test_prop_any_bit_flip_in_image_is_rejected` |
| PB-13 | Gate gibt genau dann frei, wenn neu > installiert | `test_prop_gate_accepts_only_strict_upgrades` |
| PB-14 | Register: Schreiben/Lesen im Bereich = Identität | `test_prop_register_write_read_roundtrip_in_range` |
| PB-15 | Register: jeder Wert außerhalb abgelehnt | `test_prop_register_out_of_range_always_rejected` |
| PB-16 | Zählwerke laufen nie rückwärts, Leistung ≥ 0 | `test_prop_meter_counters_never_decrease` |
| PB-17 | Vorlauf-Sollwert immer 0 oder zwischen Raumsoll und Max. | `test_prop_flow_setpoint_stays_within_safe_band` |
| PB-18 | Beliebige Fehlerfolgen: Gateway wirft nie, Ergebnis konsistent | `test_prop_gateway_never_raises_and_result_is_consistent` |
| PB-19 | Buskollision = bitweises UND mit Ruhepegel 1 | `test_prop_collision_is_bitwise_and_with_idle_mark` |

### 3.9 Versuchsplanung / DOE (`tests/test_doe.py`)

| ID | Plan | Läufe | Test |
|---|---|---|---|
| DOE-01 | 2^4 vollfaktoriell: keine Antwort × Prüfsumme × eingefroren × Fühlertausch, Erwartung aus unabhängigem Orakel | 16 | `test_doe_full_factorial_meter_faults` |
| DOE-02 | Wechselwirkung: Fühlertausch verdeckt eingefrorenes Zählwerk, nach Behebung sichtbar | 1 | `test_doe_interaction_swapped_masks_frozen` |
| DOE-03 | Betriebsart (4) × Tag/Nacht (2) × Außentemperatur (3) | 24 | `test_doe_controller_mode_schedule_weather` |

### 3.10 Statistische Absicherung (`tests/test_statistics.py`)

| ID | Testfall | Kriterium | Test |
|---|---|---|---|
| ST-01 | Cpk gegen Lehrbuchwerte | exakt | `test_cpk_reference_values` |
| ST-02 | Sigma-Niveau (1,5-σ-Verschiebung) für 3,4 / 233 / 6210 / 66 807 DPMO | ± 0,01 σ | `test_sigma_level_table` |
| ST-03 | Wilson-Intervall, t-Tabelle | Referenzwerte | `test_wilson_interval_and_t_table` |
| ST-04 | Verfügbarkeit bei 4 Störniveaus gegen Binomialmodell p = q^(r+1) | Modell im 99-%-Wilson-Intervall (n = 2000) | `test_poll_availability_matches_binomial_model` |
| ST-05 | 1 % gestörte Rahmen | obere 95-%-Grenze ≤ 200 DPMO, ≥ 5 σ | `test_poll_process_sigma_level_at_field_error_rate` |
| ST-06 | RL besser als Heizkurve | gepaarter t-Test, 30 Episoden, t > t(0,975; 29) für Belohnung und Komfort | `test_rl_improvement_is_statistically_significant` |
| ST-07 | RL verbraucht nicht signifikant mehr Energie | t < t(0,975; 29) | `test_rl_energy_not_significantly_worse` |
| ST-08 | Training reproduzierbar (5 Seeds) | identische Erträge und Tabelle | `test_rl_training_is_reproducible` |

### 3.11 Black-Box-Tests (`tests/test_blackbox.py`)

Nur über die Kommandozeile (`python -m ...`), ohne Kenntnis der Interna.

| ID | Testfall | Test |
|---|---|---|
| BB-01 | Demo-Prüfstand: erwartete Alarme je Adresse | `test_blackbox_bench_reports_expected_alarms` |
| BB-02 | Release-Gate-CLI: 10 Fälle (Freigabe, Downgrade, gleiche Version, Produkt, Hash, Vorabversion, Rollback, Pflichtfeld, unbekanntes Feld, ungültige installierte Version) mit Exit-Code 0/1/2 | `test_blackbox_release_gate_cli` |
| BB-03 | RL-Training-CLI erzeugt C-Header und JSON | `test_blackbox_rl_train_exports_header` |

### 3.12 Rückverfolgbarkeit (`tests/test_traceability.py`)

| ID | Prüfung | Test |
|---|---|---|
| TR-01 | Jede Testfunktion steht im Testplan, jeder Test im Testplan existiert | `test_every_test_is_in_testplan_and_vice_versa` |
| TR-02 | FMEA: RPZ = S·O·D; jede Zeile mit RPZ ≥ 100 oder S ≥ 9 hat einen existierenden Test | `test_fmea_rpn_is_consistent_and_high_risks_are_tested` |

### 3.13 Wirksamkeit der Tests: Mutationstest (`tools/mutation_smoke.py`)

16 gezielt eingebaute Fehler (Prüfsumme, Schwellen um 1 verschoben, FCB, Versionsvergleich, Anti-Rollback, Registergrenzen, Heizgrenze, Physik, Kollisionsmodell, Statistik, RL-Belohnung). Ziel: alle 16 Mutanten werden von der Testsuite gefunden. Ergebnis 0.3.0: 16/16 (vorher 14/16; die zwei überlebenden Mutanten führten zu BV-14 und PB-19).

## 4. Eingangs- und Ausgangskriterien

**Eingang SIL:** Code im Branch, CI-Workflow läuft.
**Ausgang SIL / Eingang HIL:** alle Tests grün, Mutation-Score 100 % auf allen Python-Versionen, `ruff` ohne Befund, Release-Gate-Demo grün.
**Ausgang HIL:** alle Punkte der HIL-Checkliste bestanden oder mit Abweichungsbericht freigegeben; kein offener Fehler der Klasse A (Datenverlust, falsche Abrechnungswerte, Installation unzulässiger Firmware).

## 5. Fehlerklassen

| Klasse | Beschreibung | Beispiel | Release |
|---|---|---|---|
| A | Abrechnungsrelevante Werte falsch, Sicherheits-/Integritätsverletzung | falscher Energiewert, Downgrade möglich | blockiert |
| B | Funktion eingeschränkt, Workaround vorhanden | Alarm erst nach zu vielen Abfragen | Freigabe nur mit Begründung |
| C | kosmetisch | Logtext | keine Auswirkung |

## 6. Rückverfolgbarkeit

Jeder Testfall hat eine ID (MB-, WMZ-, HR-, GW-, RG-). Die JUnit-Berichte aus GitHub Actions (`reports/junit-*.xml`) werden als Artefakt archiviert und dem Freigabeprotokoll beigelegt.
