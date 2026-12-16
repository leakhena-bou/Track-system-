/* Shared helpers: DOM builder, icons, number formatting, media URLs. */
const $ = id => document.getElementById(id);

const PLATFORMS = {
  facebook: {label: "Facebook", title: "Facebook Posts Tracker", ico: "f",
    sub: "Monitor and analyze your competitor's Facebook activity",
    placeholder: "https://www.facebook.com/PageName", empty: "Paste a Facebook page URL above and press Start Tracking."},
  tiktok: {label: "TikTok", title: "TikTok Posts Tracker", ico: "note",
    sub: "Monitor and analyze any TikTok account's videos",
    placeholder: "https://www.tiktok.com/@username", empty: "Paste a TikTok profile URL above and press Start Tracking."}
};

const S = p => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + p + '</svg>';
const ICON = {
  home: S('<path d="M3 11l9-8 9 8v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>'),
  list: S('<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M8 8h.01M8 12h.01M8 16h.01M12 8h5M12 12h5M12 16h5"/>'),
  chart: S('<path d="M5 21V10M12 21V3M19 21v-8"/>'),
  gear: S('<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>'),
  calendar: S('<rect x="3" y="4" width="18" height="18" rx="3"/><path d="M16 2v4M8 2v4M3 10h18"/>'),
  user: S('<circle cx="12" cy="8" r="4" fill="currentColor"/><path d="M4 21a8 8 0 0 1 16 0" fill="currentColor"/>'),
  link: S('<path d="M10 13a5 5 0 0 0 7.07 0l3-3a5 5 0 0 0-7.07-7.07l-1.5 1.5"/><path d="M14 11a5 5 0 0 0-7.07 0l-3 3a5 5 0 0 0 7.07 7.07l1.5-1.5"/>'),
  play: S('<path d="M6 4l14 8-14 8z" fill="currentColor"/>'),
  image: S('<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="9" cy="10" r="2" fill="currentColor"/><path d="M21 16l-5-5-8 8"/>'),
  heart: S('<path d="M12 21s-8-5.2-8-11a4.5 4.5 0 0 1 8-2.8A4.5 4.5 0 0 1 20 10c0 5.8-8 11-8 11z" fill="currentColor"/>'),
  download: S('<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>'),
  filter: S('<path d="M3 4h18l-7 8v6l-4 2v-8z"/>'),
  dots: S('<circle cx="5" cy="12" r="1.5" fill="currentColor"/><circle cx="12" cy="12" r="1.5" fill="currentColor"/><circle cx="19" cy="12" r="1.5" fill="currentColor"/>'),
  clock: S('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
  ext: S('<path d="M14 3h7v7M21 3l-9 9"/><path d="M19 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h5"/>'),
  left: S('<path d="M15 6l-6 6 6 6"/>'),
  right: S('<path d="M9 6l6 6-6 6"/>'),
  sun: S('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
  moon: S('<path d="M21 12.8A8.5 8.5 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>'),
  bars: S('<path d="M6 20V11M12 20V5M18 20v-6" stroke-width="3"/>')
};
function icon(name) { const i = document.createElement("i"); i.style.display = "contents"; i.innerHTML = ICON[name]; return i; }
function el(tag, props, ...kids) { const n = Object.assign(document.createElement(tag), props || {}); n.append(...kids); return n; }
ICON.note = S('<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>');
document.querySelectorAll("[data-icon]").forEach(n => { n.innerHTML = ICON[n.dataset.icon]; n.style.display = "contents"; });

const fmt = n => Number(n || 0).toLocaleString();
const compact = n => n >= 1e6 ? (n / 1e6).toFixed(1).replace(/[.]0$/, "") + "M"
                   : n >= 1e3 ? (n / 1e3).toFixed(1).replace(/[.]0$/, "") + "K" : String(n);
function toast(msg) { const t = el("div", {className: "toast", textContent: msg}); document.body.append(t); setTimeout(() => t.remove(), 2200); }

/* Photos/videos go through our server (/api/media): no hotlink blocking, and video can seek. */
const mediaSrc = (u, audio) => u ? "/api/media?u=" + encodeURIComponent(u) + (audio ? "&a=" + encodeURIComponent(audio) : "") : "";
