"use strict";
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fTime = new Intl.DateTimeFormat("de-DE", { hour: "2-digit", minute: "2-digit" });
  const fDay = new Intl.DateTimeFormat("de-DE", { weekday: "short", day: "2-digit", month: "2-digit" });
  const fDateTime = new Intl.DateTimeFormat("de-DE", { weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  const tm = (t) => fTime.format(new Date(t * 1000));
  const day = (t) => fDay.format(new Date(t * 1000));
  const nowS = () => Date.now() / 1000;
  const pxPerMin = () => (window.innerWidth < 640 ? 3 : 4.2);
  const DAY_HOURS = 30; // Tagesansicht 00:00 bis 06:00 am Folgetag (Spätprogramm)

  const S = {
    status: null, channels: [], timers: [], day: null, showAll: false,
    lastSeq: 0, events: [], evAll: false, guideFrom: 0, guideTo: 0, ppm: 4.2, sheetProg: null,
  };

  // ---------- API ----------
  async function api(path, opts = {}) {
    const o = { headers: {}, ...opts };
    if (o.body && typeof o.body !== "string") {
      o.body = JSON.stringify(o.body);
      o.headers["Content-Type"] = "application/json";
    }
    const r = await fetch(path, o);
    let data = null;
    try { data = await r.json(); } catch (_) { /* leer */ }
    if (!r.ok) throw new Error((data && data.error) || `Fehler ${r.status}`);
    return data;
  }

  let toastTimer;
  function toast(msg, err = false) {
    const t = $("#toast");
    t.textContent = msg;
    t.className = "toast" + (err ? " err" : "");
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 4200);
  }

  // ---------- Tabs ----------
  function showTab(name) {
    $$(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    $$(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + name));
    if (name === "programm") requestAnimationFrame(placeNowLine);
  }
  $$(".tab").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  $("#statusPill").addEventListener("click", () => showTab("receiver"));

  // ---------- Status ----------
  function ago(sec) {
    sec = Math.max(0, Math.round(sec));
    if (sec < 60) return `vor ${sec} s`;
    if (sec < 3600) return `vor ${Math.round(sec / 60)} min`;
    return `vor ${Math.round(sec / 3600)} h`;
  }

  async function loadStatus() {
    try {
      S.status = await api("/api/status");
    } catch (e) {
      $("#statusPill").className = "pill pill-off";
      $("#statusText").textContent = "Server nicht erreichbar";
      return;
    }
    const st = S.status;
    const dev = st.devices[0];
    const pill = $("#statusPill");
    if (st.rcu) {
      // Massgeblich fuer Aufnahmen ist die lokale Fernbedienung (UDP 8090)
      const pw = st.power && st.power.state;
      const watts = st.power && st.power.watts != null ? ` · ${Math.round(st.power.watts)} W` : "";
      pill.className = "pill " + (!st.rcu_online ? "pill-off" : pw === "standby" ? "pill-unknown" : "pill-ok");
      $("#statusText").textContent = !st.rcu_online ? "Receiver antwortet nicht"
        : pw === "an" ? `Receiver an${watts}` : pw === "standby" ? `Receiver im Standby${watts}` : "Receiver erreichbar";
    } else if (!dev) {
      pill.className = "pill pill-unknown";
      $("#statusText").textContent = "Receiver hat sich noch nicht gemeldet";
    } else if (dev.online) {
      pill.className = "pill pill-ok";
      $("#statusText").textContent = `Receiver online · ${ago(st.now - dev.last_seen)}`;
    } else {
      pill.className = "pill pill-off";
      $("#statusText").textContent = `Receiver offline · zuletzt ${ago(st.now - dev.last_seen)}`;
    }
    renderDevInfo();
  }

  function renderDevInfo() {
    const st = S.status;
    if (!st) return;
    const dev = st.devices[0];
    const pwr = st.power || {};
    const rows = [["Fernbedienung (UDP 8090)", st.rcu ? (st.rcu_online ? "erreichbar" : "antwortet nicht") : "nicht eingerichtet"],
      ["Ein/Aus (Smart Plug)", pwr.state ? `${pwr.state === "an" ? "an" : "Standby"} · ${pwr.watts} W` : (pwr.error || "nicht eingerichtet")]];
    if (dev) rows.push(
      ["Cloud-Leitung (device.yaws)", dev.online ? "online" : "offline"],
      ["Letzte Abfrage", `${fDateTime.format(new Date(dev.last_seen * 1000))} (${ago(st.now - dev.last_seen)})`],
      ["Abfragen seit Start", dev.polls],
    );
    else rows.push(["Cloud-Leitung (device.yaws)", "nicht auf diesem Server (für Aufnahmen nicht nötig)"]);
    rows.push(["Server läuft seit", fDateTime.format(new Date(st.started * 1000))]);
    $("#devInfo").innerHTML = rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");

    const e = st.epg;
    const er = [
      ["Sender", e.channels],
      ["Sendungen", e.programmes],
      ["Zeitraum", e.from ? `${day(e.from)} – ${day(e.to)}` : "–"],
      ["Geladen", e.loaded_at ? fDateTime.format(new Date(e.loaded_at * 1000)) : "noch nicht"],
    ];
    if (e.error) er.push(["Letzter Fehler", e.error]);
    $("#epgInfo").innerHTML = er.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
  }

  $("#slotImport").addEventListener("click", async () => {
    if (!confirm("Programmplätze und Senderreihenfolge vom Receiver übernehmen?")) return;
    try {
      const r = await api("/api/slots/import", { method: "POST", body: { favorites: true } });
      await loadChannels(); await reloadGuideKeepTime();
      toast(`${r.matched} Sender übernommen, ${r.missing} ohne Programmdaten`);
    } catch (e) { toast(e.message, true); }
  });

  $("#epgRefresh").addEventListener("click", async () => {
    try { await api("/api/epg/refresh", { method: "POST" }); toast("Programmdaten werden neu geladen …"); }
    catch (e) { toast(e.message, true); }
  });

  // ---------- Programm ----------
  function midnight(t) { const d = new Date(t * 1000); d.setHours(0, 0, 0, 0); return d.getTime() / 1000; }
  function addDays(t, n) { const d = new Date(t * 1000); d.setDate(d.getDate() + n); return d.getTime() / 1000; }

  function renderDays() {
    const e = S.status && S.status.epg;
    const today = midnight(nowS());
    const last = e && e.to ? midnight(e.to - 1) : addDays(today, 4);
    const days = [];
    for (let d = today; d <= last && days.length < 8; d = addDays(d, 1)) days.push(d);
    if (S.day === null || !days.includes(S.day)) S.day = today;
    const labelOf = (d, i) => (i === 0 ? "Heute" : i === 1 ? "Morgen" : day(d));
    $("#days").innerHTML = days.map((d, i) =>
      `<button class="chip${d === S.day ? " active" : ""}" data-day="${d}" type="button">${esc(labelOf(d, i))}</button>`).join("");
    $("#mDay").innerHTML = days.map((d, i) =>
      `<option value="${d}"${d === S.day ? " selected" : ""}>${esc(labelOf(d, i))}</option>`).join("");
    renderTimeOptions();
  }

  // ---------- Handy: kompakte Liste (nur senkrecht scrollen) ----------
  const isMobile = () => window.matchMedia("(max-width: 640px)").matches;
  const M_TIMES = ["06:00", "12:00", "16:00", "18:00", "20:15", "22:00", "23:30"];
  function renderTimeOptions() {
    const today = S.day === midnight(nowS());
    const opts = (today ? [["now", "Jetzt"]] : []).concat(M_TIMES.map((t) => [t, t + " Uhr"]));
    if (!S.mTime || (S.mTime === "now" && !today)) S.mTime = today ? "now" : "20:15";
    $("#mTime").innerHTML = opts.map(([v, l]) => `<option value="${v}"${v === S.mTime ? " selected" : ""}>${l}</option>`).join("");
  }
  function mobileTime() {
    if (S.mTime === "now") return nowS();
    const [h, m] = S.mTime.split(":").map(Number);
    const d = new Date(S.day * 1000); d.setHours(h, m, 0, 0);
    return d.getTime() / 1000;
  }
  $("#mDay").addEventListener("change", (e) => { S.day = Number(e.target.value); S.mTime = null; renderDays(); loadGuide(); });
  $("#mTime").addEventListener("change", (e) => { S.mTime = e.target.value; loadGuide(); });

  async function loadMobileList() {
    const box = $("#mList");
    const chans = visibleChannels();
    if (!chans.length) { box.innerHTML = `<p class="empty">Programmdaten werden geladen …</p>`; return; }
    const t = Math.floor(mobileTime());
    let data;
    try { data = await api(`/api/epg?from=${t}&to=${t + 6 * 3600}&ch=` + encodeURIComponent(chans.map((c) => c.id).join(","))); }
    catch (e) { toast(e.message, true); return; }
    const rec = recordedSet();
    const now = nowS();
    const progLine = (c, p, isCur) => {
      if (!p) return "";
      const live = p.start <= now && p.stop > now;
      const pct = live ? Math.round(((now - p.start) / (p.stop - p.start)) * 100) : 0;
      const isRec = rec.has(timerKey(c.id, p.start));
      return `<button type="button" class="mp${isCur ? " cur" : " nxt"}${isRec ? " rec" : ""}" data-ch="${esc(c.id)}" data-start="${p.start}">` +
        `<span class="mt">${tm(p.start)}</span><span class="mn">${isRec ? '<i class="mrec">●</i> ' : ""}${esc(p.title)}</span>` +
        (isCur && live ? `<span class="mbar-prog"><span style="width:${pct}%"></span></span>` : "") + `</button>`;
    };
    box.innerHTML = chans.map((c) => {
      const progs = data[c.id] || [];
      const i = progs.findIndex((p) => p.stop > t);
      const cur = i >= 0 ? progs[i] : null;
      const nxt = i >= 0 ? progs[i + 1] : null;
      return `<div class="mrow"><div class="mch"><span class="mname">${esc(c.name)}</span>` +
        `<button type="button" class="slot${c.slot ? "" : " missing"}" data-slot="${esc(c.id)}">${c.slot || "Platz?"}</button></div>` +
        `<div class="mprogs">${progLine(c, cur, true)}${progLine(c, nxt, false) || ""}</div></div>`;
    }).join("");
  }
  $("#mList").addEventListener("click", (ev) => {
    const sl = ev.target.closest("[data-slot]");
    if (sl) { editSlot(sl.dataset.slot); return; }
    const p = ev.target.closest(".mp");
    if (p) openProgramme(p.dataset.ch, Number(p.dataset.start));
  });
  $("#days").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-day]");
    if (!b) return;
    S.day = Number(b.dataset.day);
    renderDays();
    loadGuide(S.day === midnight(nowS()) ? "now" : "prime");
  });

  function visibleChannels() {
    const favs = S.channels.filter((c) => c.fav).sort((a, b) => a.fav_pos - b.fav_pos);
    if (S.showAll || favs.length === 0) return favs.concat(S.channels.filter((c) => !c.fav));
    return favs;
  }

  function timerKey(ch, start) { return ch + "|" + start; }
  function recordedSet() { return new Set(S.timers.map((t) => timerKey(t.channel_id, t.start))); }

  async function loadGuide(scrollTo) {
    const chans = visibleChannels();
    const from = S.day, to = S.day + DAY_HOURS * 3600;
    S.guideFrom = from;
    S.guideTo = to;
    if (!chans.length) {
      $("#guide").innerHTML = "";
      const em = $("#guideEmpty");
      em.hidden = false;
      em.textContent = S.status && S.status.epg.error
        ? `Noch keine Programmdaten: ${S.status.epg.error}`
        : "Programmdaten werden geladen …";
      return;
    }
    $("#guideEmpty").hidden = true;
    const q = S.showAll ? "" : "&ch=" + encodeURIComponent(chans.map((c) => c.id).join(","));
    let data;
    try { data = await api(`/api/epg?from=${from}&to=${to}${q}`); }
    catch (e) { toast(e.message, true); return; }
    renderGuide(chans, data, from, to);
    if (scrollTo) scrollGuide(scrollTo);
  }

  function renderGuide(chans, data, from, to) {
    const ppm = pxPerMin();
    S.ppm = ppm;
    const width = Math.round(((to - from) / 60) * ppm);
    const now = nowS();
    const rec = recordedSet();
    let ticks = "";
    for (let t = from; t < to; t += 1800) {
      ticks += `<div class="g-tick" style="left:${Math.round(((t - from) / 60) * ppm)}px">${tm(t)}</div>`;
    }
    let html = `<div class="g-head"><div class="g-corner"></div><div class="g-times" style="width:${width}px">${ticks}</div></div>`;
    for (const c of chans) {
      const progs = data[c.id] || [];
      let lane = "";
      for (const p of progs) {
        const a = Math.max(p.start, from), b = Math.min(p.stop, to);
        const left = Math.round(((a - from) / 60) * ppm);
        const w = Math.max(2, Math.round(((b - a) / 60) * ppm) - 2);
        const cls = ["prog"];
        let style = `left:${left}px;width:${w}px`;
        if (p.stop <= now) cls.push("past");
        else if (p.start <= now) { cls.push("live"); style += `;--done:${Math.round(((now - p.start) / (p.stop - p.start)) * 100)}%`; }
        if (rec.has(timerKey(c.id, p.start))) cls.push("rec");
        const meta = `${tm(p.start)}–${tm(p.stop)}${p.sub ? " · " + p.sub : ""}`;
        lane += `<button type="button" class="${cls.join(" ")}" style="${style}" data-ch="${esc(c.id)}" data-start="${p.start}" title="${esc(p.title + " · " + meta)}">` +
          (w > 30 ? `<span class="t">${esc(p.title)}</span><span class="m">${esc(meta)}</span>` : "") + `</button>`;
      }
      html += `<div class="g-row"><div class="g-ch"><span class="name" title="${esc(c.name)}">${esc(c.name)}</span>` +
        `<button type="button" class="slot${c.slot ? "" : " missing"}" data-slot="${esc(c.id)}" title="Programmplatz am Receiver">${c.slot ? c.slot : "Platz?"}</button>` +
        `<button type="button" class="star${c.fav ? " on" : ""}" data-fav="${esc(c.id)}" aria-label="Favorit">${c.fav ? "★" : "☆"}</button></div>` +
        `<div class="g-lane" style="width:${width}px">${lane}</div></div>`;
    }
    html += `<div class="now-line" id="nowLine" hidden></div>`;
    const g = $("#guide");
    g.style.width = `calc(var(--ch-w) + ${width}px)`;
    g.innerHTML = html;
    placeNowLine();
  }

  function chWidth() {
    const c = $(".g-ch");
    return c ? c.getBoundingClientRect().width : 132;
  }

  function placeNowLine() {
    const line = $("#nowLine");
    if (!line) return;
    const now = nowS();
    if (now < S.guideFrom || now >= S.guideTo) { line.hidden = true; return; }
    line.hidden = false;
    line.style.left = `${chWidth() + ((now - S.guideFrom) / 60) * S.ppm}px`;
  }

  function scrollGuide(where) {
    const wrap = $("#guideWrap");
    let t;
    if (where === "now") t = nowS();
    else { const d = new Date(S.day * 1000); d.setHours(20, 15, 0, 0); t = d.getTime() / 1000; }
    const x = ((t - S.guideFrom) / 60) * S.ppm;
    wrap.scrollLeft = Math.max(0, x - 40 * S.ppm);
  }

  $("#jumpNow").addEventListener("click", () => {
    const today = midnight(nowS());
    if (S.day !== today) { S.day = today; renderDays(); loadGuide("now"); } else scrollGuide("now");
  });
  $("#jumpPrime").addEventListener("click", () => scrollGuide("prime"));
  $("#allChannels").addEventListener("change", (e) => { S.showAll = e.target.checked; reloadGuideKeepTime(); });

  // Mausrad/Trackpad ueber dem Raster: immer nur EINE Richtung. Senkrecht -> Raster bzw. Seite
  // nach unten, waagerecht -> durch die Zeit. (Vorher kam senkrecht in der Mitte nichts an.)
  $("#guideWrap").addEventListener("wheel", (e) => {
    if (e.ctrlKey) return;  // Zoom-Geste nicht anfassen
    const w = e.currentTarget;
    e.preventDefault();
    if (Math.abs(e.deltaY) >= Math.abs(e.deltaX)) {
      const before = w.scrollTop;
      w.scrollTop += e.deltaY;
      if (w.scrollTop === before) window.scrollBy(0, e.deltaY);
    } else {
      w.scrollLeft += e.deltaX;
    }
  }, { passive: false });

  $("#guide").addEventListener("click", async (ev) => {
    const star = ev.target.closest("[data-fav]");
    if (star) { toggleFav(star.dataset.fav); return; }
    const sl = ev.target.closest("[data-slot]");
    if (sl) { editSlot(sl.dataset.slot); return; }
    const p = ev.target.closest(".prog");
    if (p) openProgramme(p.dataset.ch, Number(p.dataset.start));
  });

  async function reloadGuideKeepTime() {
    const wrap = $("#guideWrap");
    const t = S.guideFrom + (wrap.scrollLeft / S.ppm) * 60;
    const day0 = S.day;
    await loadGuide();
    if (S.day === day0) wrap.scrollLeft = ((t - S.guideFrom) / 60) * S.ppm;
  }

  async function editSlot(id) {
    const c = S.channels.find((x) => x.id === id);
    const v = prompt(`Programmplatz von „${c ? c.name : id}“ auf deinem Receiver (leer = entfernen):`, c && c.slot ? c.slot : "");
    if (v === null) return;
    try {
      await api("/api/slots", { method: "PUT", body: { channel_id: id, number: v.trim() || null } });
      await loadChannels();
      await reloadGuideKeepTime();
      toast(v.trim() ? `Programmplatz ${v.trim()} gespeichert` : "Programmplatz entfernt");
    } catch (e) { toast(e.message, true); }
  }

  async function toggleFav(id) {
    const favs = S.channels.filter((c) => c.fav).sort((a, b) => a.fav_pos - b.fav_pos).map((c) => c.id);
    const i = favs.indexOf(id);
    if (i >= 0) favs.splice(i, 1); else favs.push(id);
    try {
      await api("/api/favorites", { method: "PUT", body: { ids: favs } });
      await loadChannels();
      await reloadGuideKeepTime();
      toast(i >= 0 ? "Aus Favoriten entfernt" : "Zu Favoriten hinzugefügt");
    } catch (e) { toast(e.message, true); }
  }

  // ---------- Suche ----------
  let searchTimer;
  $("#searchInput").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    const q = e.target.value.trim();
    if (q.length < 2) { $("#searchResults").hidden = true; return; }
    searchTimer = setTimeout(async () => {
      try {
        const hits = await api("/api/search?q=" + encodeURIComponent(q));
        const box = $("#searchResults");
        box.hidden = false;
        box.innerHTML = hits.length ? hits.map((h) =>
          `<div class="sr-item" data-ch="${esc(h.ch)}" data-start="${h.start}" role="button" tabindex="0">` +
          `<div class="sr-when">${esc(day(h.start))} ${tm(h.start)}</div>` +
          `<div class="sr-what"><b>${esc(h.title)}</b><span>${esc(h.ch_name)}${h.sub ? " · " + esc(h.sub) : ""}</span></div></div>`).join("")
          : `<p class="empty">Nichts gefunden.</p>`;
      } catch (err) { toast(err.message, true); }
    }, 250);
  });
  $("#searchResults").addEventListener("click", (ev) => {
    const it = ev.target.closest(".sr-item");
    if (it) openProgramme(it.dataset.ch, Number(it.dataset.start));
  });

  // ---------- Detail ----------
  async function openProgramme(ch, start) {
    let p;
    try { p = await api(`/api/programme?ch=${encodeURIComponent(ch)}&start=${start}`); }
    catch (e) { toast(e.message, true); return; }
    S.sheetProg = p;
    $("#dMeta").textContent = `${p.ch_name} · ${day(p.start)} ${tm(p.start)}–${tm(p.stop)} · ${Math.round((p.stop - p.start) / 60)} min${p.cat ? " · " + p.cat : ""}`;
    $("#dTitle").textContent = p.title;
    $("#dSub").textContent = p.sub || "";
    $("#dSub").hidden = !p.sub;
    $("#dDesc").textContent = p.desc || "Keine Beschreibung.";
    const img = $("#dIcon");
    if (p.icon && /^https?:\/\//.test(p.icon)) {
      img.hidden = false;
      img.src = p.icon.replace(/^http:/, "https:");
      img.onerror = () => { img.hidden = true; };
    } else img.hidden = true;
    const planned = S.timers.find((t) => timerKey(t.channel_id, t.start) === timerKey(p.ch, p.start));
    const active = planned && ["lokal", "gesendet", "bestaetigt"].includes(planned.state);
    S.sheetTimer = active ? planned : null;
    const over = p.stop <= nowS();
    const btn = $("#dRecord");
    btn.disabled = (planned && !active) || (!planned && over);
    btn.classList.toggle("danger", !!active);
    btn.classList.toggle("primary", !active);
    btn.lastChild.textContent = active ? "Planung löschen"
      : planned ? (planned.state === "aufnahme" ? "Nimmt gerade auf" : "Bereits geplant")
      : over ? "Schon gelaufen" : "Aufnehmen";
    const chan = S.channels.find((x) => x.id === p.ch);
    const hint = $("#dRecHint");
    if (planned) {
      hint.className = "hint";
      hint.textContent = [`Geplant mit ${planned.pre} min Vorlauf / ${planned.post} min Nachlauf.`].concat(chainText(planned)).join(" ");
    } else if (chan && chan.slot) {
      hint.className = "hint";
      hint.textContent = p.start <= nowS()
        ? `Läuft gerade – der Server schaltet sofort auf Platz ${chan.slot} und drückt Aufnahme.`
        : `Der Server schaltet zur Startzeit auf Platz ${chan.slot} und drückt Aufnahme, am Ende Stopp.`;
    } else {
      hint.className = "hint warn";
      hint.textContent = `Für ${p.ch_name} ist noch kein Programmplatz eingetragen – ohne ihn kann die Aufnahme nicht starten. (Im Programm auf „Platz?“ neben dem Sender tippen.)`;
    }
    $("#sheet").hidden = false;
    btn.focus();
  }
  function closeSheet() { $("#sheet").hidden = true; S.sheetProg = null; S.sheetTimer = null; }
  $$("[data-close]").forEach((b) => b.addEventListener("click", closeSheet));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#sheet").hidden) closeSheet(); });

  $("#dRecord").addEventListener("click", async () => {
    const p = S.sheetProg;
    if (!p) return;
    if (S.sheetTimer) {
      const t = S.sheetTimer;
      try { await api("/api/timers/" + t.id, { method: "DELETE" }); closeSheet(); await afterTimerChange(); toast(`Planung „${t.title}“ gelöscht`); }
      catch (e) { toast(e.message, true); }
      return;
    }
    try {
      const t = await api("/api/timers", { method: "POST", body: { programme: { ch: p.ch, start: p.start }, pre: Number($("#dPre").value), post: Number($("#dPost").value) } });
      closeSheet();
      await afterTimerChange();
      toast(t.conflicts && t.conflicts.length ? `„${t.title}“ geplant – Vor-/Nachlauf überschneiden sich, wird ohne Lücke übergeben` : `„${t.title}“ geplant`);
    } catch (e) { toast(e.message, true); }
  });

  // ---------- Aufnahmen ----------
  const STATE_LABEL = { lokal: "geplant", gesendet: "an Receiver gesendet", bestaetigt: "vom Receiver bestätigt", fehler: "Fehler",
    aufnahme: "nimmt auf", beendet: "aufgenommen", verpasst: "verpasst" };
  const PHASE_LABEL = { geplant: "", laeuft: "läuft gerade", vorbei: "vorbei" };

  async function loadTimers() {
    S.timers = await api("/api/timers");
    const upcoming = S.timers.filter((t) => t.phase !== "vorbei");
    const past = S.timers.filter((t) => t.phase === "vorbei").reverse();
    const c = $("#timerCount");
    c.hidden = upcoming.length === 0;
    c.textContent = upcoming.length;
    $("#timerList").innerHTML = upcoming.length ? upcoming.map(timerRow).join("") : `<p class="muted">Noch keine Aufnahmen geplant. Im Programm auf eine Sendung tippen → „Aufnehmen“.</p>`;
    $("#pastList").innerHTML = past.length ? `<p class="muted" style="margin-top:6px">Vergangene Planungen:</p>` + past.slice(0, 20).map(timerRow).join("") : "";
  }

  function slotOf(cid) { const c = S.channels.find((x) => x.id === cid); return c && c.slot; }

  function timerRow(t) {
    const a = t.start - t.pre * 60, b = t.stop + t.post * 60;
    const pad = t.pre || t.post ? `<small>inkl. ${t.pre} min vor / ${t.post} min nach</small>` : "";
    const ph = PHASE_LABEL[t.phase] && t.state !== "aufnahme" && t.state !== "beendet" ? `<span class="badge b-${t.phase}">${PHASE_LABEL[t.phase]}</span> ` : "";
    return `<div class="t-item"><div class="t-when">${esc(day(t.start))} ${tm(a)}–${tm(b)}${pad}</div>` +
      `<div class="t-what"><b>${esc(t.title)}</b><span>${esc(t.channel_name)}${slotOf(t.channel_id) ? " · Platz " + slotOf(t.channel_id) : " · <em>kein Programmplatz</em>"}</span>` +
      (t.note && (t.state === "fehler" || t.state === "verpasst") ? `<span class="t-note">${esc(t.note)}</span>` : "") +
      chainText(t).map((x) => `<span class="t-chain">${esc(x)}</span>`).join("") + `</div>` +
      `<div>${ph}<span class="badge b-${esc(t.state)}">${esc(STATE_LABEL[t.state] || t.state)}</span></div>` +
      `<button class="btn small" type="button" data-del="${esc(t.id)}" aria-label="Löschen">Löschen</button></div>`;
  }

  // Uebergaenge zwischen Aufnahmen (vom Server berechnet, siehe scheduler.annotate_chain)
  function chainText(t) {
    const out = [];
    const p = t.chain_prev, n = t.chain_next;
    if (p) out.push(p.mode === "durch"
      ? `↑ Kein Start: Die Aufnahme von „${p.title}“ läuft einfach weiter.`
      : `↑ Startet direkt nach „${p.title}“ (dort wird der Nachlauf gekürzt und umgeschaltet).`);
    else if (t.chained_from && t.state === "aufnahme") out.push("↑ Kein Start: läuft von der vorigen Aufnahme ohne Stopp weiter.");
    if (n) out.push(n.mode === "durch"
      ? `↓ Kein Stopp: Die Aufnahme läuft weiter in „${n.title}“ (eine Datei).`
      : `↓ Am Ende sofort Umschalten auf „${n.title}“ (Nachlauf wird gekürzt).`);
    else if (t.handed_to && t.state === "beendet") out.push("↓ " + (t.note || "lief ohne Stopp weiter in die nächste Aufnahme"));
    return out;
  }

  async function afterTimerChange() {
    await loadTimers();
    await reloadGuideKeepTime();
  }

  document.addEventListener("click", async (ev) => {
    const b = ev.target.closest("[data-del]");
    if (!b) return;
    if (!confirm("Diese Aufnahme löschen?")) return;
    try { await api("/api/timers/" + b.dataset.del, { method: "DELETE" }); await afterTimerChange(); toast("Aufnahme gelöscht"); }
    catch (e) { toast(e.message, true); }
  });

  function fillManualForm() {
    const sel = $("#mChannel");
    const cur = sel.value;
    const favs = S.channels.filter((c) => c.fav).sort((a, b) => a.fav_pos - b.fav_pos);
    const rest = S.channels.filter((c) => !c.fav);
    const opt = (c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`;
    sel.innerHTML = (favs.length ? `<optgroup label="Favoriten">${favs.map(opt).join("")}</optgroup>` : "") +
      `<optgroup label="Alle Sender">${rest.map(opt).join("")}</optgroup>`;
    if (cur) sel.value = cur;
    if (!$("#mDate").value) {
      const d = new Date(); d.setMinutes(0, 0, 0); d.setHours(d.getHours() + 1);
      const p2 = (n) => String(n).padStart(2, "0");
      $("#mDate").value = `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
      $("#mFrom").value = `${p2(d.getHours())}:00`;
      const e = new Date(d.getTime() + 3600e3);
      $("#mTo").value = `${p2(e.getHours())}:00`;
    }
    manualHint();
  }

  function manualRange() {
    const [y, mo, d] = $("#mDate").value.split("-").map(Number);
    const [fh, fm] = $("#mFrom").value.split(":").map(Number);
    const [th, tmn] = $("#mTo").value.split(":").map(Number);
    if ([y, mo, d, fh, fm, th, tmn].some((n) => Number.isNaN(n))) return null;
    const a = new Date(y, mo - 1, d, fh, fm).getTime() / 1000;
    let b = new Date(y, mo - 1, d, th, tmn).getTime() / 1000;
    if (b <= a) b += 86400; // ueber Mitternacht
    return [a, b];
  }

  function manualHint() {
    const r = manualRange();
    const h = $("#mHint");
    if (!r) { h.textContent = ""; return; }
    const mins = Math.round((r[1] - r[0]) / 60);
    h.className = "hint";
    let txt = `Dauer: ${Math.floor(mins / 60)} h ${mins % 60} min` + (new Date(r[1] * 1000).getDate() !== new Date(r[0] * 1000).getDate() ? " (endet am Folgetag)" : "");
    const cur = S.channels.length && $("#mChannel").value;
    if (cur) {
      // Was laeuft da gerade? (nur Hinweis)
      api(`/api/epg?from=${r[0]}&to=${r[0] + 60}&ch=${encodeURIComponent(cur)}`).then((d) => {
        const p = (d[cur] || [])[0];
        if (p && manualRange() && manualRange()[0] === r[0]) h.textContent = txt + ` · läuft dann: ${p.title}`;
      }).catch(() => {});
    }
    h.textContent = txt;
  }
  ["#mDate", "#mFrom", "#mTo", "#mChannel"].forEach((s) => $(s).addEventListener("change", manualHint));

  $("#manualForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const r = manualRange();
    if (!r) { toast("Datum und Uhrzeit prüfen", true); return; }
    try {
      const t = await api("/api/timers", { method: "POST", body: { channel_id: $("#mChannel").value, start: r[0], stop: r[1], title: $("#mTitle").value } });
      $("#mTitle").value = "";
      await afterTimerChange();
      toast(`„${t.title}“ geplant`);
    } catch (e) { toast(e.message, true); }
  });

  // ---------- Fertige Aufnahmen (DLNA-Medienserver des Receivers) ----------
  function fmtSize(b) { return b == null ? "" : b > 1e9 ? (b / 1e9).toFixed(1) + " GB" : Math.round(b / 1e6) + " MB"; }
  function fmtDur(d) {
    if (!d) return "";
    const m = d.match(/^(\d+):(\d+):(\d+)/);
    return m ? `${+m[1] ? +m[1] + " h " : ""}${+m[2]} min` : d;
  }
  function fmtDate(d) {
    if (!d) return "";
    const m = d.match(/^(\d{4})-(\d{2})-(\d{2})$/);  // Receiver liefert nur das Datum
    if (m) return fDay.format(new Date(+m[1], +m[2] - 1, +m[3]));
    const t = Date.parse(d);
    return Number.isNaN(t) ? d : fDateTime.format(new Date(t));
  }
  async function loadRecordings(force) {
    const box = $("#recList");
    let r;
    try { r = await api("/api/recordings" + (force ? "?force=1" : "")); }
    catch (e) { box.innerHTML = `<p class="muted">${esc(e.message)}</p>`; return; }
    if (r.error) { box.innerHTML = `<p class="muted">Receiver-Medienserver nicht erreichbar: ${esc(r.error)}</p>`; return; }
    if (!r.items.length) {
      box.innerHTML = `<p class="muted">Der Receiver gibt keine Aufnahmen frei. Am Receiver im Menü die Netzwerk-/DLNA-Freigabe der Festplatte einschalten, dann „Neu laden“.</p>`;
      return;
    }
    box.innerHTML = `<p class="muted">${r.items.length} Aufnahmen auf der Festplatte</p>` + r.items.map((it) =>
      `<div class="t-item"><div class="t-when">${esc(fmtDate(it.date))}<small>${esc(fmtDur(it.duration))}${it.size ? " · " + fmtSize(it.size) : ""}</small></div>` +
      `<div class="t-what"><b>${esc(it.title)}</b><span>${it.nr ? "Nr. " + esc(it.nr) : ""}${it.channel ? " · " + esc(it.channel) : ""}</span></div>` +
      (it.url ? `<a class="btn small" href="${esc(it.url)}" target="_blank" rel="noopener">Datei</a>` : "") + `</div>`).join("");
    filterRecordings();
  }
  function filterRecordings() {
    const q = ($("#recFilter").value || "").trim().toLowerCase();
    $$("#recList .t-item").forEach((el) => { el.hidden = !!q && !el.textContent.toLowerCase().includes(q); });
  }
  $("#recFilter").addEventListener("input", filterRecordings);
  $("#recReload").addEventListener("click", () => loadRecordings(true));
  $$(".tab").forEach((b) => b.addEventListener("click", () => { if (b.dataset.tab === "aufnahmen") loadRecordings(false); }));

  // ---------- Fernbedienung ----------
  async function pressKey(key, btn) {
    if (btn) { btn.classList.add("pressed"); setTimeout(() => btn.classList.remove("pressed"), 200); }
    try { await api("/api/rcu/press", { method: "POST", body: { key } }); }
    catch (e) { toast(e.message, true); }
  }
  $$(".key[data-key]").forEach((b) => b.addEventListener("click", () => {
    const k = b.dataset.key;
    if ((k === "POWER" || k === "REC" || k === "STOP") && !confirm(`Taste „${b.textContent.trim()}“ wirklich drücken?`)) return;
    pressKey(k, b);
  }));
  $$(".key[data-macro]").forEach((b) => b.addEventListener("click", async () => {
    b.classList.add("pressed");
    try { await api("/api/rcu/macro", { method: "POST", body: { name: b.dataset.macro } }); toast(`${b.textContent.trim()} – gesendet`); }
    catch (e) { toast(e.message, true); }
    finally { b.classList.remove("pressed"); }
  }));
  $("#slotJump").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const n = $("#slotJumpNr").value;
    if (!n) return;
    try { await api("/api/rcu/channel", { method: "POST", body: { number: n } }); toast(`Auf Platz ${n} geschaltet`); }
    catch (e) { toast(e.message, true); }
  });
  async function loadRcuState() {
    try {
      const r = await api("/api/rcu");
      const m = r.info && r.info.match(/name="([^"]*)"/);
      $("#rcuState").textContent = r.info ? `verbunden mit ${m ? m[1] : "Receiver"}` : "Receiver antwortet nicht";
    } catch (_) { $("#rcuState").textContent = ""; }
  }
  $$(".tab").forEach((b) => b.addEventListener("click", () => { if (b.dataset.tab === "receiver") loadRcuState(); }));

  // ---------- Ereignisse ----------
  const QUIET = new Set(["server", "epg", "verbindung"]);
  async function loadEvents() {
    let evs;
    try { evs = await api("/api/events?since=" + S.lastSeq); } catch (_) { return; }
    if (!evs.length) return;
    S.lastSeq = evs[evs.length - 1].seq;
    S.events = S.events.concat(evs).slice(-400);
    renderEvents();
  }
  function renderEvents() {
    const list = S.events.filter((e) => S.evAll || !QUIET.has(e.kind)).slice().reverse();
    $("#events").innerHTML = list.length ? list.map((e) => {
      let extra = "";
      const d = e.data || {};
      const raw = d.body || d.payload;
      if (raw) extra = `<pre>${esc(raw)}</pre>`;
      else if (e.kind === "unbekannt" && d.headers) extra = `<pre>${esc(JSON.stringify({ query: d.query, headers: d.headers }, null, 1))}</pre>`;
      return `<li><time>${tm(e.t)}</time><span class="k k-${esc(e.kind)}">${esc(e.kind)}</span><div>${esc(e.msg)}${extra}</div></li>`;
    }).join("") : `<li><span></span><span></span><div class="muted">Noch keine Ereignisse.</div></li>`;
  }
  $("#evAll").addEventListener("change", (e) => { S.evAll = e.target.checked; renderEvents(); });

  $("#rawForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const payload = $("#rawPayload").value;
    if (!payload.trim()) { toast("Erst einen Text eingeben", true); return; }
    if (!confirm("Diesen Text wirklich an den Receiver schicken?")) return;
    try {
      const r = await api("/api/receiver/send", { method: "POST", body: { payload, content_type: $("#rawType").value } });
      toast(`In Warteschlange (${r.queued}). Der Receiver holt ihn bei der nächsten Abfrage ab.`);
      loadEvents();
    } catch (e) { toast(e.message, true); }
  });

  // ---------- Start ----------
  async function loadChannels() {
    S.channels = await api("/api/channels");
    fillManualForm();
  }

  async function init() {
    await loadStatus();
    renderDays();
    try { await loadChannels(); await loadTimers(); } catch (e) { toast(e.message, true); }
    await loadGuide("now");
    loadEvents();
    setInterval(loadStatus, 5000);
    setInterval(() => loadTimers().catch(() => {}), 15000);
    setInterval(loadEvents, 3000);
    setInterval(placeNowLine, 30000);
    // Programmdaten kamen erst nach dem Start an? Dann nachladen.
    setInterval(async () => {
      if (!S.channels.length && S.status && S.status.epg.channels) {
        await loadChannels(); renderDays(); loadGuide("now");
      }
    }, 5000);
    let rs;
    let lastW = window.innerWidth;
    window.addEventListener("resize", () => {
      if (window.innerWidth === lastW) return;  // iOS: Adressleiste ein/aus aendert nur die Hoehe
      lastW = window.innerWidth;
      clearTimeout(rs); rs = setTimeout(reloadGuideKeepTime, 200);
    });
    // Handy-Liste "Jetzt" jede Minute auffrischen
  }
  init();
})();
