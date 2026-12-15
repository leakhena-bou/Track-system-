/* Post viewer: photo/video gallery on the left, details on the right. */
let M = {row: null, i: 0};

function stopVideos(root) {
  root.querySelectorAll("video").forEach(v => { v.pause(); v.removeAttribute("src"); v.load(); });
}

function openModal(r, start = 0) {
  M = {row: r, i: start};
  drawModal();
  $("modal").hidden = false;
}

function closeModal() {
  stopVideos($("mbox"));
  $("modal").hidden = true;
  $("mbox").replaceChildren();
}

function step(d) {
  const n = (M.row.media || []).length;
  if (n > 1) { M.i = (M.i + d + n) % n; drawStage(); }
}

function drawModal() {
  const r = M.row, p = PLATFORMS[r.platform] || PLATFORMS.facebook, media = r.media || [];
  const box = $("mbox");
  box.className = "modal" + (media.length ? "" : " nomedia");

  const close = el("button", {className: "x", textContent: "×", title: "Close", onclick: closeModal});
  const when = r.time ? new Date(r.time).toLocaleString([], {dateStyle: "medium", timeStyle: "short"}) : "";
  const chips = [["likes", "Likes"], ["comments", "Comments"], ["shares", "Shares"], ["views", "Views"]]
    .map(([k, label]) => el("div", {className: "chip"}, el("b", {textContent: fmt(r[k])}), el("span", {textContent: label})));

  const info = el("div", {className: "info"},
    el("h3", {textContent: "#" + r.no + " · " + (r.author || "")}),
    el("div", {className: "sub2"}, el("span", {className: "plat " + r.platform, textContent: p.label}),
      el("span", {className: "badge " + r.type, textContent: r.type}), when),
    el("div", {className: "chips"}, ...chips),
    el("div", {className: "full", textContent: r.text || "(no text)"}));
  if (r.url) info.append(el("a", {className: "view open", href: r.url, target: "_blank", rel: "noopener"},
    "Open on " + p.label + " ", icon("ext")));

  if (!media.length) return box.replaceChildren(close, info);

  const viewer = el("div", {className: "viewer"});
  viewer.append(el("div", {className: "stage", id: "stage"}), el("div", {className: "note", id: "note", hidden: true}));
  if (media.length > 1) {
    viewer.append(el("div", {className: "strip", id: "strip"}, ...media.map((f, i) => {
      const b = el("button", {type: "button", title: "#" + (i + 1), onclick: () => { M.i = i; drawStage(); }});
      const src = f.type === "video" ? f.thumb : f.url;
      if (src) b.append(el("img", {src: mediaSrc(src), referrerPolicy: "no-referrer", loading: "lazy"}));
      if (f.type === "video") b.append(el("div", {className: "pl"}, icon("play")));
      return b;
    })));
  }
  box.replaceChildren(close, viewer, info);
  drawStage();
}

function showNote(text) {
  const n = $("note");
  if (n) { n.textContent = text; n.hidden = !text; }
}

function drawStage() {
  const r = M.row, f = r.media[M.i], p = PLATFORMS[r.platform] || PLATFORMS.facebook, stage = $("stage");
  stopVideos(stage);  // a removed <video> can keep playing sound, so stop it first
  showNote("");

  let node;
  if (f.type === "video") {
    node = el("video", {controls: true, playsInline: true, preload: "metadata", poster: f.thumb ? mediaSrc(f.thumb) : ""});
    node.muted = false;
    node.onerror = () => showNote("The dashboard couldn't load this video. Its media link may be expired or blocked. Run tracking again, or use Open on " + p.label + " to watch it.");
    node.onplaying = () => setTimeout(() => {
      // Chrome/Edge/Safari expose decoded audio bytes; Firefox exposes mozHasAudio
      const silent = node.mozHasAudio === false || node.webkitAudioDecodedByteCount === 0;
      if (silent && !node.paused && !node.muted && node.currentTime > 0.5)
        showNote("This file has no sound track — " + p.label + " keeps the audio separate for some videos. Use “Open on " + p.label + "” to hear it.");
    }, 1500);
    node.src = mediaSrc(f.url, f.audio);  // f.audio = separate sound stream, merged by the server
  } else {
    node = el("img", {src: mediaSrc(f.url), referrerPolicy: "no-referrer"});
    node.onerror = () => showNote("This photo failed to load (the link may have expired). Run the tracking again to refresh it.");
  }
  stage.replaceChildren(node);

  if (r.media.length > 1) {
    stage.append(
      el("span", {className: "counter", textContent: (M.i + 1) + " / " + r.media.length}),
      el("button", {className: "nav-btn prev", type: "button", title: "Previous", onclick: () => step(-1)}, icon("left")),
      el("button", {className: "nav-btn next", type: "button", title: "Next", onclick: () => step(1)}, icon("right")));
    [...$("strip").children].forEach((b, i) => {
      b.classList.toggle("on", i === M.i);
      if (i === M.i) b.scrollIntoView({block: "nearest", inline: "center"});
    });
  }
}

$("modal").onclick = e => { if (e.target === $("modal")) closeModal(); };
document.addEventListener("keydown", e => {
  if ($("modal").hidden) return;
  if (e.key === "Escape") closeModal();
  else if (e.key === "ArrowLeft") step(-1);
  else if (e.key === "ArrowRight") step(1);
});
