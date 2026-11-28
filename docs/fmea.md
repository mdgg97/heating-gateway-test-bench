# FMEA – Gebäude-Energie-Gateway HGW-100

Bewertung nach AIAG/VDA-Logik mit klassischer Risikoprioritätszahl **RPZ = S × O × D** (je 1–10).
S = Bedeutung (Severity), O = Auftreten (Occurrence), D = Entdeckung vor Auslieferung (Detection, 10 = praktisch nicht entdeckbar).
D bewertet den Stand **mit** den genannten automatisierten Tests.

Regel (geprüft durch `test_fmea_rpn_is_consistent_and_high_risks_are_tested`): RPZ = S·O·D, und jede Zeile mit RPZ ≥ 100 oder S ≥ 9 hat mindestens einen automatisierten Test.

| ID | Fehlerart | Auswirkung | Ursache | S | O | D | RPZ | Tests |
|---|---|---|---|---|---|---|---|---|
| F01 | Gestörter Rahmen wird als gültig übernommen | falscher Abrechnungswert | Prüfsummenfehler nicht erkannt | 10 | 3 | 2 | 60 | `test_prop_every_single_byte_error_is_detected`, `test_corrupted_checksum_raises_checksum_error` |
| F02 | Decoder stürzt bei Müll ab | Gateway-Neustart, Datenlücke | unbehandelte Ausnahme | 7 | 4 | 2 | 56 | `test_prop_decoder_never_crashes_on_garbage`, `test_structural_errors_raise_frame_error`, `test_short_frame_structure_errors` |
| F03 | Zähler antwortet nicht, kein Alarm | Datenlücke unbemerkt | Timeout-Behandlung fehlerhaft | 7 | 5 | 2 | 70 | `test_no_response_retries_then_raises_alarm`, `test_retry_count_boundaries` |
| F04 | Einzelne Störung führt zu Datenverlust | unnötige Lücken | keine/zu wenige Wiederholungen | 5 | 6 | 2 | 60 | `test_transient_fault_vs_retry_budget`, `test_poll_availability_matches_binomial_model`, `test_poll_process_sigma_level_at_field_error_rate` |
| F05 | Eingefrorenes Zählwerk nicht erkannt | Energie wird nicht abgerechnet | Plausibilitätsprüfung fehlt | 9 | 3 | 3 | 81 | `test_frozen_counter_detected_after_configured_polls`, `test_doe_full_factorial_meter_faults` |
| F06 | Fehlalarm „eingefroren“ bei kleiner Last | Fehleinsätze Service | Auflösung des Zählwerks ignoriert | 5 | 6 | 3 | 90 | `test_frozen_counter_detected_after_configured_polls` |
| F07 | Vertauschte Fühler nicht erkannt | Energie nicht gezählt (P = 0) | Montagefehler | 9 | 4 | 2 | 72 | `test_swapped_sensors_on_meter_detected`, `test_swapped_sensor_hysteresis_boundary` |
| F08 | Vertauschte Fühler verdecken eingefrorenes Zählwerk | zweiter Fehler bleibt unentdeckt | Wechselwirkung zweier Fehler | 8 | 2 | 4 | 64 | `test_doe_interaction_swapped_masks_frozen` |
| F09 | Zählwerküberlauf als Rücklauf gemeldet / Absturz | Fehlalarm oder Ausfall | 8-stelliges BCD-Zählwerk | 7 | 2 | 3 | 42 | `test_energy_integration_matches_thermodynamics`, `test_healthy_meter_polls_without_alarms_and_toggles_fcb` |
| F10 | Doppelte/fehlende Werte nach Wiederholung | Zeitreihe verfälscht | FCB-Handling falsch | 6 | 4 | 3 | 72 | `test_access_number_increments_per_response`, `test_single_bad_checksum_is_recovered_by_retry` |
| F11 | Adresskonflikt liefert falsche Werte | Zuordnung Zähler ↔ Wohnung falsch | doppelte Primäradresse | 9 | 3 | 3 | 81 | `test_no_response_retries_then_raises_alarm`, `test_prop_collision_is_bitwise_and_with_idle_mark` |
| F12 | Regler übernimmt unzulässigen Wert | Überhitzung, Anlagenschaden | Grenzprüfung fehlt/verschoben | 9 | 3 | 2 | 54 | `test_register_limits_reject_one_lsb_outside`, `test_prop_register_out_of_range_always_rejected` |
| F13 | Vorlauf-Sollwert außerhalb sicherer Grenzen (auch mit RL-Versatz) | Überhitzung oder Auskühlen | Begrenzung fehlt | 9 | 2 | 2 | 36 | `test_prop_flow_setpoint_stays_within_safe_band`, `test_heating_curve_limits_and_modes` |
| F14 | Frostschutz greift nicht | Frostschaden | Betriebsart „Aus“ | 10 | 2 | 2 | 40 | `test_frost_protection_boundary`, `test_doe_controller_mode_schedule_weather` |
| F15 | Manipuliertes Firmware-Image installiert | Sicherheitsvorfall | Hashprüfung fehlerhaft | 10 | 2 | 2 | 40 | `test_prop_any_bit_flip_in_image_is_rejected`, `test_integrity_checks_hash_size_and_product` |
| F16 | Downgrade/Rollback möglich | bekannte Lücke wieder offen | Versionsvergleich falsch | 9 | 3 | 2 | 54 | `test_prop_gate_accepts_only_strict_upgrades`, `test_downgrade_and_rollback_protection`, `test_prop_version_order_is_total_and_transitive` |
| F17 | Fehlerhaftes Manifest bricht Pipeline mit Traceback ab | Release blockiert, unklare Ursache | Typprüfung fehlt | 4 | 4 | 2 | 32 | `test_cli_exit_codes`, `test_blackbox_release_gate_cli` |
| F18 | RL-Strategie schlechter als Heizkurve | Komfortverlust oder Mehrverbrauch | Training nicht konvergiert | 6 | 4 | 3 | 72 | `test_rl_improvement_is_statistically_significant`, `test_rl_energy_not_significantly_worse`, `test_q_learning_beats_heating_curve_and_exports` |
| F19 | RL-Ergebnis nicht reproduzierbar | Freigabe nicht nachvollziehbar | Zufall ohne Seed | 5 | 3 | 2 | 30 | `test_rl_training_is_reproducible`, `test_env_api_is_deterministic_and_truncates` |
| F20 | Pinbelegung falsch (Strapping-Pin, Ethernet-Pin) | Gerät bootet nicht / kein Netz | Layoutfehler | 8 | 3 | 6 | 144 | — (HIL-Checkliste F2; nicht in SIL automatisierbar) |

Offene Maßnahme: **F20** hat RPZ 144 ohne automatisierten Test. Maßnahme: Pinbelegung beim ersten HIL-Aufbau mit Schaltplan und Logikanalysator prüfen (HIL-Checkliste Abschnitt F2). Danach D neu bewerten. Der Rückverfolgbarkeitstest akzeptiert diese Zeile nur, weil sie als „nicht in SIL automatisierbar“ markiert ist.
