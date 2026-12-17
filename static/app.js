/* Dashboard: platform tabs, stat cards, posts table, toolbar, and the run flow. */
const PAGE_SIZE = 5;
let platform = "facebook";
const STATE = {facebook: {rows: [], base: "", ads: "", page: 1}, tiktok: {rows: [], base: "", ads: "", page: 1}};
const cur = () => STATE[platform];

/* ---------- platform tabs ---------- */
function setPlatform(name) {
  platform = name;
  const p = PLATFORMS[name];
  document.body.dataset.platform = name;
  document.querySelectorAll(".tab").forEach(t => t.classList.toggle("on", t.dataset.p === name));
  $("title").textContent = p.title;
  $("subtitle").textContent = p.sub;
  $("url").placeholder = p.placeholder;
  $("url").value = "";
  document.title = p.title;
  status("");
  setDownloads(cur().base, cur().ads);
  renderStats(); render();
}
document.querySelectorAll(".tab").forEach(t => t.onclick = () => setPlatform(t.dataset.p));

/* ---------- stat cards ---------- */
function spark(vals, color, id) {
  if (vals.length < 2) vals = [0, 0];
  const w = 200, h = 56, max = Math.max(...vals), min = Math.min(...vals), span = (max - min) || 1;
  const pts = vals.map((v, i) => [i * w / (vals.length - 1), h - 8 - ((v - min) / span) * (h - 22)]);
  let d = "M" + pts[0][0] + "," + pts[0][1];
  for (let i = 1; i < pts.length; i++) {
    const [px, py] = pts[i - 1], [x, y] = pts[i], cx = (px + x) / 2;
    d += " C" + cx + "," + py + " " + cx + "," + y + " " + x + "," + y;
  }
  return '<svg viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none"><defs><linearGradient id="' + id + '" x1="0" y1="0" x2="0" y2="1">' +
    '<stop offset="0" stop-color="' + color + '" stop-opacity=".28"/><stop offset="1" stop-color="' + color + '" stop-opacity="0"/></linearGradient></defs>' +
    '<path d="' + d + ' L' + w + ',' + h + ' L0,' + h + ' Z" fill="url(#' + id + ')"/>' +
    '<path d="' + d + '" fill="none" stroke="' + color + '" stroke-width="2.5" vector-effect="non-scaling-stroke"/></svg>';
}
function renderStats() {
  const ROWS = cur().rows, chrono = [...ROWS].reverse();
  const cum = test => { let c = 0; return chrono.map(r => (c += test(r) ? 1 : 0)); };
  const main = platform === "tiktok" ? "#fe2c55" : "#1877f2";
  const cards = [
    {cls: "blue", ico: PLATFORMS[platform].ico, value: ROWS.length, label: "Total Posts", series: cum(() => true), color: main},
    {cls: "purple", ico: "play", value: ROWS.filter(r => r.type === "Video").length, label: "Video Posts",
      series: cum(r => r.type === "Video"), color: "#7c4dff"},
    {cls: "green", ico: "image", value: ROWS.filter(r => r.type === "Photo").length, label: "Photo Posts",
      series: cum(r => r.type === "Photo"), color: "#10b981"},
    {cls: "pink", ico: "heart", value: compact(ROWS.reduce((a, r) => a + (r.likes || 0), 0)), label: "Total Likes",
      series: chrono.map(r => r.likes || 0), color: "#f43f5e"}
  ];
  $("stats").replaceChildren(...cards.map((c, i) => {
    const ico = el("div", {className: "ico"});
    if (c.ico === "f") ico.textContent = "f"; else ico.innerHTML = ICON[c.ico];
    const sp = el("div", {className: "spark"}); sp.innerHTML = spark(c.series, c.color, "g" + i);
    return el("div", {className: "stat " + c.cls},
      el("div", {className: "stat-top"}, ico,
        el("div", {className: "num"}, el("b", {textContent: c.value}), el("span", {textContent: c.label}))), sp);
  }));
}

/* ---------- table ---------- */
function filtered() {
  const q = $("q").value.toLowerCase(), type = $("ftype").value, ad = $("fad").value, sort = $("fsort").value;
  const rows = cur().rows.filter(r => (!type || r.type === type) &&
    (!ad || r.has_ad === ad) &&
    (!q || ((r.text || "") + " " + (r.author || "")).toLowerCase().includes(q)));
  return rows.sort((a, b) => sort === "no" ? a.no - b.no : (b[sort] || 0) - (a[sort] || 0));
}
function thumb(r) {
  const m = (r.media || [])[0];
  if (!m) return el("span", {className: "muted", textContent: "—"});
  const t = el("div", {className: "thumb", title: r.media.length > 1 ? r.media.length + " files — click to view all" : "Click to view"});
  const src = m.type === "video" ? m.thumb : m.url;
  if (src) t.append(el("img", {src: mediaSrc(src), referrerPolicy: "no-referrer", loading: "lazy"}));
  if (m.type === "video") t.append(el("div", {className: "pl"}, icon("play")));
  if (r.media.length > 1) t.append(el("span", {className: "more", textContent: "1/" + r.media.length}));
  t.onclick = () => openModal(r);
  return t;
}
function row(r) {
  const lines = (r.text || "").split(/\r?\n/).filter(l => l.trim());
  const content = el("div", {className: "content", title: "Click to read the full post"},
    el("div", {className: "ct", textContent: lines[0] || "(no text)"}),
    el("div", {className: "cs", textContent: lines.slice(1).join(" ")}));
  content.onclick = () => openModal(r);
  const d = r.time ? new Date(r.time) : null;
  const time = el("div", {className: "time"}, icon("clock"), el("div", {},
    el("b", {textContent: d ? d.toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}) : ""}),
    el("span", {textContent: d ? d.toLocaleDateString("en-GB", {day: "numeric", month: "short", year: "numeric"}) : ""})));
  const view = r.url ? el("a", {className: "view", href: r.url, target: "_blank", rel: "noopener"}, "View ", icon("ext"))
                     : el("span", {className: "muted", textContent: "—"});
  const td = (child, cls) => el("td", {className: cls || ""}, child);
  const ad = r.has_ad === "Yes" ? el("span", {className: "badge Yes", textContent: "Yes"})
           : r.has_ad === "No" ? el("span", {className: "badge No", textContent: "No"})
           : el("span", {className: "muted", textContent: "—"});
  return el("tr", {},
    td(String(r.no)),
    td(el("div", {className: "pg"}, el("span", {className: "av"}, icon("bars")), r.author || ""), "l"),
    td(el("span", {className: "badge " + r.type, textContent: r.type})),
    td(ad),
    td(content, "l"), td(thumb(r)),
    td(fmt(r.likes)), td(fmt(r.comments)), td(fmt(r.shares)), td(fmt(r.views)),
    td(time, "l"), td(view));
}
function render() {
  const S = cur(), rows = filtered(), total = rows.length, pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  S.page = Math.min(Math.max(S.page, 1), pages);
  const start = (S.page - 1) * PAGE_SIZE, shown = rows.slice(start, start + PAGE_SIZE);
  if (shown.length) $("body").replaceChildren(...shown.map(row));
  else $("body").replaceChildren(el("tr", {}, el("td", {colSpan: 12, className: "empty",
    textContent: S.rows.length ? "No posts match your filter." : PLATFORMS[platform].empty})));
  $("info").textContent = total ? "Showing " + (start + 1) + " – " + (start + shown.length) + " of " + total + " posts" : "Showing 0 of 0 posts";

  const nav = (label, target, disabled) => {
    const b = el("button", {disabled}); b.append(typeof label === "string" ? label : icon(label.icon));
    b.onclick = () => { S.page = target; render(); }; return b;
  };
  const from = Math.max(1, Math.min(S.page - 2, pages - 4)), to = Math.min(pages, from + 4), btns = [nav({icon: "left"}, S.page - 1, S.page <= 1)];
  for (let p = from; p <= to; p++) { const b = nav(String(p), p, false); if (p === S.page) b.className = "on"; btns.push(b); }
  btns.push(nav({icon: "right"}, S.page + 1, S.page >= pages));
  $("pager").replaceChildren(...btns);
}

/* ---------- toolbar ---------- */
function setDownloads(base, adsQuery) {
  cur().base = base;
  cur().ads = adsQuery || "";  // full query string, e.g. "ads=ID" or "ads_provider=meta&page=..."
  $("exp").disabled = $("more").disabled = !base;
  const q = cur().ads ? "?" + cur().ads : "";
  const items = [["html", "Full report with media (HTML)"], ["csv", "CSV"], ["json", "JSON"], ["zip", "Photos & videos (ZIP)"]];
  $("more-menu").replaceChildren(...items.map(([f, label]) => el("a", {href: base + "/download." + f + q, textContent: label})));
  // Two Excel flavours: the formatted report, or plain rows like the dashboard table.
  const xlsx = f => base ? base + "/download." + f + q : "#";
  $("exp-report").href = xlsx("xlsx");
  $("exp-raw").href = xlsx("xlsx-raw");
}
function downloadExcel() {
  if (!cur().base) return false;
  location.href = cur().base + "/download.xlsx" + (cur().ads ? "?" + cur().ads : "");
  return true;
}
$("exp").onclick = () => { const open = $("exp-menu").hidden; closeMenus(); $("exp-menu").hidden = !open; };
for (const [btn, menu] of [["more", "more-menu"], ["flt", "flt-menu"]])
  $(btn).onclick = () => { const open = $(menu).hidden; closeMenus(); $(menu).hidden = !open; };
function closeMenus() { $("more-menu").hidden = $("flt-menu").hidden = $("exp-menu").hidden = true; }
document.addEventListener("click", e => { if (!e.target.closest(".pop")) closeMenus(); });
["q", "ftype", "fad", "fsort"].forEach(id => $(id).addEventListener("input", () => { cur().page = 1; render(); }));

function setNavActive(id) {
  document.querySelectorAll(".nav a").forEach(item => {
    const active = item.id === id;
    item.classList.toggle("on", active);
    if (active) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  });
}
$("n-dash").onclick = () => { setNavActive("n-dash"); window.scrollTo({top: 0, behavior: "smooth"}); };
$("n-posts").onclick = () => { setNavActive("n-posts"); $("listbox").scrollIntoView({behavior: "smooth", block: "start"}); };
$("n-reports").onclick = () => {
  if (!downloadExcel()) {
    toast("Start tracking first, then click Reports to download the Excel report.");
    $("form").scrollIntoView({behavior: "smooth", block: "center"});
  }
};
/* ---------- theme: one click, bright <-> dark ---------- */
function applyTheme(name, save = true) {
  const dark = name === "dark";
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  if (save) { try { localStorage.setItem("theme", dark ? "dark" : "light"); } catch (_) { /* private mode */ } }
  const b = $("theme-toggle");
  const slot = b.querySelector("i");
  if (slot) slot.innerHTML = ICON[dark ? "sun" : "moon"];
  else b.prepend(icon(dark ? "sun" : "moon"));
  const label = dark ? "Switch to bright theme" : "Switch to dark theme";
  b.title = label;
  b.setAttribute("aria-label", label);
  b.setAttribute("aria-pressed", String(dark));
}
$("theme-toggle").onclick = () => applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
applyTheme(document.documentElement.dataset.theme, false);  // match the theme the page booted with
document.querySelectorAll(".nav a[role='button']").forEach(item => item.addEventListener("keydown", event => {
  if (event.key === "Enter" || event.key === " ") { event.preventDefault(); item.click(); }
}));

/* ---------- run flow ---------- */
async function api(path, opt) {
  const res = await fetch(path, opt), data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}
// The server owns the cap (MAX_POSTS in .env); keep the box and hint in sync.
api("/api/config").then(cfg => {
  const max = Number(cfg && cfg.max_posts) || 500;
  $("limit").max = max;
  $("limit-hint").textContent = "1–" + max;
  $("limit").title = "How many latest posts to fetch (1 – " + max + ")";
}).catch(() => {});  // leave the HTML defaults (1–500) if the call fails
function status(text, mode) { 
  const s = $("status"); s.hidden = !text; s.className = "status" + (mode === "err" ? " err" : "");
  s.replaceChildren(...(mode === "busy" ? [el("span", {className: "spin"})] : []), text || "");
}
function setBusy(on) {
  $("btn").disabled = on;
  $("checkads").disabled = on;
  document.querySelectorAll(".tab").forEach(t => t.disabled = on);  // stay on this platform until the run ends
}
const RUNNING = ["READY", "RUNNING", "TIMING-OUT", "ABORTING"];
$("form").onsubmit = async e => {
  e.preventDefault();
  const p = platform, S = STATE[p], checkAds = $("checkads").checked;
  setBusy(true); S.rows = []; S.page = 1; setDownloads(""); renderStats(); render();
  status("Starting...", "busy");
  try {
    let run = await api("/api/runs", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({platform: p, url: $("url").value, limit: $("limit").value,
        newer: $("newer").value, check_ads: checkAds})});
    let ads = run.ads || null;
    const base = "/api/runs/" + p + "/" + run.id;
    // An owned-account check finishes immediately; only an Apify ads run has an id to poll.
    while (RUNNING.includes(run.status) || (ads && ads.id && RUNNING.includes(ads.status))) {
      status("Status: " + run.status + (ads ? " · Ads: " + (ads.id ? ads.status : "own account") : "") + "...", "busy");
      await new Promise(r => setTimeout(r, 3000));
      run = await api(base);
      if (ads && ads.id) {
        const st = await api("/api/runs/facebook/" + ads.id);
        ads.status = st.status;  // keep ads.id, only refresh the status
      }
    }
    // Only a finished ads check can say Yes/No; otherwise has_ad stays "—".
    const adsQuery = ads && ads.provider
      ? "ads_provider=" + ads.provider + "&page=" + encodeURIComponent(ads.page)
      : ads && ads.status === "SUCCEEDED" ? "ads=" + ads.id : "";
    S.rows = await api(base + "/rows" + (adsQuery ? "?" + adsQuery : ""));
    let note = "";
    if (ads && ads.provider) note = " · ads via your " + (ads.provider === "meta" ? "Meta" : "TikTok") + " account";
    else if (ads) note = ads.status === "SUCCEEDED"
      ? " · " + S.rows.filter(r => r.has_ad === "Yes").length + " with active ads"
      : " · ads check failed" + (ads.error ? ": " + ads.error : "");
    status("Status: " + run.status + " (" + S.rows.length + " posts" + note + ")");
    renderStats(); render();
    if (S.rows.length) setDownloads(base, adsQuery);
  } catch (err) { status("Error: " + err.message, "err"); }
  finally { setBusy(false); }
};

setPlatform("facebook");
