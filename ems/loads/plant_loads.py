"""
Industrial Plant Load Models
Models for production lines, HVAC, compressors, lighting, utilities

Standards: ISO 50001, IEC 61000-3-12
Author: Wassim BELAID
"""

import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
from enum import Enum
from collections import deque


class LoadPriority(Enum):
    CRITICAL   = 1   # Never shed — safety/production critical
    HIGH       = 2   # Shed last resort only
    MEDIUM     = 3   # Can be curtailed 15-30min
    LOW        = 4   # First to shed / defer
    DEFERRABLE = 5   # Can shift to off-peak


class LoadType(Enum):
    PRODUCTION   = "production"
    COMPRESSOR   = "compressor"
    HVAC         = "hvac"
    LIGHTING     = "lighting"
    UTILITIES    = "utilities"
    CHARGING     = "ev_charging"
    PROCESS_HEAT = "process_heat"


@dataclass
class LoadParams:
    load_id: str
    name: str
    load_type: LoadType
    priority: LoadPriority
    P_rated_kw: float           # Rated power (kW)
    P_min_kw: float = 0.0       # Minimum power when running
    cos_phi: float = 0.85       # Power factor
    is_running: bool = True
    is_sheddable: bool = True   # Can be turned off remotely
    min_off_time_min: float = 5  # Min time off before restart
    # Energy baseline (ISO 50001 EnB)
    baseline_kwh_h: float = 0.0  # Historical baseline kWh/hour
    # Shift flexibility
    can_shift: bool = False
    shift_window_h: float = 4   # Can be shifted ±4h


class IndustrialLoad:
    """
    Individual industrial load model.
    Tracks power, reactive power, energy, scheduling state.
    """

    def __init__(self, params: LoadParams):
        self.params = params
        self._active = params.is_running
        self._power_kw = 0.0
        self._reactive_kvar = 0.0
        self._energy_kwh = 0.0
        self._off_timer_min = 0.0
        self._state_history: deque = deque(maxlen=1440)

    def step(self, dt_s: float, hour: float, load_factor: float = 1.0) -> Dict:
        """Compute load at current time."""
        if not self._active:
            self._off_timer_min += dt_s / 60
            self._power_kw = 0.0
            self._reactive_kvar = 0.0
        else:
            self._off_timer_min = 0.0
            # Profile-based power variation
            profile = self._get_profile(hour)
            noise = np.random.normal(0, 0.03)
            self._power_kw = max(0, self.params.P_rated_kw * profile * load_factor * (1 + noise))
            # Reactive power from power factor
            if self.params.cos_phi < 1.0:
                self._reactive_kvar = self._power_kw * np.tan(np.arccos(self.params.cos_phi))
            else:
                self._reactive_kvar = 0.0

        self._energy_kwh += self._power_kw * dt_s / 3600
        state = {
            "load_id": self.params.load_id,
            "name": self.params.name,
            "active": self._active,
            "power_kw": round(self._power_kw, 3),
            "reactive_kvar": round(self._reactive_kvar, 3),
            "cos_phi": self.params.cos_phi,
            "energy_kwh": round(self._energy_kwh, 4),
            "priority": self.params.priority.name,
        }
        self._state_history.append(state)
        return state

    def _get_profile(self, hour: float) -> float:
        """Load profile based on type and hour."""
        t = self.params.load_type
        if t == LoadType.PRODUCTION:
            if 6 <= hour < 14:
                return np.random.uniform(0.85, 1.0)
            elif 14 <= hour < 22:
                return np.random.uniform(0.70, 0.90)
            else:
                return np.random.uniform(0.10, 0.20)
        elif t == LoadType.COMPRESSOR:
            if 6 <= hour < 22:
                return np.random.uniform(0.60, 0.90)
            else:
                return np.random.uniform(0.20, 0.40)
        elif t == LoadType.HVAC:
            if 7 <= hour < 18:
                base = 0.75 + 0.20 * np.sin((hour - 7) * np.pi / 11)
                return np.clip(base + np.random.normal(0, 0.05), 0.3, 1.0)
            else:
                return np.random.uniform(0.15, 0.35)
        elif t == LoadType.LIGHTING:
            if 6 <= hour < 8 or 17 <= hour < 20:
                return np.random.uniform(0.85, 1.0)
            elif 8 <= hour < 17:
                return np.random.uniform(0.70, 0.90)
            else:
                return np.random.uniform(0.05, 0.15)
        elif t == LoadType.UTILITIES:
            if 6 <= hour < 22:
                return np.random.uniform(0.50, 0.80)
            else:
                return np.random.uniform(0.10, 0.30)
        elif t == LoadType.PROCESS_HEAT:
            if 7 <= hour < 16:
                return np.random.uniform(0.80, 1.0)
            else:
                return np.random.uniform(0.05, 0.20)
        return 0.5

    def shed(self) -> bool:
        """Turn off load (demand response / peak shaving)."""
        if self.params.is_sheddable and self.params.priority.value >= 3:
            self._active = False
            return True
        return False

    def restore(self) -> bool:
        """Restore load after shedding."""
        if self._off_timer_min >= self.params.min_off_time_min:
            self._active = True
            return True
        return False

    @property
    def power_kw(self) -> float:
        return self._power_kw

    @property
    def reactive_kvar(self) -> float:
        return self._reactive_kvar

    @property
    def is_active(self) -> bool:
        return self._active


class PlantLoadManager:
    """
    Manages all industrial loads in the plant.
    Provides aggregated power, reactive power, load shedding.
    """

    def __init__(self):
        self.loads = self._create_default_loads()

    def _create_default_loads(self) -> Dict[str, IndustrialLoad]:
        """Create standard Swiss industrial plant loads."""
        configs = [
            LoadParams("PL1",  "Production Line 1 (CNC)",      LoadType.PRODUCTION,   LoadPriority.CRITICAL,  120, 20, 0.82, True, False),
            LoadParams("PL2",  "Production Line 2 (Assembly)",  LoadType.PRODUCTION,   LoadPriority.HIGH,       85, 10, 0.83, True, True, 10),
            LoadParams("PL3",  "Production Line 3 (Packaging)", LoadType.PRODUCTION,   LoadPriority.MEDIUM,     55,  5, 0.84, True, True, 5),
            LoadParams("CP1",  "Compressor Unit 1",             LoadType.COMPRESSOR,   LoadPriority.HIGH,       45,  0, 0.80, True, True, 15),
            LoadParams("CP2",  "Compressor Unit 2",             LoadType.COMPRESSOR,   LoadPriority.MEDIUM,     30,  0, 0.80, True, True, 15),
            LoadParams("HV1",  "HVAC — Production Hall",        LoadType.HVAC,         LoadPriority.MEDIUM,     40,  8, 0.88, True, True, 20),
            LoadParams("HV2",  "HVAC — Office Building",        LoadType.HVAC,         LoadPriority.LOW,        20,  4, 0.88, True, True, 10),
            LoadParams("LT1",  "Lighting — Production",         LoadType.LIGHTING,     LoadPriority.LOW,        18,  0, 0.95, True, True, 2),
            LoadParams("LT2",  "Lighting — Exterior/Emergency", LoadType.LIGHTING,     LoadPriority.CRITICAL,    7,  7, 0.95, False, False),
            LoadParams("UT1",  "Water Treatment Pumps",         LoadType.UTILITIES,    LoadPriority.HIGH,       22,  5, 0.86, True, True, 30),
            LoadParams("UT2",  "Conveyor System",               LoadType.UTILITIES,    LoadPriority.MEDIUM,     18,  0, 0.85, True, True, 5),
            LoadParams("PH1",  "Process Heating",               LoadType.PROCESS_HEAT, LoadPriority.MEDIUM,     35,  0, 0.98, True, True, 10),
            LoadParams("EV1",  "EV Charging Station",           LoadType.CHARGING,     LoadPriority.DEFERRABLE, 22,  0, 0.98, True, True, 0),
        ]
        return {p.load_id: IndustrialLoad(p) for p in configs}

    def step_all(self, dt_s: float, hour: float) -> Dict:
        """Step all loads."""
        states = {}
        P_total, Q_total = 0.0, 0.0
        for lid, load in self.loads.items():
            state = load.step(dt_s, hour)
            states[lid] = state
            P_total += state["power_kw"]
            Q_total += state["reactive_kvar"]

        # Power factor at PCC
        S = np.sqrt(P_total**2 + Q_total**2)
        pf = P_total / max(S, 0.001)

        return {
            "loads": states,
            "P_total_kw": round(P_total, 3),
            "Q_total_kvar": round(Q_total, 3),
            "S_total_kva": round(S, 3),
            "power_factor": round(pf, 4),
            "n_active": sum(1 for l in self.loads.values() if l.is_active),
        }

    def shed_loads(self, P_shed_needed_kw: float) -> List[str]:
        """Shed loads to reduce power by P_shed_needed_kw."""
        shed_order = sorted(
            [l for l in self.loads.values() if l.is_active and l.params.is_sheddable],
            key=lambda l: l.params.priority.value, reverse=True
        )
        shed_ids = []
        P_shed = 0.0
        for load in shed_order:
            if P_shed >= P_shed_needed_kw:
                break
            if load.shed():
                P_shed += load.power_kw
                shed_ids.append(load.params.load_id)
        return shed_ids

    def restore_loads(self, load_ids: List[str]) -> List[str]:
        """Restore previously shed loads."""
        restored = []
        for lid in load_ids:
            if lid in self.loads and self.loads[lid].restore():
                restored.append(lid)
        return restored

    @property
    def total_rated_kw(self) -> float:
        return sum(l.params.P_rated_kw for l in self.loads.values())
