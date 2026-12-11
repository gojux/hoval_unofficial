"""End-to-end check: onboard Home Assistant, add the integration, verify its entities.

Uses only the Python standard library and talks to a Home Assistant instance
started via tests/e2e/docker-compose.yml on localhost:8123, and directly to
the Modbus simulator to set up and verify register values.
"""
import json
import os
import socket
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HA_URL = f"http://localhost:{os.environ.get('HA_PORT', '8123')}"
CLIENT_ID = f"{HA_URL}/"
TEST_USER = {
    "name": "E2E Test",
    "username": "e2e-test",
    "password": "e2e-test-password",
    "language": "en",
}
ENTRY_NAME = "E2E Heat Pump"
MODBUS_HOST = "modbus-sim"
MODBUS_PORT = 502
MODBUS_DEVICE_ID = 1
STARTUP_TIMEOUT_SECONDS = 300
STATE_TIMEOUT_SECONDS = 120
MODBUS_SIM_ADDRESS = ("localhost", int(os.environ.get("MODBUS_SIM_PORT", "15020")))
ROOM_REGISTERS = {1: 1510, 2: 1511, 3: 1512}
STRATEGY_REGISTERS = {1: 27510, 2: 27511, 3: 27512}
SOURCE_ENTITY = "sensor.e2e_room_temperature"
# The writer sends a change at most once per minute.
WRITE_TIMEOUT_SECONDS = 90
SETPOINT_REGISTERS = {1: 1493, 2: 1494, 3: 1495}
MODE_REGISTER_HC1 = 1478
NORMAL_SETPOINT_HC1 = 1481
STATUS_HC1 = 1501
COOLING_ROOM_NORMAL_HC1 = 31796
COOLING_ROOM_ECO_HC1 = 31799
FLOW_TEMP_REGISTERS = {2: 1514, 3: 1515}
DHW_TEMP = 1500
HEAT_PUMP_STATUS = 1539
# Low word of the heat pump's operating hours (1507/1508).
OPERATING_HOURS_LOW = 1508
# Second hot water sensor at the bottom of the tank (SF2).
DHW_BOTTOM_TEMP = 27483
DHW_BOTTOM_SENSOR = "_hot_water_temperature_bottom"
COOLING_FLOW_SETPOINT_HC1 = 19482
COOLING_FLOW_MIN_HC1 = 29435
HEATING_CONSTANT_FLOW_HC1 = 1490
FLOW_SETPOINT_RAISE_HC1 = 30684
FLOW_SETPOINT_RAISE_HC2 = 30685
COOLING_FLOW_SETPOINT_HC3 = 23756
FLOW_MAX_HC1 = 30690
# Buffer sensor at the top of buffer module PS UnitId 142.
BUFFER_MODULE_TEMP = 17324
# Buffer sensor at the bottom and buffer setpoint of the same module.
BUFFER_MODULE_TEMP2 = 17325
BUFFER_MODULE_SETPOINT = 17323
# Buffer sensor at the top of buffer module PS UnitId 143.
BUFFER_MODULE_143_TEMP = 17386
# Suffixes that don't match the heating buffer's entities too.
BUFFER_MODULE_SENSOR = "_pump_buffer_temperature_top"
BUFFER_MODULE_SENSOR_BOTTOM = "_pump_buffer_temperature_bottom"
# Solar module (SOL UnitId 80, the last possible one): collector 1 / 2
# temperature, collector 1 power, total yield (high / low word), status and
# flow rate, storage tank 1 bottom temperature.
SOLAR_COLLECTOR_TEMP = 1291
SOLAR_COLLECTOR_2_TEMP = 1292
SOLAR_COLLECTOR_POWER = 1300
SOLAR_YIELD_TOTAL = (1298, 1299)
SOLAR_STATUS = 1359
SOLAR_FLOW_RATE = 1369
SOLAR_STORAGE_BOTTOM = 1361
# Ventilation module (HV UnitId 520): operating mode, airflow in "Constant",
# status and extract air temperature.
VENTILATION_MODE = 23622
VENTILATION_NORMAL_MODULATION = 23623
VENTILATION_STATUS = 23631
VENTILATION_EXTRACT_AIR_TEMP = 23633
VENTILATION_FAN = "fan.e2e_heat_pump_ventilation"
# Low word of the buffer sensor (WPF, 27493/27494).
BUFFER_SENSOR = 27494
# The simulator leaves reads of the range between these unanswered.
SIM_SILENT_FIRST = 65000
SIM_SILENT_LAST = 65001
# Buffer sensor (27493/27494, enabled by default) and heat pump circulation
# pump speed (27495/27496, disabled by default).
SILENT_RANGE = (27493, 27496)
# Outdoor temperature, the first probe of whether the controller answers.
PROBE_ADDRESS = 1477
# The room setpoint is sent after 5 minutes without a usable value.
FALLBACK_TIMEOUT_SECONDS = 6 * 60

EXPECTED_ENABLED = [
    ("sensor.", "outdoor_temperature"),
    ("sensor.", "_status"),
    ("water_heater.", None),
    ("climate.", "heating_circuit_1"),
]
EXPECTED_DISABLED_SUBSTRINGS = [
    "smart_grid",
    "cooling",
    "control_strategy",
    "flow_rate",
    "pump_speed",
    "setpoint_raise",
    "room_temperature_heating_circuit",
    "room_setpoint_heating_circuit",
    "_pump_pump_heating_circuit",
    "status_hot_water",
]


def request(method, path, body=None, form=None, token=None):
    headers = {}
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{HA_URL}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = resp.read()
        return json.loads(payload) if payload else None


def _ws_send(sock: socket.socket, text: str) -> None:
    """Sends a masked text frame, as a WebSocket client has to."""
    payload = text.encode()
    header = bytearray([0x81])
    if len(payload) < 126:
        header.append(0x80 | len(payload))
    elif len(payload) < 1 << 16:
        header.append(0x80 | 126)
        header += struct.pack("!H", len(payload))
    else:
        header.append(0x80 | 127)
        header += struct.pack("!Q", len(payload))
    mask = os.urandom(4)
    header += mask
    sock.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))


def _ws_receive(sock: socket.socket) -> dict:
    """Receives one (possibly fragmented) text message."""

    def exactly(count: int) -> bytes:
        data = b""
        while len(data) < count:
            chunk = sock.recv(count - len(data))
            if not chunk:
                raise ConnectionError("WebSocket closed")
            data += chunk
        return data

    message = b""
    while True:
        first, second = exactly(2)
        length = second & 0x7F
        if length == 126:
            length = struct.unpack("!H", exactly(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", exactly(8))[0]
        message += exactly(length)
        if first & 0x80:
            return json.loads(message)


def ws_command(token: str, command: dict) -> dict:
    """Sends one command over Home Assistant's WebSocket API and returns the
    answer to it."""
    host, port = urllib.parse.urlsplit(HA_URL).netloc.split(":")
    with socket.create_connection((host, int(port)), timeout=30) as sock:
        key = "dGhlIHNhbXBsZSBub25jZQ=="
        sock.sendall(
            (
                f"GET /api/websocket HTTP/1.1\r\nHost: {host}:{port}\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
        )
        response = b""
        while b"\r\n\r\n" not in response:
            response += sock.recv(1)
        if b" 101 " not in response.split(b"\r\n", 1)[0]:
            raise SystemExit(f"WebSocket upgrade refused: {response!r}")
        _ws_receive(sock)  # auth_required
        _ws_send(sock, json.dumps({"type": "auth", "access_token": token}))
        if _ws_receive(sock).get("type") != "auth_ok":
            raise SystemExit("WebSocket authentication failed")
        _ws_send(sock, json.dumps({"id": 1, **command}))
        while True:
            answer = _ws_receive(sock)
            if answer.get("id") == 1:
                return answer


def wait_for_home_assistant() -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        try:
            request("GET", "/api/onboarding")
            return
        except (urllib.error.URLError, ConnectionError, OSError):
            time.sleep(5)
    raise SystemExit("Home Assistant did not become reachable in time")


def onboard() -> str:
    result = request(
        "POST",
        "/api/onboarding/users",
        body={"client_id": CLIENT_ID, **TEST_USER},
    )
    tokens = request(
        "POST",
        "/auth/token",
        form={
            "grant_type": "authorization_code",
            "code": result["auth_code"],
            "client_id": CLIENT_ID,
        },
    )
    return tokens["access_token"]


def add_integration(token: str) -> str:
    flow = request(
        "POST",
        "/api/config/config_entries/flow",
        body={"handler": "hoval_unofficial", "show_advanced_options": False},
        token=token,
    )
    # A small range like the device ID's would otherwise show a slider.
    for name in ("port", "device_id"):
        number = form_fields(flow)[name].get("selector", {}).get("number", {})
        if number.get("mode") != "box":
            raise SystemExit(f"The {name} isn't an input field: {form_fields(flow)[name]}")
    result = request(
        "POST",
        f"/api/config/config_entries/flow/{flow['flow_id']}",
        body={
            "name": ENTRY_NAME,
            "host": MODBUS_HOST,
            "port": MODBUS_PORT,
            "device_id": MODBUS_DEVICE_ID,
        },
        token=token,
    )
    # Operating hours without energy meters suggest the ECR461.
    if result.get("step_id") != "controller":
        raise SystemExit(f"Config flow did not ask for the controller: {result}")
    field = {f["name"]: f for f in result["data_schema"]}["heat_pump_controller"]
    if field.get("default") != "ecr461":
        raise SystemExit(f"Config flow didn't suggest the ECR461: {field}")
    result = request(
        "POST",
        f"/api/config/config_entries/flow/{flow['flow_id']}",
        body={"heat_pump_controller": "wfa"},
        token=token,
    )
    if result.get("type") != "create_entry":
        raise SystemExit(f"Config flow did not create an entry: {result}")
    print("OK: setup suggests the ECR461 for a heat pump without energy meters")
    return result["result"]["entry_id"]


def check_diagnostics(token: str, entry_id: str) -> None:
    raw = request("GET", f"/api/diagnostics/config_entry/{entry_id}", token=token)
    text = json.dumps(raw)
    if MODBUS_HOST in text:
        raise SystemExit("Diagnostics leak the Modbus host")
    if "register_values" not in text or "**REDACTED**" not in text:
        raise SystemExit("Diagnostics download is missing expected content")
    print("OK: diagnostics download works and redacts the host")


def wait_for_states(token: str) -> list[dict]:
    deadline = time.monotonic() + STATE_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        states = request("GET", "/api/states", token=token)
        ids = [s["entity_id"] for s in states]
        if any(i.startswith("water_heater.") for i in ids):
            return states
        time.sleep(3)
    raise SystemExit("Integration entities did not appear in time")


def check(states: list[dict]) -> None:
    by_id = {s["entity_id"]: s for s in states}
    failures = []

    for prefix, fragment in EXPECTED_ENABLED:
        matches = [
            s for eid, s in by_id.items()
            if eid.startswith(prefix) and (fragment is None or fragment in eid)
        ]
        if not matches:
            failures.append(f"missing entity {prefix}*{fragment or ''}*")
            continue
        for s in matches:
            if s["state"] in ("unavailable", "unknown"):
                failures.append(f"{s['entity_id']} is {s['state']}")

    for fragment in EXPECTED_DISABLED_SUBSTRINGS:
        present = [eid for eid in by_id if fragment in eid]
        if present:
            failures.append(f"entities that should be disabled by default are present: {present}")

    if failures:
        print("FAILED:")
        for f in failures:
            print(f"  - {f}")
        raise SystemExit(1)

    print("OK: integration set up, enabled entities available, disabled-by-default entities absent")
    for eid in sorted(by_id):
        if eid.startswith(("sensor.", "water_heater.", "climate.")) and ENTRY_NAME.lower().replace(" ", "_") in eid:
            print(f"  {eid} = {by_id[eid]['state']}")


def modbus_request(pdu: bytes) -> bytes:
    frame = struct.pack(">HHHB", 1, 0, len(pdu) + 1, MODBUS_DEVICE_ID) + pdu
    with socket.create_connection(MODBUS_SIM_ADDRESS, timeout=10) as sock:
        sock.sendall(frame)
        return sock.recv(256)[7:]


def read_sim(address: int) -> int:
    return struct.unpack(">H", modbus_request(struct.pack(">BHH", 3, address, 1))[2:4])[0]


def write_sim(address: int, value: int) -> None:
    modbus_request(struct.pack(">BHH", 6, address, value))


def expect_sim(address: int, value: int, timeout: float = 15) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if read_sim(address) == value:
            return
        time.sleep(1)
    raise SystemExit(f"Register {address} is {read_sim(address)}, expected {value}")


def set_silent_range(first: int, last: int) -> None:
    write_sim(SIM_SILENT_LAST, last)
    write_sim(SIM_SILENT_FIRST, first)


def check_unanswered_registers(token: str, entry_id: str) -> None:
    """Set up while SILENT_RANGE isn't answered: the integration starts, and
    the unanswered buffer sensor counts as missing."""
    states = request("GET", "/api/states", token=token)
    if any(s["entity_id"].endswith("_buffer_temperature_wpf") for s in states):
        raise SystemExit("The buffer sensor exists although it doesn't answer")
    print("OK: an unanswered register doesn't keep the integration from starting")
    form = open_options_step(token, entry_id, "experimental")
    if form.get("type") != "form":
        raise SystemExit(f"Experimental functions don't open: {form}")
    submit_form(token, form, {})
    wait_until_polling(token)
    print("OK: experimental functions open with an unanswered buffer register")
    # The outdoor temperature is the first probe; without an answer for it,
    # the second one tells that the controller still answers.
    set_silent_range(PROBE_ADDRESS, PROBE_ADDRESS)
    wait_for_attribute(token, "_outdoor_temperature", lambda s: s["state"] == "unknown")
    state = entity_state(token, "sensor.e2e_heat_pump_status")
    if state["state"] in ("unknown", "unavailable"):
        raise SystemExit(f"Polling stopped without the outdoor temperature: {state}")
    set_silent_range(0, 0)
    # A reload reads the outdoor temperature again right away.
    request("POST", f"/api/config/config_entries/entry/{entry_id}/reload", token=token)
    wait_until_polling(token)
    print("OK: polling goes on while the outdoor temperature isn't answered")


def set_source_state(token: str, value: str) -> None:
    request(
        "POST",
        f"/api/states/{SOURCE_ENTITY}",
        body={
            "state": value,
            "attributes": {"unit_of_measurement": "°C", "device_class": "temperature"},
        },
        token=token,
    )


def open_options_step(token: str, entry_id: str, step: str) -> dict:
    # Saved options reload the entry, during which the form isn't available.
    deadline = time.monotonic() + STATE_TIMEOUT_SECONDS
    while True:
        menu = request(
            "POST",
            "/api/config/config_entries/options/flow",
            body={"handler": entry_id},
            token=token,
        )
        if menu.get("type") != "menu":
            raise SystemExit(f"Options flow did not open its menu: {menu}")
        form = request(
            "POST",
            f"/api/config/config_entries/options/flow/{menu['flow_id']}",
            body={"next_step_id": step},
            token=token,
        )
        if form.get("reason") != "not_loaded" or time.monotonic() > deadline:
            return form
        time.sleep(1)


def open_circuit_form(token: str, entry_id: str, circuit: int) -> dict:
    form = open_options_step(token, entry_id, f"heating_circuit_{circuit}")
    if form.get("type") != "form" or form.get("step_id") != "circuit":
        raise SystemExit(f"Options flow did not open the circuit form: {form}")
    return form


def open_general_form(token: str, entry_id: str) -> dict:
    form = open_options_step(token, entry_id, "general")
    if form.get("type") != "form" or form.get("step_id") != "general":
        raise SystemExit(f"Options flow did not open the general form: {form}")
    return form


def wait_until_polling(token: str) -> None:
    """Waits until the reloaded entry polls the controller again."""
    deadline = time.monotonic() + STATE_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        states = request("GET", "/api/states", token=token)
        polled = [
            s for s in states
            if s["entity_id"].startswith("sensor.") and "outdoor_temperature" in s["entity_id"]
        ]
        if polled and all(s["state"] not in ("unavailable", "unknown") for s in polled):
            return
        time.sleep(2)
    raise SystemExit("Entities did not become available again after saving options")


def open_reconfigure_form(token: str, entry_id: str) -> dict:
    form = request(
        "POST",
        "/api/config/config_entries/flow",
        body={"handler": "hoval_unofficial", "entry_id": entry_id},
        token=token,
    )
    if form.get("type") != "form" or form.get("step_id") != "reconfigure":
        raise SystemExit(f"Reconfigure did not open its form: {form}")
    return form


def advanced_values(form: dict) -> dict:
    """The suggested values in the reconfigure form's collapsed section."""
    section = form_fields(form)["advanced"]
    return {
        field["name"]: (field.get("description") or {}).get("suggested_value")
        for field in section["schema"]
    }


def reconfigure_and_wait_for_reload(token: str, entry_id: str, advanced: dict) -> None:
    """Saves the connection with the given advanced settings and waits until
    the entry has reloaded: with a gap, a poll takes several seconds and the
    reload waits for it, while the entities of the old entry still show
    values."""
    before = entity_state(token, "_outdoor_temperature")["last_updated"]
    form = open_reconfigure_form(token, entry_id)
    result = request(
        "POST",
        f"/api/config/config_entries/flow/{form['flow_id']}",
        body={
            "name": ENTRY_NAME,
            "host": MODBUS_HOST,
            "port": MODBUS_PORT,
            "device_id": MODBUS_DEVICE_ID,
            "advanced": advanced,
        },
        token=token,
    )
    if result.get("reason") != "reconfigure_successful":
        raise SystemExit(f"Reconfigure did not save: {result}")
    wait_for_attribute(
        token,
        "_outdoor_temperature",
        lambda s: s["last_updated"] != before and s["state"] not in ("unknown", "unavailable"),
    )


def check_connection_options(token: str, entry_id: str) -> None:
    """Polling interval, timeout and gap are set in the reconfigure step; an
    emptied field goes back to its default."""
    version = request("GET", "/api/config", token=token)["version"]
    values = advanced_values(open_reconfigure_form(token, entry_id))
    if "timeout" not in values:
        raise SystemExit(
            f"Timeout option not offered on Home Assistant {version}"
        )
    if "scan_interval" in form_fields(open_general_form(token, entry_id)):
        raise SystemExit("The options still offer the polling interval")

    changed = {"scan_interval": 30, "timeout": 5, "message_spacing": 200}
    reconfigure_and_wait_for_reload(token, entry_id, changed)
    values = advanced_values(open_reconfigure_form(token, entry_id))
    if any(values[key] != value for key, value in changed.items()):
        raise SystemExit(f"Connection options were not stored: {values}")

    reconfigure_and_wait_for_reload(token, entry_id, {})
    values = advanced_values(open_reconfigure_form(token, entry_id))
    defaults = {"scan_interval": 20, "timeout": 3.0, "message_spacing": 0}
    if any(values[key] != value for key, value in defaults.items()):
        raise SystemExit(f"Emptied connection options didn't go back to the defaults: {values}")
    print(f"OK: polling interval, timeout and gap are set when reconfiguring ({version})")


def submit_general_and_wait_for_reload(token: str, entry_id: str, data: dict) -> None:
    """Saves the installation options and waits until the entry has
    reloaded and polls again."""
    before = entity_state(token, "_outdoor_temperature")["last_updated"]
    result = submit_form(token, open_general_form(token, entry_id), data)
    if result.get("type") != "create_entry":
        raise SystemExit(f"Options flow did not save: {result}")
    wait_for_attribute(
        token,
        "_outdoor_temperature",
        lambda s: s["last_updated"] != before and s["state"] not in ("unknown", "unavailable"),
    )


def form_fields(form: dict) -> dict:
    return {field["name"]: field for field in form["data_schema"]}


def source_options(form: dict) -> list[str]:
    return form_fields(form)["current_temp_source"]["selector"]["select"]["options"]


def submit_form(token: str, form: dict, data: dict) -> dict:
    return request(
        "POST",
        f"/api/config/config_entries/options/flow/{form['flow_id']}",
        body=data,
        token=token,
    )


def accept_risks(token: str, result: dict) -> dict:
    if result.get("step_id") == "confirm_risks":
        return submit_form(token, result, {"accept_risks": True})
    return result


def configure_circuit(token: str, entry_id: str, circuit: int, data: dict) -> None:
    result = submit_form(token, open_circuit_form(token, entry_id, circuit), data)
    result = accept_risks(token, result)
    if result.get("type") != "create_entry":
        raise SystemExit(f"Options flow did not save: {result}")


def writer_status(token: str, entry_id: str, circuit: int) -> dict:
    diagnostics = request(
        "GET", f"/api/diagnostics/config_entry/{entry_id}", token=token
    )
    return diagnostics["data"]["room_temp_writers"][f"heating_circuit_{circuit}"]


def check_sending(token: str, entry_id: str) -> None:
    room, strategy = ROOM_REGISTERS[1], STRATEGY_REGISTERS[1]
    form = open_circuit_form(token, entry_id, 1)
    if "entity_write" in source_options(form) or "room_influence" in form_fields(form):
        raise SystemExit("Room influence is offered before it is turned on")
    set_experimental(token, entry_id, room_influence=True)
    print("OK: sending and room influence are only offered once turned on")

    set_source_state(token, "unavailable")
    form = open_circuit_form(token, entry_id, 1)
    if "entity_write" not in source_options(form):
        raise SystemExit("Sending is not offered without sensor at strategy 0")
    result = submit_form(
        token,
        form,
        {"current_temp_source": "entity_write", "current_temp_entity_id": SOURCE_ENTITY},
    )
    if result.get("errors", {}).get("current_temp_entity_id") != "entity_unavailable":
        raise SystemExit(f"Unusable source entity was not rejected: {result}")
    if read_sim(strategy) != 0:
        raise SystemExit("Strategy was changed although the form was rejected")

    set_source_state(token, "21.5")
    result = submit_form(
        token,
        open_circuit_form(token, entry_id, 1),
        {"current_temp_source": "entity_write", "current_temp_entity_id": SOURCE_ENTITY},
    )
    if result.get("type") != "create_entry":
        raise SystemExit(f"Sending without room influence asked to confirm: {result}")
    expect_sim(room, 215)
    if read_sim(strategy) != 0:
        raise SystemExit("Sending changed the strategy without being asked to")
    print("OK: choosing to send writes the temperature, strategy stays")

    data = {
        "current_temp_source": "entity_write",
        "current_temp_entity_id": SOURCE_ENTITY,
        "room_influence": True,
    }
    confirm = submit_form(token, open_circuit_form(token, entry_id, 1), data)
    if confirm.get("step_id") != "confirm_risks":
        raise SystemExit(f"Room influence on a sent value did not ask to confirm: {confirm}")
    rejected = submit_form(token, confirm, {"accept_risks": False})
    if rejected.get("errors", {}).get("base") != "risks_not_accepted":
        raise SystemExit(f"Continuing without accepting the risks was allowed: {rejected}")
    if read_sim(strategy) != 0:
        raise SystemExit("Strategy was changed before the risks were accepted")
    result = submit_form(token, rejected, {"accept_risks": True})
    if result.get("type") != "create_entry":
        raise SystemExit(f"Accepting the risks did not save: {result}")
    expect_sim(strategy, 1)
    print("OK: room influence on a sent value needs the risks to be accepted")

    confirm = submit_form(token, open_circuit_form(token, entry_id, 1), data)
    if confirm.get("step_id") != "confirm_risks":
        raise SystemExit(f"Saving while room influence stays on did not ask: {confirm}")
    accept_risks(token, confirm)
    print("OK: saving while room influence stays on asks again")

    set_source_state(token, "22.0")
    expect_sim(room, 220, WRITE_TIMEOUT_SECONDS)
    print("OK: a changed temperature is sent")

    write_sim(strategy, 3)
    set_source_state(token, "23.0")
    time.sleep(WRITE_TIMEOUT_SECONDS)
    if read_sim(room) != 220:
        raise SystemExit("Temperature was sent although the strategy is 3")
    if writer_status(token, entry_id, 1)["blocked_by_control_strategy"] != 3:
        raise SystemExit("Diagnostics don't show the blocking strategy")
    print("OK: nothing is sent at another strategy")

    write_sim(strategy, 1)
    check_fallback(token, entry_id)
    configure_circuit(
        token, entry_id, 1, {"current_temp_source": "none", "room_influence": False}
    )
    expect_sim(room, 0)
    expect_sim(strategy, 0)
    print("OK: switching off resets temperature and strategy")


def check_fallback(token: str, entry_id: str) -> None:
    room, setpoint = ROOM_REGISTERS[1], SETPOINT_REGISTERS[1]
    write_sim(setpoint, 215)
    set_source_state(token, "3.0")
    expect_sim(room, 215, FALLBACK_TIMEOUT_SECONDS)
    if not writer_status(token, entry_id, 1)["fallback_active"]:
        raise SystemExit("Diagnostics don't show the fallback")
    wait_for_current_temperature(token, None)
    print("OK: an unusable source sends the room setpoint after 5 minutes")

    write_sim(setpoint, 200)
    expect_sim(room, 200, WRITE_TIMEOUT_SECONDS)
    print("OK: a changed room setpoint is sent during the fallback")

    set_source_state(token, "22.5")
    expect_sim(room, 225)
    if writer_status(token, entry_id, 1)["fallback_active"]:
        raise SystemExit("The fallback didn't end when the source recovered")
    print("OK: a recovered source is sent again right away")
    set_source_state(token, "23.0")


def wait_for_current_temperature(token: str, expected: float | None) -> None:
    deadline = time.monotonic() + STATE_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        states = request("GET", "/api/states", token=token)
        climate = next(
            s
            for s in states
            if s["entity_id"].startswith("climate.")
            and s["entity_id"].endswith("_heating_circuit_1")
        )
        current = climate["attributes"].get("current_temperature")
        if current == expected:
            return
        time.sleep(3)
    raise SystemExit(f"current_temperature is {current}, expected {expected}")


def registered_entity(token: str, entry_id: str, key: str) -> dict:
    """The entity registry's entry of the entity with a register's key."""
    registry = ws_command(token, {"type": "config/entity_registry/list"})["result"]
    return next(e for e in registry if e.get("unique_id") == f"{entry_id}_{key}")


def set_entity_disabled(token: str, entry_id: str, key: str, disabled: bool) -> str:
    """Enables or disables an entity as a user would; returns its entity ID.
    Home Assistant reloads the entry on its own after enabling."""
    entity_id = registered_entity(token, entry_id, key)["entity_id"]
    answer = ws_command(
        token,
        {
            "type": "config/entity_registry/update",
            "entity_id": entity_id,
            "disabled_by": "user" if disabled else None,
        },
    )
    if not answer.get("success"):
        raise SystemExit(f"Changing {entity_id} in the entity registry failed: {answer}")
    return entity_id


def check_reading_room_sensor(token: str, entry_id: str) -> None:
    room, setpoint = ROOM_REGISTERS[1], SETPOINT_REGISTERS[1]
    sensor_keys = ("current_room_temp_hc1", "read_setpoint_hc1")
    room_sensor = "_room_temperature_heating_circuit_1"
    setpoint_sensor = "_current_room_setpoint_heating_circuit_1"

    def unknown(state: dict) -> bool:
        return state["state"] == "unknown"

    def reads(expected: float):
        def check(state: dict) -> bool:
            try:
                return float(state["state"]) == expected
            except ValueError:
                return False

        return check

    for key in sensor_keys:
        if registered_entity(token, entry_id, key)["disabled_by"] != "integration":
            raise SystemExit(f"The sensor {key} isn't disabled by default")
    own_sensors = [
        set_entity_disabled(token, entry_id, key, False) for key in sensor_keys
    ]
    # No source is chosen, so the climate entity doesn't read the register.
    wait_for_attribute(token, room_sensor, unknown)
    wait_for_attribute(token, setpoint_sensor, reads(read_sim(setpoint) / 10))
    print("OK: the room sensors can be enabled, register value 0 is no room temperature")

    configure_circuit(
        token, entry_id, 1, {"current_temp_source": "modbus", "room_influence": False}
    )
    wait_for_current_temperature(token, None)
    print("OK: register value 0 is shown as no current temperature")

    write_sim(room, 215)
    wait_for_current_temperature(token, 21.5)
    wait_for_attribute(token, room_sensor, reads(21.5))
    print("OK: a room sensor's value is shown")

    configure_circuit(
        token, entry_id, 1, {"current_temp_source": "none", "room_influence": False}
    )
    write_sim(room, 220)
    wait_for_attribute(token, room_sensor, reads(22.0))
    wait_for_current_temperature(token, None)
    print("OK: the room temperature sensor reads the register without a chosen source")

    form = open_circuit_form(token, entry_id, 1)
    excluded = form_fields(form)["current_temp_entity_id"]["selector"]["entity"].get(
        "exclude_entities", []
    )
    if sorted(excluded) != sorted(own_sensors):
        raise SystemExit(f"The circuit's own sensors are offered as a source: {excluded}")
    print("OK: the circuit's own sensors aren't offered as a source")

    # While sending, the register holds the value of the entity sent.
    write_sim(room, 0)
    set_source_state(token, "23.0")
    configure_circuit(
        token,
        entry_id,
        1,
        {
            "current_temp_source": "entity_write",
            "current_temp_entity_id": SOURCE_ENTITY,
            "room_influence": False,
        },
    )
    expect_sim(room, 230)
    wait_for_current_temperature(token, 23.0)
    # The changed setpoint shows that the register was polled since.
    write_sim(setpoint, 205)
    wait_for_attribute(token, setpoint_sensor, reads(20.5))
    if not unknown(entity_state(token, room_sensor)):
        raise SystemExit("The room temperature sensor shows the value sent")
    print("OK: the room temperature sensor has no value while a temperature is sent")

    configure_circuit(
        token, entry_id, 1, {"current_temp_source": "none", "room_influence": False}
    )
    expect_sim(room, 0)
    write_sim(setpoint, 200)
    for key in sensor_keys:
        set_entity_disabled(token, entry_id, key, True)


def check_schema_card(token: str, entry_id: str) -> None:
    """The system diagram card and the dashboard strategy are served, and
    their WebSocket command lists the components found with their entities."""
    for script, marker in (
        ("hoval-schema-card.js", b"hoval-schema-card"),
        ("hoval-dashboard-strategy.js", b"ll-strategy-dashboard-"),
    ):
        with urllib.request.urlopen(f"{HA_URL}/hoval_unofficial/{script}", timeout=30) as resp:
            if marker not in resp.read():
                raise SystemExit(f"The script {script} is not served")
    answer = ws_command(token, {"type": "hoval_unofficial/schema", "entry_id": entry_id})
    if not answer.get("success"):
        raise SystemExit(f"The schema command failed: {answer}")
    schema = answer["result"]
    if [c["number"] for c in schema["circuits"]] != [1, 2, 3]:
        raise SystemExit(f"The schema doesn't list the three circuits: {schema['circuits']}")
    if not (schema["hot_water"] or {}).get("water_heater", "").startswith("water_heater."):
        raise SystemExit(f"The schema doesn't list hot water: {schema['hot_water']}")
    if schema["buffers"]:
        raise SystemExit(f"The schema lists a buffer that wasn't found: {schema['buffers']}")
    if not (schema["heat_pump"]["status"] or "").startswith("sensor."):
        raise SystemExit(f"The schema doesn't list the heat pump status: {schema['heat_pump']}")
    entities = schema["entities"]
    if entities.get("heating_circuit_1") != schema["circuits"][0]["climate"]:
        raise SystemExit(f"The schema's entities don't list the first circuit: {entities}")
    if "smart_grid_trigger" in entities:
        raise SystemExit("The schema's entities list a disabled entity")
    unknown = ws_command(token, {"type": "hoval_unofficial/schema", "entry_id": "missing"})
    if unknown.get("success"):
        raise SystemExit("The schema command answered for an unknown entry")
    print("OK: the diagram card and the dashboard are served, the schema lists the components")


def meter_sensor_disabled_by(token: str, entry_id: str) -> str | None:
    answer = ws_command(token, {"type": "config/entity_registry/list"})
    return next(
        e["disabled_by"]
        for e in answer["result"]
        if e.get("unique_id") == f"{entry_id}_cop"
    )


def check_heat_pump_controller(token: str, entry_id: str) -> None:
    """Status codes are read by the chosen controller; without energy
    meters (ECR461) their sensors are disabled, and enabled again on WFA."""
    status = "_heat_pump_status"
    write_sim(HEAT_PUMP_STATUS, 10)
    wait_for_attribute(token, status, lambda s: s["state"] == "unknown_status")
    submit_general_and_wait_for_reload(
        token, entry_id, {"heat_pump_controller": "ecr461"}
    )
    wait_for_attribute(token, status, lambda s: s["state"] == "heating_mode")
    if meter_sensor_disabled_by(token, entry_id) != "integration":
        raise SystemExit("The COP sensor wasn't disabled for the ECR461")
    schema = ws_command(token, {"type": "hoval_unofficial/schema", "entry_id": entry_id})["result"]
    if schema["meters"] or schema["heat_pump"]["cop"] or schema["heat_pump"]["power"]:
        raise SystemExit(f"The schema lists meter values for the ECR461: {schema['heat_pump']}")
    submit_general_and_wait_for_reload(
        token, entry_id, {"heat_pump_controller": "wfa"}
    )
    wait_for_attribute(token, status, lambda s: s["state"] == "unknown_status")
    if meter_sensor_disabled_by(token, entry_id) is not None:
        raise SystemExit("The COP sensor wasn't enabled again for the WFA")
    schema = ws_command(token, {"type": "hoval_unofficial/schema", "entry_id": entry_id})["result"]
    if not schema["meters"] or not schema["heat_pump"]["cop"]:
        raise SystemExit(f"The schema lacks the meter values for the WFA: {schema['heat_pump']}")
    write_sim(HEAT_PUMP_STATUS, 0)
    print("OK: status codes follow the controller, meter sensors are disabled and enabled")


def check_status_counters(token: str, entry_id: str) -> None:
    """The defrost cycles count each change of the status to defrost, the
    compressor runtime in heating counts while the status is heating."""
    defrosts = "_defrost_cycles"
    runtime = "_compressor_runtime_heating"
    wait_for_attribute(token, defrosts, lambda s: s["state"] == "0")
    # The ECR461 check before already counted some heating.
    before = float(entity_state(token, runtime)["state"])
    entity_state(token, "_compressor_runtime_hot_water")
    if any(
        s["entity_id"].endswith("_compressor_runtime_cooling")
        for s in request("GET", "/api/states", token=token)
    ):
        raise SystemExit("The cooling runtime is enabled although cooling is off")
    write_sim(HEAT_PUMP_STATUS, 8)
    wait_for_attribute(token, defrosts, lambda s: s["state"] == "1")
    write_sim(HEAT_PUMP_STATUS, 1)
    # Counted in whole minutes, shown in hours.
    wait_for_attribute(token, runtime, lambda s: float(s["state"]) > before)
    counted = float(entity_state(token, runtime)["state"])
    write_sim(HEAT_PUMP_STATUS, 8)
    wait_for_attribute(token, defrosts, lambda s: s["state"] == "2")
    write_sim(HEAT_PUMP_STATUS, 0)
    # Kept across a reload.
    request("POST", f"/api/config/config_entries/entry/{entry_id}/reload", token=token)
    wait_until_polling(token)
    wait_for_attribute(token, defrosts, lambda s: s["state"] == "2")
    wait_for_attribute(token, runtime, lambda s: float(s["state"]) >= counted)
    print("OK: defrost cycles and compressor runtime are counted and kept across a reload")


def check_dhw_bottom_sensor(token: str, entry_id: str) -> None:
    """The hot water tank's bottom sensor reads 0 without the sensor; it is
    found when the installation options are saved, e.g. after fitting it."""
    states = request("GET", "/api/states", token=token)
    if any(s["entity_id"].endswith(DHW_BOTTOM_SENSOR) for s in states):
        raise SystemExit("The hot water bottom sensor exists although it reads 0")
    write_sim(DHW_BOTTOM_TEMP, 412)
    submit_general_and_wait_for_reload(token, entry_id, {})
    wait_for_attribute(token, DHW_BOTTOM_SENSOR, lambda s: s["state"] == "41.2")
    print("OK: the hot water bottom sensor is found when the installation options are saved")


def entry_devices(token: str, entry_id: str) -> list[dict]:
    return [
        device
        for device in ws_command(token, {"type": "config/device_registry/list"})["result"]
        if device.get("config_entry_id") == entry_id
        or entry_id in device.get("config_entries", ())
    ]


def entry_device(token: str, entry_id: str, module: str | None = None) -> dict | None:
    """The installation's device, or a module's (e.g. "solar_module_80")."""
    identifier = entry_id if module is None else f"{entry_id}_{module}"
    return next(
        (
            device
            for device in entry_devices(token, entry_id)
            if ["hoval_unofficial", identifier] in device["identifiers"]
        ),
        None,
    )


def check_module_device(token: str, entry_id: str, module: str, name: str) -> dict:
    """A module's device is named after the installation and the module and
    connected through the installation's device."""
    device = entry_device(token, entry_id, module)
    installation = entry_device(token, entry_id)
    if device is None or installation is None:
        raise SystemExit(f"The device of {module} or of the installation is missing")
    if device["name"] != f"{ENTRY_NAME} {name}":
        raise SystemExit(f"The device of {module} is named {device['name']!r}")
    if device["via_device_id"] != installation["id"]:
        raise SystemExit(f"The device of {module} isn't connected through the installation")
    return device


def check_solar_module(token: str, entry_id: str) -> None:
    """The solar modules' registers read 0 on the simulator, so no module
    is found; one is found at its UnitId when the experimental functions are
    saved."""

    def options() -> dict:
        return request(
            "GET", f"/api/diagnostics/config_entry/{entry_id}", token=token
        )["data"]["config_entry"]["options"]

    def reads(expected: float):
        def check(state: dict) -> bool:
            try:
                return abs(float(state["state"]) - expected) < 0.001
            except ValueError:
                return False

        return check

    def entity_ids() -> list[str]:
        return [s["entity_id"] for s in request("GET", "/api/states", token=token)]

    def registered_solar_entities() -> list[dict]:
        return [
            entity
            for entity in ws_command(token, {"type": "config/entity_registry/list"})[
                "result"
            ]
            if "_solar_" in entity["entity_id"]
        ]

    if options().get("solar_modules") != []:
        raise SystemExit(f"A solar module was found although there is none: {options()}")
    if registered_solar_entities():
        raise SystemExit("Solar entities exist without a solar module")
    print("OK: without a solar module, it has no entities")

    write_sim(SOLAR_COLLECTOR_TEMP, 853)
    write_sim(SOLAR_STORAGE_BOTTOM, 412)
    write_sim(SOLAR_COLLECTOR_POWER, 27)
    write_sim(SOLAR_YIELD_TOTAL[0], 1)
    write_sim(SOLAR_YIELD_TOTAL[1], 4464)
    write_sim(SOLAR_STATUS, 1)
    write_sim(SOLAR_FLOW_RATE, 345)
    submit_form(token, open_options_step(token, entry_id, "experimental"), {})
    collector = "_solar_module_collector_temperature"
    wait_for_attribute(token, collector, reads(85.3))
    wait_for_attribute(token, "_solar_module_storage_tank_temperature_bottom", reads(41.2))
    wait_for_attribute(token, "_solar_module_collector_power", reads(2.7))
    wait_for_attribute(token, "_solar_module_collector_total_yield", reads(70000))
    wait_for_attribute(token, "_solar_circuit_flow_rate", reads(3.45))
    wait_for_attribute(token, "_solar_control_status", lambda s: s["state"] == "charging")
    ids = entity_ids()
    for disabled in (
        "_solar_module_storage_tank_temperature_top",
        "_solar_module_collector_partial_yield",
    ):
        if any(i.endswith(disabled) for i in ids):
            raise SystemExit(f"{disabled} is enabled")
    registered = [entity["entity_id"] for entity in registered_solar_entities()]
    if not any(i.endswith("_solar_module_storage_tank_temperature_top") for i in registered):
        raise SystemExit("A solar sensor without a value isn't offered disabled")
    if any("_2_" in i for i in registered):
        raise SystemExit(f"A second collector or storage tank has entities: {registered}")
    dump = request("GET", f"/api/diagnostics/config_entry/{entry_id}", token=token)[
        "data"
    ]["solar_module_registers"]
    if dump != {"80": dump["80"]} or (
        dump["80"][str(SOLAR_COLLECTOR_TEMP)][0] != 853
        or dump["80"][str(SOLAR_STATUS)][2] != 412
    ):
        raise SystemExit(f"Diagnostics lack the solar module's registers: {dump}")
    if options().get("solar_modules") != [80]:
        raise SystemExit(f"The solar module wasn't found at UnitId 80: {options()}")
    print("OK: the solar module is found at its UnitId and its sensors are shown")

    device = check_module_device(token, entry_id, "solar_module_80", "Solar module")
    elsewhere = [
        entity["entity_id"]
        for entity in registered_solar_entities()
        if entity["device_id"] != device["id"]
    ]
    if elsewhere:
        raise SystemExit(f"Solar entities outside the solar module's device: {elsewhere}")
    print("OK: the solar module is a device of its own, connected through the controller")

    # A second collector is numbered, and so is the first one then.
    write_sim(SOLAR_COLLECTOR_2_TEMP, 601)
    submit_form(token, open_options_step(token, entry_id, "experimental"), {})
    wait_for_attribute(token, "_solar_module_collector_2_temperature", reads(60.1))
    name = wait_for_attribute(
        token,
        collector,
        lambda s: s["attributes"].get("friendly_name", "").endswith("1 temperature"),
    )["attributes"]["friendly_name"]
    if not name.endswith("Solar module Collector 1 temperature"):
        raise SystemExit(f"The first of two collectors isn't numbered: {name}")
    if sorted(options().get("solar_sensors", [])) != [
        "solar_collector_temp_80_1",
        "solar_collector_temp_80_2",
        "solar_storage_bottom_80_1",
    ]:
        raise SystemExit(f"Solar sensors detected wrongly: {options()}")
    print("OK: a second solar collector is found and numbered")


def check_ventilation_module(token: str, entry_id: str) -> None:
    """No ventilation module is found while its registers read 0; it is
    found at its UnitId when the experimental functions are saved, and its
    fan entity switches the operating mode and sets the airflow."""

    def options() -> dict:
        return request(
            "GET", f"/api/diagnostics/config_entry/{entry_id}", token=token
        )["data"]["config_entry"]["options"]

    if options().get("ventilation_modules") != []:
        raise SystemExit(f"A ventilation module was found although there is none: {options()}")
    if any(s["entity_id"].startswith("fan.") for s in request("GET", "/api/states", token=token)):
        raise SystemExit("A fan exists without a ventilation module")
    print("OK: without a ventilation module, there is no fan")

    write_sim(VENTILATION_EXTRACT_AIR_TEMP, 215)
    write_sim(VENTILATION_MODE, 1)
    write_sim(VENTILATION_NORMAL_MODULATION, 60)
    write_sim(VENTILATION_STATUS, 1)
    submit_form(token, open_options_step(token, entry_id, "experimental"), {})
    fan = wait_for_attribute(token, VENTILATION_FAN, lambda s: s["state"] == "on")
    if fan["attributes"].get("preset_mode") != "week1" or "percentage" in fan["attributes"]:
        raise SystemExit(f"The fan doesn't show week 1 without an airflow: {fan}")
    wait_for_attribute(token, "_ventilation_extract_air_temperature", lambda s: s["state"] == "21.5")
    wait_for_attribute(token, "_ventilation_status", lambda s: s["state"] == "normal")
    if options().get("ventilation_modules") != [520]:
        raise SystemExit(f"The ventilation module wasn't found at UnitId 520: {options()}")
    check_module_device(token, entry_id, "ventilation_module_520", "Ventilation")
    print("OK: the ventilation module is found at its UnitId and is a device of its own")

    call_service(token, "fan", "set_preset_mode", {"entity_id": VENTILATION_FAN, "preset_mode": "constant"})
    expect_sim(VENTILATION_MODE, 4)
    wait_for_attribute(token, VENTILATION_FAN, lambda s: s["attributes"].get("percentage") == 60)
    call_service(token, "fan", "set_percentage", {"entity_id": VENTILATION_FAN, "percentage": 10})
    expect_sim(VENTILATION_NORMAL_MODULATION, 15)
    call_service(token, "fan", "turn_off", {"entity_id": VENTILATION_FAN})
    expect_sim(VENTILATION_MODE, 0)
    call_service(token, "fan", "turn_on", {"entity_id": VENTILATION_FAN})
    expect_sim(VENTILATION_MODE, 4)
    print("OK: the fan switches the operating mode and sets the airflow, at least 15 %")

    dump = request("GET", f"/api/diagnostics/config_entry/{entry_id}", token=token)[
        "data"
    ]["ventilation_module_registers"]
    if dump["520"][str(VENTILATION_MODE)][11] != 215:
        raise SystemExit(f"Diagnostics lack the ventilation module's registers: {dump}")
    print("OK: diagnostics contain the ventilation module's registers")


def check_sensor_detection(token: str, entry_id: str) -> None:
    room, strategy = ROOM_REGISTERS[2], STRATEGY_REGISTERS[2]
    write_sim(room, 200)
    form = open_circuit_form(token, entry_id, 2)
    if "entity_write" in source_options(form):
        raise SystemExit("Sending is offered although a room sensor was found")
    if form_fields(form)["room_influence"].get("default") is not False:
        raise SystemExit("Strategy change is not offered for a found room sensor")
    result = submit_form(
        token, form, {"current_temp_source": "modbus", "room_influence": True}
    )
    if result.get("type") != "create_entry":
        raise SystemExit(f"Options flow did not save: {result}")
    expect_sim(strategy, 1)
    print("OK: a room sensor is detected and strategy 1 is offered")

    write_sim(STRATEGY_REGISTERS[3], 2)
    if "entity_write" in source_options(open_circuit_form(token, entry_id, 3)):
        raise SystemExit("Sending is offered at strategy 2")
    write_sim(STRATEGY_REGISTERS[3], 1)
    form = open_circuit_form(token, entry_id, 3)
    if form_fields(form)["room_influence"].get("default") is not True:
        raise SystemExit("The checkbox doesn't reflect strategy 1")
    if "modbus" not in source_options(form):
        raise SystemExit("Reading the controller's sensor is not offered")
    print("OK: the offers follow the control strategy")

    # Room influence without any room temperature is refused.
    write_sim(STRATEGY_REGISTERS[3], 0)
    form = open_circuit_form(token, entry_id, 3)
    result = submit_form(
        token, form, {"current_temp_source": "none", "room_influence": True}
    )
    if result.get("errors", {}).get("base") != "room_influence_without_temperature":
        raise SystemExit(f"Room influence without a room temperature was accepted: {result}")
    time.sleep(2)
    if read_sim(STRATEGY_REGISTERS[3]) != 0:
        raise SystemExit("Strategy was changed although saving was refused")
    print("OK: room influence without a room temperature is refused")


def call_service(token: str, domain: str, service: str, data: dict) -> None:
    request("POST", f"/api/services/{domain}/{service}", body=data, token=token)


def entity_state(token: str, suffix: str) -> dict:
    states = request("GET", "/api/states", token=token)
    return next(s for s in states if s["entity_id"].endswith(suffix))


def wait_for_attribute(token: str, suffix: str, check) -> dict:
    deadline = time.monotonic() + STATE_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        try:
            state = entity_state(token, suffix)
        except StopIteration:
            state = None
        if state is not None and check(state):
            return state
        time.sleep(2)
    raise SystemExit(f"{suffix} did not reach the expected state: {state}")


def check_cooling(token: str, entry_id: str) -> None:
    climate = "_heating_circuit_1"
    number = "_cooling_flow_setpoint_heating_circuit_1"
    if "cool" in entity_state(token, climate)["attributes"]["hvac_modes"]:
        raise SystemExit("Cooling is offered although the strategy has no cooling")

    write_sim(STRATEGY_REGISTERS[1], 4)
    write_sim(COOLING_FLOW_MIN_HC1, 160)
    configure_circuit(token, entry_id, 1, {"current_temp_source": "none"})
    wait_until_polling(token)
    if "cool" in entity_state(token, "climate.e2e_heat_pump_heating_circuit_1")[
        "attributes"
    ]["hvac_modes"]:
        raise SystemExit("Cooling is offered although cooling is turned off")
    states = {s["entity_id"] for s in request("GET", "/api/states", token=token)}
    if any(eid.endswith(number) for eid in states):
        raise SystemExit("The cooling flow setpoint exists although cooling is off")
    print("OK: without the cooling option, strategy 4 is handled like 0")

    # Cooling turned on at the controller shows, and can be left but not
    # chosen again.
    climate_entity = "climate.e2e_heat_pump_heating_circuit_1"
    write_sim(COOLING_FLOW_SETPOINT_HC1, 200)
    wait_for_attribute(token, climate_entity, lambda s: s["state"] == "cool")
    call_service(
        token, "climate", "set_hvac_mode", {"entity_id": climate_entity, "hvac_mode": "heat"}
    )
    expect_sim(COOLING_FLOW_SETPOINT_HC1, 0)
    expect_sim(MODE_REGISTER_HC1, 4)
    wait_for_attribute(
        token,
        climate_entity,
        lambda s: s["state"] == "heat" and "cool" not in s["attributes"]["hvac_modes"],
    )
    print("OK: without the cooling option, cooling set at the controller shows and can be left")

    set_experimental(token, entry_id, cooling=True)
    wait_for_attribute(token, climate, lambda s: "cool" in s["attributes"]["hvac_modes"])
    wait_for_attribute(
        token,
        "sensor.e2e_heat_pump_current_cooling_power",
        lambda s: s["state"] not in ("unavailable", "unknown"),
    )
    print("OK: turning cooling on enables the cooling sensors")
    state = wait_for_attribute(token, number, lambda s: s["state"] == "18.0")
    if state["attributes"]["min"] != 16 or state["attributes"]["max"] != 25:
        raise SystemExit(f"Cooling flow range is wrong: {state['attributes']}")
    print("OK: saving the circuit finds cooling and the minimum flow temperature")

    configure_circuit(
        token,
        entry_id,
        1,
        {
            "current_temp_source": "entity_write",
            "current_temp_entity_id": SOURCE_ENTITY,
            "room_influence": True,
        },
    )
    expect_sim(STRATEGY_REGISTERS[1], 5)
    expect_sim(ROOM_REGISTERS[1], 230)
    wait_until_polling(token)
    wait_for_attribute(token, climate, lambda s: "cool" in s["attributes"]["hvac_modes"])
    configure_circuit(
        token, entry_id, 1, {"current_temp_source": "none", "room_influence": False}
    )
    expect_sim(STRATEGY_REGISTERS[1], 4)
    expect_sim(ROOM_REGISTERS[1], 0)
    wait_until_polling(token)
    wait_for_attribute(token, climate, lambda s: "cool" in s["attributes"]["hvac_modes"])
    state = wait_for_attribute(token, number, lambda s: s["state"] == "18.0")
    print("OK: room influence switches between strategies 4 and 5")

    number_id = state["entity_id"]
    climate_id = entity_state(token, climate)["entity_id"]
    write_sim(MODE_REGISTER_HC1, 1)
    write_sim(HEATING_CONSTANT_FLOW_HC1, 690)
    call_service(token, "number", "set_value", {"entity_id": number_id, "value": 20})
    time.sleep(3)
    if read_sim(COOLING_FLOW_SETPOINT_HC1) != 0:
        raise SystemExit("The cooling flow setpoint was written while not cooling")

    call_service(
        token, "climate", "set_hvac_mode", {"entity_id": climate_id, "hvac_mode": "cool"}
    )
    expect_sim(COOLING_FLOW_SETPOINT_HC1, 200)
    if read_sim(HEATING_CONSTANT_FLOW_HC1) != 0:
        raise SystemExit("Cooling didn't set the constant heating flow setpoint to 0")
    if read_sim(MODE_REGISTER_HC1) != 1:
        raise SystemExit("Cooling changed the operating mode")
    state = wait_for_attribute(token, climate, lambda s: s["state"] == "cool")
    if "temperature" in state["attributes"]:
        raise SystemExit("A target temperature is shown while cooling")
    print("OK: cool sets heating flow 0 and writes the cooling flow, mode unchanged")

    call_service(token, "number", "set_value", {"entity_id": number_id, "value": 21})
    expect_sim(COOLING_FLOW_SETPOINT_HC1, 210)
    print("OK: a changed flow temperature is sent while cooling")

    call_service(
        token, "climate", "set_hvac_mode", {"entity_id": climate_id, "hvac_mode": "heat"}
    )
    expect_sim(COOLING_FLOW_SETPOINT_HC1, 0)
    expect_sim(MODE_REGISTER_HC1, 4)
    if read_sim(HEATING_CONSTANT_FLOW_HC1) != 0:
        raise SystemExit("Turning cooling off changed the constant heating flow setpoint")
    print("OK: heat turns cooling off, then writes the operating mode")

    write_sim(STRATEGY_REGISTERS[1], 0)
    try:
        call_service(
            token, "climate", "set_hvac_mode", {"entity_id": climate_id, "hvac_mode": "cool"}
        )
    except urllib.error.HTTPError:
        pass
    else:
        raise SystemExit("Cooling was accepted although the strategy has no cooling")
    if read_sim(COOLING_FLOW_SETPOINT_HC1) != 0:
        raise SystemExit("Cooling was written although the strategy has no cooling")
    print("OK: cooling is refused once the strategy no longer includes it")

    # Turning the cooling option off while the circuit cools.
    write_sim(STRATEGY_REGISTERS[1], 4)
    configure_circuit(token, entry_id, 1, {"current_temp_source": "none"})
    wait_until_polling(token)
    write_sim(COOLING_FLOW_SETPOINT_HC1, 200)
    form = open_options_step(token, entry_id, "experimental")
    confirm = submit_form(token, form, {"experimental_cooling": False})
    if confirm.get("step_id") != "confirm_cooling_off":
        raise SystemExit(f"Turning cooling off while cooling was not confirmed: {confirm}")
    if confirm["description_placeholders"].get("circuits") != "1":
        raise SystemExit(f"The cooling circuits are not named: {confirm}")
    if read_sim(COOLING_FLOW_SETPOINT_HC1) != 200:
        raise SystemExit("Cooling was turned off before the confirmation")
    result = submit_form(token, confirm, {})
    if result.get("type") != "create_entry":
        raise SystemExit(f"Confirming did not save: {result}")
    if read_sim(COOLING_FLOW_SETPOINT_HC1) != 0:
        raise SystemExit("Cooling was not turned off before saving")
    wait_until_polling(token)
    wait_for_attribute(
        token, climate, lambda s: "cool" not in s["attributes"]["hvac_modes"]
    )
    print("OK: turning the cooling option off turns cooling off first, once confirmed")
    write_sim(STRATEGY_REGISTERS[1], 0)
    configure_circuit(token, entry_id, 1, {"current_temp_source": "none"})
    wait_until_polling(token)


def check_weather_cooling(token: str, entry_id: str) -> None:
    """Strategy 0 cooling by the outdoor temperature, seen in the status."""
    climate = "climate.e2e_heat_pump_heating_circuit_1"
    write_sim(MODE_REGISTER_HC1, 4)
    write_sim(SETPOINT_REGISTERS[1], 215)
    write_sim(COOLING_ROOM_NORMAL_HC1, 245)
    write_sim(COOLING_ROOM_ECO_HC1, 270)
    write_sim(STATUS_HC1, 1)
    wait_for_attribute(
        token,
        climate,
        lambda s: s["attributes"].get("hvac_action") == "heating"
        and s["attributes"].get("temperature") == 21.5,
    )
    heating_normal = read_sim(NORMAL_SETPOINT_HC1)

    write_sim(STATUS_HC1, 9)
    state = wait_for_attribute(
        token,
        climate,
        lambda s: s["attributes"].get("hvac_action") == "cooling"
        and s["attributes"].get("temperature") == 24.5,
    )
    if state["state"] != "heat" or "cool" in state["attributes"]["hvac_modes"]:
        raise SystemExit(f"Weather-compensated cooling changed the modes: {state}")
    try:
        call_service(
            token, "climate", "set_temperature", {"entity_id": climate, "temperature": 25}
        )
    except urllib.error.HTTPError:
        pass
    else:
        raise SystemExit("A cooling room setpoint was accepted without the cooling option")
    if read_sim(COOLING_ROOM_NORMAL_HC1) != 245:
        raise SystemExit("A cooling room setpoint was written without the cooling option")
    print("OK: weather-compensated cooling shows its room setpoint, read-only without the option")

    set_experimental(token, entry_id, cooling=True)
    wait_for_attribute(token, climate, lambda s: s["attributes"].get("temperature") == 24.5)
    call_service(
        token, "climate", "set_temperature", {"entity_id": climate, "temperature": 25}
    )
    expect_sim(COOLING_ROOM_NORMAL_HC1, 250)
    wait_for_attribute(
        token,
        climate,
        lambda s: s["attributes"].get("temperature") == 25.0
        and s["attributes"].get("temperature_change_pending") is False,
    )
    if read_sim(NORMAL_SETPOINT_HC1) != heating_normal:
        raise SystemExit("Setting a cooling room setpoint changed the heating one")
    call_service(
        token, "climate", "set_hvac_mode", {"entity_id": climate, "hvac_mode": "auto"}
    )
    call_service(
        token, "climate", "set_preset_mode", {"entity_id": climate, "preset_mode": "eco"}
    )
    expect_sim(MODE_REGISTER_HC1, 5)
    wait_for_attribute(token, climate, lambda s: s["attributes"].get("temperature") == 27.0)
    call_service(
        token, "climate", "set_temperature", {"entity_id": climate, "temperature": 26.5}
    )
    expect_sim(COOLING_ROOM_ECO_HC1, 265)
    print("OK: with the cooling option, the cooling room setpoint of the mode is written")

    write_sim(STATUS_HC1, 1)
    wait_for_attribute(
        token,
        climate,
        lambda s: s["attributes"].get("hvac_action") == "heating"
        and s["attributes"].get("temperature") == 21.5,
    )
    print("OK: back in heating operation, the current room setpoint is shown again")
    write_sim(MODE_REGISTER_HC1, 4)
    set_experimental(token, entry_id, cooling=False)


def check_flow_setpoint_raise(token: str, entry_id: str) -> None:
    bounds = ("flow_setpoint_raise_min", "flow_setpoint_raise_max")
    number = "_pump_flow_setpoint_raise_heating_circuit_1"
    switch = "_automatic_flow_setpoint_raise_heating_circuit_1"
    if set(bounds) & set(form_fields(open_circuit_form(token, entry_id, 1))):
        raise SystemExit("The flow setpoint raise is offered before it is turned on")

    write_sim(FLOW_SETPOINT_RAISE_HC1, 5)
    write_sim(FLOW_SETPOINT_RAISE_HC2, 7)
    write_sim(BUFFER_SENSOR, 452)
    set_experimental(token, entry_id, flow_setpoint_raise=True)
    state = wait_for_attribute(token, number, lambda s: s["state"] == "0.5")
    if state["attributes"]["max"] != 3:
        raise SystemExit(f"The raise doesn't have the default range: {state['attributes']}")
    wait_for_attribute(token, switch, lambda s: s["state"] == "off")
    wait_for_attribute(
        token, "_suggested_flow_setpoint_raise_heating_circuit_1", lambda s: True
    )
    print("OK: once turned on, heating circuit 1 gets the raise and its adjustment")

    # Heating circuit 2's raise, offered at its strategy 1, is now remembered.
    write_sim(FLOW_SETPOINT_RAISE_HC2, 20)
    if not set(bounds) <= set(form_fields(open_circuit_form(token, entry_id, 2))):
        raise SystemExit("Heating circuit 2's raise range is not offered")
    form = open_circuit_form(token, entry_id, 1)
    if form["description_placeholders"].get("current_raise") != "0.5":
        raise SystemExit(f"The current raise is not shown: {form['description_placeholders']}")
    result = submit_form(
        token, form, {"current_temp_source": "none", bounds[0]: 2.0, bounds[1]: 1.0}
    )
    if result.get("errors", {}).get("base") != "raise_bounds":
        raise SystemExit(f"A lowest raise above the highest was accepted: {result}")
    configure_circuit(
        token, entry_id, 1, {"current_temp_source": "none", bounds[0]: 0.0, bounds[1]: 2.0}
    )
    wait_for_attribute(token, number, lambda s: s["attributes"].get("max") == 2)
    state = wait_for_attribute(
        token, switch, lambda s: s["attributes"].get("maximum") == 2.0
    )
    print("OK: the range set in the circuit applies to the raise and its adjustment")

    number_id = entity_state(token, number)["entity_id"]
    call_service(token, "number", "set_value", {"entity_id": number_id, "value": 1.3})
    state = entity_state(token, number)
    if state["state"] != "1.3":
        raise SystemExit(f"The written value is not shown right away: {state}")
    expect_sim(FLOW_SETPOINT_RAISE_HC1, 13)
    wait_for_attribute(
        token, number, lambda s: s["attributes"].get("change_pending") is False
    )
    print("OK: a written raise is shown right away and confirmed by the next poll")

    # While the circuit cools, the raise found on the controller applies.
    write_sim(STATUS_HC1, 9)
    # Seen on the next poll.
    expect_sim(FLOW_SETPOINT_RAISE_HC1, 5, timeout=45)
    try:
        call_service(token, "number", "set_value", {"entity_id": number_id, "value": 1.0})
    except urllib.error.HTTPError:
        pass
    else:
        raise SystemExit("The raise could be changed while the circuit cools")
    # The raise from before cooling is kept across a reload.
    request("POST", f"/api/config/config_entries/entry/{entry_id}/reload", token=token)
    wait_until_polling(token)
    write_sim(STATUS_HC1, 1)
    expect_sim(FLOW_SETPOINT_RAISE_HC1, 13, timeout=45)
    print("OK: while cooling, the raise found on the controller applies, then the one from before")

    set_experimental(token, entry_id, flow_setpoint_raise=False)
    expect_sim(FLOW_SETPOINT_RAISE_HC1, 5)
    expect_sim(FLOW_SETPOINT_RAISE_HC2, 7)
    print("OK: turning the raise off restores the raises from before")

    # Without a buffer sensor only the number entity.
    write_sim(BUFFER_SENSOR, 0)
    set_experimental(token, entry_id, flow_setpoint_raise=True)
    wait_for_attribute(token, number, lambda s: s["state"] == "0.5")
    if entity_state(token, switch)["state"] != "unavailable":
        raise SystemExit("The automatic adjustment exists without a buffer sensor")
    print("OK: without a buffer sensor, there is no suggestion or adjustment")
    write_sim(BUFFER_SENSOR, 452)
    set_experimental(token, entry_id, flow_setpoint_raise=True)
    wait_for_attribute(token, switch, lambda s: s["state"] == "off")
    write_sim(FLOW_SETPOINT_RAISE_HC1, 13)

    # Only at strategies 0 and 1: saving the circuit at another one restores.
    write_sim(STRATEGY_REGISTERS[1], 2)
    form = open_circuit_form(token, entry_id, 1)
    if set(bounds) & set(form_fields(form)):
        raise SystemExit("The flow setpoint raise is offered at strategy 2")
    result = submit_form(token, form, {"current_temp_source": "none"})
    if result.get("type") != "create_entry":
        raise SystemExit(f"Options flow did not save: {result}")
    if read_sim(FLOW_SETPOINT_RAISE_HC1) != 5:
        raise SystemExit("The raise was not restored when the strategy changed")
    wait_until_polling(token)
    print("OK: the raise is only offered at strategies 0 and 1")
    write_sim(STRATEGY_REGISTERS[1], 0)
    configure_circuit(token, entry_id, 1, {"current_temp_source": "none"})
    wait_for_attribute(token, number, lambda s: s["state"] == "0.5")
    write_sim(FLOW_SETPOINT_RAISE_HC1, 13)

    # Not with a buffer module.
    write_sim(BUFFER_MODULE_TEMP, 452)
    write_sim(BUFFER_MODULE_TEMP2, 301)
    write_sim(BUFFER_MODULE_SETPOINT, 500)
    form = open_options_step(token, entry_id, "experimental")
    if "experimental_flow_setpoint_raise" in form_fields(form):
        raise SystemExit("The flow setpoint raise is offered with a buffer module")
    result = submit_form(token, form, {})
    if result.get("type") != "create_entry":
        raise SystemExit(f"Experimental functions were not saved: {result}")
    if read_sim(FLOW_SETPOINT_RAISE_HC1) != 5:
        raise SystemExit("The raise was not restored when a buffer module was found")
    wait_until_polling(token)
    print("OK: the raise is not offered with a buffer module")
    wait_for_attribute(token, BUFFER_MODULE_SENSOR, lambda s: s["state"] == "45.2")
    wait_for_attribute(token, BUFFER_MODULE_SENSOR_BOTTOM, lambda s: s["state"] == "30.1")
    wait_for_attribute(token, "_pump_buffer_setpoint", lambda s: s["state"] == "50.0")
    name = entity_state(token, BUFFER_MODULE_SENSOR)["attributes"].get("friendly_name", "")
    if not name.endswith("Buffer Temperature top"):
        raise SystemExit(f"A single buffer module isn't named plainly: {name}")
    check_module_device(token, entry_id, "buffer_module_142", "Buffer")
    print("OK: the buffer module's temperatures and setpoint are shown on its device")

    # Separate heating buffer (module 143, top sensor only) and cooling buffer
    # (module 142, bottom sensor only).
    write_sim(BUFFER_MODULE_TEMP, 0)
    write_sim(BUFFER_MODULE_143_TEMP, 389)
    # Saving the experimental functions detects the modules again.
    submit_form(token, open_options_step(token, entry_id, "experimental"), {})
    wait_for_attribute(
        token, "_heating_buffer_temperature_top", lambda s: s["state"] == "38.9"
    )
    name = entity_state(token, BUFFER_MODULE_SENSOR_BOTTOM)["attributes"].get(
        "friendly_name", ""
    )
    if not name.endswith("Cooling buffer Temperature bottom"):
        raise SystemExit(f"Module 142 isn't named as the cooling buffer: {name}")
    check_module_device(token, entry_id, "buffer_module_142", "Cooling buffer")
    check_module_device(token, entry_id, "buffer_module_143", "Heating buffer")
    states = request("GET", "/api/states", token=token)
    if any(s["entity_id"].endswith("_heating_buffer_temperature_bottom") for s in states):
        raise SystemExit("A buffer sensor without a value is enabled")
    options = request(
        "GET", f"/api/diagnostics/config_entry/{entry_id}", token=token
    )["data"]["config_entry"]["options"]
    expected = {
        "buffer_module_142": True,
        "buffer_module_temp_142_found": False,
        "buffer_module_temp2_142_found": True,
        "buffer_module_143": True,
        "buffer_module_temp2_143_found": False,
    }
    if any(options.get(key) != value for key, value in expected.items()):
        raise SystemExit(f"Buffer sensors detected wrongly: {options}")
    print("OK: separate heating and cooling buffers are found and named")
    write_sim(BUFFER_MODULE_143_TEMP, 0)

    write_sim(BUFFER_MODULE_TEMP2, 0)
    set_experimental(token, entry_id, flow_setpoint_raise=True)
    # Kept like other enabled entities that are no longer provided.
    wait_for_attribute(token, BUFFER_MODULE_SENSOR, lambda s: s["state"] == "unavailable")
    print("OK: without the buffer module, its sensor is unavailable")
    check_stale_module_devices(token, entry_id)
    wait_for_attribute(token, number, lambda s: s["state"] == "0.5")
    write_sim(FLOW_SETPOINT_RAISE_HC1, 13)


def check_stale_module_devices(token: str, entry_id: str) -> None:
    """The device of a module no longer found can be deleted with its
    entities; once it has no entities left, it is removed on its own. The
    installation's device can't be deleted."""

    def remove(device: dict) -> dict:
        return ws_command(
            token,
            {"type": "config/device_registry/remove", "device_id": device["id"]},
        )

    if remove(entry_device(token, entry_id)).get("success"):
        raise SystemExit("The installation's device could be deleted")
    heating_buffer = entry_device(token, entry_id, "buffer_module_143")
    if not remove(heating_buffer).get("success"):
        raise SystemExit("The device of a buffer module no longer found can't be deleted")
    registry = ws_command(token, {"type": "config/entity_registry/list"})["result"]
    if any(e["device_id"] == heating_buffer["id"] for e in registry):
        raise SystemExit("The entities of a deleted module device are left")
    print("OK: the device of a module no longer found can be deleted, the controller's can't")

    cooling_buffer = entry_device(token, entry_id, "buffer_module_142")
    for entity in registry:
        if entity["device_id"] == cooling_buffer["id"] and not entity["disabled_by"]:
            ws_command(
                token,
                {
                    "type": "config/entity_registry/update",
                    "entity_id": entity["entity_id"],
                    "disabled_by": "user",
                },
            )
    request("POST", f"/api/config/config_entries/entry/{entry_id}/reload", token=token)
    wait_until_polling(token)
    if entry_device(token, entry_id, "buffer_module_142") is not None:
        raise SystemExit("The device of a module no longer found is left without entities")
    print("OK: the device of a module no longer found is removed with its last entity")


def set_experimental(token: str, entry_id: str, **functions: bool) -> None:
    """Turns experimental functions on or off; the others stay as they are."""
    form = open_options_step(token, entry_id, "experimental")
    result = submit_form(
        token, form, {f"experimental_{name}": on for name, on in functions.items()}
    )
    if result.get("type") != "create_entry":
        raise SystemExit(f"Experimental functions were not saved: {result}")
    wait_until_polling(token)


def check_constant_control(token: str, entry_id: str) -> None:
    climate = "climate.e2e_heat_pump_heating_circuit_1"
    select = "select.e2e_heat_pump_constant_control_heating_circuit_1"
    heating = "number.e2e_heat_pump_constant_heating_flow_setpoint_heating_circuit_1"
    cooling = "number.e2e_heat_pump_constant_cooling_flow_setpoint_heating_circuit_1"
    write_sim(STRATEGY_REGISTERS[1], 3)
    write_sim(FLOW_MAX_HC1, 450)
    write_sim(HEATING_CONSTANT_FLOW_HC1, 0)
    write_sim(COOLING_FLOW_SETPOINT_HC1, 0)
    form = open_circuit_form(token, entry_id, 1)
    if "current_temp_source" in form_fields(form):
        raise SystemExit("A room temperature source is offered at strategy 3")
    result = submit_form(token, form, {})
    if result.get("type") != "create_entry":
        raise SystemExit(f"Options flow did not save: {result}")
    wait_until_polling(token)
    wait_for_attribute(token, climate, lambda s: s["state"] == "unavailable")
    states = {s["entity_id"] for s in request("GET", "/api/states", token=token)}
    if select in states:
        raise SystemExit("Constant control is offered before it is turned on")
    print("OK: strategy 3 without constant control has no climate entity")

    set_experimental(token, entry_id, constant_control=True, cooling=False)
    state = wait_for_attribute(token, select, lambda s: s["state"] == "off")
    if state["attributes"]["options"] != ["heat", "off"]:
        raise SystemExit(f"Cooling is offered without its option: {state['attributes']}")
    state = wait_for_attribute(token, heating, lambda s: s["state"] == "35.0")
    if state["attributes"]["min"] != 20 or state["attributes"]["max"] != 45:
        raise SystemExit(f"Heating flow range is wrong: {state['attributes']}")
    wait_for_attribute(token, climate, lambda s: s["state"] == "unavailable")
    states = {s["entity_id"] for s in request("GET", "/api/states", token=token)}
    if cooling in states:
        raise SystemExit("The cooling flow setpoint exists without its option")
    print("OK: constant control replaces the climate entity once turned on")

    set_experimental(token, entry_id, cooling=True)
    state = wait_for_attribute(token, select, lambda s: s["state"] == "off")
    if state["attributes"]["options"] != ["heat", "off", "cool"]:
        raise SystemExit(f"Cooling is not offered: {state['attributes']}")
    wait_for_attribute(token, cooling, lambda s: s["state"] == "20.0")
    print("OK: cooling is offered with its own option")

    call_service(token, "select", "select_option", {"entity_id": select, "option": "heat"})
    state = entity_state(token, select)
    if state["state"] != "heat" or state["attributes"]["change_pending"] is not True:
        raise SystemExit(f"The chosen mode is not shown right away: {state}")
    time.sleep(5)
    if read_sim(HEATING_CONSTANT_FLOW_HC1) != 0:
        raise SystemExit("The heating setpoint was written without a pause")
    expect_sim(HEATING_CONSTANT_FLOW_HC1, 350, timeout=30)
    if read_sim(COOLING_FLOW_SETPOINT_HC1) != 0:
        raise SystemExit("The cooling setpoint is not 0 while heating")
    wait_for_attribute(
        token,
        select,
        lambda s: s["state"] == "heat" and s["attributes"]["change_pending"] is False,
    )
    print("OK: heating writes cooling 0 first and the heating setpoint after a pause")

    call_service(token, "number", "set_value", {"entity_id": heating, "value": 40})
    expect_sim(HEATING_CONSTANT_FLOW_HC1, 400)
    call_service(token, "number", "set_value", {"entity_id": cooling, "value": 21})
    time.sleep(3)
    if read_sim(COOLING_FLOW_SETPOINT_HC1) != 0:
        raise SystemExit("The cooling setpoint was written while heating")
    if entity_state(token, cooling)["state"] != "21.0":
        raise SystemExit("The cooling setpoint was not kept")
    print("OK: only the setpoint of the active mode is written")

    write_sim(HEATING_CONSTANT_FLOW_HC1, 380)
    wait_for_attribute(token, heating, lambda s: s["state"] == "38.0")
    print("OK: a setpoint changed on the controller is taken over")

    call_service(token, "select", "select_option", {"entity_id": select, "option": "cool"})
    expect_sim(HEATING_CONSTANT_FLOW_HC1, 0)
    expect_sim(COOLING_FLOW_SETPOINT_HC1, 210, timeout=30)
    wait_for_attribute(
        token,
        select,
        lambda s: s["state"] == "cool" and s["attributes"]["change_pending"] is False,
    )
    print("OK: cooling writes heating 0 first and the cooling setpoint after a pause")

    write_sim(HEATING_CONSTANT_FLOW_HC1, 300)
    wait_for_attribute(token, select, lambda s: s["state"] == "unknown")
    print("OK: both setpoints above 0 are shown as unknown")

    call_service(token, "select", "select_option", {"entity_id": select, "option": "off"})
    expect_sim(HEATING_CONSTANT_FLOW_HC1, 0)
    expect_sim(COOLING_FLOW_SETPOINT_HC1, 0)
    wait_for_attribute(token, select, lambda s: s["state"] == "off")
    if entity_state(token, heating)["state"] != "38.0":
        raise SystemExit("Off changed the kept heating setpoint")
    print("OK: off writes both setpoints 0 and keeps them")

    write_sim(STRATEGY_REGISTERS[1], 0)
    configure_circuit(token, entry_id, 1, {"current_temp_source": "none"})
    wait_until_polling(token)
    set_experimental(token, entry_id, constant_control=False, cooling=False)
    wait_for_attribute(token, climate, lambda s: s["state"] != "unavailable")


def check_room_influence_off(token: str, entry_id: str) -> None:
    configure_circuit(
        token,
        entry_id,
        1,
        {
            "current_temp_source": "entity_write",
            "current_temp_entity_id": SOURCE_ENTITY,
            "room_influence": True,
        },
    )
    expect_sim(STRATEGY_REGISTERS[1], 1)
    wait_until_polling(token)
    form = open_options_step(token, entry_id, "experimental")
    result = submit_form(token, form, {"experimental_room_influence": False})
    if result.get("errors", {}).get("base") != "room_influence_sending":
        raise SystemExit(f"Room influence was turned off while sending: {result}")
    if result["description_placeholders"].get("circuits") != "1":
        raise SystemExit(f"The sending circuits are not named: {result}")
    print("OK: room influence can't be turned off while a circuit sends")

    configure_circuit(
        token, entry_id, 1, {"current_temp_source": "none", "room_influence": False}
    )
    expect_sim(STRATEGY_REGISTERS[1], 0)
    wait_until_polling(token)
    # Heating circuit 2: room influence switched on by the integration, with
    # the controller's own room sensor.
    if read_sim(STRATEGY_REGISTERS[2]) != 1:
        raise SystemExit("Heating circuit 2 is not on room influence")
    form = open_options_step(token, entry_id, "experimental")
    confirm = submit_form(token, form, {"experimental_room_influence": False})
    if confirm.get("step_id") != "confirm_room_influence_off":
        raise SystemExit(f"Setting the strategy back was not confirmed: {confirm}")
    if confirm["description_placeholders"].get("circuits") != "2":
        raise SystemExit(f"The circuits to set back are not named: {confirm}")
    if read_sim(STRATEGY_REGISTERS[2]) != 1:
        raise SystemExit("The strategy was set back before the confirmation")
    result = submit_form(token, confirm, {})
    if result.get("type") != "create_entry":
        raise SystemExit(f"Confirming did not save: {result}")
    if read_sim(STRATEGY_REGISTERS[2]) != 0:
        raise SystemExit("The strategy was not set back before saving")
    wait_until_polling(token)
    if "room_influence" in form_fields(open_circuit_form(token, entry_id, 2)):
        raise SystemExit("Room influence is offered after turning it off")
    print("OK: turning room influence off sets back the strategies it changed")
    set_experimental(token, entry_id, room_influence=True)


def check_presence(token: str, entry_id: str) -> None:
    form = open_options_step(token, entry_id, "general")
    fields = form_fields(form)
    if fields["heating_circuit_3_present"].get("default") is not True:
        raise SystemExit(f"Heating circuit 3 was not detected: {fields}")
    if fields["dhw_present"].get("default") is not True:
        raise SystemExit(f"Domestic hot water was not detected: {fields}")
    result = submit_form(
        token, form, {"heating_circuit_3_present": False, "dhw_present": False}
    )
    if result.get("type") != "create_entry":
        raise SystemExit(f"General options were not saved: {result}")
    wait_until_polling(token)
    wait_for_attribute(
        token, "climate.e2e_heat_pump_heating_circuit_3", lambda s: s["state"] == "unavailable"
    )
    wait_for_attribute(token, "water_heater.e2e_heat_pump_water_heater", lambda s: s["state"] == "unavailable")
    menu = request(
        "POST", "/api/config/config_entries/options/flow", body={"handler": entry_id}, token=token
    )
    if "heating_circuit_3" in menu["menu_options"]:
        raise SystemExit(f"An absent heating circuit is in the menu: {menu}")
    print("OK: a heating circuit or hot water that isn't there gets no entities")

    set_general = open_options_step(token, entry_id, "general")
    submit_form(
        token, set_general, {"heating_circuit_3_present": True, "dhw_present": True}
    )
    wait_until_polling(token)
    wait_for_attribute(
        token, "climate.e2e_heat_pump_heating_circuit_3", lambda s: s["state"] != "unavailable"
    )
    wait_for_attribute(token, "water_heater.e2e_heat_pump_water_heater", lambda s: s["state"] != "unavailable")


def check_removal(token: str, entry_id: str) -> None:
    # Heating circuit 3 cools at strategy 4; removing leaves cooling on.
    set_experimental(token, entry_id, cooling=True)
    write_sim(STRATEGY_REGISTERS[3], 4)
    configure_circuit(
        token, entry_id, 3, {"current_temp_source": "none", "room_influence": False}
    )
    wait_until_polling(token)
    write_sim(COOLING_FLOW_SETPOINT_HC3, 200)
    write_sim(FLOW_SETPOINT_RAISE_HC2, 25)
    configure_circuit(
        token,
        entry_id,
        1,
        {
            "current_temp_source": "entity_write",
            "current_temp_entity_id": SOURCE_ENTITY,
            "room_influence": True,
        },
    )
    expect_sim(ROOM_REGISTERS[1], 230)
    expect_sim(STRATEGY_REGISTERS[1], 1)
    form = open_circuit_form(token, entry_id, 1)
    result = submit_form(
        token, form, {"current_temp_source": "none", "room_influence": True}
    )
    if result.get("errors", {}).get("base") != "room_influence_without_temperature":
        raise SystemExit(f"Stopping to send with room influence on was accepted: {result}")
    if read_sim(ROOM_REGISTERS[1]) != 230:
        raise SystemExit("The room temperature was reset although saving was refused")
    print("OK: stopping to send while room influence stays on is refused")
    request("DELETE", f"/api/config/config_entries/entry/{entry_id}", token=token)
    expect_sim(ROOM_REGISTERS[1], 0)
    expect_sim(STRATEGY_REGISTERS[1], 0)
    expect_sim(STRATEGY_REGISTERS[2], 0)
    if read_sim(COOLING_FLOW_SETPOINT_HC3) != 200:
        raise SystemExit("Removal turned cooling off")
    if read_sim(STRATEGY_REGISTERS[3]) != 4:
        raise SystemExit("Removal changed a strategy the integration didn't set")
    if read_sim(ROOM_REGISTERS[2]) != 200:
        raise SystemExit("Removal overwrote the value of a physical room sensor")
    expect_sim(FLOW_SETPOINT_RAISE_HC1, 5)
    expect_sim(FLOW_SETPOINT_RAISE_HC2, 7)
    print("OK: removing the integration resets what it changed")


def main() -> None:
    wait_for_home_assistant()
    token = onboard()
    # Heating circuits 2 and 3 and domestic hot water are detected by a
    # temperature other than 0.
    for address in (*FLOW_TEMP_REGISTERS.values(), DHW_TEMP):
        write_sim(address, 350)
    write_sim(OPERATING_HOURS_LOW, 1600)
    set_silent_range(*SILENT_RANGE)
    entry_id = add_integration(token)
    states = wait_for_states(token)
    check(states)
    check_unanswered_registers(token, entry_id)
    check_diagnostics(token, entry_id)
    check_schema_card(token, entry_id)
    check_connection_options(token, entry_id)
    check_heat_pump_controller(token, entry_id)
    check_status_counters(token, entry_id)
    check_dhw_bottom_sensor(token, entry_id)
    check_solar_module(token, entry_id)
    check_ventilation_module(token, entry_id)
    check_sending(token, entry_id)
    check_reading_room_sensor(token, entry_id)
    check_sensor_detection(token, entry_id)
    check_cooling(token, entry_id)
    check_weather_cooling(token, entry_id)
    check_flow_setpoint_raise(token, entry_id)
    check_constant_control(token, entry_id)
    check_room_influence_off(token, entry_id)
    check_presence(token, entry_id)
    check_removal(token, entry_id)


if __name__ == "__main__":
    sys.exit(main())
