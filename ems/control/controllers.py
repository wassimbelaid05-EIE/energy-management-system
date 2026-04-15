"""
EMS Controllers
Peak Shaving, Power Factor Correction, Demand Response

Standards: ISO 50001, IEC 61000-3-2, EN 50160
Author: Wassim BELAID
"""

import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from collections import deque
from datetime import datetime
from enum import Enum


class DemandResponseSignal(Enum):
    NORMAL     = "normal"
    ALERT      = "alert"       # 30min warning
    EMERGENCY  = "emergency"   # Immediate load reduction
    RESTORE    = "restore"     # Resume normal operation


@dataclass
class PeakShavingParams:
    """Peak shaving configuration."""
    demand_target_kw: float = 350.0        # Peak demand target (kW)
    demand_limit_kw: float = 400.0         # Hard limit (grid connection)
    measurement_window_min: float = 15.0   # 15-min demand window
    pre_shave_margin_kw: float = 20.0      # Start shaving X kW before limit
    battery_reserve_pct: float = 0.15      # Keep 15% battery for emergencies


@dataclass
class PFCParams:
    """Power Factor Correction configuration."""
    cos_phi_target: float = 0.95           # Target power factor
    cos_phi_min: float = 0.90             # Minimum (below = penalty)
    capacitor_steps_kvar: List[float] = field(default_factory=lambda: [25, 50, 100, 200])
    dead_band: float = 0.02               # ±0.02 dead band


class PeakShavingController:
    """
    Peak Shaving Controller.

    Manages battery dispatch and load shedding to keep
    demand below target peak (reduce demand charges).

    Swiss context: Swissgrid charges ~€8-15/kW/month for peak demand.
    Reducing peak by 50 kW = savings of €400-750/month.

    Strategy:
    1. Monitor 15-min rolling average demand
    2. When demand → target: discharge battery
    3. When demand > limit: shed loads (cascade by priority)
    4. Off-peak: charge battery for next peak
    """

    def __init__(self, params: PeakShavingParams = None):
        self.params = params or PeakShavingParams()
        self._demand_window: deque = deque(maxlen=90)  # 15min × 6 samples/min
        self._monthly_peak_kw = 0.0
        self._shed_loads: List[str] = []
        self._battery_setpoint_kw = 0.0
        self._events: List[Dict] = []
        self._t = 0.0
        self._savings_eur = 0.0

    def compute(self, P_total_kw: float, battery_soc: float,
                P_solar_kw: float, dt_s: float) -> Dict:
        """
        Compute peak shaving setpoints.

        Returns:
            battery_setpoint_kw: + = charge, - = discharge
            load_shed_kw: load to shed (0 if battery sufficient)
        """
        self._t += dt_s
        self._demand_window.append(P_total_kw)

        # 15-min rolling average demand
        demand_15min = np.mean(self._demand_window)
        self._monthly_peak_kw = max(self._monthly_peak_kw, demand_15min)

        p = self.params
        battery_sp = 0.0
        load_shed_kw = 0.0
        action = "normal"

        # How much above target?
        excess = P_total_kw - (p.demand_target_kw - p.pre_shave_margin_kw)

        if excess > 0:
            # Discharge battery to cover excess
            bat_available = battery_soc > p.battery_reserve_pct
            if bat_available:
                battery_sp = -min(excess, 75.0)  # Max 75kW discharge
                action = "battery_discharge"
            else:
                load_shed_kw = excess - 75.0 * battery_soc
                load_shed_kw = max(0, load_shed_kw)
                battery_sp = -75.0 * battery_soc
                action = "load_shed_required"

        elif P_total_kw < p.demand_target_kw * 0.60 and battery_soc < 0.85:
            # Off-peak: charge battery
            battery_sp = min(50.0, (0.85 - battery_soc) * 300)
            action = "battery_charge"

        # Hard limit override
        if P_total_kw > p.demand_limit_kw:
            battery_sp = -75.0  # Max discharge
            load_shed_kw = P_total_kw - p.demand_limit_kw
            action = "emergency_shed"

        # Monthly savings estimate (Swiss tariff: €10/kW)
        baseline_peak = 420.0  # kW without EMS
        savings = (baseline_peak - self._monthly_peak_kw) * 10.0
        self._savings_eur = max(0, savings)

        return {
            "battery_setpoint_kw": round(battery_sp, 2),
            "load_shed_kw": round(load_shed_kw, 2),
            "demand_15min_kw": round(demand_15min, 2),
            "monthly_peak_kw": round(self._monthly_peak_kw, 2),
            "demand_target_kw": p.demand_target_kw,
            "demand_limit_kw": p.demand_limit_kw,
            "action": action,
            "monthly_savings_eur": round(self._savings_eur, 0),
            "demand_charge_eur": round(self._monthly_peak_kw * 10, 0),
        }

    def reset_monthly_peak(self):
        self._monthly_peak_kw = 0.0


class PowerFactorController:
    """
    Automatic Power Factor Correction Controller.

    Controls capacitor bank switching to maintain cos φ ≥ 0.95.
    Swiss electricity tariff penalizes cos φ < 0.90.

    Capacitor bank: 4 steps × 25 kVAr = 100 kVAr total
    Additional BESS reactive power support available.
    """

    def __init__(self, params: PFCParams = None):
        self.params = params or PFCParams()
        self._steps_on: List[bool] = [False] * 4
        self._Q_cap_kvar = 0.0
        self._switch_timer = 0.0
        self._switch_delay_s = 30.0  # Anti-hunting delay
        self._penalty_eur = 0.0
        self._corrections = 0

    def compute(self, P_kw: float, Q_kvar: float, dt_s: float) -> Dict:
        """Compute capacitor switching and BESS Q support."""
        self._switch_timer += dt_s
        p = self.params

        # Current PF
        S = np.sqrt(P_kw**2 + Q_kvar**2)
        pf = P_kw / max(S, 0.001)

        # Q needed to reach target PF
        Q_target = P_kw * np.tan(np.arccos(p.cos_phi_target))
        Q_needed = max(0, Q_kvar - Q_target)

        # Switch capacitors (with anti-hunting delay)
        if self._switch_timer >= self._switch_delay_s:
            if pf < p.cos_phi_target - p.dead_band and Q_needed > 10:
                # Add capacitor steps
                for i, (step, cap) in enumerate(zip(self._steps_on, p.capacitor_steps_kvar)):
                    if not step and Q_needed > cap * 0.5:
                        self._steps_on[i] = True
                        self._switch_timer = 0
                        self._corrections += 1
                        break
            elif pf > p.cos_phi_target + p.dead_band:
                # Remove capacitor steps
                for i in range(len(self._steps_on) - 1, -1, -1):
                    if self._steps_on[i]:
                        self._steps_on[i] = False
                        self._switch_timer = 0
                        break

        # Capacitor reactive power
        self._Q_cap_kvar = sum(
            cap for step, cap in zip(self._steps_on, p.capacitor_steps_kvar) if step
        )

        # Corrected Q and PF
        Q_corrected = max(0, Q_kvar - self._Q_cap_kvar)
        S_corr = np.sqrt(P_kw**2 + Q_corrected**2)
        pf_corrected = P_kw / max(S_corr, 0.001)

        # Penalty calculation (Swiss: +5% bill if cos φ < 0.90)
        penalty_factor = 0.0
        if pf_corrected < p.cos_phi_min:
            penalty_factor = 0.05  # 5% surcharge
        self._penalty_eur += P_kw * 0.30 * penalty_factor * dt_s / 3600

        return {
            "pf_raw": round(pf, 4),
            "pf_corrected": round(pf_corrected, 4),
            "Q_load_kvar": round(Q_kvar, 3),
            "Q_cap_kvar": round(self._Q_cap_kvar, 3),
            "Q_corrected_kvar": round(Q_corrected, 3),
            "capacitor_steps": self._steps_on.copy(),
            "n_steps_on": sum(self._steps_on),
            "pf_ok": pf_corrected >= p.cos_phi_min,
            "penalty_eur": round(self._penalty_eur, 2),
            "pf_target": p.cos_phi_target,
        }


class DemandResponseController:
    """
    Demand Response Controller.

    Responds to grid operator signals (Swissgrid flexibility market).
    Manages load flexibility to:
    - Reduce consumption during grid stress events
    - Provide ancillary services (frequency regulation)
    - Participate in spot market price arbitrage

    Programs:
    - Direct Load Control (DLC): grid operator sheds loads
    - Time-of-Use (TOU): shift loads to cheap hours
    - Emergency Demand Response (EDR): immediate reduction
    """

    def __init__(self):
        self._signal = DemandResponseSignal.NORMAL
        self._reduction_target_kw = 0.0
        self._event_active = False
        self._event_start: Optional[datetime] = None
        self._event_log: List[Dict] = []
        self._total_reduction_kwh = 0.0
        self._revenue_eur = 0.0  # DR program revenue

    def receive_signal(self, signal: DemandResponseSignal,
                       reduction_kw: float = 0.0):
        """Receive signal from grid operator."""
        self._signal = signal
        self._reduction_target_kw = reduction_kw
        if signal != DemandResponseSignal.NORMAL and not self._event_active:
            self._event_active = True
            self._event_start = datetime.now()
            self._event_log.append({
                "timestamp": datetime.now().isoformat(),
                "signal": signal.value,
                "reduction_kw": reduction_kw,
            })

    def compute(self, P_total_kw: float, price_eur_kwh: float,
                dt_s: float) -> Dict:
        """Compute DR response."""
        load_reduction_kw = 0.0
        action = "none"

        if self._signal == DemandResponseSignal.EMERGENCY:
            load_reduction_kw = min(self._reduction_target_kw, P_total_kw * 0.3)
            action = "emergency_curtailment"
            # DR revenue (ancillary services: ~€150/MW/h)
            self._revenue_eur += load_reduction_kw / 1000 * 150 * dt_s / 3600

        elif self._signal == DemandResponseSignal.ALERT:
            # Prepare — pre-cool HVAC, charge battery
            action = "prepare_reduction"
            load_reduction_kw = 0.0

        elif self._signal == DemandResponseSignal.NORMAL:
            self._event_active = False
            # Price-responsive: reduce if price high
            if price_eur_kwh > 0.35:  # Above threshold: reduce 15%
                load_reduction_kw = P_total_kw * 0.15
                action = "price_response"

        self._total_reduction_kwh += load_reduction_kw * dt_s / 3600

        return {
            "dr_signal": self._signal.value,
            "load_reduction_kw": round(load_reduction_kw, 2),
            "action": action,
            "event_active": self._event_active,
            "total_reduction_kwh": round(self._total_reduction_kwh, 3),
            "dr_revenue_eur": round(self._revenue_eur, 2),
            "price_eur_kwh": round(price_eur_kwh, 4),
        }

    @property
    def event_log(self) -> List[Dict]:
        return self._event_log
