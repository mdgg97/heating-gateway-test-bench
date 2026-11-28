"""Einfaches thermisches Gebäudemodell (1R1C) mit Heizkörpern.

    C · dT_raum/dt = Q_heiz - UA · (T_raum - T_außen)
    Q_heiz         = K_hk · max(0, T_vorlauf - T_raum)

Standardwerte: kleines Einfamilienhaus, Zeitkonstante C/UA ≈ 18,5 h.
Mit der Standard-Heizkurve des Reglers (Steilheit 1,2) wird der Raum um
1–3 K überheizt – ein in der Praxis typischer Fall, den der RL-Agent
korrigieren soll.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class BuildingModel:
    room_temp_c: float = 20.5
    ua_w_per_k: float = 150.0          # Wärmeverlust Gebäudehülle + Lüftung
    capacity_j_per_k: float = 10.0e6   # wirksame Wärmekapazität
    radiator_w_per_k: float = 150.0    # Heizkörper-Übertragungsleistung

    def heat_input_w(self, supply_temp_c: float) -> float:
        return max(0.0, self.radiator_w_per_k * (supply_temp_c - self.room_temp_c))

    def step(self, supply_temp_c: float, outdoor_temp_c: float, dt_s: float) -> float:
        """Integriert dt_s Sekunden (explizites Euler in 60-s-Teilschritten).

        Gibt die in diesem Schritt abgegebene Wärme in Wh zurück.
        """
        energy_wh = 0.0
        remaining = dt_s
        while remaining > 0:
            h = min(60.0, remaining)
            q = self.heat_input_w(supply_temp_c)
            loss = self.ua_w_per_k * (self.room_temp_c - outdoor_temp_c)
            self.room_temp_c += (q - loss) * h / self.capacity_j_per_k
            energy_wh += q * h / 3600.0
            remaining -= h
        return energy_wh
