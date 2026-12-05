"""Suggests the flow setpoint raise of heating circuit 1 (register 30684).

The raise lifts the heat generator's setpoint above the flow setpoint the
circuit requests, to make up for water that cools down or mixes on its way to
the circuit, e.g. in a buffer. This module only works out a suggestion; it
never writes to the controller.

While the heat pump heats the circuit, it is in one of these states, judged
over the last minutes once the start-up phase is over:

- Surplus: the heat generator runs clearly above its setpoint and keeps
  rising, and the circuit reaches its setpoint. Even at its lowest output the
  heat pump delivers more than the circuit takes, the buffer charges until
  the heat pump switches off. A raise only lifts the temperature level, so
  the suggestion is the lowest raise. Above its lowest output, the heat pump
  is still coming down from catching up (after a defrost or a start): that
  surplus passes and is not remembered.
- Balance: the heat generator holds its setpoint. Now the raise decides what
  reaches the circuit. The temperature the circuit could get with the mixing
  valve fully open (its flow temperature if the valve is open, otherwise the
  buffer temperature plus the usual difference between the two) lies as far
  below the heat generator setpoint as needed for the suggested raise:
  raise = heat generator setpoint - available temperature (+ an allowance for
  the setpoint being rounded down to 0.5 K).
- Anything else (starting up, between the two, not heating): no new
  measurement.

The start-up phase ends once the heat pump has come down to the lowest output
seen during a surplus, at the latest after a fixed time.

Each measurement updates a table of the raise per outdoor temperature range,
kept across restarts. Without a current measurement, the suggestion comes from
that table, so it is already right when the heat pump starts. Before the
table holds any value, there is no suggestion.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import fmean
from typing import Any

# Measurements start once the start-up phase with higher modulation is over:
# when the modulation is down to the lowest value seen during a surplus (plus
# MODULATION_MARGIN), but not before MIN_SETTLE_TIME, which skips the odd
# values right after switching on; without that value, after SETTLE_TIME.
MIN_SETTLE_TIME = timedelta(minutes=5)
SETTLE_TIME = timedelta(minutes=20)
MODULATION_MARGIN = 1.0
# A surplus lasts if the modulation is at most this far above the lowest
# value seen during a surplus; further up the heat pump can still reduce.
LASTING_SURPLUS_MARGIN = 5.0
# Values are judged over this window. A surplus is clear sooner than a
# balance, so the window must be filled to SURPLUS_MIN_WINDOW before a
# surplus is decided and to BALANCE_MIN_WINDOW before anything else.
WINDOW = timedelta(minutes=15)
SURPLUS_MIN_WINDOW = timedelta(minutes=5)
BALANCE_MIN_WINDOW = timedelta(minutes=10)

# Heat generator actual minus setpoint, in K.
SURPLUS_OFFSET = 2.5
SURPLUS_RISE = 0.3  # minimum rise of the actual temperature over the window
BALANCE_OFFSET = 1.5
BALANCE_MAX_CHANGE = 0.5  # maximum change of the actual temperature over the window

# The mixing valve counts as fully open when the circuit's flow temperature
# is at most this far above the buffer temperature (the buffer sensor reads
# somewhat lower than the flow sensor), the circuit is below its setpoint and
# the controller keeps opening the valve.
MIXER_OPEN_MARGIN = 1.2
MIXER_OPEN_MIN_DEFICIT = 0.2
# Flow temperature minus buffer temperature while the valve is open, used
# before it has been measured.
DEFAULT_BUFFER_OFFSET = 0.6

# The heat generator setpoint is rounded down to 0.5 K, i.e. by 0.25 K on
# average.
ROUNDING_ALLOWANCE = 0.25
# The circuit sets the heat generator setpoint while that is its flow
# setpoint plus raise, rounded down to 0.5 K, within this tolerance. Only then
# does the heat generator's behaviour say something about this circuit.
DEMAND_TOLERANCE = 0.3

MIN_RAISE = 0.0
MAX_RAISE = 5.0

# Outdoor temperature ranges of the table, in K. The outdoor temperature is
# the controller's own sensor, which its heating curve uses as well. Mounted
# on a wall, it can vary much less than the air temperature, so the ranges
# are kept narrow.
BIN_WIDTH = 1.0
# Weight of a new measurement in the table and in the buffer offset, used at
# most every LEARN_INTERVAL so that a long phase doesn't push out the rest.
LEARN_RATE = 0.1
LEARN_INTERVAL = timedelta(minutes=5)

MODE_IDLE = "idle"
MODE_STARTING = "starting"
MODE_SURPLUS = "surplus"
MODE_BALANCE = "balance"
MODE_TRANSITION = "transition"
MODE_UNCLEAR = "unclear"
# The heat generator setpoint is set by another demand (another heating
# circuit, or an offset on the heat generator), not by this circuit.
MODE_OTHER_DEMAND = "other_demand"


@dataclass
class Sample:
    """One set of values from a poll."""

    time: datetime
    actual: float  # heat generator actual temperature
    setpoint: float  # heat generator setpoint
    flow: float  # circuit flow temperature
    flow_setpoint: float  # circuit flow setpoint
    buffer: float
    mixer: float  # mixing valve signal, > 0 = opening


@dataclass
class Suggestion:
    """The suggested raise and why."""

    value: float | None
    mode: str
    attributes: dict[str, Any] = field(default_factory=dict)


class FlowSetpointRaiseAdvisor:
    """Works out the suggested raise from the polled values."""

    def __init__(self, stored: dict[str, Any] | None = None) -> None:
        stored = stored or {}
        self.table: dict[int, float] = {
            int(key): float(value) for key, value in stored.get("table", {}).items()
        }
        self.buffer_offset: float = float(
            stored.get("buffer_offset", DEFAULT_BUFFER_OFFSET)
        )
        lowest = stored.get("lowest_modulation")
        self.lowest_modulation: float | None = None if lowest is None else float(lowest)
        self._samples: deque[Sample] = deque()
        self._run_start: datetime | None = None
        self._settled = False
        self._last_learned: datetime | None = None

    def to_store(self) -> dict[str, Any]:
        return {
            "table": {str(key): round(value, 2) for key, value in self.table.items()},
            "buffer_offset": round(self.buffer_offset, 2),
            "lowest_modulation": self.lowest_modulation,
        }

    def update(
        self,
        now: datetime,
        heating: bool,
        outdoor: float | None,
        current_raise: float | None,
        modulation: float | None,
        sample: Sample | None,
    ) -> Suggestion:
        """Processes one poll and returns the suggestion."""
        if not heating or sample is None:
            self._run_start = None
            self._samples.clear()
            return self._from_table(MODE_IDLE, outdoor, current_raise)

        if self._run_start is None:
            self._run_start = now
            self._settled = False
        running = now - self._run_start
        if not self._settled:
            self._settled = running >= SETTLE_TIME or (
                running >= MIN_SETTLE_TIME and self._at_lowest_output(modulation)
            )
            if not self._settled:
                return self._from_table(
                    MODE_STARTING, outdoor, current_raise, running=running
                )

        self._samples.append(sample)
        while self._samples and now - self._samples[0].time > WINDOW:
            self._samples.popleft()
        span = self._samples[-1].time - self._samples[0].time
        if span < SURPLUS_MIN_WINDOW:
            return self._from_table(
                MODE_STARTING, outdoor, current_raise, running=running
            )

        samples = list(self._samples)
        # Learned only while this circuit sets the heat generator setpoint.
        if current_raise is not None:
            demand_gap = fmean(
                s.setpoint - _rounded_down(s.flow_setpoint + current_raise)
                for s in samples
            )
            if abs(demand_gap) > DEMAND_TOLERANCE:
                return self._from_table(
                    MODE_OTHER_DEMAND,
                    outdoor,
                    current_raise,
                    demand_gap=round(demand_gap, 2),
                )
        offset = fmean(s.actual - s.setpoint for s in samples)
        change = samples[-1].actual - samples[0].actual
        deficit = fmean(s.flow_setpoint - s.flow for s in samples)
        flow_over_buffer = fmean(s.flow - s.buffer for s in samples)
        mixer = fmean(s.mixer for s in samples)
        details = {
            "running_minutes": round(running.total_seconds() / 60),
            "heat_generator_offset": round(offset, 2),
            "heat_generator_change": round(change, 2),
            "deficit": round(deficit, 2),
            "flow_over_buffer": round(flow_over_buffer, 2),
            "mixer_signal": round(mixer, 1),
        }

        # Surplus only counts while the circuit reaches its setpoint: with a
        # large loss on the way, the circuit can still fall short although
        # the heat generator runs above its setpoint.
        if (
            offset >= SURPLUS_OFFSET
            and change >= SURPLUS_RISE
            and deficit < MIXER_OPEN_MIN_DEFICIT
        ):
            # Not known before the lowest output has been seen: lasting.
            lasting = (
                modulation is None
                or self.lowest_modulation is None
                or modulation <= self.lowest_modulation + LASTING_SURPLUS_MARGIN
            )
            details["lasting_surplus"] = lasting
            if modulation is not None and modulation > 0:
                self.lowest_modulation = (
                    modulation
                    if self.lowest_modulation is None
                    else min(self.lowest_modulation, modulation)
                )
            if lasting:
                self._learn(now, outdoor, MIN_RAISE)
            return self._result(MIN_RAISE, MODE_SURPLUS, outdoor, current_raise, details)

        if span < BALANCE_MIN_WINDOW:
            return self._from_table(MODE_STARTING, outdoor, current_raise, **details)

        if offset > BALANCE_OFFSET or abs(change) > BALANCE_MAX_CHANGE:
            return self._from_table(
                MODE_TRANSITION, outdoor, current_raise, **details
            )

        setpoint = fmean(s.setpoint for s in samples)
        mixer_open = (
            flow_over_buffer <= MIXER_OPEN_MARGIN
            and deficit >= MIXER_OPEN_MIN_DEFICIT
            and mixer > 0
        )
        details["mixer_open"] = mixer_open
        if mixer_open:
            if self._may_learn(now):
                self.buffer_offset += LEARN_RATE * (
                    flow_over_buffer - self.buffer_offset
                )
            available = fmean(s.flow for s in samples)
        elif deficit < MIXER_OPEN_MIN_DEFICIT:
            # The valve throttles: with it open, the circuit would get about
            # the buffer temperature.
            available = fmean(s.buffer for s in samples) + self.buffer_offset
        else:
            # Below the setpoint without the valve being clearly open.
            return self._from_table(MODE_UNCLEAR, outdoor, current_raise, **details)

        needed = setpoint - available + ROUNDING_ALLOWANCE
        details["available_temperature"] = round(available, 2)
        value = self._clamp(needed)
        self._learn(now, outdoor, value)
        return self._result(value, MODE_BALANCE, outdoor, current_raise, details)

    def _result(
        self,
        value: float,
        mode: str,
        outdoor: float | None,
        current_raise: float | None,
        details: dict[str, Any],
    ) -> Suggestion:
        return Suggestion(
            round(value, 1), mode, self._attributes(outdoor, current_raise, details)
        )

    def _from_table(
        self,
        mode: str,
        outdoor: float | None,
        current_raise: float | None,
        running: timedelta | None = None,
        **details: Any,
    ) -> Suggestion:
        if running is not None:
            details["running_minutes"] = round(running.total_seconds() / 60)
        value = self._table_value(outdoor)
        return Suggestion(
            None if value is None else round(self._clamp(value), 1),
            mode,
            self._attributes(outdoor, current_raise, details),
        )

    def _attributes(
        self, outdoor: float | None, current_raise: float | None, details: dict[str, Any]
    ) -> dict[str, Any]:
        return {
            **details,
            "current_raise": current_raise,
            "outdoor_range": self._range_label(outdoor),
            "buffer_offset": round(self.buffer_offset, 2),
            "lowest_modulation": self.lowest_modulation,
            "table": {
                self._range_label(key * BIN_WIDTH): round(value, 1)
                for key, value in sorted(self.table.items())
            },
        }

    def _at_lowest_output(self, modulation: float | None) -> bool:
        return (
            modulation is not None
            and self.lowest_modulation is not None
            and 0 < modulation <= self.lowest_modulation + MODULATION_MARGIN
        )

    def _may_learn(self, now: datetime) -> bool:
        return self._last_learned is None or now - self._last_learned >= LEARN_INTERVAL

    def _learn(self, now: datetime, outdoor: float | None, value: float) -> None:
        if outdoor is None or not self._may_learn(now):
            return
        self._last_learned = now
        key = self._bin(outdoor)
        old = self.table.get(key)
        self.table[key] = value if old is None else old + LEARN_RATE * (value - old)

    def _table_value(self, outdoor: float | None) -> float | None:
        if outdoor is None or not self.table:
            return None
        key = self._bin(outdoor)
        if key in self.table:
            return self.table[key]
        lower = [k for k in self.table if k < key]
        upper = [k for k in self.table if k > key]
        if lower and upper:
            low, high = max(lower), min(upper)
            share = (key - low) / (high - low)
            return self.table[low] + share * (self.table[high] - self.table[low])
        return self.table[max(lower) if lower else min(upper)]

    @staticmethod
    def _bin(outdoor: float) -> int:
        return int(outdoor // BIN_WIDTH)

    @staticmethod
    def _range_label(outdoor: float | None) -> str | None:
        if outdoor is None:
            return None
        low = (outdoor // BIN_WIDTH) * BIN_WIDTH
        return f"{low:g}..{low + BIN_WIDTH:g}"

    @staticmethod
    def _clamp(value: float) -> float:
        return min(max(value, MIN_RAISE), MAX_RAISE)


# Automatic adjustment (AutoRaise): the raise is regulated on what reaches
# the circuit. While the circuit stays below its flow setpoint the raise goes
# up, while it runs above it the raise goes down.
#
# The heat pump switches off once it runs a few K above its setpoint, and a
# lower raise lowers that setpoint. Above its lowest output the heat pump can
# still reduce by itself, so the raise only goes down as far as the heat
# generator stays less than DOWN_GUARD above its new setpoint. At its lowest
# output it cannot, and a circuit that still runs above its setpoint has a
# surplus that lasts: then the raise goes down regardless.
#
# Changes are judged on averages (the mixing valve keeps the flow temperature
# moving around its setpoint) and only made while the circuit sets the heat
# generator setpoint.
AVERAGE_WINDOW = timedelta(minutes=3)
STEP = 0.5  # like the rounding of the heat generator setpoint
UP_DEFICIT = 0.5  # circuit below its flow setpoint by this much: up
# A step takes a while to show in the circuit.
UP_INTERVAL = timedelta(minutes=10)
# Up to the raise from before the start, which has proven itself.
CATCH_UP_INTERVAL = timedelta(minutes=5)
DOWN_EXCESS = 0.3  # circuit above its flow setpoint by more than this: down
DOWN_LARGE_EXCESS = 1.0  # by this much: a larger step
DOWN_LARGE_STEP = 1.0
DOWN_INTERVAL = timedelta(minutes=2)
# Heat generator actual temperature minus its setpoint after a step down.
DOWN_GUARD = 2.5
# At the lowest output: the modulation is at most LOWEST_OUTPUT_MARGIN above
# the lowest value seen during a surplus (before one has been seen: has not
# moved by more than that) for LOWEST_OUTPUT_WAIT; down while the circuit was
# LOWEST_OUTPUT_EXCESS above its setpoint on average over that time.
LOWEST_OUTPUT_MARGIN = 2.0
LOWEST_OUTPUT_WAIT = timedelta(minutes=10)
LOWEST_OUTPUT_EXCESS = 0.5
LOWEST_OUTPUT_DOWN_INTERVAL = timedelta(minutes=5)
# Start hold: when the heat pump starts heating, it has a lot to catch up and
# ramps its output up for as long as it is below its setpoint. With the raise
# on top, it ramps up further and overshoots. So the raise goes to its lowest
# value as soon as the heat pump has started (not before: a lower setpoint
# could delay the start) and is regulated again once the heat pump is past
# its peak: the modulation has fallen for SETTLE_FALL without a break, or
# risen again by SETTLE_CHANGE after falling by as much, and SETTLE_WAIT has
# passed since; at the latest after START_HOLD_MAX. The first SETTLE_SKIP are
# left out: right after switching on, the modulation shows odd values.
START_HOLD_WINDOW = timedelta(minutes=2)  # after the start, to begin the hold
START_HOLD_MAX = timedelta(minutes=60)
# A pause that began before a restart is taken up again if it was seen at
# most this long ago.
PAUSE_RESTORE_MAX = timedelta(minutes=15)
SETTLE_SKIP = timedelta(minutes=5)
SETTLE_FALL = timedelta(minutes=5)
SETTLE_CHANGE = 3.0
SETTLE_WAIT = timedelta(minutes=5)
# A value written is expected to be read back within this time.
WRITE_TIMEOUT = timedelta(minutes=2)
# A window counts as filled when its values reach back this share of it.
WINDOW_FILL = 0.8

# What the heat pump is doing, for AutoRaise.observe.
PHASE_HEATING = "heating"
PHASE_DEFROST = "defrost"
PHASE_RESTART_STEP = "restart_step"  # short step around any restart
PHASE_OTHER = "other"


class AutoRaise:
    """Decides which raise to write."""

    def __init__(self, stored: dict[str, Any] | None = None) -> None:
        # The raise from before a start, until it has been reached again.
        previous = (stored or {}).get("previous")
        self.previous: float | None = None if previous is None else float(previous)
        # None until the first poll: a run already going on is not a start.
        self._heating: bool | None = None
        self._pause_other = False
        self._pause_complete = False  # seen from its beginning
        # When a pause that counts was last seen. Kept across restarts, so
        # a restart during the pause doesn't hide what came before it.
        self._pause_at: datetime | None = None
        try:
            self._pause_at = datetime.fromisoformat((stored or {})["pause_at"])
        except (KeyError, TypeError, ValueError):
            pass
        self._start: datetime | None = None  # start not yet acted on
        # While the start hold lasts. Kept across restarts, so a restart
        # during the hold doesn't end it; dropped on the first poll if the
        # heat pump isn't heating then.
        self._hold_start: datetime | None = None
        try:
            self._hold_start = datetime.fromisoformat((stored or {})["hold_start"])
        except (KeyError, TypeError, ValueError):
            pass
        self._peak = 0.0  # highest modulation during the hold
        self._trough = 0.0  # lowest modulation since the peak
        self._last = 0.0  # modulation of the poll before
        self._falling_since: datetime | None = None
        self._settled: datetime | None = None  # when the modulation came down
        # Values while heating: modulation, and circuit flow temperature
        # minus its setpoint.
        self._modulation: deque[tuple[datetime, float]] = deque()
        self._excess: deque[tuple[datetime, float]] = deque()
        self._written: float | None = None  # last value written
        self._written_at: datetime | None = None
        self._confirmed = False  # read back
        self._last_change: datetime | None = None

    def to_store(self) -> dict[str, Any]:
        return {
            "previous": self.previous,
            "hold_start": (
                None if self._hold_start is None else self._hold_start.isoformat()
            ),
            "pause_at": (
                None if self._pause_at is None else self._pause_at.isoformat()
            ),
        }

    def observe(self, now: datetime, phase: str | None) -> None:
        """Follows the heat pump's state; to be called on every poll."""
        if phase is None:
            return
        if phase == PHASE_HEATING:
            # A pause seen only in part (the integration started during it)
            # counts if it showed more than a defrost and restart steps.
            if self._heating is False and (self._pause_complete or self._pause_other):
                self._start = now
            self._heating = True
            self._pause_other = False
            self._pause_at = None
            return
        if self._heating is not False:
            self._pause_complete = self._heating is True or (
                self._pause_at is not None
                and now - self._pause_at <= PAUSE_RESTORE_MAX
            )
        self._heating = False
        self._start = None
        self._hold_start = None
        self._modulation.clear()
        self._excess.clear()
        if phase not in (PHASE_DEFROST, PHASE_RESTART_STEP):
            self._pause_other = True
        counts = self._pause_complete or self._pause_other
        self._pause_at = now if counts else None

    def next_value(
        self,
        now: datetime,
        sample: Sample | None,
        modulation: float | None,
        lowest_modulation: float | None,
        current: float | None,
        lower: float,
        upper: float,
    ) -> float | None:
        """The raise to write now, or None to leave it as it is."""
        if current is None:
            return None
        current = round(current, 1)
        lower = round(lower, 1)
        upper = round(upper, 1)

        if self._written is not None:
            if current == self._written:
                self._confirmed = True
            elif not self._confirmed:
                if now - self._written_at <= WRITE_TIMEOUT:
                    return self._written  # not written yet
                self._written = None
            else:
                # Changed by someone else: that value counts.
                self._written = None
                self.previous = None
                self._start = self._hold_start = None
                self._last_change = now

        if not self._heating or sample is None:
            return self._write(now, min(max(current, lower), upper), current)

        window = now - LOWEST_OUTPUT_WAIT
        for values, value in (
            (self._modulation, modulation),
            (self._excess, sample.flow - sample.flow_setpoint),
        ):
            if value is not None:
                values.append((now, value))
            # One value from before the window stays, to show it is filled.
            while len(values) > 1 and values[1][0] <= window:
                values.popleft()

        if self._start is not None:
            start, self._start = self._start, None
            if now - start <= START_HOLD_WINDOW:
                # One not reached again since the start before stays.
                self.previous = max(current, self.previous or current)
                self._hold_start = start
                self._peak = self._trough = self._last = 0.0
                self._falling_since = start
                self._settled = None
                if current > lower:
                    return self._write(now, lower, current)
        if self._hold_start is not None:
            if not self._hold_over(now, modulation):
                return None
            self._hold_start = None
            self._last_change = None

        if not lower <= current <= upper:
            return self._write(now, min(max(current, lower), upper), current)
        if abs(
            sample.setpoint - _rounded_down(sample.flow_setpoint + current)
        ) > DEMAND_TOLERANCE:
            return None
        excess = self._average(self._excess, now, AVERAGE_WINDOW)
        if excess is None:
            return None
        # The values are multiples of 0.1 K with float noise, which must
        # not decide at a threshold.
        excess = round(excess, 2)

        if excess <= -UP_DEFICIT:
            catching_up = self.previous is not None and current < self.previous
            interval = CATCH_UP_INTERVAL if catching_up else UP_INTERVAL
            if current >= upper or not self._due(now, interval):
                return None
            value = current + STEP
            if catching_up:
                value = min(value, self.previous)
            return self._write(now, min(value, upper), current)

        if current <= lower:
            return None
        lowest_output = (
            modulation is not None
            and lowest_modulation is not None
            and modulation <= lowest_modulation + LOWEST_OUTPUT_MARGIN
        )
        if self._lowest_output_lasting(now, lowest_modulation):
            lasting_excess = self._average(self._excess, now, LOWEST_OUTPUT_WAIT)
            if (
                lasting_excess is not None
                and round(lasting_excess, 2) >= LOWEST_OUTPUT_EXCESS
                and self._due(now, LOWEST_OUTPUT_DOWN_INTERVAL)
            ):
                return self._write(now, max(current - STEP, lower), current)
            return None
        if lowest_output or excess <= DOWN_EXCESS:
            return None
        if not self._due(now, DOWN_INTERVAL):
            return None
        steps = (DOWN_LARGE_STEP, STEP) if excess >= DOWN_LARGE_EXCESS else (STEP,)
        for step in steps:
            value = round(max(current - step, lower), 1)
            setpoint = _rounded_down(sample.flow_setpoint + value)
            if sample.actual - setpoint < DOWN_GUARD:
                return self._write(now, value, current)
        return None

    def _hold_over(self, now: datetime, modulation: float | None) -> bool:
        """Whether the heat pump is past its peak after the start."""
        running = now - self._hold_start
        if running >= START_HOLD_MAX:
            return True
        if running < SETTLE_SKIP:
            return False
        if self._settled is None and modulation is not None:
            fell = self._peak - self._trough >= SETTLE_CHANGE
            if fell and modulation - self._trough >= SETTLE_CHANGE:
                self._settled = now
            elif modulation >= self._peak or modulation > self._last:
                # At the peak, or a break in falling.
                self._peak = max(self._peak, modulation)
                if modulation == self._peak:
                    self._trough = modulation
                self._falling_since = now
            else:
                self._trough = min(self._trough, modulation)
                if now - self._falling_since >= SETTLE_FALL:
                    self._settled = now
            self._last = modulation
        return self._settled is not None and now - self._settled >= SETTLE_WAIT

    def _lowest_output_lasting(
        self, now: datetime, lowest_modulation: float | None
    ) -> bool:
        recent = self._since(self._modulation, now, LOWEST_OUTPUT_WAIT)
        if recent is None:
            return False
        if lowest_modulation is not None:
            return max(recent) <= lowest_modulation + LOWEST_OUTPUT_MARGIN
        return max(recent) - min(recent) <= LOWEST_OUTPUT_MARGIN

    @staticmethod
    def _since(
        values: deque[tuple[datetime, float]], now: datetime, window: timedelta
    ) -> list[float] | None:
        """The values of the window, or None while it isn't filled."""
        if not values or values[0][0] > now - window * WINDOW_FILL:
            return None
        return [value for time, value in values if time >= now - window]

    def _average(
        self, values: deque[tuple[datetime, float]], now: datetime, window: timedelta
    ) -> float | None:
        recent = self._since(values, now, window)
        return fmean(recent) if recent else None

    def _due(self, now: datetime, interval: timedelta) -> bool:
        return self._last_change is None or now - self._last_change >= interval

    def _write(self, now: datetime, value: float, current: float) -> float | None:
        value = round(value, 1)
        if value == current:
            return None
        if self._hold_start is None:
            self._last_change = now
            # Reached again, or no longer needed.
            if self.previous is not None and (
                value < current or value >= self.previous
            ):
                self.previous = None
        self._written = value
        self._written_at = now
        self._confirmed = False
        return value


def _rounded_down(value: float) -> float:
    """The value rounded down to 0.5 K, like the heat generator setpoint."""
    return math.floor(value * 2 + 1e-6) / 2
