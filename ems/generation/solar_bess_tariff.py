"""
Solar PV, Battery BESS, and Swiss Electricity Tariff Models
Author: Wassim BELAID
"""

import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from datetime import datetime
from collections import deque


# ── SOLAR PV ──────────────────────────────────────────────────────────────────

class SolarPVModel:
    """Solar PV production model — Sandia + MPPT."""

    def __init__(self, P_rated_kw: float = 150.0, efficiency: float = 0.18,
                 inverter_eta: float = 0.97, area_m2: float = 750.0):
        self.P_rated_kw = P_rated_kw
        self.efficiency = efficiency
        self.inverter_eta = inverter_eta
        self.area_m2 = area_m2
        self._energy_kwh = 0.0
        self._history: deque = deque(maxlen=1440)

    def get_irradiance(self, hour: float, month: int = 6) -> float:
        """Compute GHI from hour and month."""
        declination = 23.45 * np.sin(np.radians(360 / 365 * ((month - 1) * 30.5 + 15 - 81)))
        lat = 47.0  # Swiss latitude
        hour_angle = (hour - 12) * 15
        alt = np.degrees(np.arcsin(
            np.sin(np.radians(lat)) * np.sin(np.radians(declination)) +
            np.cos(np.radians(lat)) * np.cos(np.radians(declination)) *
            np.cos(np.radians(hour_angle))
        ))
        if alt <= 0:
            return 0.0
        am = 1.0 / max(np.sin(np.radians(alt)), 0.01)
        ghi = 1367 * np.sin(np.radians(alt)) * 0.7 ** am
        # Add cloud variability
        cloud = np.random.uniform(0.75, 1.0)
        return max(0, ghi * cloud)

    def step(self, hour: float, ambient_c: float = 20.0,
             dt_s: float = 60.0, month: int = 6) -> Dict:
        irradiance = self.get_irradiance(hour, month)
        # Temperature derating
        cell_temp = ambient_c + (45 - 20) / 800 * irradiance
        derating = 1 + (-0.0035) * (cell_temp - 25)
        P_dc = self.P_rated_kw * (irradiance / 1000) * derating
        P_ac = max(0, P_dc * self.inverter_eta)
        self._energy_kwh += P_ac * dt_s / 3600

        state = {
            "power_kw": round(P_ac, 3),
            "irradiance_wm2": round(irradiance, 1),
            "cell_temp_c": round(cell_temp, 1),
            "energy_kwh": round(self._energy_kwh, 3),
        }
        self._history.append(state)
        return state

    @property
    def energy_kwh(self) -> float:
        return round(self._energy_kwh, 3)


# ── BATTERY BESS ──────────────────────────────────────────────────────────────

class BESSModel:
    """Li-Ion Battery Energy Storage System — ECM model."""

    def __init__(self, E_kwh: float = 300.0, P_max_kw: float = 75.0,
                 soc_init: float = 0.60, eta: float = 0.96):
        self.E_kwh = E_kwh
        self.P_max_kw = P_max_kw
        self._soc = soc_init
        self.eta = eta
        self.soc_min = 0.10
        self.soc_max = 0.95
        self._power_kw = 0.0
        self._energy_in_kwh = 0.0
        self._energy_out_kwh = 0.0
        self._cycles = 0.0
        self._history: deque = deque(maxlen=1440)

    def step(self, P_setpoint_kw: float, dt_s: float) -> Dict:
        """+ = charge, - = discharge."""
        dt_h = dt_s / 3600
        P_cmd = np.clip(P_setpoint_kw, -self.P_max_kw, self.P_max_kw)

        if P_cmd > 0 and self._soc >= self.soc_max:
            P_cmd = 0
        if P_cmd < 0 and self._soc <= self.soc_min:
            P_cmd = 0

        # SoC update
        if P_cmd > 0:
            dE = P_cmd * self.eta * dt_h
            self._energy_in_kwh += P_cmd * dt_h
        else:
            dE = P_cmd / self.eta * dt_h
            self._energy_out_kwh += abs(P_cmd) * dt_h

        self._soc += dE / self.E_kwh
        self._soc = np.clip(self._soc, self.soc_min, self.soc_max)
        self._power_kw = P_cmd
        self._cycles += abs(dE / (2 * self.E_kwh))

        rte = self._energy_out_kwh / max(self._energy_in_kwh, 0.001) * 100

        state = {
            "power_kw": round(self._power_kw, 3),
            "soc_pct": round(self._soc * 100, 2),
            "energy_stored_kwh": round(self._soc * self.E_kwh, 2),
            "cycles": round(self._cycles, 3),
            "rte_pct": round(rte, 1),
        }
        self._history.append(state)
        return state

    @property
    def soc(self) -> float:
        return self._soc

    @property
    def power_kw(self) -> float:
        return self._power_kw


# ── SWISS TARIFF ──────────────────────────────────────────────────────────────

class SwissTariff:
    """
    Swiss industrial electricity tariff.
    Includes: energy rate (TOU) + demand charge + network + taxes.
    Based on typical Romande Energie / EWZ industrial tariff.
    """

    def __init__(self):
        # CHF/kWh (energy component)
        self.peak_rate = 0.142       # HT (haute tension) peak
        self.offpeak_rate = 0.098    # HT off-peak
        self.weekend_rate = 0.085    # Weekend

        # CHF/kW/month (demand charge)
        self.demand_charge_chf_kw = 12.50

        # Network + taxes (CHF/kWh)
        self.network_charge = 0.062
        self.levies = 0.024          # KEV, Netzzuschlag, etc.
        self.vat = 0.077             # 7.7% TVA

        # Feed-in tariff (CHF/kWh)
        self.feedin_rate = 0.075

        # Carbon intensity (Swiss grid average)
        self.carbon_gco2_kwh = 41.0  # Very low (hydro dominated)

        self._monthly_peak_kw = 0.0
        self._monthly_energy_kwh = 0.0
        self._monthly_cost_chf = 0.0

    def get_price(self, hour: float, is_weekend: bool = False) -> float:
        """Get current electricity price CHF/kWh."""
        if is_weekend:
            base = self.weekend_rate
        elif 7 <= hour < 21:
            base = self.peak_rate
        else:
            base = self.offpeak_rate
        total = (base + self.network_charge + self.levies) * (1 + self.vat)
        return round(total, 5)

    def get_24h_prices(self, n: int = 96) -> List[float]:
        """Get 24h price forecast."""
        prices = []
        for i in range(n):
            h = i * 24 / n
            prices.append(self.get_price(h))
        return prices

    def compute_bill(self, energy_kwh: float, peak_kw: float,
                     solar_kwh: float = 0, dt_h: float = 1/60) -> Dict:
        """Compute electricity bill components."""
        price = self.get_price(12)  # Simplified
        energy_cost = energy_kwh * price
        demand_cost = peak_kw * self.demand_charge_chf_kw / (30 * 24)  # Pro-rated
        feedin_revenue = solar_kwh * self.feedin_rate

        return {
            "energy_cost_chf": round(energy_cost, 4),
            "demand_cost_chf": round(demand_cost, 4),
            "feedin_revenue_chf": round(feedin_revenue, 4),
            "net_cost_chf": round(energy_cost + demand_cost - feedin_revenue, 4),
            "carbon_kg": round(energy_kwh * self.carbon_gco2_kwh / 1000, 5),
        }

    def get_signal(self, hour: float) -> float:
        """Charge signal: 1.0 = charge now (cheap), 0.0 = avoid (expensive)."""
        price = self.get_price(hour)
        p_min = self.offpeak_rate + self.network_charge + self.levies
        p_max = self.peak_rate + self.network_charge + self.levies
        signal = 1 - (price - p_min * 1.077) / max((p_max - p_min) * 1.077, 0.01)
        return round(float(np.clip(signal, 0, 1)), 3)
