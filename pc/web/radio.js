"use strict";
/* TRX Console - okno RADIO: wszystkie funkcje CAT, pamięci/przemienniki, menu EX, zegar i znak, zasilanie */

/* ---------------------------------------------------------------- wywołania narzędzi */
let _rid = 0;
const _pending = {};
function tool(op, args = {}) {
  return new Promise((res, rej) => {
    const rid = ++_rid;
    _pending[rid] = {res, rej};
    send(Object.assign({t: "tool", op, rid}, args));
    setTimeout(() => { if (_pending[rid]) { delete _pending[rid]; rej((EN ? "No reply (" : "Brak odpowiedzi (") + op + ")"); } }, 600000);
  });
}
function toolReply(m) {
  const p = _pending[m.rid];
  if (!p) return;
  delete _pending[m.rid];
  $("#rProgress").textContent = "";
  m.error ? p.rej(m.error) : p.res(m.data);
}
function toolProgress(m) {
  $("#rProgress").textContent = `${m.label || m.op}: ${m.i}/${m.n}`;
}
function busy(btn, on) { if (btn) { btn.disabled = on; btn.classList.toggle("sel", on); } }
const fmtF = hz => (hz / 1e6).toFixed(5).replace(/0+$/, "").replace(/\.$/, "");
function download(name, text, type = "text/plain") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], {type}));
  a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function pickFile(accept) {
  return new Promise(res => {
    const f = $("#fileIn"); f.accept = accept; f.value = "";
    f.onchange = () => { const x = f.files[0]; if (!x) return; const r = new FileReader(); r.onload = () => res(r.result); r.readAsText(x, "utf-8"); };
    f.click();
  });
}

/* ---------------------------------------------------------------- okno */
let rPage = "func";
$("#btnRadio").onclick = () => {
  $("#radio").classList.remove("hidden");
  $("#rModel").textContent = S.connected && P ? "· " + P.name : (EN ? "· radio not connected" : "· radio niepołączone");
  const vis = $$("#rNav button").filter(b => !b.classList.contains("na") && (S.connected || b.dataset.rp === "rpt"));
  $$("#rNav button").forEach(b => b.disabled = !S.connected && b.dataset.rp !== "rpt");
  if (!vis.find(b => b.dataset.rp === rPage)) rPage = vis.length ? vis[0].dataset.rp : "rpt";
  openPage(rPage);
};
$("#rClose").onclick = () => $("#radio").classList.add("hidden");
$$("#rNav button").forEach(b => b.onclick = () => openPage(b.dataset.rp));
function openPage(p) {
  rPage = p;
  $$("#rNav button").forEach(x => x.classList.toggle("on", x.dataset.rp === p));
  $$(".rpage").forEach(x => x.classList.toggle("on", x.id === "rp-" + p));
  if (p === "func" && !fLoaded) loadFunc();
  if (p === "mem" && !mLoaded) initMem();
  if (p === "menu" && !xDefs) loadMenuDefs();
  if (p === "clock") initClock();
  if (p === "rpt") initRpt();
  if (p === "power") $("#pState").textContent = !S.connected ? (EN ? "disconnected" : "rozłączone") : S.power_on === false ? (EN ? "OFF (standby)" : "WYŁĄCZONE (czuwanie)") : (EN ? "on" : "włączone");
}

/* po podłączeniu innego radia: wyczyść odczytane pamięci, funkcje i menu */
function resetRadioWindow() {
  fLoaded = mLoaded = false; xDefs = null; fItems = []; fVals = {}; mRows = {}; mOrig = {}; mStatus = {};
  $("#fBody").innerHTML = $("#mBody").innerHTML = "";
  if (!$("#radio").classList.contains("hidden")) $("#rClose").click();
}

/* ================================================================ WSZYSTKIE FUNKCJE */
let fLoaded = false, fItems = [], fVals = {};
async function loadFunc() {
  const d = await tool("catalog");
  fItems = d.items; fLoaded = true;
  renderFunc();
  readFunc();
}
async function readFunc() {
  const b = $("#fRead"); busy(b, true);
  try { fVals = await tool("cat_all"); renderFunc(); } catch (e) { toast(e); }
  busy(b, false);
}
$("#fRead").onclick = readFunc;
$("#fFilter").oninput = () => renderFunc();
function shown(it) {
  const f = $("#fFilter").value.trim().toLowerCase();
  return !f || (it.name + " " + it.grp).toLowerCase().includes(f);
}
function dispNum(it, raw) {
  if (raw == null) return "—";
  const v = (raw + (it.offset || 0)) * (it.scale || 1);
  return (Math.round(v * 10) / 10) + (it.unit ? " " + it.unit : "");
}
function renderFunc() {
  const body = $("#fBody"); body.innerHTML = "";
  const groups = {};
  for (const it of fItems) if (shown(it)) (groups[it.grp] = groups[it.grp] || []).push(it);
  for (const [g, items] of Object.entries(groups)) {
    const card = document.createElement("div"); card.className = "fcard";
    card.innerHTML = `<h4>${esc(g)}</h4>`;
    for (const it of items) card.appendChild(funcItem(it));
    body.appendChild(card);
  }
}
function funcItem(it) {
  const row = document.createElement("div"); row.className = "fitem" + (it.kind === "multi" ? " multi" : "");
  const v = fVals[it.id];
  row.innerHTML = `<span class="nm">${esc(it.name)}</span><span class="ctl"></span>`;
  const ctl = $(".ctl", row);
  const set = async val => {
    if (it.confirm && !confirm(it.confirm)) return renderFunc();
    try { await tool("cat_item_set", {id: it.id, v: val}); if (it.readable) { fVals[it.id] = await tool("cat_item_read", {id: it.id}); } } catch (e) { toast(e); }
    renderFunc();
  };
  switch (it.kind) {
    case "toggle": {
      const b = document.createElement("button"); b.className = "t" + (v ? " on" : ""); b.textContent = v ? (EN ? "ON" : "WŁ.") : (EN ? "OFF" : "WYŁ.");
      b.onclick = () => set(!v); ctl.appendChild(b); break;
    }
    case "enum": case "tone": case "dcs": {
      const sel = document.createElement("select");
      let opts = it.opts;
      if (it.kind === "tone") opts = CTCSS.map((f, i) => [String(i), f.toFixed(1) + " Hz"]);
      if (it.kind === "dcs") opts = DCSL.map((c, i) => [String(i), String(c).padStart(3, "0")]);
      sel.innerHTML = '<option value="">—</option>' + opts.map(([c, l]) => `<option value="${esc(c)}">${esc(l)}</option>`).join("");
      if (v != null) sel.value = (it.kind === "tone" || it.kind === "dcs") ? String(v) : v;
      sel.onchange = () => sel.value !== "" && set(sel.value); ctl.appendChild(sel); break;
    }
    case "int": {
      const r = document.createElement("input"); r.type = "range"; r.min = it.min; r.max = it.max; r.step = 1;
      const lab = document.createElement("span"); lab.className = "val"; lab.textContent = dispNum(it, v);
      if (v != null) r.value = it.fmt === "ss_level" ? v * 2 : v;
      r.oninput = () => lab.textContent = dispNum(it, +r.value);
      r.onchange = () => set(+r.value);
      ctl.append(r, lab); break;
    }
    case "text": {
      const t = document.createElement("input"); t.value = v || ""; t.maxLength = it.max || 50; t.style.textTransform = "uppercase";
      const b = document.createElement("button"); b.textContent = (EN ? "Write" : "Zapisz"); b.onclick = () => set(t.value);
      ctl.append(t, b); break;
    }
    case "action": {
      const b = document.createElement("button"); b.textContent = "▶"; b.title = it.name;
      b.onclick = () => set(null); ctl.appendChild(b); break;
    }
    case "ro": {
      const s = document.createElement("span"); s.className = "ro";
      const o = it.opts && it.opts.find(x => x[0] === v);
      s.textContent = v == null ? "—" : (o ? o[1] : v); ctl.appendChild(s); break;
    }
    case "multi": {
      const vals = v || it.multi.fields.map(f => f[1]);
      it.multi.fields.forEach((f, i) => {
        const w = document.createElement("label"); w.className = "small"; w.textContent = f[0] + " ";
        const r = document.createElement("input"); r.type = "range"; r.min = f[1]; r.max = f[2]; r.value = vals[i];
        const lab = document.createElement("b"); lab.textContent = " " + vals[i];
        r.oninput = () => lab.textContent = " " + r.value;
        r.onchange = () => { vals[i] = +r.value; set(vals); };
        w.append(r, lab); ctl.appendChild(w);
      });
      break;
    }
  }
  return row;
}
const DCSL = [23, 25, 26, 31, 32, 36, 43, 47, 51, 53, 54, 65, 71, 72, 73, 74, 114, 115, 116, 122, 125, 131, 132, 134, 143, 145, 152, 155, 156, 162, 165, 172, 174, 205, 212, 223, 225, 226, 243, 244, 245, 246, 251, 252, 255, 261, 263, 265, 266, 271, 274, 306, 311, 315, 325, 331, 332, 343, 346, 351, 356, 364, 365, 371, 411, 412, 413, 423, 431, 432, 445, 446, 452, 454, 455, 462, 464, 465, 466, 503, 506, 516, 523, 526, 532, 546, 565, 606, 612, 624, 627, 631, 632, 654, 662, 664, 703, 712, 723, 731, 732, 734, 743, 754];

/* ================================================================ PAMIĘCI */
let mLoaded = false, mRows = {}, mOrig = {}, mStatus = {};
const TONE_MODES = () => isIK() ? ["—", "TSQL", "TONE"].concat(P.dcs ? ["DTCS"] : []) : P.model === "FT-991A" ? ["—", "TSQ", "ENC", "DCS", "DCS ENC"] : (P.model === "FTDX10" ? ["—", "TSQ", "ENC"] : ["—", "TSQ", "ENC", "DCS"]);
function initMem() {
  mLoaded = true;
  mRows = {}; mOrig = {}; mStatus = {};
  const note = [];
  $("#mOffTh").classList.toggle("na", !isIK()); $("#mReadT").classList.toggle("na", isIK()); $("#mOffsets").classList.toggle("na", isIK());
  if (isIK()) {
    $("#mNote").textContent = (EN ? "After writing, the program reads the channel back and compares it – see the Status column." : "Po zapisie program odczytuje kanał i porównuje – wynik widać w kolumnie Stan.") + (P.caps.mem_names ? "" : (EN ? " This radio does not give channel names over CAT." : " Nazw kanałów to radio nie podaje przez CAT.")) +
      (P.caps.rpt ? "" : (EN ? " The shift is stored as a SPLIT channel (separate transmit frequency)." : " Przesunięcie zapisywane jest jako kanał SPLIT (osobna częstotliwość nadawania).")) + (P.caps.mem_write ? "" : (EN ? " Writing channels over CAT is disabled for this model." : " Zapis kanałów przez CAT jest w tym modelu wyłączony."));
    $("#mWrite").classList.toggle("na", !P.caps.mem_write);
    return renderMem();
  }
  $("#mWrite").classList.remove("na");
  if (!P.caps.mt) note.push((EN ? "The FT-991 (without A) does not store channel names over CAT – the Name column is ignored when writing." : "FT-991 (bez A) nie zapisuje przez CAT nazw kanałów – kolumna Nazwa jest ignorowana przy zapisie."));
  note.push((EN ? "The CTCSS/DCS tone is written through VFO-A (the VFO is set like the channel, then the AM command), because MT/MW do not carry the tone frequency. After writing, the program reads the channel back and compares it – see the Status column. The VFO returns to its previous frequency." : "Ton CTCSS/DCS zapisywany jest przez VFO-A (ustawienie VFO jak kanał i polecenie AM), bo polecenia MT/MW nie przenoszą częstotliwości tonu. Po zapisie program odczytuje kanał i porównuje – wynik widać w kolumnie Stan. VFO wraca do poprzedniej częstotliwości."));
  note.push((EN ? "CAT has no way to erase a channel – delete an empty channel in the radio (MCLR)." : "Kasowania kanałów CAT nie przewiduje – pusty kanał usuń w radiu (MCLR)."));
  $("#mNote").textContent = note.join(" ");
  renderMem();
  loadOffsets();
}
async function loadOffsets() {
  try {
    const o = await tool("rpt_offsets");
    const box = $("#mOffsets");
    box.innerHTML = (EN ? "<b class=\"small\" style=\"color:var(--cyan)\">REPEATER OFFSET (radio menu):</b>" : '<b class="small" style="color:var(--cyan)">PRZESUNIĘCIE PRZEMIENNIKÓW (menu radia):</b>') + Object.entries(o).map(([b, v]) =>
      `<label class="small">${b} MHz <input type="number" data-band="${b}" value="${v ?? ""}" step="10" style="width:80px"> kHz</label>`).join("") +
      (EN ? " <button id=\"mOffSave\">Save offsets</button>" : ' <button id="mOffSave">Zapisz przesunięcia</button>');
    $("#mOffSave").onclick = async () => {
      for (const i of $$("#mOffsets input")) {
        if (i.value === "" || +i.value === o[i.dataset.band]) continue;
        try { await tool("rpt_offset_set", {band: i.dataset.band, khz: +i.value}); } catch (e) { toast(e); }
      }
      toast((EN ? "Offsets saved in the radio menu" : "Zapisano przesunięcia w menu radia"), true); loadOffsets();
    };
  } catch (e) { $("#mOffsets").textContent = ""; }
}
async function readMem(tones) {
  const b = tones ? $("#mReadT") : $("#mRead"); busy(b, true);
  try {
    const rows = await tool("mem_read", {tones});
    mRows = {}; mOrig = {}; mStatus = {};
    for (const r of rows) { mRows[r.ch] = r; mOrig[r.ch] = JSON.stringify(norm(r)); }
    renderMem();
    toast((EN ? `${rows.length} channels read` : `Odczytano ${rows.length} kanałów`), true);
  } catch (e) { toast(e); }
  busy(b, false);
}
$("#mRead").onclick = () => readMem(false);
$("#mReadT").onclick = () => readMem(true);
$("#mFilter").oninput = () => renderMem();
function norm(r) {
  return {off: isIK() && +r.shift ? +r.offset_khz || 0 : 0, freq: r.freq, name: (r.name || "").trim(), mode: r.mode, shift: +r.shift || 0, tone_mode: +r.tone_mode || 0,
          ctcss: r.tone_mode && r.tone_mode < 3 ? r.ctcss || null : null, dcs: r.tone_mode >= 3 ? r.dcs || null : null};
}
function isDirty(ch) { return mRows[ch] && mRows[ch].freq && JSON.stringify(norm(mRows[ch])) !== mOrig[ch]; }
function renderMem() {
  const f = $("#mFilter").value.trim().toUpperCase();
  const modes = P.modes, tms = TONE_MODES();
  const html = [];
  for (const ch of P.channels) {
    const r = mRows[ch] || {};
    if (f && !(`${ch} ${r.name || ""} ${r.freq ? fmtF(r.freq) : ""}`.toUpperCase().includes(f))) continue;
    const st = mStatus[ch];
    const cls = (st && !st.ok ? "err" : isDirty(ch) ? "dirty" : "") + (r.freq ? "" : " empty");
    html.push((EN ? `<tr data-ch="${ch}" class="${cls}"><td class="ch">${ch}</td>
      <td><input data-k="name" maxlength="${isIK() ? 16 : 12}" value="${esc(r.name || "")}" ${isIK() ? (P.caps.mem_names ? "" : "disabled") : P.caps.mt ? "" : (EN ? "title=\"The FT-991 does not store names\"" : 'title="FT-991 nie zapisuje nazw"')}></td>
      <td><input data-k="freq" value="${r.freq ? fmtF(r.freq) : ""}" placeholder="empty"></td>
      <td><select data-k="mode">${r.freq ? "" : '<option value="">—</option>'}${modes.map(m => `<option ${m === r.mode ? "selected" : ""}>${m}</option>`).join("")}</select></td>
      <td><select data-k="shift">${["SIMP", "+", "−"].map((s, i) => `<option value="${i}" ${i === (+r.shift || 0) ? "selected" : ""}>${s}</option>`).join("")}</select></td>
      ${isIK() ? `<td><input data-k="offset_khz" value="${+r.shift ? r.offset_khz || "" : ""}" ${+r.shift ? "" : "disabled"} style="width:70px"></td>` : ""}
      <td><select data-k="tone_mode">${tms.map((s, i) => `<option value="${i}" ${i === (+r.tone_mode || 0) ? "selected" : ""}>${s}</option>`).join("")}</select></td>
      <td><select data-k="ctcss"><option value="">—</option>${CTCSS.map(t => `<option ${r.ctcss && r.tone_mode > 0 && r.tone_mode < 3 && Math.abs(r.ctcss - t) < .05 ? "selected" : ""}>${t.toFixed(1)}</option>`).join("")}</select></td>
      <td>${P.dcs ? `<select data-k="dcs"><option value="">—</option>${DCSL.map(c => `<option value="${c}" ${r.tone_mode >= 3 && +r.dcs === c ? "selected" : ""}>${String(c).padStart(3, "0")}</option>`).join("")}</select>` : "—"}</td>
      <td class="st">${st ? (st.ok ? (EN ? "✓ written" : "✓ zapisany") : "✕ " + esc(st.notes.join("; "))) : isDirty(ch) ? (EN ? "changed" : "zmieniony") : (r.freq ? "" : "")}</td>
      <td><button data-recall="${ch}" title="Recall the channel in the radio" ${r.freq ? "" : "disabled"}>▶</button></td></tr>` : `<tr data-ch="${ch}" class="${cls}"><td class="ch">${ch}</td>
      <td><input data-k="name" maxlength="${isIK() ? 16 : 12}" value="${esc(r.name || "")}" ${isIK() ? (P.caps.mem_names ? "" : "disabled") : P.caps.mt ? "" : (EN ? "title=\"The FT-991 does not store names\"" : 'title="FT-991 nie zapisuje nazw"')}></td>
      <td><input data-k="freq" value="${r.freq ? fmtF(r.freq) : ""}" placeholder="pusty"></td>
      <td><select data-k="mode">${r.freq ? "" : '<option value="">—</option>'}${modes.map(m => `<option ${m === r.mode ? "selected" : ""}>${m}</option>`).join("")}</select></td>
      <td><select data-k="shift">${["SIMP", "+", "−"].map((s, i) => `<option value="${i}" ${i === (+r.shift || 0) ? "selected" : ""}>${s}</option>`).join("")}</select></td>
      ${isIK() ? `<td><input data-k="offset_khz" value="${+r.shift ? r.offset_khz || "" : ""}" ${+r.shift ? "" : "disabled"} style="width:70px"></td>` : ""}
      <td><select data-k="tone_mode">${tms.map((s, i) => `<option value="${i}" ${i === (+r.tone_mode || 0) ? "selected" : ""}>${s}</option>`).join("")}</select></td>
      <td><select data-k="ctcss"><option value="">—</option>${CTCSS.map(t => `<option ${r.ctcss && r.tone_mode > 0 && r.tone_mode < 3 && Math.abs(r.ctcss - t) < .05 ? "selected" : ""}>${t.toFixed(1)}</option>`).join("")}</select></td>
      <td>${P.dcs ? `<select data-k="dcs"><option value="">—</option>${DCSL.map(c => `<option value="${c}" ${r.tone_mode >= 3 && +r.dcs === c ? "selected" : ""}>${String(c).padStart(3, "0")}</option>`).join("")}</select>` : "—"}</td>
      <td class="st">${st ? (st.ok ? (EN ? "✓ written" : "✓ zapisany") : "✕ " + esc(st.notes.join("; "))) : isDirty(ch) ? (EN ? "changed" : "zmieniony") : (r.freq ? "" : "")}</td>
      <td><button data-recall="${ch}" title="Wywołaj kanał w radiu" ${r.freq ? "" : "disabled"}>▶</button></td></tr>`));
  }
  $("#mBody").innerHTML = html.join("");
}
$("#mBody").addEventListener("change", e => {
  const tr = e.target.closest("tr"), ch = tr.dataset.ch, k = e.target.dataset.k;
  const r = mRows[ch] = mRows[ch] || {ch, mode: "FM", shift: 0, tone_mode: 0};
  let v = e.target.value;
  if (k === "freq") { const hz = parseFreq(v); if (!hz) { toast((EN ? "Invalid frequency" : "Zła częstotliwość")); return; } r.freq = hz; if (!r.mode) r.mode = hz > 29e6 ? "FM" : (hz < 10e6 ? "LSB" : "USB"); }
  else if (k === "shift" || k === "tone_mode") r[k] = +v;
  else if (k === "offset_khz") r.offset_khz = Math.round(+v.replace(",", ".")) || 0;
  else if (k === "ctcss") r.ctcss = v ? +v : null;
  else if (k === "dcs") r.dcs = v ? +v : null;
  else r[k] = v;
  if (k === "shift" && +v && !r.offset_khz) r.offset_khz = r.freq > 1e9 ? 28000 : r.freq > 3e8 ? 7600 : r.freq > 1e8 ? 600 : 100;
  if (k === "ctcss" && v && !r.tone_mode) r.tone_mode = 2;
  if (k === "dcs" && v && r.tone_mode < 3) r.tone_mode = 3;
  delete mStatus[ch];
  renderMem();
});
$("#mBody").addEventListener("click", e => { const b = e.target.closest("[data-recall]"); if (b) tool("mem_recall", {ch: b.dataset.recall}); });
$("#mWrite").onclick = async () => {
  const rows = P.channels.filter(isDirty).map(ch => Object.assign({}, mRows[ch], {ch}));
  if (!rows.length) return toast((EN ? "No changed channels" : "Brak zmienionych kanałów"), true);
  for (const r of rows) {
    if (r.tone_mode && r.tone_mode < 3 && !r.ctcss) return toast((EN ? `Channel ${r.ch}: choose a CTCSS tone` : `Kanał ${r.ch}: wybierz ton CTCSS`));
    if (r.tone_mode >= 3 && !r.dcs) return toast((EN ? `Channel ${r.ch}: choose a DCS code` : `Kanał ${r.ch}: wybierz kod DCS`));
  }
  if (!confirm((EN ? `Write ${rows.length} channel(s) to the ${P.name} memory? Existing data in these channels will be overwritten.` : `Zapisać ${rows.length} kanał(ów) do pamięci ${P.name}? Istniejące dane w tych kanałach zostaną nadpisane.`))) return;
  const b = $("#mWrite"); busy(b, true);
  try {
    const res = await tool("mem_write", {rows});
    let ok = 0;
    for (const r of res) { mStatus[r.ch] = r; if (r.ok) { ok++; mOrig[r.ch] = JSON.stringify(norm(mRows[r.ch])); } }
    renderMem();
    toast((EN ? `${ok}/${res.length} channels written` : `Zapisano ${ok}/${res.length} kanałów`) + (ok < res.length ? (EN ? " – details in the Status column" : " – szczegóły w kolumnie Stan") : ""), ok === res.length);
  } catch (e) { toast(e); }
  busy(b, false);
};
$("#mImport").onclick = async () => {
  const text = await pickFile(".csv,text/csv");
  try {
    const d = await tool("mem_import_csv", {text});
    for (const r of d.rows) { mRows[r.ch] = r; delete mStatus[r.ch]; if (!(r.ch in mOrig)) mOrig[r.ch] = "{}"; }
    renderMem();
    const offs = [...new Set(d.rows.filter(r => r.shift).map(r => r.offset_khz))];
    toast((EN ? `${d.rows.length} channels loaded (marked as changed – check them and click “Write”).` : `Wczytano ${d.rows.length} kanałów (oznaczone jako zmienione – sprawdź i kliknij „Zapisz”).`) +
          (d.errors.length ? (EN ? ` Skipped: ${d.errors.slice(0, 3).join("; ")}` : ` Pominięto: ${d.errors.slice(0, 3).join("; ")}`) : "") +
          (offs.length ? (EN ? ` Offsets in the file: ${offs.join(", ")} kHz – set them in the offset fields above.` : ` Przesunięcia w pliku: ${offs.join(", ")} kHz – ustaw je w polach przesunięcia powyżej.`) : ""), !d.errors.length);
  } catch (e) { toast(e); }
};
async function exportMem(fmt) {
  const rows = P.channels.filter(ch => mRows[ch] && mRows[ch].freq).map(ch => Object.assign({}, mRows[ch], {ch}));
  if (!rows.length) return toast((EN ? "Read the channels from the radio first" : "Najpierw odczytaj kanały z radia"));
  const text = await tool("mem_export_csv", {rows, fmt});
  download((EN ? `${P.model}-memories-${new Date().toISOString().slice(0, 10)}${fmt === "chirp" ? "-chirp" : ""}.csv` : `${P.model}-pamieci-${new Date().toISOString().slice(0, 10)}${fmt === "chirp" ? "-chirp" : ""}.csv`), text, "text/csv");
}
$("#mExport").onclick = () => exportMem("chirp");
$("#mExportOwn").onclick = () => exportMem("trx");

/* ================================================================ MENU EX */
let xDefs = null, xVals = {}, xOrig = {}, xGroup = "";
async function loadMenuDefs() {
  const d = await tool("menu_defs");
  xDefs = d.items;
  const groups = [...new Set(xDefs.map(x => x.group))];
  $("#xGroups").innerHTML = (EN ? `<button data-g="" class="on">All (${xDefs.length})</button>` : `<button data-g="" class="on">Wszystkie (${xDefs.length})</button>`) + groups.map(g => `<button data-g="${esc(g)}">${esc(g)}</button>`).join("");
  $$("#xGroups button").forEach(b => b.onclick = () => { xGroup = b.dataset.g; $$("#xGroups button").forEach(x => x.classList.toggle("on", x === b)); renderMenu(); });
  renderMenu();
}
function menuKeyLabel(k) { return k.length === 6 ? `${k.slice(0, 2)}-${k.slice(2, 4)}-${k.slice(4)}` : (k.length === 4 ? `${k.slice(0, 2)}-${k.slice(2)}` : k); }
function fieldText(it, v) {
  const f = it.field;
  if (v == null) return "—";
  if (f.t === "enum") { const o = f.opts.find(x => x[0] === v); return o ? o[1] : v; }
  if (f.t === "tz") { const s = v < 0 ? "−" : "+", a = Math.abs(v); return `UTC ${s}${String(Math.floor(a / 60)).padStart(2, "0")}:${String(a % 60).padStart(2, "0")}`; }
  if (f.t === "int") { if (f.extra && f.extra[String(v)]) return f.extra[String(v)]; if (f.zero && v === 0) return f.zero; return (f.scale ? (v * f.scale).toFixed(1) : v) + (f.unit ? " " + f.unit : ""); }
  if (f.t === "signed") return (v > 0 ? "+" : "") + v;
  return String(v);
}
function renderMenu() {
  if (!xDefs) return;
  const f = $("#xFilter").value.trim().toLowerCase(), only = $("#xChanged").checked;
  const rows = [];
  for (const it of xDefs) {
    if (xGroup && it.group !== xGroup) continue;
    if (f && !(`${it.key} ${it.name} ${it.group}`.toLowerCase().includes(f))) continue;
    const v = xVals[it.key];
    const changed = it.key in xOrig && xOrig[it.key] !== JSON.stringify(v);
    if (only && !changed) continue;
    rows.push(`<tr data-k="${it.key}" class="${changed ? "changed" : ""}"><td>${menuKeyLabel(it.key)}</td><td>${esc(it.name)}<br><small>${esc(it.group)}</small></td><td>${menuCtl(it, v)}</td><td>EX${it.key}</td></tr>`);
  }
  $("#xBody").innerHTML = rows.join("") || (EN ? "<tr><td colspan=\"4\" class=\"muted\">No items</td></tr>" : '<tr><td colspan="4" class="muted">Brak pozycji</td></tr>');
}
function menuCtl(it, v) {
  const f = it.field;
  const dis = v === undefined ? "" : "";
  if (f.t === "ro") return `<span class="ro">${esc(v ?? "—")}</span>`;
  if (f.t === "action") return (EN ? `<span class="muted small">only in the radio</span>` : `<span class="muted small">tylko w radiu</span>`);
  if (f.t === "enum") return `<select data-mk>${v === undefined ? (EN ? "<option value=\"\">(not read)</option>" : '<option value="">(nie odczytano)</option>') : ""}${f.opts.map(([c, l]) => `<option value="${esc(c)}" ${c === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  if (f.t === "text") return (EN ? `<div class="ctlrow"><input data-mk value="${esc(v ?? "")}" maxlength="${f.max}" style="text-transform:uppercase;width:170px"><button data-save>Write</button></div>` : `<div class="ctlrow"><input data-mk value="${esc(v ?? "")}" maxlength="${f.max}" style="text-transform:uppercase;width:170px"><button data-save>Zapisz</button></div>`);
  if (f.t === "tz") { const opts = []; for (let m = -720; m <= 840; m += 30) opts.push(`<option value="${m}" ${m === v ? "selected" : ""}>${fieldText(it, m)}</option>`); return `<select data-mk>${v === undefined ? (EN ? "<option value=\"\">(not read)</option>" : '<option value="">(nie odczytano)</option>') : ""}${opts.join("")}</select>`; }
  if (f.t === "int" || f.t === "signed") {
    const step = f.step || 1;
    return `<div class="ctlrow"><input type="range" data-mk min="${f.min}" max="${f.max}" step="${step}" value="${v ?? f.min}"><b data-lab>${fieldText(it, v)}</b>${f.extra ? `<button data-extra="${Object.keys(f.extra)[0]}">${Object.values(f.extra)[0]}</button>` : ""}</div>`;
  }
  return `<input data-mk value="${esc(v ?? "")}">`;
}
$("#xBody").addEventListener("input", e => {
  if (e.target.type === "range") { const tr = e.target.closest("tr"); const it = xDefs.find(x => x.key === tr.dataset.k); $("[data-lab]", tr).textContent = fieldText(it, +e.target.value); }
});
async function menuSet(key, value) {
  const it = xDefs.find(x => x.key === key);
  try {
    await tool("menu_write", {key, v: value});
    const r = await tool("menu_read", {key});
    if (!(key in xOrig)) xOrig[key] = JSON.stringify(xVals[key]);
    xVals[key] = r.value;
    if (JSON.stringify(r.value) !== JSON.stringify(value) && it.field.t !== "text") toast((EN ? `${it.name}: the radio returned ${fieldText(it, r.value)}` : `${it.name}: radio zwróciło ${fieldText(it, r.value)}`));
  } catch (e) { toast(e); }
  renderMenu();
}
$("#xBody").addEventListener("change", e => {
  const tr = e.target.closest("tr"); if (!tr || !e.target.matches("[data-mk]")) return;
  const it = xDefs.find(x => x.key === tr.dataset.k);
  if (it.field.t === "text") return;
  let v = e.target.value; if (v === "") return;
  if (["int", "signed", "tz"].includes(it.field.t)) v = +v;
  menuSet(it.key, v);
});
$("#xBody").addEventListener("click", e => {
  const tr = e.target.closest("tr"); if (!tr) return;
  if (e.target.matches("[data-save]")) menuSet(tr.dataset.k, $("[data-mk]", tr).value);
  if (e.target.matches("[data-extra]")) menuSet(tr.dataset.k, +e.target.dataset.extra);
});
$("#xFilter").oninput = renderMenu; $("#xChanged").onchange = renderMenu;
$("#xRead").onclick = async () => {
  const b = $("#xRead"); busy(b, true);
  try {
    const d = await tool("menu_read_all");
    xVals = {}; xOrig = {};
    for (const [k, v] of Object.entries(d)) { xVals[k] = v.value; xOrig[k] = JSON.stringify(v.value); xRaw[k] = v.raw; }
    renderMenu();
    toast((EN ? `${Object.keys(d).length} menu items read` : `Odczytano ${Object.keys(d).length} pozycji menu`), true);
  } catch (e) { toast(e); }
  busy(b, false);
};
const xRaw = {};
$("#xBackup").onclick = async () => {
  const b = $("#xBackup"); busy(b, true);
  try {
    const d = await tool("menu_read_all");
    const items = {}; for (const [k, v] of Object.entries(d)) items[k] = v.raw;
    const backup = {app: "TRX Console", type: "menu", model: P.model, date: new Date().toISOString(), items};
    download(`${P.model}-menu-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-")}.json`, JSON.stringify(backup, null, 1), "application/json");
    toast((EN ? `Menu backup: ${Object.keys(items).length} items` : `Kopia menu: ${Object.keys(items).length} pozycji`), true);
  } catch (e) { toast(e); }
  busy(b, false);
};
$("#xRestore").onclick = async () => {
  let backup;
  try { backup = JSON.parse(await pickFile(".json,application/json")); } catch (e) { return toast((EN ? "This is not a menu backup file" : "To nie jest plik kopii menu")); }
  if (backup.type !== "menu") return toast((EN ? "This is not a TRX Console menu backup file" : "To nie jest plik kopii menu TRX Console"));
  if (backup.model !== P.model) return toast((EN ? `The backup is from ${backup.model}, but ${P.model} is connected` : `Kopia jest z ${backup.model}, a podłączone jest ${P.model}`));
  if (!confirm((EN ? `Restore the ${P.model} menu from the backup of ${backup.date ? backup.date.slice(0, 16).replace("T", " ") : ""}? Only items that differ from the current ones will be written (the CAT speed is not changed).` : `Przywrócić menu ${P.model} z kopii ${backup.date ? backup.date.slice(0, 16).replace("T", " ") : ""}? Zapisane zostaną tylko pozycje różniące się od obecnych (prędkość CAT nie jest zmieniana).`))) return;
  const b = $("#xRestore"); busy(b, true);
  try {
    const r = await tool("menu_restore", {backup, only_changed: true});
    toast((EN ? `${r.written} items restored` : `Przywrócono ${r.written} pozycji`) + (r.skipped.length ? (EN ? ` (skipped: ${r.skipped.join(", ")})` : ` (pominięto: ${r.skipped.join(", ")})`) : "") + (r.failed.length ? (EN ? `. The radio did not accept: ${r.failed.join(", ")}` : `. Radio nie przyjęło: ${r.failed.join(", ")}`) : ""), !r.failed.length);
    $("#xRead").click();
  } catch (e) { toast(e); }
  busy(b, false);
};

/* ================================================================ ZEGAR I ZNAK */
function initClock() {
  $("#cAuto").checked = SET.clock_autosync !== false;
  $("#cLoc").value = SET.locator || "";
  const dt = P.caps.dt;
  $("#cSync").disabled = $("#cRead").disabled = !dt;
  $("#cRadLab").textContent = isIK() ? (EN ? "Radio (local time)" : "Radio (czas lokalny)") : "Radio (UTC)";
  $("#cLocNote").textContent = isIK() ? (EN ? "TRX Console keeps the locator (the radio does not accept it over CAT)." : "Lokator jest przechowywany w TRX Console (radio nie przyjmuje go przez CAT).") : $("#cLocNote").textContent;
  $("#cTzRow").style.display = (isIK() || P.model === "FT-991A" || P.model === "FT-991") ? "" : "none";
  $("#cNote").textContent = dt ? (P.model === "FTDX10" ? (EN ? "The FTDX10 stores UTC time (DT0/DT1)." : "FTDX10 przechowuje czas UTC (DT0/DT1).") : (EN ? "FT-991/991A: UTC time + time zone (menu 027) set from the PC time zone." : "FT-991/991A: czas UTC + strefa (menu 027) ustawiana wg strefy PC.")) : (EN ? "The FT-891 has no clock available over CAT." : "FT-891 nie ma zegara dostępnego przez CAT.");
  if (isIK()) $("#cNote").textContent = dt ? (EN ? "The program writes the local time and the UTC offset according to the PC clock. If NTP or GPS sync is on in the radio, the radio may reject the write." : "Program wpisuje czas lokalny i przesunięcie względem UTC według zegara PC. Jeśli w radiu włączona jest synchronizacja NTP lub GPS, radio może odrzucić zapis.") : (EN ? `The ${P.name} has no clock that can be set over CAT.` : `${P.name} nie ma zegara ustawianego przez CAT.`);
  const mc = P.caps.mycall;
  $("#cCall").disabled = $("#cCallSave").disabled = $("#cCallRead").disabled = !mc;
  $("#cCallNote").textContent = mc ? (EN ? "Callsign shown when the radio turns on (menu DISPLAY → MY CALL, up to 12 characters)." : "Znak wyświetlany przy włączaniu radia (menu DISPLAY → MY CALL, do 12 znaków).") :
    (EN ? `The ${P.name} does not give access to the callsign over CAT – ${P.model.startsWith("FT-991") ? (EN ? "in the FT-991/991A the callsign (RADIO ID / C4FM) is read-only" : "w FT-991/991A znak (RADIO ID / C4FM) jest tylko do odczytu") : (EN ? "the FT-891 has no such setting" : "FT-891 nie ma takiego ustawienia")}. The program keeps the callsign in Settings.` : `${P.name} nie udostępnia znaku przez CAT – ${P.model.startsWith("FT-991") ? (EN ? "in the FT-991/991A the callsign (RADIO ID / C4FM) is read-only" : "w FT-991/991A znak (RADIO ID / C4FM) jest tylko do odczytu") : (EN ? "the FT-891 has no such setting" : "FT-891 nie ma takiego ustawienia")}. Program zapamiętuje znak w Ustawieniach.`);
  if (isIK()) $("#cCallNote").textContent = (EN ? `${P.name}: the callsign is set in the radio menu. The program keeps the callsign in Settings.` : `${P.name}: znak ustawia się w menu radia. Program zapamiętuje znak w Ustawieniach.`);
  if (!mc) $("#cCall").value = SET.callsign || "";
  if (dt) readClock();
  if (mc) tool("mycall_read").then(v => $("#cCall").value = (v || "").trim()).catch(() => {});
}
clearInterval(window._clk);
window._clk = setInterval(() => { $("#cPc").textContent = new Date().toISOString().slice(0, 19).replace("T", " "); }, 500);
async function readClock() {
  try {
    const c = await tool("clock_read");
    if (!c) return;
    $("#cRadio").textContent = c.date && c.time ? `${c.date.slice(0, 4)}-${c.date.slice(4, 6)}-${c.date.slice(6, 8)} ${c.time.slice(0, 2)}:${c.time.slice(2, 4)}:${c.time.slice(4, 6)}` : "—";
    $("#cTz").textContent = c.tz ? `UTC ${c.tz.slice(0, 3)}:${c.tz.slice(3)}` : "—";
  } catch (e) { toast(e); }
}
$("#cRead").onclick = readClock;
$("#cSync").onclick = async () => {
  try { const r = await tool("clock_sync", {tz: -new Date().getTimezoneOffset()}); toast((EN ? "Radio clock set: " : "Zegar radia ustawiony: ") + r.utc + " UTC", true); setTimeout(readClock, 600); } catch (e) { toast(e); }
};
$("#cAuto").onchange = () => cmd("settings_set", {settings: {clock_autosync: $("#cAuto").checked}});
$("#cCallSave").onclick = async () => {
  const call = $("#cCall").value.trim().toUpperCase();
  try { await tool("mycall_write", {call}); toast((EN ? "Callsign written to the radio: " : "Zapisano znak w radiu: ") + call, true); cmd("settings_set", {settings: {callsign: call.split("/")[0]}}); } catch (e) { toast(e); }
};
$("#cCallRead").onclick = () => tool("mycall_read").then(v => $("#cCall").value = (v || "").trim()).catch(e => toast(e));
$("#cLocSave").onclick = () => { cmd("settings_set", {settings: {locator: $("#cLoc").value.trim().toUpperCase()}}); toast((EN ? "Locator saved" : "Zapisano lokator"), true); };

/* ================================================================ ZASILANIE */
$("#pOn").onclick = () => { if (!S.connected) cmd("power_on_port"); else cmd("toggle", {n: "power_on", on: true}); toast((EN ? "Turning the radio on…" : "Włączam radio…"), true); };
$("#pOff").onclick = () => { if (confirm((EN ? "Turn the radio off?" : "Wyłączyć radio?"))) cmd("toggle", {n: "power_on", on: false}); };


/* ---------------------------------------------------------------- przemienniki (przemienniki.net / plik) */
let rItems = [], rInit = false;
const RBANDS = ["10", "6", "4", "2", "70cm", "23cm"];
function initRpt() {
  const have = (P && S.connected ? P.bands.map(b => b.name) : RBANDS).filter(b => RBANDS.includes(b));
  $("#rBands").innerHTML = have.map(b => `<label><input type="checkbox" data-rb="${b}" ${b === "2" || b === "70cm" || have.length < 3 ? "checked" : ""}> ${bandName(b)}</label>`).join(" ");
  if (!rInit) {
    $("#rUrl").value = SET.rpt_url || "";
    $("#rLoc").value = SET.locator || "";
    $("#rKm").value = SET.rpt_max_km != null ? SET.rpt_max_km : 60;
    rInit = true;
  }
  const chs = S.connected && P ? (P.channels || []) : [];
  $("#rStart").innerHTML = chs.map(c => `<option>${c}</option>`).join("");
  rList();
}
function rArgs() {
  return {bands: $$("[data-rb]").filter(x => x.checked).map(x => x.dataset.rb), locator: $("#rLoc").value.trim(),
          max_km: +$("#rKm").value || 0, only_working: $("#rWork").checked, modes: $("#rMode").value ? [$("#rMode").value] : [],
          q: $("#rQ").value};
}
async function rList() {
  try {
    const d = await tool("rpt_list", rArgs());
    rItems = d.items;
    const when = d.time ? new Date(d.time * 1000).toLocaleString() : "";
    $("#rSrc").textContent = d.total ? (EN ? `${d.total} repeaters in the list · source: ${d.source} ${when}` : `${d.total} przemienników w bazie · źródło: ${d.source} ${when}`) : (EN ? "No list – download it from przemienniki.net or load a file." : "Brak listy – pobierz z przemienniki.net albo wczytaj plik.");
    $("#rNote").textContent = (d.center ? (EN ? `Distance from ${d.center}. ` : `Odległość od ${d.center}. `) : (EN ? "Enter a locator to filter by distance. " : "Wpisz lokator, żeby filtrować po odległości. ")) +
      (EN ? `Shown: ${d.shown}${d.shown > 500 ? (EN ? " (first 500)" : " (pierwsze 500)") : ""}. ` : `Pokazano ${d.shown}${d.shown > 500 ? (EN ? " (first 500)" : " (pierwsze 500)") : ""}. `) +
      (S.connected && isIK() && P.caps.mem_write ? (EN ? "Frequency, direction, offset and tone are stored separately in every channel." : "Częstotliwość, kierunek, wartość przesunięcia i ton zapisywane są osobno w każdym kanale.") :
       S.connected && P && P.caps.mem_write ? (EN ? "The radio stores the frequency, shift direction and tone; the offset is shared by the whole band (radio menu)." : "Radio zapisuje częstotliwość, kierunek przesunięcia i ton; wartość przesunięcia jest wspólna dla pasma (menu radia).") :
       S.connected ? (EN ? `${P.name}: writing memories over CAT is not available – use the CHIRP export.` : `${P.name}: zapis pamięci przez CAT niedostępny – użyj eksportu do CHIRP.`) : "");
    rRender();
  } catch (e) { toast(e); }
}
function rRender() {
  const sh = r => r.shift === 1 ? "+" + (r.offset_hz / 1e6).toFixed(r.offset_hz % 1e5 ? 3 : 1) : r.shift === 2 ? "−" + (r.offset_hz / 1e6).toFixed(r.offset_hz % 1e5 ? 3 : 1) : "simp";
  $("#rBody").innerHTML = rItems.map(r => `<tr data-id="${r.id}"><td><input type="checkbox" data-rs="${r.id}"></td><td><b>${esc(r.call)}</b></td><td>${/cm$/.test(r.band) ? r.band : r.band + " m"}</td>
    <td>${fmtF(r.out_hz)}</td><td>${fmtF(r.in_hz)}</td><td>${sh(r)}</td><td>${r.ctcss ? r.ctcss.toFixed(1) : ""}</td><td>${esc(r.mode)}</td>
    <td>${esc(r.qth || "")} ${esc(r.locator || "")}</td><td>${r.dist_km != null ? r.dist_km : ""}</td>
    <td>${S.connected ? (EN ? `<button data-rtune="${r.id}" title="Set VFO-A to the repeater output">▶ VFO</button>` : `<button data-rtune="${r.id}" title="Ustaw VFO-A na wyjście przemiennika">▶ VFO</button>`) : ""}</td></tr>`).join("") ||
    (EN ? `<tr><td colspan="11" class="muted">No repeaters for these filters.</td></tr>` : `<tr><td colspan="11" class="muted">Brak przemienników dla wybranych filtrów.</td></tr>`);
  rSelCount();
}
function rSelected() { return $$("[data-rs]").filter(x => x.checked).map(x => +x.dataset.rs); }
function rSelCount() { const n = rSelected().length; $("#rSel").textContent = n ? (EN ? `${n} selected` : `zaznaczono ${n}`) : ""; }
$("#rBody").addEventListener("change", rSelCount);
$("#rAll").onchange = e => { $$("[data-rs]").forEach(x => x.checked = e.target.checked); rSelCount(); };
$("#rBody").addEventListener("click", e => {
  const b = e.target.closest("[data-rtune]");
  if (!b) return;
  const r = rItems.find(x => x.id === +b.dataset.rtune);
  if (!r) return;
  tool("rpt_tune", {id: r.id}).then(async d => {
    if (d.warn && confirm((EN ? `${d.warn}.\n\nThe offset is shared by the whole band. Set it in the radio menu now?` : `${d.warn}.\n\nPrzesunięcie jest wspólne dla całego pasma. Ustawić je teraz w menu radia?`)))
      { await tool("rpt_offset_set", d.offset); toast((EN ? `VFO-A → ${d.call}, offset set` : `VFO-A → ${d.call}, przesunięcie ustawione`), true); }
    else toast(`VFO-A → ${d.call} ${fmtF(d.hz)} MHz` + (d.warn ? " – " + d.warn : ""), !d.warn);
  }).catch(e => toast(e));
});
["#rShow"].forEach(id => $(id).onclick = rList);
["#rLoc", "#rKm", "#rQ"].forEach(id => $(id).addEventListener("keydown", e => { if (e.key === "Enter") rList(); }));
["#rWork", "#rMode"].forEach(id => $(id).addEventListener("change", rList));
$("#rBands").addEventListener("change", rList);
$("#rFetch").onclick = async () => {
  const b = $("#rFetch"); busy(b, true);
  const url = $("#rUrl").value.trim();
  try {
    const d = await tool("rpt_fetch", {url});
    cmd("settings_set", {settings: {rpt_url: url, locator: $("#rLoc").value.trim() || SET.locator, rpt_max_km: +$("#rKm").value || 0}});
    toast((EN ? `${d.count} repeaters downloaded` : `Pobrano ${d.count} przemienników`), true);
    rList();
  } catch (e) { toast(e); $("#rNote").textContent = e; }
  busy(b, false);
};
$("#rLoad").onclick = () => {
  const f = $("#fileIn"); f.accept = ".xml,.rxf,.csv,.gpx,.kml,.json,.txt"; f.value = "";
  f.onchange = () => {
    const x = f.files[0]; if (!x) return;
    const rd = new FileReader();
    rd.onload = async () => {
      try {
        const b64 = String(rd.result).split(",")[1] || "";
        const d = await tool("rpt_load", {b64, name: x.name});
        toast((EN ? `${d.count} repeaters loaded from ${x.name}` : `Wczytano ${d.count} przemienników z ${x.name}`), true);
        rList();
      } catch (e) { toast(e); }
    };
    rd.readAsDataURL(x);
  };
  f.click();
};
$("#rExport").onclick = async () => {
  const ids = rSelected();
  if (!ids.length) return toast((EN ? "Select repeaters" : "Zaznacz przemienniki"));
  try { download("przemienniki_chirp.csv", await tool("rpt_export", {ids, narrow: $("#rNarrow").checked}), "text/csv"); }
  catch (e) { toast(e); }
};
$("#rSend").onclick = async () => {
  const ids = rSelected();
  if (!ids.length) return toast((EN ? "Select repeaters" : "Zaznacz przemienniki"));
  const start = $("#rStart").value;
  const chs = P.channels, i = chs.indexOf(start), b = $("#rSend"), mhz = k => (k / 1000).toString().replace(".", ",") + " MHz";
  busy(b, true);
  try {
    const c = await tool("rpt_check", {ids, start});
    if (!c.count) { toast((EN ? "The selected repeaters have their input in another band – the radio cannot store such an offset" : "Wybrane przemienniki mają wejście w innym paśmie – radio nie zapisze takiego przesunięcia")); busy(b, false); return; }
    const last = chs[Math.min(chs.length - 1, i + c.count - 1)], notes = [], offsets = {};
    if (c.note) notes.push(c.note);
    if (c.cross.length) notes.push((EN ? `Skipped (input in another band): ${c.cross.join(", ")}.` : `Pominięte (wejście w innym paśmie): ${c.cross.join(", ")}.`));
    for (const x of c.bands) {
      if (x.have !== x.need) { offsets[x.key] = x.need; notes.push((EN ? `${x.key} MHz offset in the radio menu: ${x.have == null ? (EN ? "not read" : "nieodczytane") : mhz(x.have)} → ${mhz(x.need)} (shared by the whole band, also by channels already stored).` : `Przesunięcie ${x.key} MHz w menu radia: ${x.have == null ? (EN ? "not read" : "nieodczytane") : mhz(x.have)} → ${mhz(x.need)} (wspólne dla całego pasma, także dla kanałów już zapisanych).`)); }
      for (const o of x.other) notes.push((EN ? `NOTE: ${o.calls.join(", ")} needs ${mhz(o.khz)} and will not work with this setting.` : `UWAGA: ${o.calls.join(", ")} wymaga ${mhz(o.khz)} i z tym ustawieniem nie zadziała.`));
    }
    if (!confirm((EN ? `Write ${c.count} repeaters to channels ${start}–${last}?\nThe current contents of these channels will be overwritten.` : `Zapisać ${c.count} przemienników do kanałów ${start}–${last}?\nDotychczasowa zawartość tych kanałów zostanie nadpisana.`) + (notes.length ? "\n\n" + notes.join("\n") : ""))) { busy(b, false); return; }
    const d = await tool("rpt_send", {ids, start, narrow: $("#rNarrow").checked, offsets});
    const bad = d.results.filter(x => !x.ok);
    toast(bad.length ? (EN ? `Written with errors: ${bad.map(x => x.ch + " " + x.notes.join(", ")).join("; ")}` : `Zapisano z błędami: ${bad.map(x => x.ch + " " + x.notes.join(", ")).join("; ")}`) : (EN ? `✓ ${d.results.length} channels written` : `✓ Zapisano ${d.results.length} kanałów`), !bad.length);
    mLoaded = false;
  } catch (e) { toast(e); }
  busy(b, false);
};
$("#rPreview").onclick = () => openPage("mem");
