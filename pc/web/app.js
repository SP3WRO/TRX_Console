"use strict";
/* TRX Console - panel PC */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

let ws = null, S = {}, P = null, SET = {}, spots = [], voice = [], myId = null;
let isServer = false, appVersion = "";
let audioDevices = {inputs: [], outputs: []}, ports = [];

/* ================================================================ WebSocket */
function connectWS() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws?lang=${LANG}`);
  ws.binaryType = "arraybuffer";
  ws.onopen = () => ws.send(JSON.stringify({t: "hello", kind: "pc", lang: LANG, fft: true, audio: monitorOn}));
  ws.onclose = async () => {
    if (isServer) try { if (!(await fetch("/api/state")).ok) { location.reload(); return; } } catch (e) { /* serwer się uruchamia */ }
    setConnChip(false, (EN ? "No connection to the program" : "Brak połączenia z programem")); setTimeout(connectWS, 1500); };
  ws.onmessage = ev => {
    if (typeof ev.data !== "string") return onBinary(new Uint8Array(ev.data));
    const m = JSON.parse(ev.data);
    switch (m.t) {
      case "welcome":
        myId = m.id; S = m.state || {}; P = m.profile; spots = m.spots || []; voice = m.voice || [];
        if (m.settings) SET = m.settings;
        isServer = !!m.server; appVersion = m.version || ""; $("#stServer").classList.toggle("na", !isServer); $("#stLink").classList.toggle("na", isServer);
        if (!isServer && SET.lang !== LANG) cmd("settings_set", {settings: {lang: LANG}});
        if (m.ports) ports = m.ports;
        if (m.audio_devices) audioDevices = m.audio_devices;
        if (m.models) MODELS = m.models;
        buildProfile(); renderAll(); renderSpots(); renderVoice(); fillSettings(); linkAuto();
        if (isServer && (m.codecs || []).includes("opus")) opusSetup();
        break;
      case "state": Object.assign(S, m.s); renderPartial(m.s); break;
      case "profile": P = m.profile; buildProfile(); renderAll(); break;
      case "spot": spots.unshift(m.spot); spots = spots.slice(0, 150); renderSpots(); break;
      case "voice": voice = m.voice; renderVoice(); break;
      case "settings": SET = m.settings; fillSettings(); renderLinks(); break;
      case "ports": ports = m.ports; audioDevices = m.audio_devices; fillSettings(); break;
      case "error": toast(m.msg); break;
      case "relogin": location.reload(); break;
      case "link_list": linkFound(m.raw); break;
      case "link_fail": linkState(m.msg, true); toast(m.msg); break;
      case "link_ask": linkAsk(m); break;
      case "link": location.href = m.url; break;
      case "ptt_refused": pttDrop(); break;
      case "cat_test": catTest(m); break;
      case "ptt_test": toast(m.msg, m.ok !== false); break;
      case "cat_raw": termLine("» " + m.q, "tx"); termLine("« " + m.r, "rx"); break;
      case "tool": toolReply(m); break;
      case "progress": toolProgress(m); break;
      case "raw": if ($("#termAll").checked) termLine((m.d === "TX" ? "» " : "« ") + m.x, m.d === "TX" ? "tx" : "rx"); break;
    }
  };
}
function send(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }
function cmd(c, extra = {}) { send(Object.assign({t: "cmd", c}, extra)); }

let toastT = null;
function toast(msg, info = false) {
  if (!msg) return;
  const t = $("#toast"); t.textContent = msg; t.className = info ? "info" : ""; t.style.display = "block";
  clearTimeout(toastT); toastT = setTimeout(() => t.style.display = "none", 4500);
}

/* ================================================================ profil radia */
const BAND_LABEL = {"160": "1.8", "80": "3.5", "60": "5", "40": "7", "30": "10", "20": "14", "17": "18", "15": "21", "12": "24", "10": "28", "6": "50", "4": "70", "2": "144", "1.25": "222", "70cm": "430", "23cm": "1240", "13cm": "2300", "6cm": "5650", "3cm": "10 GHz", "MW": "0.5–1.6", "UKF": "88–108", "AIR": "118–137"};
const bandName = (b, sp = " ") => /^[\d.]+$/.test(b) ? b + sp + "m" : b;
const isIK = () => !!P && (P.vendor === "Icom" || P.vendor === "Kenwood");
const PROTO = {old: (EN ? "old binary CAT (5-byte blocks)" : "stary, binarny CAT (bloki 5-bajtowe)"), new: (EN ? "ASCII CAT (commands ending with “;”)" : "CAT ASCII (polecenia zakończone „;”)"), civ: (EN ? "Icom CI-V (binary frames)" : "Icom CI-V (ramki binarne)"),
  kenwood: (EN ? "Kenwood CAT (ASCII commands ending with “;”)" : "Kenwood CAT (polecenia ASCII zakończone „;”)"), kenth: (EN ? "Kenwood TM/TH (ASCII commands ending with CR)" : "Kenwood TM/TH (polecenia ASCII zakończone CR)")};
let radioModel = null;
function buildProfile() {
  if (P && P.model !== radioModel) {            // inne radio: dane poprzedniego w oknie RADIO są nieważne
    radioModel = P.model;
    if (typeof resetRadioWindow === "function") resetRadioWindow();
    for (const id of ["#fft", "#wf"]) { const c = $(id); c.getContext("2d").clearRect(0, 0, c.width, c.height); }
  }
  const bands = $("#bands"), modes = $("#modes");
  bands.innerHTML = ""; modes.innerHTML = "";
  const bl = P ? P.bands : [];
  for (const b of bl) {
    const e = document.createElement("button");
    e.innerHTML = `${bandName(b.name, "")}<small>${BAND_LABEL[b.name] || ""}${b.name === "3cm" ? "" : " MHz"}</small>`;
    e.dataset.band = b.name; e.onclick = () => cmd("band", {b: b.name});
    bands.appendChild(e);
  }
  for (const m of (P ? P.modes : [])) {
    const e = document.createElement("button");
    e.textContent = m; e.dataset.mode = m; e.onclick = () => cmd("mode", {m});
    modes.appendChild(e);
  }
  const caps = P ? P.caps : {};
  const capOn = k => { const v = caps[k]; return Array.isArray(v) ? v.length > 0 : !!v; };
  $$("[data-cap]").forEach(e => e.classList.toggle("na", !!P && !capOn(e.dataset.cap)));
  $$("[data-autohide]").forEach(pn => pn.classList.toggle("na", !!P && ![...pn.querySelectorAll("[data-cap]")].some(e => !e.classList.contains("na"))));
  const tms = $("#txMeterSel");
  if (P) [...tms.options].forEach(o => o.hidden = o.value !== "PO" && !(caps.meters || []).includes(o.value));
  fillSel("agc", caps.agc || ["OFF", "FAST", "MID", "SLOW", "AUTO"]);
  fillSel("ipo", caps.ipo || ["IPO", "AMP1", "AMP2"]);
  fillSel("att", caps.att || ["OFF", "ON"]);
  fillSel("rf_span", caps.rf_span || []);
  if (!caps.rf_scope) S.rf_scope = false;
  for (const box of $$(".slider")) {            // zakresy suwaków wg radia
    const k = box.dataset.lvl, z = LVL0[k], mx = caps[{nr_level: "nr"}[k] ? "nr_max" : k + "_max"], i = $("input", box);
    const l = (caps.lvl || {})[k] || (z && mx > 0 && k !== "rf" && k !== "shift" ? [Math.min(z[0], mx), mx, z[2]] : z);
    if (l) { i.min = l[0]; i.max = l[1]; i.step = l[2] || 1; if (+box.dataset.def > l[1]) box.dataset.def = Math.round(l[1] / 2); }
  }
  $('[data-lvl=pwr] span').textContent = caps.pwr_pct ? "PWR%" : "PWR";
  $("#ptt").classList.toggle("na", !!P && caps.ptt === false); $("#pttHold").classList.toggle("na", !!P && caps.ptt === false);
  $("#txPanel").classList.toggle("na", !!P && caps.ptt === false && !capOn("atu"));
  const vt = $('[data-tab=voice]'), noTx = !!P && caps.ptt === false;     // bez PTT z CAT nie ma czym nadać CQ
  vt.classList.toggle("na", noTx); if (noTx && vt.classList.contains("on")) $('[data-tab=cluster]').click();
  // ustawienia WSJT-X dopasowane do radia
  const wjData = !P || P.modes.includes("DATA-U"), wj = [];
  $("#wjMode").textContent = wjData ? "Data/Pkt" : P.modes.includes("USB") ? "USB" : "None";
  if (P && caps.ptt === false && P.max_power > 0) wj.push(EN ? "This radio does not transmit over CAT. Set PTT to RTS or DTR in Settings → Radio here and keep PTT Method: CAT in WSJT-X." : "To radio nie nadaje przez CAT. Tutaj w Ustawieniach → Radio wybierz PTT linią RTS albo DTR, a w WSJT-X zostaw PTT Method: CAT.");
  if (!wjData) wj.push(EN ? "This radio has no data mode over CAT. If you turn one on at the radio, choose Mode: None." : "Przez CAT to radio nie ma trybu danych. Jeśli włączasz go na radiu, ustaw Mode: None.");
  if (P && caps.meter_tx && (caps.meters || []).includes("SWR")) wj.push(EN ? "WSJT-X 3 can show power and SWR: tick Read and display PWR and SWR." : "WSJT-X 3 może pokazywać moc i SWR: zaznacz Read and display PWR and SWR.");
  $("#wjNote").textContent = wj.join(" "); $("#wjNote").classList.toggle("na", !wj.length);
  $("#pttNone").classList.toggle("na", !(P && caps.ptt === false && P.max_power > 0));
  const ctOpts = isIK() ? ["OFF", "TSQL", "TONE"].concat(caps.dcs_ok ? ["DTCS"] : []) : {"FT-991A": ["OFF", "TSQ", "ENC", "DCS", "DCS ENC"]}[P && P.model] || (P && P.dcs ? ["OFF", "TSQ", "ENC", "DCS"] : ["OFF", "TSQ", "ENC"]);
  $("#fmCt").innerHTML = ctOpts.map((o, i) => `<option value="${i}">${o}</option>`).join("");
  $("#fmCn").innerHTML = CTCSS.map((f, i) => `<option value="${i}">${f.toFixed(1)}</option>`).join("");
  const rf = $('[data-lvl=rf] input'); if (P) { rf.max = caps.rf_max || 255; $('[data-lvl=rf]').dataset.def = caps.rf_max || 255; }
  const sh = $('[data-lvl=shift] input'); if (P && !isIK()) { sh.min = -(caps.shift_max || 1200); sh.max = caps.shift_max || 1200; }
  const pw = $('[data-lvl=pwr] input'); if (P) { pw.min = caps.pwr_pct ? 0 : P.min_power; pw.max = S.pwr_max && S.connected ? S.pwr_max : caps.pwr_pct ? 100 : P.max_power; }
  const chip = $("#chipModel");
  if (P) {
    const st = P.protocol === "old" ? "old" : P.status;
    const lab = {old: (EN ? "old CAT" : "stary CAT"), "instrukcja": (EN ? "per manual" : "wg instrukcji"), "przybliżony": (EN ? "approximate" : "przybliżony"), "sprzęt": (EN ? "verified" : "sprawdzony")}[st] || st;
    chip.innerHTML = `${esc(P.name)}<span class="badge ${st === "sprzęt" ? "hw" : st}">${lab}</span>${(P.limits || []).length ? " ⓘ" : ""}`;
  } else chip.textContent = "—";
  $("#termIn").placeholder = P && P.protocol === "civ" ? (EN ? "hex bytes without FE FE and FD, e.g. 03 or 14 0A" : "bajty hex bez FE FE i FD, np. 03 albo 14 0A") : P && P.protocol === "kenth" ? "np. ID   FO 0   BC" :
    P && P.protocol === "kenwood" ? "np. ID;  IF;  FA;  MD;" : P && P.protocol === "old" ? (EN ? "hex bytes, e.g. 00 00 00 00 03 /5" : "bajty hex, np. 00 00 00 00 03 /5") : "np. ID;  FA;  MD0;  RM5;";
  $("#termHint").textContent = P && P.protocol === "old" ? (EN ? "binary protocol: 5 hex bytes, after / the number of reply bytes" : "protokół binarny: 5 bajtów hex, po / liczba bajtów odpowiedzi") : P && P.protocol === "civ" ? (EN ? "CI-V: command, subcommand, data" : "CI-V: polecenie, podpolecenie, dane") : "";
  scopeMode();
}
let MODELS = [];
const LVL0 = {af: [0, 255, 1], sql: [0, 100, 1], mic: [0, 100, 1], ks: [4, 60, 1], nr_level: [1, 15, 1], width: [0, 23, 1], shift: [-1200, 1200, 20]};
function showLimits() {
  if (!P) return;
  $("#limTitle").textContent = P.name;
  const proto = PROTO[P.protocol] || P.protocol;
  const st = {"instrukcja": (EN ? "formats from the CAT manual" : "formaty wg instrukcji CAT"), "przybliżony": (EN ? "approximate formats – no complete CAT manual" : "formaty przybliżone – brak pełnej instrukcji CAT"), "sprzęt": (EN ? "verified on the radio" : "sprawdzony na radiu")}[P.status] || P.status;
  const un = (P.unsupported || []).length ? (EN ? `<p>Commands disabled after connecting (the radio rejected them): <code>${P.unsupported.join(" ")}</code></p>` : `<p>Polecenia wyłączone po połączeniu (radio je odrzuciło): <code>${P.unsupported.join(" ")}</code></p>`) : "";
  $("#limBody").innerHTML = (EN ? `<p><b>Protocol:</b> ${proto}<br><b>Status:</b> ${st}<br><b>Command set:</b> ${esc(P.cmdset_source || "—")}</p>
    <p><b>Limitations:</b></p><ul class="limlist">${(P.limits || []).map(l => `<li>${esc(l)}</li>`).join("") || (EN ? "<li>none known</li>" : "<li>brak znanych</li>")}</ul>${un}
    <p class="muted small">Buttons and sliders this radio does not have are hidden.</p>` : `<p><b>Protokół:</b> ${proto}<br><b>Status:</b> ${st}<br><b>Zestaw poleceń:</b> ${esc(P.cmdset_source || "—")}</p>
    <p><b>Ograniczenia:</b></p><ul class="limlist">${(P.limits || []).map(l => `<li>${esc(l)}</li>`).join("") || (EN ? "<li>none known</li>" : "<li>brak znanych</li>")}</ul>${un}
    <p class="muted small">Przyciski i suwaki, których to radio nie ma, są ukryte.</p>`);
  $("#limits").classList.remove("hidden");
}
const CTCSS = [67.0, 69.3, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5, 94.8, 97.4, 100.0, 103.5, 107.2, 110.9, 114.8, 118.8, 123.0, 127.3, 131.8, 136.5, 141.3, 146.2, 151.4, 156.7, 159.8, 162.2, 165.5, 167.9, 171.3, 173.8, 177.3, 179.9, 183.5, 186.2, 189.9, 192.8, 196.6, 199.5, 203.5, 206.5, 210.7, 218.1, 225.7, 229.1, 233.6, 241.8, 250.3, 254.1];
function fillSel(n, list) {
  const s = $(`[data-sel=${n}]`); if (!s) return; s.innerHTML = list.map(v => `<option>${v}</option>`).join("");
}

/* ================================================================ render */
function renderAll() { renderPartial(S); renderMems(); }
function renderFirewall(f) {
  if (!f) return;
  if (f.supported === false) { $("#fwBox").classList.add("na"); return; }
  $("#fwState").innerHTML = f.ok ? (EN ? "<span class=\"ok\">✓ rules are fine</span>" : '<span class="ok">✓ reguły w porządku</span>') : '<span class="bad">✗ ' + esc((f.problems || []).join("; ") || f.error || "problem") + "</span>";
  const nets = (f.networks || []).map(n => `${esc(n.name)} (${n.category === "Public" ? (EN ? "public" : "publiczna") : n.category === "Private" ? (EN ? "private" : "prywatna") : esc(n.category)})`).join(", ");
  $("#fwInfo").textContent = (f.error && f.ok ? f.error + " " : "") + (nets ? (EN ? "Networks: " : "Sieci: ") + nets : "");
}
function renderPartial(d) {
  if ("firewall" in d) { renderFirewall(d.firewall); if (d.firewall && d.firewall.supported && !d.firewall.ok && SET.remote_enabled) toast((EN ? "Windows Firewall blocks the phone – Settings → Remote access → Allow in Windows Firewall" : "Zapora Windows blokuje telefon – Ustawienia → Zdalny dostęp → Zezwól w Zaporze Windows")); }
  if ("swr_trip" in d) { $("#swrTrip").classList.toggle("na", !S.swr_trip); $("#swrTripV").textContent = S.swr_trip ? S.swr_trip.toFixed(1) : ""; }
  if ("rec" in d || "rec_s" in d) recButton();
  if ("rec" in d && !$("#settings").classList.contains("hidden")) recLoad();
  if ("update" in d) renderUpdate();
  if ("name_a" in d) drawName("#nameA", S.name_a);
  if ("name_b" in d) drawName("#nameB", S.name_b);
  if ("pwr_max" in d && S.pwr_max) {
    $("[data-lvl=pwr] input").max = S.pwr_max; $("[data-lvl=pwr]").dataset.def = Math.round(S.pwr_max / 2);
    if (S.pwr != null) setSlider("pwr", S.pwr);
    txScale();
  }
  if ("mic_level" in d) {
    const i = $("#micLev i"), v = Math.min(1, S.mic_level || 0);
    i.style.width = (v > 0 ? Math.max(0, 1 + Math.log10(v) / 2.5) * 100 : 0).toFixed(0) + "%"; i.classList.toggle("hot", v > 0.97);
  }
  if ("connected" in d || "port" in d || "error" in d || "waiting" in d) {
    if (S.connected) setConnChip(true, (S.port || "").split("/").pop() + (S.baud ? " · " + S.baud : ""));
    else setConnChip(false, S.waiting ? (EN ? "Waiting for the radio…" : "Czekam na radio…") : S.error || (EN ? "Disconnected" : "Rozłączone"));
    if (d.error && !S.swr_trip) toast(d.error);
  }
  if ("freq_a" in d || "tx" in d || "split" in d) drawFreq("A", S.freq_a);
  if ("freq_b" in d || "tx" in d || "split" in d) drawFreq("B", S.freq_b);
  if ("mode_a" in d) {
    $("#modeA").textContent = S.mode_a || "---";
    $$("#modes button").forEach(b => b.classList.toggle("sel", b.dataset.mode === S.mode_a));
  }
  if ("band" in d) {
    $("#bandA").textContent = S.band ? bandName(S.band) : (EN ? "out of band" : "poza pasmem");
    $$("#bands button").forEach(b => b.classList.toggle("sel", b.dataset.band === S.band));
  }
  if ("tx" in d || "split" in d) {
    const tx = !!S.tx;
    $("#rxtxA").textContent = tx && !S.split ? "TX" : "RX"; $("#rxtxA").classList.toggle("tx", tx && !S.split);
    $("#rxtxB").textContent = S.split ? (tx ? "TX" : "TX VFO") : ""; $("#rxtxB").classList.toggle("tx", tx && !!S.split);
    $("#ptt").classList.toggle("on", tx);
    if (!tx) $("#pttHold").classList.remove("on");
    if (!tx) { $("#txFill").style.width = "0%"; $("#txVal").textContent = "--"; $("#poVal").textContent = "0"; }
    else renderTxMeter();
  }
  if ("s_raw" in d && !S.tx) {
    const pc = S.s_raw / 255 * 100;
    $("#sFill").style.width = pc.toFixed(1) + "%";
    const now = Date.now();
    if (pc >= sPeak || now - sPeakT > 1500) { sPeak = pc; sPeakT = now; $("#sPeak").style.left = pc.toFixed(1) + "%"; }
    $("#sVal").textContent = S.s_text || "--";
  }
  if (S.tx && ("po" in d || "swr" in d || "alc" in d || "comp" in d || "idd" in d)) renderTxMeter();
  if ("po" in d) $("#poVal").textContent = S.tx ? Math.round(S.po || 0) : "0";
  if ("swr" in d) $("#swrVal").textContent = S.swr != null ? S.swr.toFixed(1) : "--";
  if ("vdd" in d) $("#vddVal").textContent = S.vdd != null ? S.vdd.toFixed(1) : "--";
  if ("clar" in d || "rit" in d || "xit" in d) {
    const c = S.clar || 0, on = !!(S.rit || S.xit);
    $("#clarVal").textContent = (c >= 0 ? "+" : "−") + (Math.abs(c) / 1000).toFixed(2);
    $("#clarVal").classList.toggle("on", on); $("#clarTag").classList.toggle("on", on);
    $("#clarTag").textContent = S.rit && S.xit ? "RIT/XIT" : S.rit ? "RIT" : S.xit ? "XIT" : "CLAR";
  }
  renderInd(d);
  for (const k of ["lock", "fine", "vox", "split", "txw", "rit", "xit", "nb", "nr", "dnf", "notch", "contour", "proc", "atu"])
    if (k in d) $$(`[data-tog=${k}]`).forEach(b => b.classList.toggle("on", !!S[k]));
  for (const k of ["af", "rf", "sql", "mic", "pwr", "ks", "nr_level", "width", "shift"]) if (k in d) setSlider(k, S[k]);
  if ("width_txt" in d || "width" in d) if (S.width_txt) $("[data-lvl=width] b").textContent = S.width_txt;
  if ("rf_scope" in d) scopeMode();
  for (const k of ["agc", "ipo", "att", "rf_span"]) if (k in d && S[k] != null) { const s = $(`[data-sel=${k}]`); if (document.activeElement !== s) s.value = S[k]; }
  if ("atu_tuning" in d) $("#btnTune").classList.toggle("sel", !!S.atu_tuning);
  if ("power_on" in d || "connected" in d) $("#btnPower").classList.toggle("off", S.power_on === false || !S.connected);
  if (d.info) toast(d.info, true);
  if ("mem_ch" in d) $("#memCh").textContent = S.mem_ch || "—";
  if ("rpt_shift" in d && document.activeElement !== $("#fmShift")) $("#fmShift").value = S.rpt_shift ?? 0;
  if ("tone_mode" in d && document.activeElement !== $("#fmCt")) $("#fmCt").value = S.tone_mode ?? 0;
  if ("tone" in d && document.activeElement !== $("#fmCn")) $("#fmCn").value = S.tone ?? 0;
  if ("audio" in d || "audio_info" in d || "audio_error" in d) {
    $("#btnAudio").classList.toggle("on", S.audio === "on" || S.audio === "sim");
    $("#sAudioInfo").textContent = S.audio === "off" ? (S.audio_error || (EN ? "Audio is off" : "Audio wyłączone")) : (S.audio_info || "");
    if (d.audio_error) toast(d.audio_error);
  }
  if ("remote_clients" in d || "remote_list" in d) {
    $("#chipRemote").textContent = "📱 " + (S.remote_clients || 0);
    $("#chipRemote").classList.toggle("ok", (S.remote_clients || 0) > 0);
    $("#chipRemote").title = (EN ? "Remote clients: " : "Zdalni klienci: ") + ((S.remote_list || []).join(", ") || (EN ? "none" : "brak"));
  }
  if ("rigctld" in d || "rigctld_clients" in d || "rigctld_error" in d) {
    const c = $("#chipRig");
    c.textContent = S.rigctld === "on" ? `rigctld :${S.rigctld_port || 4532}` + (S.rigctld_clients ? ` · ${S.rigctld_clients}` : "") : "rigctld off";
    c.classList.toggle("ok", S.rigctld === "on" && S.rigctld_clients > 0);
    if (d.rigctld_error) toast(d.rigctld_error);
  }
  if ("wsjtx_mode" in d || "wsjtx_tx" in d || "wsjtx_dial" in d) {
    const on = !!S.wsjtx_mode;
    $("#chipWsjtx").textContent = on ? "WSJT-X " + S.wsjtx_mode : "WSJT-X —";
    $("#chipWsjtx").classList.toggle("ok", on);
    $("#wsjtxStatus").textContent = on ? `${S.wsjtx_id || "WSJT-X"}: ${S.wsjtx_mode}, dial ${(S.wsjtx_dial / 1e6).toFixed(3)} MHz, ${S.wsjtx_tx ? "TX" : "RX"}` : (EN ? "WSJT-X is not sending status." : "WSJT-X nie wysyła statusu.");
    $("#ft8").classList.toggle("sel", S.wsjtx_mode === "FT8"); $("#ft4").classList.toggle("sel", S.wsjtx_mode === "FT4");
  }
  if ("cluster_state" in d || "cluster_info" in d) {
    const c = $("#chipCluster");
    c.textContent = {on: "Cluster ✓", off: "Cluster —", connecting: "Cluster …", error: "Cluster ✕"}[S.cluster_state] || "Cluster";
    c.classList.toggle("ok", S.cluster_state === "on"); c.classList.toggle("warn", S.cluster_state === "error");
    c.title = S.cluster_info || "";
  }
  if ("memories" in d) renderMems();
  if ("cq_busy" in d || "cq_slot" in d || "beacon" in d || "beacon_count" in d || "beacon_left" in d || "beacon_phase" in d) renderVoiceStatus();
  if (d.cq_error) toast(d.cq_error);
  if ("ptt_source" in d) {
    const src = S.ptt_source || "";
    $("#micLev").classList.toggle("on", src.startsWith("ws:") && (src !== "ws:" + myId || pcMicOn));
    $("#micLev i").style.width = "0";
    $("#pttInfo").textContent = !src ? "" : src === "voice" ? (EN ? "VOICE CQ is transmitting" : "Nadaje VOICE CQ") : src === "rigctld" ? (EN ? "PTT from WSJT-X / rigctld" : "PTT z WSJT-X / rigctld") :
      src === "ws:" + myId ? (pcMicOn ? (EN ? "You are transmitting with the PC microphone" : "Nadajesz mikrofonem PC") : (EN ? "You are transmitting (radio microphone / VOX)" : "Nadajesz (mikrofon radia / VOX)")) : (EN ? "The phone / a remote client is transmitting" : "Nadaje telefon / klient zdalny");
  }
}
function renderInd(d) {
  for (const b of $$("[data-ind]")) {
    const k = b.dataset.ind; if (!(k in d)) continue;
    const v = S[k];
    if (k === "mode_a") { b.textContent = v || "---"; continue; }
    if (k === "agc") { b.textContent = "AGC-" + (v ? (v === "OFF" ? "OFF" : v[0]) : "-"); b.classList.toggle("on", !!v && v !== "OFF"); continue; }
    if (k === "ipo") { b.textContent = !isIK() ? v || "IPO" : v && v !== "OFF" ? v : "PRE"; b.classList.toggle("on", !!v && v !== "IPO" && v !== "OFF"); continue; }
    if (k === "rpt_shift") { b.textContent = ["RPT", "RPT +", "RPT −"][v] || "RPT"; b.classList.toggle("on", !!v); continue; }
    if (k === "tone_mode") { b.textContent = (isIK() ? ["TONE", "TSQL", "TONE", "DTCS"] : ["TONE", "TSQ", "ENC", "DCS", "DCS ENC"])[v] || "TONE"; b.classList.toggle("on", !!v); continue; }
    if (k === "vfo_mem") { b.textContent = v || "VFO"; b.classList.toggle("on", !!v && v !== "VFO"); continue; }
    if (k === "att") { b.textContent = "ATT" + (v && v !== "OFF" && v !== "ON" ? " " + v : ""); b.classList.toggle("on", !!v && v !== "OFF"); continue; }
    b.classList.toggle("on", !!v);
  }
}
function setConnChip(ok, txt) {
  const c = $("#chipConn"); c.classList.toggle("ok", ok); c.classList.toggle("err", !ok);
  c.title = ok ? S.port || "" : txt;
  $("span", c).textContent = ok ? (EN ? "Connected " : "Połączone ") + txt : txt;
}
let sPeak = 0, sPeakT = 0;
const maxPwr = () => S.po_max || S.pwr_max || (P ? P.max_power : 100);
const TXSCALES = {SWR: [[0, "1"], [25, "1.5"], [50, "2"], [75, "2.5"], [100, "3"]],
  ALC: [[0, "0"], [50, ""], [100, "MAX"]], COMP: [[0, "0"], [33, "5"], [66, "10"], [100, "15dB"]], IDD: [[0, "0"], [40, "10"], [80, "20"], [100, "25A"]]};
function txScale() {
  const sel = $("#txMeterSel").value;
  $("#txScale").innerHTML = (TXSCALES[sel] || [0, 25, 50, 75, 100].map(p => [p, +(maxPwr() * p / 100).toFixed(1) + (p === 100 ? "W" : "")])).map(([p, t]) => `<span style="left:${Math.min(97, Math.max(3, p))}%">${t}</span>`).join("");
}
function renderTxMeter() {
  const sel = $("#txMeterSel").value;
  let pct = 0, txt = "--";
  const maxp = maxPwr();
  if (sel === "PO") { pct = (S.po || 0) / maxp * 100; txt = (S.po || 0).toFixed(0) + " W"; }
  if (sel === "SWR") { pct = Math.min(100, ((S.swr || 1) - 1) / 2 * 100); txt = (S.swr || 1).toFixed(1); }
  if (sel === "ALC") { pct = (S.alc || 0) / 255 * 100; txt = S.alc ?? "--"; }
  if (sel === "COMP") { pct = (S.comp || 0) / 255 * 100; txt = S.comp ?? "--"; }
  if (sel === "IDD") { pct = (S.idd || 0) / 25 * 100; txt = (S.idd || 0).toFixed(1) + " A"; }
  $("#txFill").style.width = Math.min(100, pct).toFixed(1) + "%";
  $("#poVal").textContent = Math.round(S.po || 0);
  $("#txVal").textContent = txt;
  $("#sFill").style.width = "0%"; $("#sVal").textContent = "TX";
}
$("#txMeterSel").addEventListener("change", txScale); txScale();
(function sScale() {
  const pts = [[6, "S", ""], [15, "1", ""], [45, "3", ""], [75, "5", ""], [105, "7", ""], [130, "9", ""], [172, "+20", "red"], [212, "+40", "red"], [246, "+60dB", "red"]];
  $("#sScale").innerHTML = pts.map(([r, t, c]) => `<span class="${c}" style="left:${r / 255 * 100}%">${t}</span>`).join("");
  $("#meterS .mbar").insertAdjacentHTML("beforeend", '<div class="mred"></div>');
})();

/* ---------- nazwa stacji ---------- */
function drawName(sel, n) {
  const el = $(sel); el.classList.toggle("empty", !n || !(n.name || n.ch));
  if (!n || !(n.name || n.ch)) { el.textContent = (EN ? "+ name" : "+ nazwa"); return; }
  const bits = [];
  if (n.ch) bits.push((EN ? "channel " : "kanał ") + n.ch);
  if (n.call) bits.push(n.call);
  if (n.qth) bits.push(n.qth);
  if (n.km != null) bits.push((EN ? String(n.km) : String(n.km).replace(".", ",")) + " km");
  if (n.mode) bits.push(n.mode);
  if (n.more) bits.push(`+${n.more} ${n.km == null ? (EN ? "– enter your locator" : "– wpisz lokator") : (EN ? "further away" : "dalej")}`);
  el.innerHTML = `${esc(n.name || "")}${bits.length ? `<small>${esc(bits.join(" · "))}</small>` : ""}${n.side === "in" ? (EN ? "<small class=\"warn\">repeater INPUT</small>" : '<small class="warn">WEJŚCIE przemiennika</small>') : ""}`;
}
for (const v of ["A", "B"]) $("#name" + v).onclick = () => {
  const hz = S["freq_" + v.toLowerCase()], n = S["name_" + v.toLowerCase()];
  if (!hz) return;
  const t = prompt((EN ? `Your own name for ${(hz / 1e6).toFixed(4)} MHz (an empty field restores the name from the list):` : `Własna nazwa dla ${(hz / 1e6).toFixed(4)} MHz (puste pole przywraca nazwę z listy):`), n && n.src === "own" ? n.name : "");
  if (t !== null) cmd("freq_name", {hz, name: t});
};

/* ---------- częstotliwość ---------- */
function drawFreq(vfo, hz) {
  const el = $("#freq" + vfo);
  if (!hz) { el.textContent = "--.---.---"; return; }
  const s = String(hz).padStart(P && P.fmax >= 1e9 ? 10 : 9, " "), n = s.length;
  el.classList.toggle("long", n > 9);
  // podział: MHz . kHz . Hz  -> wagi cyfr do kółka myszy
  let html = "";
  for (let i = 0; i < s.length; i++) {
    const w = 10 ** (s.length - 1 - i);
    if ((i === n - 6 || i === n - 3) && s[i - 1] !== " ") html += '<span class="p">.</span>';
    const ch = s[i] === " " ? "" : s[i];
    html += `<span class="d${i >= n - 3 ? " hz" : ""}" data-w="${w}">${ch}</span>`;
  }
  el.innerHTML = html;
  const txOnThis = S.tx && ((vfo === "A" && !S.split) || (vfo === "B" && S.split));
  el.classList.toggle("tx", !!txOnThis);
}
let wheelAcc = {A: 0, B: 0}, wheelT = {};
function onWheel(ev) {
  ev.preventDefault();
  const vfo = ev.currentTarget.dataset.vfo;
  const d = ev.target.closest(".d");
  let w = d ? +d.dataset.w : +$("#stepSel").value;
  if (S.fine) w = 1;
  const dir = ev.deltaY < 0 ? 1 : -1;
  wheelAcc[vfo] += dir * w;
  const k = "freq_" + vfo.toLowerCase();
  S[k] = (S[k] || 0) + dir * w; drawFreq(vfo, S[k]); // natychmiastowy podgląd
  clearTimeout(wheelT[vfo]);
  wheelT[vfo] = setTimeout(() => { cmd("freq", {vfo, hz: S[k]}); wheelAcc[vfo] = 0; }, 40);
}
function parseFreq(t) {
  t = t.trim().replace(/,/g, ".");
  if (!t) return null;
  const dots = (t.match(/\./g) || []).length;
  if (dots >= 2) return parseInt(t.replace(/\./g, ""), 10);
  const v = parseFloat(t);
  if (isNaN(v)) return null;
  const mhz = Math.round(v * 1e6), khz = Math.round(v * 1e3), ok = f => P && f >= (P.fmin || 3e4) && f <= P.fmax;
  if (v >= 1000 && ok(mhz) && !P.bands.some(b => khz >= b.lo && khz <= b.hi)) return mhz;      // np. 1296.2 w radiu z pasmem 23 cm
  return v < 1000 ? mhz : khz;
}
function editFreq(vfo) {
  const el = $("#freq" + vfo), inp = $("#freqEdit" + vfo);
  el.style.display = "none"; inp.style.display = "block"; inp.value = ""; inp.focus();
  const done = ok => {
    inp.onkeydown = inp.onblur = null;
    if (ok) { const hz = parseFreq(inp.value); if (hz) cmd("freq", {vfo, hz}); }
    inp.style.display = "none"; el.style.display = "block";
  };
  inp.onkeydown = e => { if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); };
  inp.onblur = () => done(false);
}
for (const v of ["A", "B"]) {
  const el = $("#freq" + v);
  el.addEventListener("wheel", onWheel, {passive: false});
  el.addEventListener("click", () => editFreq(v));
  el.addEventListener("keydown", e => {
    const st = +$("#stepSel").value;
    if (e.key === "ArrowUp" || e.key === "ArrowRight") { cmd("step", {vfo: v, hz: st}); e.preventDefault(); }
    if (e.key === "ArrowDown" || e.key === "ArrowLeft") { cmd("step", {vfo: v, hz: -st}); e.preventDefault(); }
  });
}

/* ---------- suwaki ---------- */
function setSlider(k, v) {
  const box = $(`[data-lvl=${k}]`); if (!box || v == null) return;
  const inp = $("input", box);
  if (!box.dragging) inp.value = v;
  $("b", box).textContent = k === "shift" ? (v > 0 ? "+" : "") + v : v;
}
$$(".slider").forEach(box => {
  const k = box.dataset.lvl, inp = $("input", box);
  let t = null;
  inp.addEventListener("pointerdown", () => box.dragging = true);
  inp.addEventListener("pointerup", () => setTimeout(() => box.dragging = false, 400));
  inp.addEventListener("input", () => {
    $("b", box).textContent = inp.value;
    clearTimeout(t); t = setTimeout(() => cmd("level", {n: k, v: +inp.value}), 30);
  });
  inp.addEventListener("contextmenu", e => { e.preventDefault(); inp.value = box.dataset.def; cmd("level", {n: k, v: +box.dataset.def}); });
  inp.addEventListener("wheel", e => {
    e.preventDefault(); inp.value = +inp.value + (e.deltaY < 0 ? 1 : -1) * (+inp.step || 1);
    inp.dispatchEvent(new Event("input"));
  }, {passive: false});
});
$$("[data-sel]").forEach(s => s.addEventListener("change", () => cmd("select", {n: s.dataset.sel, v: s.value})));
$$("[data-tog]").forEach(b => b.addEventListener("click", () => cmd("toggle", {n: b.dataset.tog})));
$$("[data-act]").forEach(b => { if (b.id !== "qmb") b.addEventListener("click", () => cmd("action", {a: b.dataset.act})); });
$$("[data-clar]").forEach(b => b.addEventListener("click", () => cmd("clar_step", {hz: +b.dataset.clar})));
$("#bandUp").onclick = () => cmd("action", {a: "band_up"});
$("#bandDown").onclick = () => cmd("action", {a: "band_down"});
$("#txMeterSel").onchange = renderTxMeter;
$("#btnScope").onclick = () => cmd("toggle", {n: "rf_scope"});
$("#btnPower").onclick = () => {
  if (!S.connected) { cmd("power_on_port"); toast((EN ? "Turning the radio on…" : "Włączam radio…"), true); }
  else if (S.power_on === false) { cmd("toggle", {n: "power_on", on: true}); toast((EN ? "Turning the radio on…" : "Włączam radio…"), true); }
  else if (confirm((EN ? "Turn the radio off?" : "Wyłączyć radio?"))) cmd("toggle", {n: "power_on", on: false});
};
// QMB: klik = wywołaj, przytrzymanie = zapisz
(() => {
  const b = $("#qmb"); let t = null, held = false;
  b.addEventListener("pointerdown", () => { held = false; t = setTimeout(() => { held = true; cmd("action", {a: "qmb_store"}); toast((EN ? "QMB stored" : "QMB zapisane"), true); }, 700); });
  b.addEventListener("pointerup", () => { clearTimeout(t); if (!held) cmd("action", {a: "qmb_recall"}); });
})();

/* ---------- pamięci M1-M6 ---------- */
let storing = false;
function renderMems() {
  const box = $("#mems"); box.innerHTML = "";
  const mem = S.memories || [];
  for (let i = 0; i < 6; i++) {
    const m = mem[i], b = document.createElement("button");
    b.innerHTML = `<b>M${i + 1}</b>${m ? (m.f / 1e6).toFixed(3) + (m.n ? `<span>${esc(m.n)}</span>` : "<br>" + esc(m.m || "")) : "—"}`;
    if (m) b.title = `${(m.f / 1e6).toFixed(5)} MHz ${m.m || ""} ${m.n || ""}`;
    b.onclick = () => {
      if (storing) { cmd("mem_store", {i}); storing = false; box.classList.remove("storing"); }
      else cmd("mem_recall", {i});
    };
    box.appendChild(b);
  }
}
$("#memStore").onclick = () => { storing = !storing; $("#mems").classList.toggle("storing", storing); };

/* ================================================================ PTT */
let pttHeld = false, pttKeep = null, pttHoldOn = false;
function pttDown() {
  if (pttHeld) return;
  pttHeld = true;
  cmd("ptt", {on: true, mic: pcMicOn});
  if (pcMicOn) startMicTx();
  clearInterval(pttKeep);
  pttKeep = setInterval(() => cmd("ptt_keepalive"), 400);
}
function pttUp() {
  if (!pttHeld) return;
  pttHeld = false; pttHoldOn = false; $("#pttHold").classList.remove("on");
  clearInterval(pttKeep);
  stopMicTx();
  cmd("ptt", {on: false});
}
// PC odmówił nadawania: stan przycisku wraca bez wysyłania kolejnych poleceń
function pttDrop() { pttHeld = false; pttHoldOn = false; $("#pttHold").classList.remove("on"); clearInterval(pttKeep); stopMicTx(); }
const pttBtn = $("#ptt");
pttBtn.addEventListener("pointerdown", e => { e.preventDefault(); pttBtn.setPointerCapture(e.pointerId); pttDown(); });
pttBtn.addEventListener("pointerup", pttUp);
pttBtn.addEventListener("pointercancel", pttUp);
$("#pttHold").onclick = () => {
  if (pttHoldOn) { pttUp(); return; }
  pttDown(); pttHoldOn = true; $("#pttHold").classList.add("on");
};
// Klawisz PTT działa tylko na głównym ekranie: bez otwartego okna i bez pola, listy czy przycisku z fokusem
function pttKeyFree(e) {
  if ($$(".modal").some(m => !m.classList.contains("hidden"))) return false;
  const t = e.target;
  return !(t && t.closest && t.closest("input,select,textarea,button,[contenteditable]"));
}
const isPttKey = e => SET.keyboard_ptt !== false && e.code === (SET.ptt_key || "Space");
document.addEventListener("keydown", e => {
  if (!isPttKey(e) || !pttKeyFree(e)) return;
  e.preventDefault();
  if (e.repeat) return;
  if ((SET.ptt_key_mode || "momentary") === "toggle") { pttHeld ? pttUp() : pttDown(); } else pttDown();
});
document.addEventListener("keyup", e => {
  // puszczenie klawisza zawsze zwalnia nadawanie, bez względu na to, gdzie jest fokus
  if (e.code !== (SET.ptt_key || "Space")) return;
  if ((SET.ptt_key_mode || "momentary") === "momentary" && !pttHoldOn && pttHeld) { e.preventDefault(); pttUp(); }
});
// po kliknięciu myszą fokus wraca do ekranu, żeby spacja znów była PTT, a nie "kliknięciem" ostatniego przycisku
document.addEventListener("click", e => {
  const t = e.target.closest && e.target.closest("button,input[type=range],input[type=checkbox]");
  if (t && e.detail > 0 && !t.closest(".modal")) t.blur();
});
document.addEventListener("change", e => { if (e.target.tagName === "SELECT" && !e.target.closest(".modal")) e.target.blur(); });
window.addEventListener("blur", () => { if (pttHeld) pttUp(); });
window.addEventListener("beforeunload", () => { if (pttHeld) cmd("ptt", {on: false}); });

/* ================================================================ AUDIO: widmo, waterfall, odsłuch, mikrofon PC */
const fftC = $("#fft"), wfC = $("#wf");
const fctx = fftC.getContext("2d"), wctx = wfC.getContext("2d");
let pal = null;
const PALS = {
  yaesu: [[0, 0, 0, 30], [.18, 0, 10, 90], [.38, 0, 70, 200], [.55, 0, 190, 255], [.7, 255, 240, 0], [.85, 255, 70, 0], [1, 255, 255, 255]],
  yaesu2: [[0, 0, 0, 0], [.25, 0, 50, 20], [.5, 0, 200, 60], [.7, 230, 255, 0], [.86, 255, 60, 0], [1, 255, 255, 255]],
  turbo: [[0, 0, 0, 20], [.15, 20, 30, 120], [.35, 30, 140, 220], [.55, 50, 220, 120], [.72, 240, 220, 40], [.88, 255, 110, 20], [1, 255, 255, 255]],
  amber: [[0, 0, 0, 0], [.3, 50, 20, 0], [.6, 200, 110, 10], [.85, 255, 190, 60], [1, 255, 255, 220]],
  ocean: [[0, 0, 0, 10], [.3, 0, 40, 90], [.6, 20, 140, 200], [.85, 120, 230, 255], [1, 255, 255, 255]],
  mono: [[0, 0, 0, 0], [1, 255, 255, 255]],
};
function buildPal(name) {
  const st = PALS[name] || PALS.turbo, out = new Uint8Array(256 * 3);
  for (let i = 0; i < 256; i++) {
    const x = i / 255; let k = 0;
    while (k < st.length - 2 && x > st[k + 1][0]) k++;
    const a = st[k], b = st[k + 1], f = (x - a[0]) / (b[0] - a[0] || 1);
    for (let c = 0; c < 3; c++) out[i * 3 + c] = a[c + 1] + (b[c + 1] - a[c + 1]) * Math.max(0, Math.min(1, f));
  }
  pal = out;
}
buildPal("yaesu");
$("#wfPal").onchange = e => buildPal(e.target.value);
function sizeCanvas() {
  for (const c of [fftC, wfC]) {
    const w = Math.floor(c.clientWidth * devicePixelRatio), h = Math.floor(c.clientHeight * devicePixelRatio);
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
  }
  if (S.rf_scope && rfHi) return;
  const sc = $("#fscale"); sc.innerHTML = "";
  for (let k = 0; k <= 4000; k += 500) sc.innerHTML += `<span style="left:${k / 4000 * 100}%">${k ? (k / 1000) + "k" : "0"}</span>`;
}
new ResizeObserver(sizeCanvas).observe(wfC); new ResizeObserver(sizeCanvas).observe(fftC);
let avg = null;
function onBinary(u8) {
  if (u8[0] === 2) { if (!S.rf_scope) drawFFT(u8.subarray(1)); }
  else if (u8[0] === 3) { if (S.rf_scope) drawRF(u8); }
  else if (u8[0] === 1 && monitorOn) playPcm(u8.subarray(1));
  else if (u8[0] === 4 && monitorOn) playOpus(u8.subarray(1));
}
/* widmo RF wysyłane przez radio (Icom 27 00): od, do [Hz], punkty 0-255 */
let rfLo = 0, rfHi = 0;
function scopeMode() {
  const rf = !!S.rf_scope;
  $("#scopeTag").textContent = rf ? (EN ? "RF SPECTRUM" : "WIDMO RF") : "AF-FFT"; $("#btnScope").classList.toggle("on", rf); $("#btnScope").textContent = rf ? "AF" : "RF";
  if (!rf) { $("#scopeRange").textContent = "0–4 kHz"; rfLo = rfHi = 0; }
  $("#rfSpan").classList.toggle("na", !rf);
  sizeCanvas();
}
function drawRF(u8) {
  const dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength), lo = dv.getFloat64(1, true), hi = dv.getFloat64(9, true);
  if (lo !== rfLo || hi !== rfHi) {
    rfLo = lo; rfHi = hi;
    $("#scopeRange").textContent = (EN ? `${(lo / 1e6).toFixed(3)}–${(hi / 1e6).toFixed(3)} MHz · click = tune` : `${(lo / 1e6).toFixed(3)}–${(hi / 1e6).toFixed(3)} MHz · klik = strojenie`);
    $("#fscale").innerHTML = [0, .25, .5, .75, 1].map(p => `<span style="left:${Math.min(97, Math.max(3, p * 100))}%">${((lo + (hi - lo) * p) / 1e6).toFixed(3)}</span>`).join("");
  }
  const src = u8.subarray(17), out = new Uint8Array(src.length);
  for (let i = 0; i < src.length; i++) out[i] = Math.min(255, 60 + src[i] * 0.95);
  drawFFT(out);
  const x = (S.freq_a - lo) / (hi - lo) * fftC.width;
  if (x >= 0 && x <= fftC.width) { fctx.strokeStyle = "#ff5a4a"; fctx.lineWidth = 1.5 * devicePixelRatio; fctx.beginPath(); fctx.moveTo(x, 0); fctx.lineTo(x, fftC.height); fctx.stroke(); }
}
for (const c of [fftC, wfC]) c.addEventListener("click", e => {
  if (!S.rf_scope || !rfHi) return;
  const st = +$("#stepSel").value || 1000, f = rfLo + (rfHi - rfLo) * e.offsetX / c.clientWidth;
  cmd("freq", {hz: Math.round(f / st) * st});
});
function drawFFT(line) {
  const n = line.length, W = fftC.width, H = fftC.height;
  const gain = +$("#wfGain").value / 50; // 0..2
  if (!avg || avg.length !== n) avg = new Float32Array(n);
  for (let i = 0; i < n; i++) avg[i] = avg[i] * 0.6 + line[i] * 0.4;
  // FFT
  fctx.fillStyle = "#000"; fctx.fillRect(0, 0, W, H);
  fctx.strokeStyle = "#2a333d"; fctx.lineWidth = 1; fctx.setLineDash([2 * devicePixelRatio, 3 * devicePixelRatio]);
  for (let k = 500; k < 4000; k += 500) { const x = Math.round(k / 4000 * W) + .5; fctx.beginPath(); fctx.moveTo(x, 0); fctx.lineTo(x, H); fctx.stroke(); }
  for (let j = 1; j < 4; j++) { const y = Math.round(j * H / 4) + .5; fctx.beginPath(); fctx.moveTo(0, y); fctx.lineTo(W, y); fctx.stroke(); }
  fctx.setLineDash([]);
  const grad = fctx.createLinearGradient(0, 0, 0, H);
  grad.addColorStop(0, "rgba(120,200,255,.95)"); grad.addColorStop(.6, "rgba(30,120,230,.75)"); grad.addColorStop(1, "rgba(10,50,140,.55)");
  fctx.beginPath(); fctx.moveTo(0, H);
  for (let i = 0; i < n; i++) {
    const v = Math.max(0, Math.min(1, (avg[i] - 70 + 40 * (gain - 1)) / 150 * gain * 1.4));
    fctx.lineTo(i / (n - 1) * W, H - v * H);
  }
  fctx.lineTo(W, H); fctx.closePath(); fctx.fillStyle = grad; fctx.fill();
  fctx.strokeStyle = "#e8f6ff"; fctx.lineWidth = 1 * devicePixelRatio; fctx.stroke();
  // waterfall: przesuń w dół o 1 px i narysuj nową linię
  const WW = wfC.width, WH = wfC.height;
  if (WW < 2 || WH < 2) return;
  wctx.drawImage(wfC, 0, 0, WW, WH - 1, 0, 1, WW, WH - 1);
  const img = wctx.createImageData(WW, 1), d = img.data;
  for (let x = 0; x < WW; x++) {
    const i = Math.floor(x / WW * n);
    let v = (line[i] - 60 - 60 * (1 - gain)) * 2.2 * gain;
    v = Math.max(0, Math.min(255, v | 0));
    d[x * 4] = pal[v * 3]; d[x * 4 + 1] = pal[v * 3 + 1]; d[x * 4 + 2] = pal[v * 3 + 2]; d[x * 4 + 3] = 255;
  }
  wctx.putImageData(img, 0, 0);
}

/* odsłuch radia przez głośniki PC (PCM16 12 kHz z serwera) */
let monitorOn = false, actx = null, playT = 0, monGain = null;
function ensureCtx() {
  if (!actx) { actx = new (window.AudioContext || window.webkitAudioContext)(); monGain = actx.createGain(); monGain.connect(actx.destination); }
  if (actx.state === "suspended") actx.resume();
  monGain.gain.value = +$("#monVol").value / 100;
}
function playPcm(b) {
  if (!actx || S.tx) return;
  const n = b.length >> 1; if (!n) return;
  const dv = new DataView(b.buffer, b.byteOffset, b.byteLength);
  const buf = actx.createBuffer(1, n, 12000), ch = buf.getChannelData(0);
  for (let i = 0; i < n; i++) ch[i] = dv.getInt16(i * 2, true) / 32768;
  playBuf(buf);
}
function playBuf(buf) {
  const src = actx.createBufferSource(); src.buffer = buf; src.connect(monGain);
  const now = actx.currentTime;
  if (playT < now + 0.03 || playT > now + 0.5) playT = now + 0.12; // bufor jitter ~120 ms
  src.start(playT); playT += buf.duration;
}
/* panel serwera: dźwięk w Opus, gdy przeglądarka umie go rozpakować (WebCodecs); inaczej zwykłe PCM */
let opusDec = null, opusTs = 0;
async function opusSetup() {
  const cfg = {codec: "opus", sampleRate: 48000, numberOfChannels: 1};
  try {
    if (!window.AudioDecoder || !(await AudioDecoder.isConfigSupported(cfg)).supported) return;
    opusDec = new AudioDecoder({
      output: a => {
        if (actx && !S.tx) {
          const buf = actx.createBuffer(1, a.numberOfFrames, a.sampleRate);
          a.copyTo(buf.getChannelData(0), {planeIndex: 0, format: "f32-planar"}); playBuf(buf);
        }
        a.close();
      },
      error: () => { opusDec = null; send({t: "sub", codecs: []}); }
    });
    opusDec.configure(cfg); send({t: "sub", codecs: ["opus"]});
  } catch (e) { opusDec = null; }
}
function playOpus(b) {
  if (!opusDec || opusDec.state !== "configured") return;
  opusDec.decode(new EncodedAudioChunk({type: "key", timestamp: opusTs, data: b})); opusTs += 40000;
}
$("#btnMonitor").onclick = () => {
  monitorOn = !monitorOn; if (monitorOn) ensureCtx();
  $("#btnMonitor").classList.toggle("on", monitorOn);
  send({t: "sub", audio: monitorOn});
};
$("#monVol").oninput = () => { if (monGain) monGain.gain.value = +$("#monVol").value / 100; };
$("#btnAudio").onclick = () => (S.audio === "on" || S.audio === "sim") ? cmd("audio_stop") : cmd("audio_start");

/* mikrofon PC -> radio (PCM16 12 kHz do serwera, ten sam kanał co telefon) */
let pcMicOn = false, micStream = null, micNode = null, micSrc = null;
$("#btnPcMic").onclick = async () => {
  pcMicOn = !pcMicOn;
  $("#btnPcMic").classList.toggle("on", pcMicOn);
  if (pcMicOn) {
    try {
      micStream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: false, noiseSuppression: false, autoGainControl: false}});
      toast((EN ? "PC microphone ready – press PTT. If the radio does not modulate: Settings → Audio → Prepare the radio." : "Mikrofon PC gotowy – wciśnij PTT. Jeśli radio nie moduluje: Ustawienia → Audio → Przygotuj radio."), true);
    } catch (e) { pcMicOn = false; $("#btnPcMic").classList.remove("on"); toast((EN ? "No access to the microphone: " : "Brak dostępu do mikrofonu: ") + e.message); }
  } else { stopMicTx(); if (micStream) micStream.getTracks().forEach(t => t.stop()); micStream = null; }
};
let micCtx = null;
function startMicTx() {
  if (!micStream) return;
  // przeglądarka sama przepróbkuje mikrofon do 12 kHz (z filtrem); gdy nie umie, uśredniamy próbki
  if (!micCtx) { try { micCtx = new AudioContext({sampleRate: 12000}); } catch (e) { micCtx = new AudioContext(); } }
  micCtx.resume();
  try { micSrc = micCtx.createMediaStreamSource(micStream); }
  catch (e) { micCtx = new AudioContext(); micSrc = micCtx.createMediaStreamSource(micStream); }
  const ratio = micCtx.sampleRate / 12000;
  micNode = micCtx.createScriptProcessor(ratio < 1.5 ? 512 : 2048, 1, 1);
  let acc = 0, cnt = 0, pos = 0;
  micNode.onaudioprocess = ev => {
    if (!pttHeld) return;
    const x = ev.inputBuffer.getChannelData(0), out = [];
    for (let i = 0; i < x.length; i++) {
      acc += x[i]; cnt++; pos += 1;
      if (pos >= ratio) { out.push(acc / cnt); acc = 0; cnt = 0; pos -= ratio; }
    }
    const pkt = new Uint8Array(1 + out.length * 2), dv = new DataView(pkt.buffer);
    pkt[0] = 0x10;
    for (let i = 0; i < out.length; i++) dv.setInt16(1 + i * 2, Math.max(-1, Math.min(1, out[i])) * 32767, true);
    if (ws && ws.readyState === 1) ws.send(pkt);
  };
  const mute = micCtx.createGain(); mute.gain.value = 0;
  micSrc.connect(micNode); micNode.connect(mute); mute.connect(micCtx.destination);
}
function stopMicTx() {
  try { if (micSrc) micSrc.disconnect(); if (micNode) micNode.disconnect(); } catch (e) {}
  micSrc = micNode = null;
}

/* ================================================================ DX Cluster */
function bandOfKhz(khz) {
  if (!P) return null;
  const hz = khz * 1000;
  const b = P.bands.find(b => hz >= b.lo && hz <= b.hi);
  return b ? b.name : null;
}
function renderSpots() {
  const f = $("#spotFilter").value.trim().toUpperCase(), only = $("#spotMyBands").checked;
  const rows = [];
  for (const s of spots) {
    const band = bandOfKhz(s.khz);
    if (only && P && !band) continue;
    const txt = `${s.call} ${s.de} ${s.comment} ${band || ""}`.toUpperCase();
    if (f && !txt.includes(f)) continue;
    rows.push(`<tr data-khz="${s.khz}" data-cmt="${encodeURIComponent(s.comment)}"><td>${s.utc}</td><td>${s.khz.toFixed(1)}</td><td class="call">${esc(s.call)}</td><td>${esc(s.comment)}</td><td>${esc(s.de)}</td></tr>`);
    if (rows.length > 120) break;
  }
  $("#spotBody").innerHTML = rows.join("") || `<tr><td colspan="5" class="muted">${S.cluster_state === "on" ? (EN ? "Waiting for spots…" : "Czekam na spoty…") : (EN ? "The cluster is off - turn it on in Settings → DX Cluster." : "Cluster wyłączony - włącz go w Ustawieniach → DX Cluster.")}</td></tr>`;
}
function esc(s) { return String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c])); }
$("#spotBody").onclick = e => { const tr = e.target.closest("tr[data-khz]"); if (tr) cmd("spot_tune", {khz: +tr.dataset.khz, comment: decodeURIComponent(tr.dataset.cmt)}); };
$("#spotFilter").oninput = renderSpots; $("#spotMyBands").onchange = renderSpots;
$("#clusterSend").onclick = () => { const v = $("#clusterCmd").value.trim(); if (v) { cmd("cluster_cmd", {x: v}); $("#clusterCmd").value = ""; } };

/* ================================================================ VOICE CQ */
let recState = null;
function renderVoice() {
  const g = $("#voiceGrid"); g.innerHTML = "";
  for (const v of voice) {
    const d = document.createElement("div");
    d.className = "vslot" + (v.exists ? "" : " empty"); d.dataset.slot = v.slot;
    d.innerHTML = (EN ? `<div class="top"><b>M${v.slot}</b><input value="${esc(v.name || "")}" placeholder="name, e.g. CQ DX"></div>
      <div class="btns"><button class="rec" title="Record from the PC microphone">● REC</button><button class="play" title="Play on the PC" ${v.exists ? "" : "disabled"}>▶</button>
      <button class="txb danger" title="Transmit through the radio" ${v.exists ? "" : "disabled"}>TX</button>
      <button class="imp" title="Import WAV/MP3">⤓</button><button class="del" title="Delete" ${v.exists ? "" : "disabled"}>🗑</button></div>
      <div class="len">${v.exists ? v.seconds.toFixed(1) + " s" : (EN ? "empty" : "pusta")}</div>` : `<div class="top"><b>M${v.slot}</b><input value="${esc(v.name || "")}" placeholder="nazwa, np. CQ DX"></div>
      <div class="btns"><button class="rec" title="Nagraj z mikrofonu PC">● REC</button><button class="play" title="Odsłuch na PC" ${v.exists ? "" : "disabled"}>▶</button>
      <button class="txb danger" title="Nadaj przez radio" ${v.exists ? "" : "disabled"}>TX</button>
      <button class="imp" title="Importuj WAV/MP3">⤓</button><button class="del" title="Usuń" ${v.exists ? "" : "disabled"}>🗑</button></div>
      <div class="len">${v.exists ? v.seconds.toFixed(1) + " s" : (EN ? "empty" : "pusta")}</div>`);
    $("input", d).onchange = e => cmd("voice_name", {slot: v.slot, name: e.target.value});
    $(".rec", d).onclick = () => toggleRecord(v.slot, $(".rec", d));
    $(".play", d).onclick = () => new Audio(`/api/voice/${v.slot}.wav?t=${Date.now()}`).play();
    $(".txb", d).onclick = () => cmd("voice_tx", {slot: v.slot});
    $(".imp", d).onclick = () => importVoice(v.slot);
    $(".del", d).onclick = async () => { if (confirm((EN ? `Delete recording M${v.slot}?` : `Usunąć nagranie M${v.slot}?`))) await fetch(`/api/voice/${v.slot}`, {method: "DELETE"}); };
    g.appendChild(d);
  }
  renderVoiceStatus();
}
function renderVoiceStatus() {
  $$(".vslot").forEach(d => d.classList.toggle("busy", !!S.cq_busy && +d.dataset.slot === S.cq_slot));
  const st = $("#bcStatus");
  if (S.beacon) {
    const m = Math.floor((S.beacon_left || 0) / 60), s = (S.beacon_left || 0) % 60;
    st.textContent = (EN ? `${S.beacon_phase === "TX" ? (EN ? "TRANSMITTING" : "NADAJE") : (EN ? "PAUSE" : "PRZERWA")} · calls: ${S.beacon_count || 0} · left ${m}:${String(s).padStart(2, "0")}` : `${S.beacon_phase === "TX" ? (EN ? "TRANSMITTING" : "NADAJE") : (EN ? "PAUSE" : "PRZERWA")} · wywołań: ${S.beacon_count || 0} · zostało ${m}:${String(s).padStart(2, "0")}`);
  } else st.textContent = "";
}
async function toggleRecord(slot, btn) {
  if (recState) {
    recState.rec.stop(); return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: false, noiseSuppression: false, autoGainControl: false}});
    const rec = new MediaRecorder(stream), chunks = [];
    rec.ondataavailable = e => chunks.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach(t => t.stop());
      btn.classList.remove("on"); btn.textContent = "● REC"; recState = null;
      const blob = new Blob(chunks); await uploadDecoded(slot, await blob.arrayBuffer());
    };
    rec.start(); recState = {rec, slot};
    btn.classList.add("on"); btn.textContent = "■ STOP";
  } catch (e) { toast((EN ? "Microphone: " : "Mikrofon: ") + e.message); }
}
function importVoice(slot) {
  const inp = document.createElement("input"); inp.type = "file"; inp.accept = "audio/*,.wav,.mp3";
  inp.onchange = async () => { if (inp.files[0]) await uploadDecoded(slot, await inp.files[0].arrayBuffer()); };
  inp.click();
}
async function uploadDecoded(slot, ab) {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const buf = await ctx.decodeAudioData(ab);
    // mono, normalizacja do -1 dBFS
    const n = buf.length, x = new Float32Array(n);
    for (let c = 0; c < buf.numberOfChannels; c++) { const d = buf.getChannelData(c); for (let i = 0; i < n; i++) x[i] += d[i] / buf.numberOfChannels; }
    let pk = 0; for (let i = 0; i < n; i++) pk = Math.max(pk, Math.abs(x[i]));
    const g = pk > 0.01 ? 0.89 / pk : 1;
    const wav = encodeWav(x, buf.sampleRate, g);
    ctx.close();
    const r = await fetch(`/api/voice/${slot}?lang=${LANG}`, {method: "POST", body: wav});
    if (!r.ok) toast((EN ? "Saving failed: " : "Zapis nie powiódł się: ") + await r.text()); else toast((EN ? `M${slot} saved (${(n / buf.sampleRate).toFixed(1)} s)` : `Zapisano M${slot} (${(n / buf.sampleRate).toFixed(1)} s)`), true);
  } catch (e) { toast((EN ? "Could not read the sound: " : "Nie udało się odczytać dźwięku: ") + e.message); }
}
function encodeWav(x, rate, g) {
  const n = x.length, b = new ArrayBuffer(44 + n * 2), v = new DataView(b);
  const w = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVE"); w(12, "fmt "); v.setUint32(16, 16, true);
  v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true);
  v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, x[i] * g)) * 32767, true);
  return new Blob([b], {type: "audio/wav"});
}
$("#bcStart").onclick = () => cmd("beacon_start", {slot: +$("#bcSlot").value, pause: +$("#bcPause").value, minutes: +$("#bcMin").value});
$("#bcStop").onclick = () => cmd("voice_stop");

/* ================================================================ WSJT-X, terminal */
$("#ft8").onclick = () => cmd("wsjtx_mode", {m: "FT8"});
$("#ft4").onclick = () => cmd("wsjtx_mode", {m: "FT4"});
function termLine(t, cls) {
  const o = $("#termOut"), s = document.createElement("div"); s.className = cls; s.textContent = t; o.appendChild(s);
  while (o.childNodes.length > 400) o.removeChild(o.firstChild);
  o.scrollTop = o.scrollHeight;
}
$("#termSend").onclick = () => { const v = $("#termIn").value.trim(); if (v) cmd("cat_raw", {x: v}); };
$("#termIn").onkeydown = e => { if (e.key === "Enter") $("#termSend").click(); };
$("#termAll").onchange = () => cmd("cat_raw", {x: ""});
$("#termClear").onclick = () => $("#termOut").innerHTML = "";

/* zakładki */
$$(".tabs button").forEach(b => b.onclick = () => {
  $$(".tabs button").forEach(x => x.classList.toggle("on", x === b));
  $$(".tabpage").forEach(p => p.classList.toggle("on", p.id === "tab-" + b.dataset.tab));
});

/* ================================================================ Ustawienia */
function opt(v, t, sel) { return `<option value="${esc(v)}" ${sel ? "selected" : ""}>${esc(t)}</option>`; }
function fillSettings() {
  const sp = $("#sPort");
  sp.innerHTML = ports.map(p => opt(p.port, p.port + (p.desc ? " – " + p.desc : ""), p.port === SET.port)).join("");
  if (SET.port && !ports.find(p => p.port === SET.port)) sp.innerHTML += opt(SET.port, SET.port + (EN ? " (not available)" : " (niedostępny)"), true);
  const sm = $("#sModel");
  if (MODELS.length && sm.options.length < 3) {
    const nm = x => `<option value="${x.model}">${esc(x.name.replace(/^(Icom|Kenwood|Yaesu) /, ""))}${x.status === "przybliżony" ? (EN ? " (approximate)" : " (przybliżony)") : ""}</option>`;
    const ven = (v, label, f = () => true) => `<optgroup label="${label}">` + MODELS.filter(x => x.vendor === v && f(x)).map(nm).join("") + "</optgroup>";
    const grp = (proto, label) => `<optgroup label="${label}">` + MODELS.filter(x => x.protocol === proto).map(x =>
      `<option value="${x.model}">${esc(x.name)}${x.status === "przybliżony" ? (EN ? " (approximate)" : " (przybliżony)") : ""}</option>`).join("") + "</optgroup>";
    sm.innerHTML = (EN ? "<option value=\"auto\">Auto (read the ID from the radio)</option>" : '<option value="auto">Auto (odczyt ID z radia)</option>') + grp("new", (EN ? "Yaesu – ASCII CAT, detected automatically" : "Yaesu – CAT ASCII, wykrywane automatycznie")) +
      grp("old", (EN ? "Yaesu – old binary CAT, choose manually" : "Yaesu – stary CAT binarny, wybierz ręcznie")) + ven("Icom", "Icom – CI-V", x => !/IC-R|^ID-|IC-2730/.test(x.model)) +
      ven("Icom", (EN ? "Icom – D-STAR and mobile VHF/UHF" : "Icom – D-STAR i przewoźne VHF/UHF"), x => /^ID-|IC-2730/.test(x.model)) + ven("Icom", (EN ? "Icom – receivers" : "Icom – odbiorniki"), x => /IC-R/.test(x.model)) +
      ven("Kenwood", (EN ? "Kenwood – HF and base stations" : "Kenwood – HF i stacjonarne"), x => x.protocol === "kenwood") + ven("Kenwood", (EN ? "Kenwood – TM and TH" : "Kenwood – TM i TH"), x => x.protocol === "kenth");
  }
  $("#sModel").value = SET.model || "auto"; $("#sBaud").value = String(SET.baud || 0); $("#sStop").value = String(SET.stopbits || 0);
  $("#sPoll").value = String(SET.poll || 0.15); $("#sAuto").checked = !!SET.auto_connect; $("#sSideband").checked = SET.auto_sideband !== false;
  const auto = (EN ? "<option value=\"\">Automatic (USB AUDIO CODEC)</option>" : '<option value="">Automatycznie (USB AUDIO CODEC)</option>');
  $("#sIn").innerHTML = auto + (audioDevices.inputs || []).map(d => opt(d.name, d.name, d.name === SET.audio_in)).join("");
  $("#sOut").innerHTML = auto + (audioDevices.outputs || []).map(d => opt(d.name, d.name, d.name === SET.audio_out)).join("");
  if (audioDevices.available === false) $("#sAudioInfo").textContent = (EN ? "The sounddevice/numpy module is missing – install: pip install numpy sounddevice" : "Brak modułu sounddevice/numpy – zainstaluj: pip install numpy sounddevice");
  $("#sAudioAuto").checked = !!SET.audio_autostart;
  $("#sRemote").checked = !!SET.remote_enabled; $("#sHttpPort").value = SET.http_port || 7800; $("#sPin").textContent = SET.remote_pin || "------";
  $("#sRemotePtt").checked = !!SET.allow_remote_ptt; $("#sMaxTx").value = SET.max_tx_s || 180;
  $$(".pport").forEach(e => e.textContent = SET.http_port || 7800);
  const addrs = (S.remote_addrs || []).map(a => `${a}:${SET.http_port || 7800}`).join(", ");
  $("#sAddrs").innerHTML = SET.remote_enabled ? (EN ? `Address of this PC in the network: <b>${addrs || "?"}</b> – the app finds it by itself (the “Search” button).` : `Adres tego PC w sieci: <b>${addrs || "?"}</b> – aplikacja znajdzie go sama (przycisk „Szukaj”).`) : (EN ? "Remote access is off." : "Zdalny dostęp jest wyłączony.");
  $("#sRig").checked = !!SET.rigctld_enabled; $("#sRigPort").value = SET.rigctld_port || 4532;
  $("#sWsjtx").checked = !!SET.wsjtx_enabled; $("#sWsjtxPort").value = SET.wsjtx_port || 2237;
  $("#rigAddr").textContent = "127.0.0.1:" + (SET.rigctld_port || 4532); $("#udpPort").textContent = SET.wsjtx_port || 2237;
  $("#sClus").checked = !!SET.cluster_enabled; $("#sClusHost").value = SET.cluster_host || ""; $("#sClusPort").value = SET.cluster_port || 23; $("#sCall").value = SET.callsign || "";
  $("#sCiv").value = SET.civ_addr || ""; $("#sPttLine").value = SET.ptt_line || "cat"; $("#sRts").value = SET.cat_rts || "auto"; $("#sDtr").value = SET.cat_dtr || "auto";
  $("#sPttPort").innerHTML = `<option value="">${EN ? "same as CAT" : "ten sam co CAT"}</option>` + ports.filter(p => p.port !== "SIM").map(p => opt(p.port, p.port + (p.desc ? " – " + p.desc : ""))).join("");
  if (SET.ptt_port && !ports.find(p => p.port === SET.ptt_port)) $("#sPttPort").innerHTML += opt(SET.ptt_port, SET.ptt_port + (EN ? " (not available)" : " (niedostępny)"));
  $("#sPttPort").value = SET.ptt_port || ""; $("#sLines").open = $("#sLines").open || $("#sRts").value !== "auto" || $("#sDtr").value !== "auto" || $("#sStop").value !== "0"; modelHints();
  $("#sReconn").checked = SET.auto_reconnect !== false; $("#sAI").checked = SET.cat_ai !== false;
  $("#sMicGain").value = SET.mic_gain || 100; $("#sMicGainV").textContent = (SET.mic_gain || 100) + "%";
  $("#sLocator").value = SET.locator || ""; $("#sNameKm").value = SET.name_max_km ?? 100; $("#sRptAuto").checked = SET.rpt_auto !== false;
  $("#sSwrOn").checked = SET.swr_limit !== 0; if (SET.swr_limit) $("#sSwr").value = String(SET.swr_limit); swrRow(); $("#sUpd").checked = SET.update_check !== false; renderUpdate();
  $("#lkRig").checked = !!SET.link_rig;
  const none = `<option value="">${EN ? "none (rig control only)" : "brak (tylko sterowanie)"}</option>`;
  $("#lkRx").innerHTML = none + (audioDevices.outputs || []).map(d => opt(d.name, d.name, d.name === SET.link_rx_out)).join("");
  $("#lkTx").innerHTML = none + (audioDevices.inputs || []).map(d => opt(d.name, d.name, d.name === SET.link_tx_in)).join("");
  $("#sKbd").checked = SET.keyboard_ptt !== false; $("#sKey").textContent = SET.ptt_key || "Space"; $("#sKeyMode").value = SET.ptt_key_mode || "momentary";
}
function collectSettings() {
  return {
    model: $("#sModel").value, baud: +$("#sBaud").value, stopbits: +$("#sStop").value, poll: +$("#sPoll").value,
    auto_connect: $("#sAuto").checked, auto_sideband: $("#sSideband").checked,
    audio_in: $("#sIn").value, audio_out: $("#sOut").value, audio_autostart: $("#sAudioAuto").checked,
    remote_enabled: $("#sRemote").checked, http_port: +$("#sHttpPort").value || 7800, allow_remote_ptt: $("#sRemotePtt").checked,
    max_tx_s: +$("#sMaxTx").value || 180, swr_limit: $("#sSwrOn").checked ? +$("#sSwr").value || 3 : 0, update_check: $("#sUpd").checked,
    rigctld_enabled: $("#sRig").checked, rigctld_port: +$("#sRigPort").value || 4532,
    wsjtx_enabled: $("#sWsjtx").checked, wsjtx_port: +$("#sWsjtxPort").value || 2237,
    cluster_enabled: $("#sClus").checked, cluster_host: $("#sClusHost").value.trim(), cluster_port: +$("#sClusPort").value || 23,
    callsign: $("#sCall").value.trim().toUpperCase(),
    civ_addr: $("#sCiv").value.trim().toUpperCase(), ptt_line: $("#sPttLine").value,
    ptt_port: $("#sPttLine").value === "cat" ? "" : $("#sPttPort").value, cat_rts: $("#sRts").value, cat_dtr: $("#sDtr").value,
    auto_reconnect: $("#sReconn").checked, cat_ai: $("#sAI").checked, mic_gain: +$("#sMicGain").value,
    locator: $("#sLocator").value.trim().toUpperCase(), name_max_km: +$("#sNameKm").value || 0, rpt_auto: $("#sRptAuto").checked,
    keyboard_ptt: $("#sKbd").checked, ptt_key: $("#sKey").textContent, ptt_key_mode: $("#sKeyMode").value,
  };
}
/* w ustawieniach radia widać tylko pola właściwe dla wybranego producenta */
function modelHints() {
  const m = MODELS.find(x => x.model === $("#sModel").value), v = m ? m.vendor : "";
  $("#sCivRow").classList.toggle("na", v !== "Icom"); $("#sPttPortRow").classList.toggle("na", $("#sPttLine").value === "cat");
  $("#sAIRow").classList.toggle("na", !!v && v !== "Yaesu");
  $$("[data-hint]").forEach(e => e.classList.toggle("na", e.dataset.hint !== (v || "auto")));
}
$("#sModel").addEventListener("change", modelHints); $("#sPttLine").addEventListener("change", modelHints);
$("#btnSettings").onclick = () => { cmd("ports"); $("#settings").classList.remove("hidden"); };
$("#setClose").onclick = () => $("#settings").classList.add("hidden");
$("#settings").addEventListener("mousedown", e => { if (e.target.id === "settings") $("#settings").classList.add("hidden"); });
$$(".stabs button").forEach(b => b.onclick = () => {
  $$(".stabs button").forEach(x => x.classList.toggle("on", x === b));
  $$(".spage").forEach(p => p.classList.toggle("on", p.id === "st-" + b.dataset.st));
});
$("#setSave").onclick = () => {
  const n = collectSettings();
  if (n.http_port !== SET.http_port && !confirm((EN ? `The panel port will change to ${n.http_port}. You will have to open the program at the new address. Continue?` : `Port panelu zmieni się na ${n.http_port}. Program trzeba będzie otworzyć pod nowym adresem. Kontynuować?`))) return;
  cmd("settings_set", {settings: n}); $("#setStatus").textContent = (EN ? "Saved." : "Zapisano."); setTimeout(() => $("#setStatus").textContent = "", 2500);
};
$("#sRefresh").onclick = () => cmd("ports");
$("#sConnect").onclick = () => { cmd("settings_set", {settings: collectSettings()}); cmd("connect", {port: $("#sPort").value, baud: +$("#sBaud").value, model: $("#sModel").value, stopbits: +$("#sStop").value}); toast((EN ? "Connecting…" : "Łączenie…"), true); };
$("#sDisconnect").onclick = () => cmd("disconnect");
/* test połączenia i PTT */
let ctRes = null;
$("#sTest").onclick = () => {
  if (!confirm(EN ? "The test tries baud rates and the RTS and DTR lines in turn. If your interface uses one of these lines for PTT, the radio may switch to transmit for a moment – connect an antenna or a dummy load.\n\nStart the test?"
    : "Test sprawdza po kolei prędkości oraz linie RTS i DTR. Jeżeli Twój interfejs ma w jednej z nich PTT, radio może na moment przejść na nadawanie – podłącz antenę albo sztuczne obciążenie.\n\nRozpocząć test?")) return;
  cmd("settings_set", {settings: collectSettings()}); ctRes = null;
  $("#ctBox").classList.remove("na"); $("#ctAdvice").replaceChildren(); $("#ctStep").textContent = EN ? "starting…" : "zaczynam…";
  ["#ctReport", "#ctUse", "#ctCopy", "#ctIssue"].forEach(x => $(x).classList.add("na")); $("#ctStop").classList.remove("na"); $("#sTest").disabled = true;
  cmd("cat_test", {port: $("#sPort").value, model: $("#sModel").value});
};
function catTest(m) {
  if (m.step) { $("#ctStep").textContent = m.step; return; }
  ctRes = m; $("#sTest").disabled = false; $("#ctStop").classList.add("na");
  $("#ctStep").textContent = m.stopped ? (EN ? "stopped" : "przerwany") : m.ok ? (EN ? "the radio answers" : "radio odpowiada") : (EN ? "no connection" : "brak łączności");
  $("#ctStep").className = "small " + (m.ok ? "ok" : "bad");
  $("#ctAdvice").replaceChildren(...(m.advice || []).map(t => { const l = document.createElement("li"); l.textContent = t; return l; }));
  $("#ctReport").value = m.raw || ""; ["#ctReport", "#ctCopy", "#ctIssue"].forEach(x => $(x).classList.remove("na")); $("#ctUse").classList.toggle("na", !m.ok);
  const body = (EN ? "Radio and cable/interface:\n\nWhat does not work:\n\n" : "Radio i kabel/interfejs:\n\nCo nie działa:\n\n") + "```\n" + (m.raw || "").slice(0, 5000) + "\n```";
  $("#ctIssue").href = "https://github.com/SP3WRO/TRX_Console/issues/new?title=" + encodeURIComponent("CAT: " + (m.model || $("#sModel").value)) + "&body=" + encodeURIComponent(body);
}
$("#ctStop").onclick = () => cmd("cat_test_stop");
$("#ctUse").onclick = () => { $("#sBaud").value = String(ctRes.baud || 0); if (ctRes.model && $("#sModel").value !== "auto") $("#sModel").value = ctRes.model; $("#sConnect").click(); };
$("#ctCopy").onclick = async () => {
  const t = $("#ctReport");
  try { await navigator.clipboard.writeText(t.value); } catch (e) { t.select(); document.execCommand("copy"); }
  toast(EN ? "Report copied" : "Raport skopiowany", true);
};
$("#sPttTest").onclick = () => {
  if (confirm(EN ? "The radio will transmit for about one second. Connect an antenna or a dummy load and set low power. Continue?" : "Radio będzie nadawać przez około sekundę. Podłącz antenę albo sztuczne obciążenie i ustaw małą moc. Kontynuować?")) cmd("ptt_test");
};
$("#sAudioStart").onclick = () => cmd("audio_start", {in: $("#sIn").value, out: $("#sOut").value});
$("#sAudioStop").onclick = () => cmd("audio_stop");
$("#sPinNew").onclick = () => { if (confirm((EN ? "Generate a new PIN? The phone will have to connect again." : "Wygenerować nowy PIN? Telefon trzeba będzie połączyć ponownie."))) cmd("remote_pin_new"); };
$("#sKey").onclick = () => {
  const b = $("#sKey"); b.textContent = (EN ? "press a key…" : "naciśnij klawisz…");
  const h = e => { e.preventDefault(); b.textContent = e.code; document.removeEventListener("keydown", h, true); };
  document.addEventListener("keydown", h, true);
};

/* zegar */
setInterval(() => {
  const d = new Date();
  $("#clkLocal").textContent = d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"});
  $("#clkUtc").textContent = d.toISOString().substr(11, 5);
}, 1000);

sizeCanvas();
renderMems();
connectWS();

/* FM / przemiennik na panelu głównym */
$("#fmShift").onchange = e => tool("cat_item_set", {id: "os", v: e.target.value}).catch(err => toast(err));
$("#fmCt").onchange = e => tool("cat_item_set", {id: "ct", v: e.target.value}).catch(err => toast(err));
$("#fmCn").onchange = e => tool("cat_item_set", {id: P && P.model === "FT-991" ? "cn991" : "cn", v: e.target.value}).catch(err => toast(err));
$("#vmBtn").onclick = () => tool("cat_item_set", {id: "vm"});
$("#chUp").onclick = () => tool("cat_item_set", {id: "chu"});
$("#chDn").onclick = () => tool("cat_item_set", {id: "chd"});

$("#chipModel").onclick = showLimits;
/* ================================================================ serwer Linux (z programu na PC) */
let linkName = "", linkTried = false;
function linkState(t, bad = false) { const e = $("#lkState"); e.textContent = t; e.className = "small" + (bad ? " bad" : ""); }
function linkOpen(addr, name = "", trust = "") { linkName = name; linkState(EN ? "Connecting to the server…" : "Łączenie z serwerem…"); toast(EN ? "Connecting to the server…" : "Łączenie z serwerem…", true); cmd("link_open", {addr, name, trust}); }
function linkRow(x, saved) {
  const d = document.createElement("div"), a = x.host + ":" + x.port;
  const n = document.createElement("span"); n.innerHTML = `<b>${esc(x.name || x.host)}</b> <small class="muted">${esc([a, x.model].filter(Boolean).join(" · "))}</small>`; d.append(n);
  const o = document.createElement("button"); o.className = "primary"; o.textContent = EN ? "Connect" : "Połącz"; o.onclick = () => linkOpen(a, x.name); d.append(o);
  if (saved) { const f = document.createElement("button"); f.textContent = EN ? "Forget" : "Usuń z listy"; f.onclick = () => cmd("link_forget", {host: x.host, port: x.port}); d.append(f); }
  return d;
}
function linkFound(list) {
  $("#lkFound").replaceChildren(...list.map(x => linkRow(x, false)));
  linkState(list.length ? "" : (EN ? "No server found. Enter its address below." : "Nie znaleziono serwera. Wpisz jego adres poniżej."));
}
function renderLinks() {
  const l = isServer ? [] : SET.link_servers || [];
  $("#btnLink").classList.toggle("na", !l.length);
  $("#lkSaved").replaceChildren(...l.map(x => linkRow(x, true))); $("#lkSavedH").classList.toggle("na", !l.length); $("#lkAuto").parentNode.classList.toggle("na", !l.length);
  $("#lkAuto").innerHTML = `<option value="">${EN ? "do not connect" : "nie łącz sam"}</option>` + l.map(x => `<option value="${esc(x.host + ":" + x.port)}">${esc(x.name)}</option>`).join("");
  $("#lkAuto").value = SET.link_auto || "";
}
function linkAsk(m) {
  const t = m.changed
    ? (EN ? `WARNING: the certificate of ${m.host} has changed. This is normal only after the server was reinstalled.` : `UWAGA: certyfikat serwera ${m.host} się zmienił. To normalne tylko po ponownej instalacji serwera.`)
    : (EN ? `First connection to ${m.host}.` : `Pierwsze połączenie z ${m.host}.`);
  const q = EN ? "Certificate fingerprint (compare with “sudo trxconsole info” on the server):" : "Odcisk certyfikatu (porównaj z „sudo trxconsole info” na serwerze):";
  if (confirm(`${t}\n\n${q}\n\n${m.x}\n\n${EN ? "Connect and remember it?" : "Połączyć i zapamiętać go?"}`)) linkOpen(m.host + ":" + m.port, linkName, m.fp);
  else linkState("");
}
function linkAuto() {
  renderLinks();
  if (isServer || linkTried) return;
  linkTried = true;
  if (location.hash === "#local") { history.replaceState(null, "", location.pathname); return; }      // powrót z serwera
  const x = (SET.link_servers || []).find(x => x.host + ":" + x.port === SET.link_auto);
  if (x) linkOpen(SET.link_auto, x.name);
}
$("#lkFind").onclick = () => { linkState(EN ? "Searching…" : "Szukam…"); $("#lkFound").replaceChildren(); cmd("link_search"); };
$("#lkOpen").onclick = () => linkOpen($("#lkAddr").value);
$("#lkAddr").onkeydown = e => { if (e.key === "Enter") $("#lkOpen").click(); };
$("#lkAuto").onchange = e => cmd("settings_set", {settings: {link_auto: e.target.value}});
$("#btnLink").onclick = () => {
  const l = SET.link_servers || [];
  if (l.length === 1) linkOpen(l[0].host + ":" + l[0].port, l[0].name);
  else { $("#btnSettings").click(); $("[data-st=link]").click(); }
};

const lkBridge = () => {
  if ($("#lkRx").value && $("#lkRx").value.replace(/ \(.*$/, "") === $("#lkTx").value.replace(/ \(.*$/, "")) toast(EN ? "Choose two different virtual cables" : "Wybierz dwa różne wirtualne kable");
  cmd("settings_set", {settings: {link_rig: $("#lkRig").checked, link_rx_out: $("#lkRx").value, link_tx_in: $("#lkTx").value}});
};
$("#lkRig").onchange = $("#lkRx").onchange = $("#lkTx").onchange = lkBridge;

/* ================================================================ ochrona SWR, nagrania, kopia ustawień, nowa wersja */
function swrRow() { $("#sSwrRow").classList.toggle("na", !$("#sSwrOn").checked); }
$("#sSwrOn").onchange = swrRow;
$("#swrReset").onclick = () => cmd("swr_reset");
const hms = s => (s >= 3600 ? Math.floor(s / 3600) + ":" : "") + String(Math.floor(s / 60) % 60).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
function recButton() { const b = $("#btnRec"); b.classList.toggle("on", !!S.rec); b.textContent = S.rec ? "REC " + hms(S.rec_s || 0) : "REC"; }
$("#btnRec").onclick = () => cmd("rec", {on: !S.rec});
async function recLoad() {
  let d; try { d = await (await fetch("/api/rec")).json(); } catch (e) { return; }
  $("#recPath").textContent = d.folder; $("#recFolder").classList.toggle("na", isServer);
  if (!d.items.length) { $("#recList").innerHTML = `<p class="muted small">${EN ? "No recordings yet." : "Nie ma jeszcze nagrań."}</p>`; return; }
  $("#recList").replaceChildren(...d.items.map(x => {
    const r = document.createElement("div"), u = "/api/rec/" + encodeURIComponent(x.file), live = S.rec && S.rec_file === x.file;
    r.innerHTML = `<span><b>${esc(x.file.replace(/\.wav$/, "").replace(/_/g, " "))}</b> <small class="muted">${hms(x.s)} · ${(x.size / 1048576).toFixed(1)} MB${live ? (EN ? " · recording" : " · trwa") : ""}</small></span>`;
    const g = document.createElement("a"); g.href = u; g.download = x.file; g.innerHTML = `<button>${EN ? "Save as…" : "Pobierz"}</button>`; r.append(g);
    const k = document.createElement("button"); k.textContent = EN ? "Delete" : "Usuń"; k.disabled = live;
    k.onclick = async () => { if (confirm((EN ? "Delete this recording?" : "Usunąć to nagranie?") + "\n" + x.file)) { await fetch(u, {method: "DELETE"}); recLoad(); } };
    r.append(k); return r;
  }));
}
$("[data-st=prog]").addEventListener("click", recLoad);
$("#recFolder").onclick = () => cmd("rec_folder");
$("#bkSave").onclick = () => { const a = document.createElement("a"); a.href = "/api/settings"; a.download = ""; a.click(); };
$("#bkLoad").onclick = () => $("#bkFile").click();
$("#bkFile").onchange = async e => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f || !confirm(EN ? "Replace the current settings with those from the file?" : "Zastąpić obecne ustawienia tymi z pliku?")) return;
  const r = await fetch("/api/settings?lang=" + LANG, {method: "POST", body: await f.text()});
  if (r.ok) toast(EN ? "Settings loaded. Check the COM port and audio devices." : "Ustawienia wczytane. Sprawdź port COM i urządzenia audio.", true); else toast(await r.text());
};
function renderUpdate() {
  const u = S.update, on = !!(u && u.newer);
  $("#chipUpdate").classList.toggle("na", !on);
  if (on) $("#chipUpdate").textContent = (EN ? "New version " : "Nowa wersja ") + u.latest;
  $("#updInfo").innerHTML = (EN ? "This version: " : "Ta wersja: ") + esc(appVersion) + (u ? (on ? ` · <a href="${esc(u.url)}" target="_blank" rel="noopener">${EN ? "download" : "pobierz"} ${esc(u.latest)}</a>` : (EN ? " · up to date" : " · aktualna")) : "")
    + "<br>" + (EN ? "Only the version number is read. Nothing is downloaded or installed by itself." : "Program odczytuje tylko numer wersji. Niczego sam nie pobiera ani nie instaluje.");
}
$("#chipUpdate").onclick = () => window.open(S.update.url, "_blank", "noopener");

/* język, manifest, konto serwera */
$("#btnLang").textContent = EN ? "PL" : "EN";
$("#btnLang").onclick = () => setLang(EN ? "pl" : "en");
const MANIFEST = EN ? ["TRX Console and TRX Remote are free and will stay free.", "Amateur radio is built on sharing knowledge and work. We build repeaters, describe antennas and help newcomers on the air, and we do not send anyone a bill for it. Software for radio amateurs should be made in the same spirit.", "That is why I believe apps for radio amateurs should always be free: for everyone, with every function, with no paid versions and no fees to unlock a radio.", "Use it, pass it on, report a bug, and if you build something yourself, share it for free.", "73 de SP3WRO"] : ["Programy TRX Console i TRX Remote są darmowe i takie pozostaną.", "Krótkofalarstwo opiera się na dzieleniu się wiedzą i pracą. Budujemy przemienniki, opisujemy anteny, pomagamy nowym kolegom i koleżankom w eterze i nie wystawiamy za to rachunków. Programy dla krótkofalowców powinny powstawać w tym samym duchu.", "Dlatego uważam, że aplikacje dla krótkofalowców powinny być zawsze darmowe: dla każdego, z wszystkimi funkcjami, bez płatnych wersji i bez opłat za odblokowanie radia.", "Korzystaj, przekaż dalej, zgłoś błąd, a jeśli sam coś zbudujesz, podziel się tym za darmo.", "73 de SP3WRO"];
$("#btnAbout").onclick = () => {
  $("#aboutBody").innerHTML = `<p class="muted small">${EN ? "version" : "wersja"} ${esc(appVersion)}${isServer ? " · Linux server" : ""}</p>` + MANIFEST.map((p, i) => `<p${i === 0 ? ' class="lead"' : ""}>${p}</p>`).join("");
  $("#about").classList.remove("hidden");
};
$("#pwSet").onclick = () => { cmd("admin_pw_set", {old: $("#pwOld").value, new: $("#pwNew").value}); $("#pwOld").value = $("#pwNew").value = ""; };
$("#btnLogout").onclick = async () => { await fetch("/logout", {method: "POST"}); location.reload(); };
document.addEventListener("click", e => { const c = e.target.closest("[data-close]"); if (c) $("#" + c.dataset.close).classList.add("hidden"); });

$("#fwCheck").onclick = () => { $("#fwState").textContent = (EN ? "checking…" : "sprawdzam…"); cmd("firewall_check"); };
$("#fwFix").onclick = () => { $("#fwState").textContent = (EN ? "confirm the administrator rights window…" : "potwierdź okno uprawnień administratora…"); cmd("firewall_fix"); };

/* przygotowanie menu radia do nadawania dźwiękiem z PC/telefonu */
$("#sMicGain").oninput = () => $("#sMicGainV").textContent = $("#sMicGain").value + "%";
$("#prepGo").onclick = async () => {
  const info = $("#prepInfo"); info.textContent = (EN ? "Reading the radio menu…" : "Odczytuję menu radia…");
  try {
    const p = await tool("remote_plan"), ch = p.items.filter(x => x.raw !== x.want);
    const usb = p.usb_audio || isIK() ? "" : (EN ? " The FT-891 has no USB sound card – an external audio interface is needed." : " FT-891 nie ma karty dźwiękowej w USB – potrzebny jest zewnętrzny interfejs audio.");
    if (!ch.length) { info.textContent = (EN ? "The radio is already prepared." : "Radio jest już przygotowane.") + usb; return; }
    const list = ch.map(x => `${isIK() ? "" : menuKeyLabel(x.key)} ${x.name}: ${x.now} → ${x.to}`).join("\n");
    if (!confirm((EN ? `Change in the radio menu?\n\n${list}\n\nThe current settings will be remembered.` : `Zmienić w menu radia?\n\n${list}\n\nObecne ustawienia zostaną zapamiętane.`))) { info.textContent = (EN ? "Nothing was changed." : "Nic nie zmieniono."); return; }
    const r = await tool("remote_apply");
    info.textContent = (r.failed.length ? (EN ? "The radio did not accept: " : "Radio nie przyjęło: ") + r.failed.join(", ") : (EN ? `Done, ${ch.length} items changed. “Restore the hand microphone” undoes the change.` : `Gotowe, zmieniono ${ch.length} pozycji. „Przywróć mikrofon ręczny” cofa zmianę.`)) + usb;
  } catch (e) { info.textContent = e; }
};
$("#prepBack").onclick = async () => {
  try {
    const r = await tool("remote_restore");
    $("#prepInfo").textContent = r.failed.length ? (EN ? "The radio did not accept: " : "Radio nie przyjęło: ") + r.failed.join(", ") : (EN ? "The previous menu settings have been restored." : "Przywrócono poprzednie ustawienia menu.");
  } catch (e) { $("#prepInfo").textContent = e; }
};
