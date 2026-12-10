/*
 * Hoval system diagram card (custom:hoval-schema-card).
 *
 * Shows the components the integration found (heat pump, buffer, hot water,
 * heating circuits) as a symbolic diagram with their values. Which
 * components exist and which entity shows which value comes from the
 * integration's WebSocket command "hoval_unofficial/schema"; the values are
 * read from the entities' states. Clicking a value opens its more-info
 * dialog.
 *
 * Plain web component without a build step, served by the integration.
 */

const CARD_TYPE = "hoval-schema-card";
const EDITOR_TYPE = "hoval-schema-card-editor";
// How often the footer's 24-hour values are read from the long-term statistics.
const CHANGES_REFRESH_MS = 10 * 60 * 1000;

const TEXT = {
  en: {
    heat_pump: "Heat pump",
    buffer: "Buffer",
    heating_buffer: "Heating buffer",
    cooling_buffer: "Cooling buffer",
    hot_water: "Hot water",
    circuit: "Heating circuit {n}",
    flow_short: "Flow",
    return_short: "Return",
    temperature: "Temp.",
    return: "Return",
    heat_output: "Heat output",
    cooling_output: "Cooling output",
    modulation: "Modulation",
    flow: "Flow",
    room: "Room",
    top: "top",
    bottom: "bottom",
    middle: "middle",
    actual_target: "Actual {actual}, target {target}",
    target: "Target",
    dhw_target_tip: "Loading starts when the top falls below the target and ends when the bottom reaches it.",
    outdoor: "Outdoor temperature",
    power_input: "Power input",
    cop: "COP",
    spf: "SPF",
    starts: "Starts 24 h",
    heat: "Heat 24 h",
    electricity: "Electricity 24 h",
    runtime: "Runtime 24 h",
    defrosts: "Defrosts 24 h",
    heating_share: "Heating 24 h",
    hot_water_share: "Hot water 24 h",
    cooling_share: "Cooling 24 h",
    gives_heat: "Gives off heat",
    not_found: "No loaded Hoval integration found.",
    editor_title: "Title",
    editor_title_helper: "Default: the name of the integration entry.",
    editor_entry_id: "Installation",
    editor_entry_id_helper: "Only needed with more than one Hoval installation; default: the first one.",
    editor_show_buffer: "Show buffer without sensor",
    editor_show_buffer_helper: "Draws a buffer without values if the installation has one without a buffer sensor (WPF or buffer module).",
    editor_footer: "Footer values",
    editor_footer_helper: "The values over 24 hours come from the long-term statistics. A value whose entity is disabled is left out.",
    editor_footer_entities: "Further entities in the footer",
    editor_footer_entities_helper: "Shown after the values chosen above.",
  },
  de: {
    heat_pump: "Wärmepumpe",
    buffer: "Puffer",
    heating_buffer: "Heizpuffer",
    cooling_buffer: "Kühlpuffer",
    hot_water: "Warmwasser",
    circuit: "Heizkreis {n}",
    flow_short: "VL",
    return_short: "RL",
    temperature: "Temperatur",
    return: "Rücklauf",
    heat_output: "Wärmeleistung",
    cooling_output: "Kühlleistung",
    modulation: "Modulation",
    flow: "Vorlauf",
    room: "Raum",
    top: "oben",
    bottom: "unten",
    middle: "Mitte",
    actual_target: "Ist {actual}, Soll {target}",
    target: "Soll",
    dhw_target_tip: "Die Ladung startet, wenn oben unter den Sollwert fällt, und endet, wenn unten ihn erreicht.",
    outdoor: "Außentemperatur",
    power_input: "Leistungsaufnahme",
    cop: "COP",
    spf: "JAZ",
    starts: "Starts 24 h",
    heat: "Wärme 24 h",
    electricity: "Strom 24 h",
    runtime: "Laufzeit 24 h",
    defrosts: "Abtauungen 24 h",
    heating_share: "Heizen 24 h",
    hot_water_share: "Warmwasser 24 h",
    cooling_share: "Kühlen 24 h",
    gives_heat: "Gibt Wärme ab",
    not_found: "Keine geladene Hoval-Integration gefunden.",
    editor_title: "Titel",
    editor_title_helper: "Standard: der Name des Integrationseintrags.",
    editor_entry_id: "Anlage",
    editor_entry_id_helper: "Nur bei mehreren Hoval-Anlagen nötig; Standard: die erste.",
    editor_show_buffer: "Puffer ohne Fühler anzeigen",
    editor_show_buffer_helper: "Zeichnet einen Puffer ohne Werte, wenn die Anlage einen Puffer ohne Pufferfühler (WPF oder Puffermodul) hat.",
    editor_footer: "Werte in der Fußzeile",
    editor_footer_helper: "Die Werte über 24 Stunden stammen aus der Langzeitstatistik. Ein Wert, dessen Entität deaktiviert ist, entfällt.",
    editor_footer_entities: "Weitere Entitäten in der Fußzeile",
    editor_footer_entities_helper: "Stehen hinter den oben gewählten Werten.",
  },
};

// Heat pump status (enum sensor state) -> what the diagram shows.
const MODE_BY_STATUS = {
  heating_mode: "heat",
  active_cooling: "cool",
  passive_cooling: "cool",
  free_cooling: "cool",
  active_cooling_passive_cooling_dhw: "cool",
  auxiliary_heating_only: "heat",
  hot_water: "dhw",
  dhw_auxiliary_heating_only: "dhw",
  defrost: "defrost",
};
const SMART_GRID_ACTIVE = ["preferred_operation", "forced_consumption"];
const UNUSABLE = ["unavailable", "unknown", "", undefined, null];

// Values the footer can show: a sensor's state or, with "change", what a
// counter gained within the last 24 hours (from the long-term statistics,
// converted to "units", multiplied by "scale" if given). The compressor's
// runtime per mode is shown as its share of the 24 hours.
const FOOTER_VALUES = {
  outdoor: { entity: (s) => s.heat_pump.outdoor },
  power_input: { entity: (s) => s.heat_pump.electrical_power, digits: 2 },
  cop: { entity: (s) => s.heat_pump.cop },
  spf: { entity: (s) => s.entities.seasonal_performance_factor },
  starts: { entity: (s) => s.heat_pump.starts, change: { digits: 0 } },
  heat: {
    entity: (s) => s.entities.heat_quantity_heat_generator,
    change: { units: { energy: "kWh" }, unit: "kWh", digits: 1 },
  },
  electricity: {
    entity: (s) => s.entities.total_electrical_energy_heat_generator,
    change: { units: { energy: "kWh" }, unit: "kWh", digits: 1 },
  },
  runtime: {
    entity: (s) => s.entities.operating_hours_heat_generator,
    change: { units: { duration: "h" }, unit: "h", digits: 0 },
  },
  defrosts: { entity: (s) => s.entities.defrost_cycles, change: { digits: 0 } },
  heating_share: {
    entity: (s) => s.entities.compressor_runtime_heating,
    change: { units: { duration: "h" }, scale: 100 / 24, unit: "%", digits: 0 },
  },
  hot_water_share: {
    entity: (s) => s.entities.compressor_runtime_hot_water,
    change: { units: { duration: "h" }, scale: 100 / 24, unit: "%", digits: 0 },
  },
  cooling_share: {
    entity: (s) => s.entities.compressor_runtime_cooling,
    change: { units: { duration: "h" }, scale: 100 / 24, unit: "%", digits: 0 },
  },
};
const FOOTER_DEFAULT = ["outdoor", "power_input", "cop", "starts"];
// Without energy meters (ECR461) there is no power input or COP.
const FOOTER_DEFAULT_WITHOUT_METERS = ["outdoor", "runtime", "starts"];

// The footer's values unless chosen in the card's settings.
function footerDefault(schema) {
  return schema && schema.meters === false ? FOOTER_DEFAULT_WITHOUT_METERS : FOOTER_DEFAULT;
}

// Geometry of the diagram (SVG user units).
const HP_RIGHT = 200;
const DIVERTER_X = 255;
const RETURN_JOIN_X = 285;
const FLOW_MANIFOLD_X = 545;
const RETURN_MANIFOLD_X = 520;
const CIRCUIT_X = 600;
const CIRCUIT_WIDTH = 165;
const CIRCUIT_HEIGHT = 150;
const CIRCUIT_PITCH = 175;
const FLOW_Y = 85;
const RETURN_Y = 160;

// After loading the schema failed, e.g. while the integration is still
// starting, it is tried again at most this often.
const LOAD_RETRY_MS = 10000;

const esc = (value) =>
  String(value).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

class HovalSchemaCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._schema = null;
    this._error = null;
    this._retryAt = 0;
    this._loading = false;
    this._changes = {};
    this._changesTimer = null;
    this._renderKey = null;
    this.shadowRoot.addEventListener("click", (ev) => this._onActivate(ev));
    this.shadowRoot.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") this._onActivate(ev);
    });
  }

  static getConfigElement() {
    return document.createElement(EDITOR_TYPE);
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    this._config = { ...config };
    this._schema = null;
    this._error = null;
    this._changes = {};
    this._stopChanges();
    this._renderKey = null;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._schema && !this._loading && (!this._error || Date.now() >= this._retryAt)) this._load();
    this._render();
  }

  connectedCallback() {
    if (this._schema) this._scheduleChanges();
  }

  disconnectedCallback() {
    this._stopChanges();
  }

  getCardSize() {
    return 7;
  }

  // The whole width of its section, also of a section spanning several
  // columns (12 grid columns each).
  getGridOptions() {
    return { columns: "full", min_columns: 6 };
  }

  async _load() {
    const config = this._config;
    this._loading = true;
    let schema = null;
    let error = null;
    try {
      const msg = { type: "hoval_unofficial/schema" };
      if (config && config.entry_id) msg.entry_id = config.entry_id;
      schema = await this._hass.callWS(msg);
      schema.entities = schema.entities || {};
    } catch (err) {
      error = err;
    }
    this._loading = false;
    // The configuration changed meanwhile: the answer is for the previous one.
    if (config !== this._config) {
      this._load();
      return;
    }
    this._schema = schema;
    this._error = error;
    if (error) this._retryAt = Date.now() + LOAD_RETRY_MS;
    else if (this.isConnected) this._scheduleChanges();
    this._renderKey = null;
    this._render();
  }

  // The footer's values in their order: [key, definition, entity id].
  _footerValues() {
    const chosen = Array.isArray(this._config.footer) ? this._config.footer : footerDefault(this._schema);
    return chosen
      .filter((key) => Object.prototype.hasOwnProperty.call(FOOTER_VALUES, key))
      .map((key) => [key, FOOTER_VALUES[key], FOOTER_VALUES[key].entity(this._schema)])
      .filter(([, , entityId]) => entityId);
  }

  _footerEntities() {
    const ids = this._config.footer_entities;
    return Array.isArray(ids) ? ids.filter((id) => typeof id === "string" && id) : [];
  }

  _scheduleChanges() {
    if (this._changesTimer || !this._footerValues().some(([, def]) => def.change)) return;
    this._loadChanges();
    this._changesTimer = setInterval(() => this._loadChanges(), CHANGES_REFRESH_MS);
  }

  _stopChanges() {
    clearInterval(this._changesTimer);
    this._changesTimer = null;
  }

  async _loadChanges() {
    const schema = this._schema;
    const changes = {};
    await Promise.all(
      this._footerValues()
        .filter(([, def]) => def.change)
        .map(async ([key, def, entityId]) => {
          try {
            const msg = {
              type: "recorder/statistic_during_period",
              statistic_id: entityId,
              rolling_window: { duration: { hours: 24 } },
              types: ["change"],
            };
            if (def.change.units) msg.units = def.change.units;
            const result = await this._hass.callWS(msg);
            changes[key] = typeof result.change === "number" ? result.change * (def.change.scale || 1) : null;
          } catch (err) {
            changes[key] = null;
          }
        })
    );
    // The configuration changed while the statistics were read.
    if (schema !== this._schema) return;
    this._changes = changes;
    this._renderKey = null;
    this._render();
  }

  // ---- helpers -----------------------------------------------------------

  _t(key, vars = {}) {
    const lang = (this._hass && this._hass.locale && this._hass.locale.language) || "en";
    const table = TEXT[lang.split("-")[0]] || TEXT.en;
    return (table[key] || TEXT.en[key] || key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
  }

  _state(entityId) {
    return entityId ? this._hass.states[entityId] : undefined;
  }

  _usable(entityId) {
    const st = this._state(entityId);
    return st && !UNUSABLE.includes(st.state) ? st : undefined;
  }

  _num(value, digits = 1) {
    const n = Number(value);
    if (value === null || value === undefined || value === "" || Number.isNaN(n)) return "—";
    const lang = (this._hass.locale && this._hass.locale.language) || "en";
    return n.toLocaleString(lang, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }

  // A sensor's value with its unit, e.g. "40,5 °C".
  _value(entityId, digits = 1) {
    const st = this._usable(entityId);
    if (!st) return "—";
    const unit = st.attributes.unit_of_measurement;
    const text = this._num(st.state, digits);
    if (text === "—" || !unit) return text;
    return unit === "%" ? `${text} %` : `${text} ${unit}`;
  }

  _temp(value) {
    const text = this._num(value);
    return text === "—" ? text : `${text} °C`;
  }

  _formatState(entityId) {
    const st = this._usable(entityId);
    if (!st) return undefined;
    return this._hass.formatEntityState ? this._hass.formatEntityState(st) : st.state;
  }

  // An entity's name without the installation's name in front; a module's
  // entity (e.g. a buffer module's) keeps the module's name.
  _entityName(entityId) {
    const name = this._hass.states[entityId].attributes.friendly_name || entityId;
    const entry = this._hass.entities && this._hass.entities[entityId];
    const devices = this._hass.devices || {};
    const device = entry && entry.device_id && devices[entry.device_id];
    const installation = (device && device.via_device_id && devices[device.via_device_id]) || device;
    const deviceName = installation && (installation.name_by_user || installation.name);
    return deviceName && name.startsWith(`${deviceName} `) ? name.slice(deviceName.length + 1) : name;
  }

  _onActivate(ev) {
    const target = ev.composedPath().find((el) => el.dataset && el.dataset.entity);
    if (!target) return;
    ev.preventDefault();
    this.dispatchEvent(
      new CustomEvent("hass-more-info", {
        detail: { entityId: target.dataset.entity },
        bubbles: true,
        composed: true,
      }),
    );
  }

  // ---- SVG building blocks ----------------------------------------------

  // "actual / target": the target smaller and grey, explained by a tooltip.
  _withTarget(value, target) {
    return target !== undefined ? `${esc(value)}<tspan class="soft"> / ${esc(target)}</tspan>` : esc(value);
  }

  _targetTip(value, target) {
    return target !== undefined ? this._t("actual_target", { actual: value, target }) : undefined;
  }

  _row(x1, x2, y, label, value, target, entityId) {
    const text =
      `<text class="label" x="${x1}" y="${y}">${esc(label)}</text>` +
      `<text class="value" x="${x2}" y="${y}" text-anchor="end">${this._withTarget(value, target)}</text>`;
    return this._spot(x1 - 5, y - 14, x2 - x1 + 10, 20, entityId, text, this._targetTip(value, target));
  }

  _spot(x, y, w, h, entityId, inner, tip) {
    const title = tip ? `<title>${esc(tip)}</title>` : "";
    if (!entityId) return title ? `<g>${title}${inner}</g>` : inner;
    return (
      `<g class="spot" tabindex="0" role="button" data-entity="${esc(entityId)}">${title}` +
      `<rect class="hit" x="${x}" y="${y}" width="${w}" height="${h}" rx="5"/>${inner}</g>`
    );
  }

  _pill(x, y, text, color, maxWidth = 150, anchor = "start") {
    let label = String(text);
    const charWidth = color === "sg" ? 6.1 : 6.6;
    const pad = color === "sg" ? 12 : 18;
    const maxChars = Math.floor((maxWidth - pad) / charWidth);
    if (label.length > maxChars) label = `${label.slice(0, maxChars - 1)}…`;
    const w = Math.round(label.length * charWidth + pad);
    const h = color === "sg" ? 18 : 20;
    const left = anchor === "middle" ? x - w / 2 : x;
    return (
      `<rect class="pill-bg ${color}" x="${left}" y="${y}" width="${w}" height="${h}" rx="${h / 2}"/>` +
      `<text class="pill ${color}" x="${left + w / 2}" y="${y + (color === "sg" ? 12.5 : 14)}" text-anchor="middle">${esc(label)}</text>`
    );
  }

  // Smart Grid offset badge: only while Smart Grid is in preferred operation
  // or forced consumption, and only for an offset other than 0.
  _sgBadge(x, y, offsetEntity, anchor = "start") {
    if (!this._sgActive) return "";
    const st = this._usable(offsetEntity);
    const offset = st ? Number(st.state) : 0;
    if (!offset) return "";
    this._sgBadges += 1;
    const sign = offset > 0 ? "+" : "−";
    const text = `SG ${sign}${this._num(Math.abs(offset))} K`;
    return this._spot(anchor === "middle" ? x - 36 : x - 2, y - 2, 72, 22, offsetEntity, this._pill(x, y, text, "sg", 80, anchor));
  }

  _tri(points, color) {
    return `<polygon class="sym f-${color}" points="${points}"/>`;
  }

  _pump(cx, cy, color) {
    return (
      `<circle class="pump c-${color}" cx="${cx}" cy="${cy}" r="9"/>` +
      `<polygon class="f-${color}" points="${cx - 4},${cy - 5} ${cx - 4},${cy + 5} ${cx + 5},${cy}"/>`
    );
  }

  // ---- rendering ---------------------------------------------------------

  _relevantEntities() {
    const s = this._schema;
    const ids = [...Object.values(s.heat_pump), s.smart_grid_status, ...this._footerEntities()];
    for (const [, , entityId] of this._footerValues()) ids.push(entityId);
    for (const b of s.buffers) ids.push(b.top, b.bottom, b.middle, b.sg_offset_heating, b.sg_offset_cooling);
    if (s.hot_water) ids.push(s.hot_water.water_heater, s.hot_water.bottom, s.hot_water.sg_offset);
    for (const c of s.circuits) ids.push(c.climate, c.flow, c.flow_target, c.status, c.sg_offset_heating, c.sg_offset_cooling);
    return ids.filter(Boolean);
  }

  _render() {
    if (!this._hass) return;
    if (this._error) {
      this._renderShell(`<div class="message">${esc(this._t("not_found"))}</div>`);
      return;
    }
    if (!this._schema) return;
    // Only redraw when a shown state changed, so the flow animation keeps running.
    const key = JSON.stringify([
      this._hass.locale && this._hass.locale.language,
      this._changes,
      this._relevantEntities().map((id) => {
        const st = this._hass.states[id];
        return st ? [st.state, st.attributes.current_temperature, st.attributes.temperature, st.attributes.hvac_action] : null;
      }),
    ]);
    if (key === this._renderKey) return;
    this._renderKey = key;
    this._renderShell(this._diagram());
  }

  _renderShell(body) {
    const s = this._schema;
    const title = (this._config && this._config.title) || (s && s.title) || "Hoval";
    // Only while an offset actually changes a setpoint, i.e. a badge shows.
    const sgChip =
      s && this._sgActive && this._sgBadges > 0
        ? `<span class="chip spot" tabindex="0" role="button" data-entity="${esc(s.smart_grid_status)}">Smart Grid · ${esc(this._formatState(s.smart_grid_status) || "")}</span>`
        : "";
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <ha-card>
        <div class="head"><div class="title">${esc(title)}</div>${sgChip}</div>
        ${body}
      </ha-card>`;
  }

  _diagram() {
    const s = this._schema;
    const hp = s.heat_pump;
    const statusState = this._usable(hp.status);
    const mode = (statusState && MODE_BY_STATUS[statusState.state]) || "idle";
    const sgState = this._usable(s.smart_grid_status);
    this._sgActive = !!(sgState && SMART_GRID_ACTIVE.includes(sgState.state));
    // Counted while drawing; the Smart Grid chip only shows with a badge.
    this._sgBadges = 0;

    const defrost = mode === "defrost";
    const hpColor = { heat: "hot", cool: "cold", dhw: "hot", defrost: "amber", idle: "idle" }[mode];
    const buffers = this._buffers();
    const hasBuffer = buffers.length > 0;
    const hasDhw = !!s.hot_water;
    const bufferFeed = ["heat", "cool", "defrost"].includes(mode);
    const dhwFeed = mode === "dhw";

    // Heating circuits: running and their colour.
    const circuits = s.circuits.map((c, i) => {
      const climate = this._usable(c.climate);
      const action = climate && climate.attributes.hvac_action;
      // Without a buffer a circuit only gets water while the heat pump
      // heats or cools for it, or takes defrost heat from it.
      const supplied = hasBuffer || bufferFeed;
      const on = supplied && (action === "heating" || action === "cooling");
      const color = !on ? "idle" : defrost ? "amber" : action === "cooling" ? "cold" : "hot";
      const top = 40 + i * CIRCUIT_PITCH;
      return { ...c, climate, action, on, color, top, flowY: top + 45, returnY: top + 120 };
    });
    const anyOn = circuits.some((c) => c.on);
    const lineColor = circuits.find((c) => c.on)?.color || "idle";
    const last = circuits[circuits.length - 1];

    const pipes = [];
    const add = (d, role, on, color) => pipes.push({ d, role, on, color: on ? color : "idle" });
    add(`M${HP_RIGHT} ${FLOW_Y} H${DIVERTER_X}`, "f", mode !== "idle", hpColor);
    add(`M${RETURN_JOIN_X} ${RETURN_Y} H${HP_RIGHT}`, "r", mode !== "idle", hpColor);
    if (hasDhw) {
      add(`M${DIVERTER_X} ${FLOW_Y} V330 H${HP_RIGHT}`, "f", dhwFeed, "hot");
      add(`M${HP_RIGHT} 385 H${RETURN_JOIN_X} V${RETURN_Y}`, "r", dhwFeed, "hot");
    }

    let bufferSvg = "";
    if (buffers.length === 1) {
      const b = buffers[0];
      add(`M${DIVERTER_X} ${FLOW_Y} H360`, "f", bufferFeed, hpColor);
      add(`M360 ${RETURN_Y} H${RETURN_JOIN_X}`, "r", bufferFeed, hpColor);
      add(`M456 ${FLOW_Y} H${FLOW_MANIFOLD_X}`, "f", anyOn, lineColor);
      add(`M${RETURN_MANIFOLD_X} ${RETURN_Y} H456`, "r", anyOn, lineColor);
      bufferSvg = this._singleBuffer(b, mode, defrost);
    } else if (buffers.length === 2) {
      const heating = buffers.find((b) => b.role === "heating_buffer") || buffers[0];
      const cooling = buffers.find((b) => b.role === "cooling_buffer") || buffers[1];
      const cooling_on = mode === "cool" || circuits.some((c) => c.on && c.action === "cooling");
      const heating_on = !cooling_on && (["heat", "defrost"].includes(mode) || circuits.some((c) => c.on));
      const heatColor = defrost ? "amber" : "hot";
      const on = bufferFeed || anyOn;
      const color = cooling_on ? "cold" : heatColor;
      add(`M${DIVERTER_X} ${FLOW_Y} H${FLOW_MANIFOLD_X}`, "f", on, color);
      add(`M${RETURN_MANIFOLD_X} ${RETURN_Y} V250 H${RETURN_JOIN_X} V${RETURN_Y}`, "r", on, color);
      add(`M365 ${FLOW_Y} V100`, "f", heating_on, heatColor);
      add("M365 230 V250", "r", heating_on, heatColor);
      add(`M455 ${FLOW_Y} V100`, "f", cooling_on, "cold");
      add("M455 230 V250", "r", cooling_on, "cold");
      bufferSvg = this._splitBuffers(heating, cooling, heating_on, cooling_on, defrost);
    } else {
      const on = anyOn && ["heat", "cool", "defrost"].includes(mode);
      add(`M${DIVERTER_X} ${FLOW_Y} H${FLOW_MANIFOLD_X}`, "f", on, lineColor);
      add(`M${RETURN_MANIFOLD_X} ${RETURN_Y} H${RETURN_JOIN_X}`, "r", on, lineColor);
    }

    for (const c of circuits) {
      if (c.flowY === FLOW_Y) {
        add(`M${FLOW_MANIFOLD_X} ${FLOW_Y} H${CIRCUIT_X}`, "f", c.on, c.color);
        add(`M${CIRCUIT_X} ${RETURN_Y} H${RETURN_MANIFOLD_X}`, "r", c.on, c.color);
      } else {
        add(`M${FLOW_MANIFOLD_X} ${FLOW_Y} V${c.flowY} H${CIRCUIT_X}`, "f", c.on, c.color);
        add(`M${CIRCUIT_X} ${c.returnY} H${RETURN_MANIFOLD_X} V${RETURN_Y}`, "r", c.on, c.color);
      }
      // Mixing valve bypass from the return.
      add(`M565 ${c.returnY} V${c.flowY}`, "r", c.on, c.color);
    }

    // Returns first, so a flow line crossing a return cuts it visibly.
    const ordered = [...pipes.filter((p) => p.role === "r"), ...pipes.filter((p) => p.role === "f")];
    let pipeSvg = "";
    for (const p of ordered) {
      pipeSvg += `<path class="halo" d="${p.d}"/><path class="pipe ${p.role} c-${p.color}" d="${p.d}"/>`;
      if (p.on) pipeSvg += `<path class="flow" d="${p.d}"/>`;
    }

    let symbols = "";
    if (hasDhw) {
      const toBuffer = bufferFeed || (!hasBuffer && anyOn);
      symbols +=
        this._tri(`${DIVERTER_X - 12},78 ${DIVERTER_X - 12},92 ${DIVERTER_X},85`, mode !== "idle" ? hpColor : "idle") +
        this._tri(`${DIVERTER_X + 12},78 ${DIVERTER_X + 12},92 ${DIVERTER_X},85`, toBuffer ? hpColor : "idle") +
        this._tri(`${DIVERTER_X - 7},97 ${DIVERTER_X + 7},97 ${DIVERTER_X},85`, dhwFeed ? "hot" : "idle");
    }
    // Heat pump circulation pump (CP), in the flow inside the indoor unit.
    symbols += this._pump(229, FLOW_Y, mode !== "idle" ? hpColor : "idle");
    for (const c of circuits) {
      const y = c.flowY;
      symbols +=
        this._tri(`553,${y - 7} 553,${y + 7} 565,${y}`, c.color) +
        this._tri(`577,${y - 7} 577,${y + 7} 565,${y}`, c.color) +
        this._tri(`558,${y + 12} 572,${y + 12} 565,${y}`, c.color) +
        this._pump(588, y, c.color);
    }

    const height = Math.max(hasDhw ? 445 : 250, last ? last.top + CIRCUIT_HEIGHT + 15 : 0);
    return `
      <div class="diagram">
        <svg viewBox="0 0 780 ${height}" role="img" aria-label="${esc(this._t("heat_pump"))}">
          ${bufferSvg}${pipeSvg}${symbols}
          ${this._heatPump(hp, mode, hpColor, statusState)}
          ${hasDhw ? this._hotWater(s.hot_water, dhwFeed) : ""}
          ${circuits.map((c) => this._circuit(c, defrost)).join("")}
          <text class="small" x="204" y="72">${esc(this._t("flow_short"))}</text>
          <text class="small" x="204" y="176">${esc(this._t("return_short"))}</text>
        </svg>
      </div>
      ${this._footer()}`;
  }

  _heatPump(hp, mode, color, statusState) {
    const cooling = mode === "cool";
    const power = cooling ? hp.cooling_power : hp.power;
    const status = statusState ? this._formatState(hp.status) : "—";
    // A fault shows red; nothing flows, as while idle.
    const pillColor = statusState && statusState.state.endsWith("_fault")
      ? "fault"
      : mode === "idle" ? "idle" : color;
    const target = this._usable(hp.target);
    // Without a demand the controller reports a target of 0: shown as a dash.
    const targetText = target && Number(target.state) !== 0 ? this._num(target.state) : "—";
    const rows = [
      [this._t("temperature"), hp.temperature, 1, target ? targetText : undefined],
      [this._t("return"), hp.return, 1],
      [this._t(cooling ? "cooling_output" : "heat_output"), power, 1],
      [this._t("modulation"), hp.modulation, 0],
    ].filter(([, id]) => id);
    let svg =
      `<rect class="box" x="10" y="40" width="190" height="170" rx="12"/>` +
      `<text class="title" x="24" y="64">${esc(this._t("heat_pump"))}</text>` +
      this._spot(20, 72, 170, 26, hp.status, this._pill(24, 74, status, pillColor, 162));
    rows.forEach(([label, id, digits, rowTarget], i) => {
      svg += this._row(24, 188, 122 + i * 22, label, this._value(id, digits), rowTarget, id);
    });
    return svg;
  }

  // The buffers to draw: the ones found, or, with the option "show_buffer",
  // a buffer without values for an installation whose buffer has no sensor.
  _buffers() {
    if (this._schema.buffers.length || !(this._config && this._config.show_buffer)) return this._schema.buffers;
    return [{ role: "buffer", top: null, bottom: null, middle: null, setpoint: null, sg_offset_heating: null, sg_offset_cooling: null }];
  }

  _singleBuffer(b, mode, defrost) {
    const tint = mode === "idle" || mode === "dhw" ? "tank" : mode === "cool" ? "cold-tint" : defrost ? "amber-tint" : "hot-tint";
    const offset = mode === "cool" ? b.sg_offset_cooling : b.sg_offset_heating;
    let svg =
      `<defs><linearGradient id="hsc-buffer" x1="0" y1="0" x2="0" y2="1">` +
      `<stop offset="0" style="stop-color:var(--hsc-${tint})"/><stop offset="1" style="stop-color:var(--hsc-tank)"/></linearGradient></defs>` +
      `<rect class="tank" x="360" y="40" width="96" height="190" rx="24" fill="url(#hsc-buffer)"/>`;
    if (!b.top && !b.bottom && !b.middle) {
      svg += `<text class="title" x="408" y="140" text-anchor="middle">${esc(this._t("buffer"))}</text>`;
      return svg;
    }
    if (b.middle) {
      svg +=
        `<text class="title" x="408" y="120" text-anchor="middle">${esc(this._t("buffer"))}</text>` +
        this._spot(368, 128, 80, 24, b.middle, `<text class="value" x="408" y="145" text-anchor="middle">${esc(this._value(b.middle))}</text>`) +
        this._sgBadge(408, 160, offset, "middle");
      return svg;
    }
    svg += `<text class="title" x="408" y="134" text-anchor="middle">${esc(this._t("buffer"))}</text>`;
    svg += this._sgBadge(408, 144, offset, "middle");
    if (b.top) {
      svg += this._spot(368, 56, 80, 42, b.top,
        `<text class="small" x="408" y="72" text-anchor="middle">${esc(this._t("top"))}</text>` +
        `<text class="value" x="408" y="90" text-anchor="middle">${esc(this._value(b.top))}</text>`);
    }
    if (b.bottom) {
      svg += this._spot(368, 176, 80, 42, b.bottom,
        `<text class="small" x="408" y="192" text-anchor="middle">${esc(this._t("bottom"))}</text>` +
        `<text class="value" x="408" y="210" text-anchor="middle">${esc(this._value(b.bottom))}</text>`);
    }
    return svg;
  }

  _splitBuffers(heating, cooling, heatingOn, coolingOn, defrost) {
    const tank = (x, b, on, tint, nameKey, prefer, offset, badgeY) => {
      const id = b[prefer] || b[prefer === "top" ? "bottom" : "top"];
      const where = b[prefer] ? prefer : prefer === "top" ? "bottom" : "top";
      const valueY = where === "top" ? 150 : 194;
      return (
        `<rect class="tank" x="${x - 35}" y="100" width="70" height="130" rx="18" style="fill:var(--hsc-${on ? tint : "tank"})"/>` +
        `<text class="title sm" x="${x}" y="124" text-anchor="middle">${esc(this._t(nameKey))}</text>` +
        (id
          ? this._spot(x - 31, valueY - 14, 62, 40, id,
              `<text class="small" x="${x}" y="${valueY}" text-anchor="middle">${esc(this._t(where))}</text>` +
              `<text class="value" x="${x}" y="${valueY + 18}" text-anchor="middle">${esc(this._value(id))}</text>`)
          : "") +
        this._sgBadge(x, badgeY, offset, "middle")
      );
    };
    return (
      tank(365, heating, heatingOn, defrost ? "amber-tint" : "hot-tint", "heating_buffer", "top", heating.sg_offset_heating, 190) +
      tank(455, cooling, coolingOn, "cold-tint", "cooling_buffer", "bottom", cooling.sg_offset_cooling, 136)
    );
  }

  _hotWater(dhw, loading) {
    const heater = this._usable(dhw.water_heater);
    const attrs = heater ? heater.attributes : {};
    const id = dhw.water_heater;
    // The controller loads the tank to its target at the (top) sensor SF/SF1.
    const current = this._temp(attrs.current_temperature);
    const target = attrs.temperature !== undefined && attrs.temperature !== null ? this._num(attrs.temperature) : undefined;
    const tip = this._targetTip(current, target);
    let svg =
      `<rect class="tank" x="40" y="280" width="160" height="150" rx="28" style="fill:var(--hsc-${loading ? "hot-tint" : "tank"})"/>` +
      `<path class="pipe c-${loading ? "hot" : "idle"}" style="stroke-width:3" d="M200 330 H190 L179 338 L197 346 L179 354 L197 362 L179 370 L190 378 V385 H200"/>` +
      `<text class="title" x="58" y="308">${esc(this._t("hot_water"))}</text>`;
    let pillY;
    if (dhw.bottom) {
      // With two sensors the target belongs to the tank: loading starts at
      // the top sensor and ends at the bottom one (SF2, switch-off sensor).
      svg +=
        this._row(58, 166, 334, this._t("top"), current, undefined, id) +
        this._row(58, 166, 356, this._t("bottom"), this._value(dhw.bottom), undefined, dhw.bottom) +
        this._spot(52, 364, 114, 20, id,
          `<text class="label" x="58" y="378">${esc(this._t("target"))} ${esc(this._temp(attrs.temperature))}</text>`,
          this._t("dhw_target_tip"));
      pillY = 386;
    } else {
      svg +=
        `<text class="small" x="58" y="326">${esc(this._t("middle"))}</text>` +
        this._spot(52, 330, 112, 28, id,
          `<text class="big" x="58" y="352">${esc(current)}` +
          (target !== undefined ? `<tspan class="soft target"> / ${esc(target)}</tspan>` : "") +
          `</text>`, tip);
      pillY = 368;
    }
    const mode = heater ? this._formatState(id) : "—";
    svg += this._spot(52, pillY - 4, 100, 26, id, this._pill(58, pillY, mode, "idle", 96));
    svg += this._sgBadge(58, pillY + 24, dhw.sg_offset);
    return svg;
  }

  _circuit(c, defrost) {
    const top = c.top;
    let status;
    if (defrost && c.on) status = this._t("gives_heat");
    else if (this._usable(c.status)) status = this._formatState(c.status);
    else if (c.climate && c.action) {
      status = this._hass.formatEntityAttributeValue
        ? this._hass.formatEntityAttributeValue(c.climate, "hvac_action")
        : c.action;
    } else status = "—";
    const flowTarget = this._usable(c.flow_target);
    const room = c.climate ? c.climate.attributes : {};
    const offset = c.action === "cooling" ? c.sg_offset_cooling : c.sg_offset_heating;
    return (
      `<rect class="box" x="${CIRCUIT_X}" y="${top}" width="${CIRCUIT_WIDTH}" height="${CIRCUIT_HEIGHT}" rx="12"/>` +
      `<text class="title" x="614" y="${top + 24}">${esc(this._t("circuit", { n: c.number }))}</text>` +
      this._spot(610, top + 32, 150, 26, c.status || (c.climate && c.climate.entity_id), this._pill(614, top + 34, status, c.color, 145)) +
      this._row(614, 752, top + 82, this._t("flow"), this._value(c.flow), flowTarget ? this._num(flowTarget.state) : undefined, c.flow) +
      this._row(614, 752, top + 105, this._t("room"), this._temp(room.current_temperature),
        room.temperature !== undefined && room.temperature !== null ? this._num(room.temperature) : undefined,
        c.climate && c.climate.entity_id) +
      this._sgBadge(614, top + 120, offset)
    );
  }

  _footer() {
    const stat = (label, value, entityId) =>
      `<div class="stat spot" tabindex="0" role="button" data-entity="${esc(entityId)}"><span>${esc(label)}</span><b>${esc(value)}</b></div>`;
    const stats = this._footerValues().map(([key, def, entityId]) => {
      if (!def.change) return stat(this._t(key), this._value(entityId, def.digits), entityId);
      const change = this._changes[key];
      let value = "—";
      if (typeof change === "number") {
        value = this._num(change, def.change.digits);
        if (def.change.unit) value += ` ${def.change.unit}`;
      }
      return stat(this._t(key), value, entityId);
    });
    for (const entityId of this._footerEntities()) {
      const st = this._state(entityId);
      if (!st) continue;
      stats.push(stat(this._entityName(entityId), this._formatState(entityId) || "—", entityId));
    }
    return stats.length ? `<div class="foot">${stats.join("")}</div>` : "";
  }
}

const STYLE = `
  :host {
    --hsc-card: var(--ha-card-background, var(--card-background-color, #fff));
    --hsc-fg: var(--primary-text-color, #1d232c);
    --hsc-muted: var(--secondary-text-color, #66707e);
    --hsc-line: var(--divider-color, #d6dce4);
    --hsc-idle: var(--disabled-text-color, #bdbdbd);
    --hsc-hot: var(--state-climate-heat-color, #ff8100);
    --hsc-cold: var(--state-climate-cool-color, #2b9af9);
    --hsc-amber: var(--warning-color, #ffa600);
    --hsc-fault: var(--error-color, #db4437);
    --hsc-sg: var(--success-color, #43a047);
    --hsc-box: color-mix(in srgb, var(--hsc-fg) 3%, var(--hsc-card));
    --hsc-tank: color-mix(in srgb, var(--hsc-fg) 6%, var(--hsc-card));
    --hsc-hot-tint: color-mix(in srgb, var(--hsc-hot) 18%, var(--hsc-card));
    --hsc-cold-tint: color-mix(in srgb, var(--hsc-cold) 18%, var(--hsc-card));
    --hsc-amber-tint: color-mix(in srgb, var(--hsc-amber) 18%, var(--hsc-card));
    --hsc-fault-tint: color-mix(in srgb, var(--hsc-fault) 16%, var(--hsc-card));
    --hsc-sg-tint: color-mix(in srgb, var(--hsc-sg) 16%, var(--hsc-card));
  }
  ha-card { overflow: hidden; }
  .head { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 14px 16px 2px; }
  .head .title { font-size: var(--ha-card-header-font-size, 20px); color: var(--hsc-fg); }
  .chip { font-size: 12.5px; font-weight: 500; color: var(--hsc-sg); background: var(--hsc-sg-tint); border-radius: 16px; padding: 4px 12px; white-space: nowrap; cursor: pointer; }
  .diagram { padding: 0 8px; }
  svg { display: block; width: 100%; height: auto; font-family: inherit; }
  svg text { font-variant-numeric: tabular-nums; }
  .message { padding: 16px; color: var(--hsc-muted); }
  .box { fill: var(--hsc-box); stroke: var(--hsc-line); stroke-width: 1; }
  .tank { stroke: var(--hsc-line); stroke-width: 1.5; }
  text.title { font-size: 14px; font-weight: 600; fill: var(--hsc-fg); }
  text.title.sm { font-size: 12.5px; }
  .label { font-size: 12.5px; fill: var(--hsc-muted); }
  .value { font-size: 13px; font-weight: 600; fill: var(--hsc-fg); }
  .soft { font-weight: 400; fill: var(--hsc-muted); }
  .small { font-size: 11.5px; fill: var(--hsc-muted); }
  .big { font-size: 20px; font-weight: 500; fill: var(--hsc-fg); }
  .big .target { font-size: 13px; }
  .halo { fill: none; stroke: var(--hsc-card); stroke-width: 10; }
  .pipe { fill: none; stroke-width: 4; stroke-linecap: round; stroke-linejoin: round; }
  .pipe.r { stroke-opacity: .5; }
  .c-idle { stroke: var(--hsc-idle); } .c-hot { stroke: var(--hsc-hot); } .c-cold { stroke: var(--hsc-cold); } .c-amber { stroke: var(--hsc-amber); }
  .f-idle { fill: var(--hsc-idle); } .f-hot { fill: var(--hsc-hot); } .f-cold { fill: var(--hsc-cold); } .f-amber { fill: var(--hsc-amber); }
  .flow { fill: none; stroke: var(--hsc-card); stroke-width: 1.6; stroke-dasharray: 3 11; stroke-linecap: round; opacity: .9; animation: hsc-flow .9s linear infinite; }
  @keyframes hsc-flow { to { stroke-dashoffset: -14; } }
  @media (prefers-reduced-motion: reduce) { .flow { animation: none; } }
  .sym { stroke: var(--hsc-card); stroke-width: 1.5; stroke-linejoin: round; }
  .pump { fill: var(--hsc-card); stroke-width: 2.5; }
  .pill-bg.hot { fill: var(--hsc-hot-tint); } .pill-bg.cold { fill: var(--hsc-cold-tint); } .pill-bg.amber { fill: var(--hsc-amber-tint); }
  .pill-bg.idle { fill: var(--hsc-tank); } .pill-bg.sg { fill: var(--hsc-sg-tint); } .pill-bg.fault { fill: var(--hsc-fault-tint); }
  .pill { font-size: 11.5px; font-weight: 600; }
  .pill.hot { fill: var(--hsc-hot); } .pill.cold { fill: var(--hsc-cold); } .pill.amber { fill: var(--hsc-amber); }
  .pill.idle { fill: var(--hsc-muted); } .pill.sg { fill: var(--hsc-sg); font-size: 10.5px; } .pill.fault { fill: var(--hsc-fault); }
  .hit { fill: transparent; }
  .spot { cursor: pointer; outline: none; }
  .spot:hover .value, .spot:focus-visible .value, .spot:hover .big { text-decoration: underline; }
  .spot:focus-visible .hit { stroke: var(--primary-color, #03a9f4); stroke-width: 1.5; }
  .foot { display: flex; flex-wrap: wrap; gap: 6px 26px; padding: 10px 16px 14px; border-top: 1px solid var(--hsc-line); }
  .stat { display: grid; }
  .stat span { font-size: 11.5px; color: var(--hsc-muted); }
  .stat b { font-size: 15px; font-weight: 500; color: var(--hsc-fg); font-variant-numeric: tabular-nums; }
  .stat:hover b { text-decoration: underline; }
  .stat:focus-visible, .chip:focus-visible { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 2px; }
`;

// Card editor: a form instead of YAML in the dashboard's card dialog.
const editorSchema = (t) => [
  { name: "title", selector: { text: {} } },
  { name: "entry_id", selector: { config_entry: { integration: "hoval_unofficial" } } },
  { name: "show_buffer", selector: { boolean: {} } },
  {
    name: "footer",
    selector: {
      select: {
        multiple: true,
        reorder: true,
        mode: "dropdown",
        options: Object.keys(FOOTER_VALUES).map((key) => ({ value: key, label: t(key) })),
      },
    },
  },
  { name: "footer_entities", selector: { entity: { multiple: true } } },
];

class HovalSchemaCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  // The footer's default depends on whether the heat pump has energy
  // meters, which the schema tells.
  async _loadFooterDefault() {
    const entryId = this._config.entry_id;
    this._footerLoaded = true;
    this._footerEntry = entryId;
    let schema = null;
    try {
      schema = await this._hass.callWS({ type: "hoval_unofficial/schema", ...(entryId ? { entry_id: entryId } : {}) });
    } catch (err) {
      // Without the schema, the default with meters applies.
    }
    if (this._footerEntry !== entryId) return;
    this._footerDefault = footerDefault(schema);
    this._render();
  }

  _t(key) {
    const lang = (this._hass && this._hass.locale && this._hass.locale.language) || "en";
    const table = TEXT[lang.split("-")[0]] || TEXT.en;
    return table[key] || TEXT.en[key] || key;
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._footerLoaded || this._footerEntry !== this._config.entry_id) this._loadFooterDefault();
    const defaultFooter = this._footerDefault || FOOTER_DEFAULT;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (field) => this._t(`editor_${field.name}`);
      this._form.computeHelper = (field) => this._t(`editor_${field.name}_helper`);
      this._form.addEventListener("value-changed", (ev) => {
        ev.stopPropagation();
        const config = { ...this._config, ...ev.detail.value };
        // Unset options stay out of the YAML.
        for (const key of ["title", "entry_id", "show_buffer"]) {
          if (config[key] === "" || config[key] === undefined || config[key] === null || config[key] === false) delete config[key];
        }
        if (!Array.isArray(config.footer) || config.footer.join() === (this._footerDefault || FOOTER_DEFAULT).join()) delete config.footer;
        if (!Array.isArray(config.footer_entities) || !config.footer_entities.length) delete config.footer_entities;
        this._config = config;
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = { footer: defaultFooter, ...this._config };
    const lang = this._hass.locale && this._hass.locale.language;
    if (lang !== this._schemaLang) {
      this._schemaLang = lang;
      this._form.schema = editorSchema((key) => this._t(key));
    }
  }
}

if (!customElements.get(EDITOR_TYPE)) customElements.define(EDITOR_TYPE, HovalSchemaCardEditor);

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, HovalSchemaCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD_TYPE,
    name: "Hoval system diagram",
    description: "Heat pump, buffer, hot water and heating circuits with their values.",
    preview: false,
  });
}
