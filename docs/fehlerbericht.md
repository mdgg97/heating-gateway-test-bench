# Fehlerbericht (v0.1.0 → v0.2.0)

Für Version 0.2 wurde das Projekt vollständig durchgetestet: Installation in einer sauberen virtuellen Umgebung unter Python 3.10, 3.11, 3.12 und 3.13, dazu ruff, pytest und Coverage. Die Demo-Schritte aus der CI wurden zusätzlich von Hand ausgeführt. Ein Fuzz-Test mit 200.000 fehlerhaften M-Bus-Rahmen und gezielte Grenzfälle ergänzten die Prüfung.

Alle 32 Tests von v0.1.0 waren grün, haben diese Fehler also nicht gefunden. Für jeden der 8 Fehler unten wurde der passende Test um eine Regressionsprüfung erweitert. Mit dem alten Code schlagen dabei 5 Tests fehl und 6 Tests brechen mit einem Fehler ab. Mit dem neuen Code sind alle 36 Tests grün.

| # | Schwere | Modul | Fehler | Wie gefunden | Behebung | Test |
|---|---|---|---|---|---|---|
| 1 | **A** | `gateway.py` | **Falscher Alarm „eingefrorener Zähler“.** Bei kleiner Leistung und kurzem Abfrageintervall (116 W, 2 s) steigt der Energiezähler wegen der Auflösung von 1 Wh nicht bei jeder Abfrage. Das Gateway hielt das für einen eingefrorenen Zähler: 14 Fehlalarme bei 20 Abfragen. | Grenzfall | Das Gateway nutzt jetzt eine Uhr (`clock`) und summiert die „erwartete Energie“ aus der gemeldeten Leistung. Ein Alarm kommt nur, wenn sich der Wert über N Abfragen nicht ändert **und** mindestens 10 Wh erwartet wurden. Neu: `SimClock` als gemeinsame Simulationszeit. | GW-05 |
| 2 | **A** | `heat_meter.py` | **Absturz beim Überlauf des Energiezählers.** Nach 99.999.999 Wh warf die BCD-Kodierung einen `ValueError`, und der gesamte Busbetrieb brach ab. | Grenzfall | Der Zähler läuft wie ein echtes Gerät nach 8 Stellen auf null über. Das Gateway wertet den Überlauf nicht als „Rückwärtszählen“. | WMZ-04, GW-01 |
| 3 | **B** | `heat_meter.py` | **FCB nicht beachtet (EN 13757-2).** Fragte der Master mit demselben FCB erneut, erzeugte der Simulator neue Daten und erhöhte die Zugriffsnummer. Nach der Norm muss die letzte Antwort unverändert wiederholt werden. | Abgleich mit der Norm | Letzter FCB und letzte Antwort werden gespeichert; eine wiederholte Anfrage bekommt dieselbe Antwort. SND_NKE setzt diesen Speicher zurück. | WMZ-05, GW-03 |
| 4 | **B** | `release_gate.py` | **Falsche Sortierung von SemVer-Vorabversionen.** `2.0.0-rc.10` < `2.0.0-rc.2`, weil als Text verglichen wurde. | Grenzfall | Nach SemVer §11: numerische Teile als Zahl, Text als Text; numerische Teile sind kleiner als Text. | RG-04 |
| 5 | **B** | `release_gate.py` | **Datentypen im Manifest nicht geprüft.** Werte wie `"version": 1.5` oder `"security_version": "3"` führten in der CLI zu einem Python-Traceback statt Exit-Code 2, ebenso ein Manifest als JSON-Liste. | Grenzfall | Typprüfung ergänzt: Felder müssen Strings sein, Zahlen ganzzahlig und ≥ 0; `bool` wird ausdrücklich abgelehnt. Ein fehlerhaftes Manifest liefert jetzt `ManifestError` und Exit-Code 2. | RG-05 |
| 6 | C | `release_gate.py` | Die Prüfung der installierten Version erschien im Bericht nur bei einem Fehler. Für die Rückverfolgbarkeit fehlte sie. | Durchsicht des Berichts | Die Prüfung `installed_version` steht jetzt immer im Bericht. | RG-01 |
| 7 | B | `bus.py` | **Adresskonflikt erschien als „keine Antwort“.** Antworteten zwei Zähler mit derselben Adresse, lieferte der Bus `None`. In Wirklichkeit überlagern sich die Antworten zu einem gestörten Rahmen; Punkt D6 der HIL-Checkliste war entsprechend formuliert. | Abgleich mit der HIL-Checkliste | Der Bus verknüpft die Antworten jetzt bitweise. Beim M-Bus dominiert „Space“ (0), daher ist es ein UND. Das Gateway meldet `checksum_error` oder `frame_error`. | GW-02 |
| 8 | C | `heat_meter.py` | Bei Rückfluss (negativer Durchfluss) zählte der Volumenzähler rückwärts. | Grenzfall | Der Volumenzähler zählt nur in Vorwärtsrichtung. | WMZ-04 |

Weitere Verbesserungen:
- `ruff` auf `>=0.16,<0.17` festgelegt, damit die CI nicht plötzlich durch neue Regeln einer neuen ruff-Version rot wird.
- Ruff-Regeln ausdrücklich gewählt: `E, F, I, UP, B`.
- Im Fuzz-Test mit 200.000 fehlerhaften Rahmen trat außer `MBusError` keine unerwartete Exception auf.
- Die für RL erzeugte `rl_policy.h` kompiliert fehlerfrei mit gcc `-Wall -Wextra -Werror`. Das Tabellen-Lookup in C wurde in 300 zufälligen Zuständen mit der Python-Strategie verglichen, ohne Abweichung.

Die Schwereklassen entsprechen dem [Testplan](testplan.md#5-fehlerklassen). A: abrechnungsrelevanter Wert falsch oder Systemabsturz. B: Funktion eingeschränkt. C: kosmetisch.
