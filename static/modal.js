/* Post viewer: photo/video gallery on the left, details on the right. */
let modalState = {row: null, i: 0};
let separateAudio = null;
let preloadedAudio = null;

/* Cleanup */
function stopVideos(root) {
  stopSound();
  root.querySelectorAll("video").forEach(video => {
    video.pause();
    video.removeAttribute("src");
    video.load();
  });
}

function stopSound() {
  if (preloadedAudio) {
    preloadedAudio.pause();
    preloadedAudio.removeAttribute("src");
    preloadedAudio.load();
    preloadedAudio = null;
  }
  if (!separateAudio) return;
  clearInterval(separateAudio.timer);
  separateAudio.el.pause();
  separateAudio.el.removeAttribute("src");
  separateAudio.el.load();
  separateAudio = null;
}

/* Buffer the extra track as soon as a video opens. A muted play/unpause during
   the user's control click unlocks it for browser autoplay policies. */
function preloadSound(url) {
  const audio = new Audio();
  audio.preload = "auto";
  audio.src = mediaSrc(url);
  preloadedAudio = audio;
  return audio;
}

/* Modal navigation */
function openModal(r, start = 0) {
  const media = r.media || [];
  const i = media.length ? Math.min(Math.max(start, 0), media.length - 1) : 0;
  modalState = {row: r, i};
  drawModal();
  $("modal").hidden = false;
}

function closeModal() {
  stopVideos($("mbox"));
  $("modal").hidden = true;
  $("mbox").replaceChildren();
}

function step(d) {
  const n = (modalState.row.media || []).length;
  if (n > 1) {
    modalState.i = (modalState.i + d + n) % n;
    drawStage();
  }
}

/* Modal layout */
function drawModal() {
  const r = modalState.row;
  const p = PLATFORMS[r.platform] || PLATFORMS.facebook;
  const media = r.media || [];
  const box = $("mbox");
  box.className = "modal" + (media.length ? "" : " nomedia");
  stopVideos(box);  // stop anything still playing from a previously opened post

  const close = el("button", {className: "x", textContent: "×", title: "Close", onclick: closeModal});
  const when = r.time ? new Date(r.time).toLocaleString([], {dateStyle: "medium", timeStyle: "short"}) : "";
  const chips = [["likes", "Likes"], ["comments", "Comments"], ["shares", "Shares"], ["views", "Views"]]
    .map(([k, label]) => el("div", {className: "chip"}, el("b", {textContent: fmt(r[k])}), el("span", {textContent: label})));

  const sub2 = el("div", {className: "sub2"}, el("span", {className: "plat " + r.platform, textContent: p.label}),
    el("span", {className: "badge " + r.type, textContent: r.type}));
  if (r.has_ad === "Yes") sub2.append(el("span", {className: "badge Yes", textContent: "Running as ad"}));
  sub2.append(when);

  const info = el("div", {className: "info"},
    el("h3", {textContent: "#" + r.no + " · " + (r.author || "")}),
    sub2,
    el("div", {className: "chips"}, ...chips),
    el("div", {className: "full", textContent: r.text || "(no text)"}));
  if (r.url) {
    const openLink = el("a", {className: "view open", href: r.url, target: "_blank", rel: "noopener"},
      "Open on " + p.label + " ", icon("ext"));
    info.append(el("div", {className: "info-footer"}, openLink));
  }

  if (!media.length) return box.replaceChildren(close, info);

  const viewer = el("div", {className: "viewer"});
  viewer.append(el("div", {className: "stage", id: "stage"}), el("div", {className: "note", id: "note", hidden: true}));
  if (media.length > 1) {
    viewer.append(el("div", {className: "strip", id: "strip"}, ...media.map((f, i) => {
      const b = el("button", {type: "button", title: "#" + (i + 1), onclick: () => {
        modalState.i = i;
        drawStage();
      }});
      const src = f.type === "video" ? f.thumb : f.url;
      if (src) b.append(el("img", {src: mediaSrc(src), referrerPolicy: "no-referrer", loading: "lazy"}));
      if (f.type === "video") b.append(el("div", {className: "pl"}, icon("play")));
      return b;
    })));
  }
  box.replaceChildren(close, viewer, info);
  drawStage();
}

/* Separate audio sync */
function showNote(text, action) {
  const n = $("note");
  if (!n) return;
  n.textContent = text;
  n.hidden = !text;
  n.classList.toggle("action", !!action);
  n.onclick = action || null;
}

/* Firefox exposes mozHasAudio. Chromium/Safari expose decoded audio bytes.
   null means the browser did not expose an audio status. */
function audioStatus(video) {
  if (typeof video.mozHasAudio === "boolean") return video.mozHasAudio;
  if (typeof video.webkitAudioDecodedByteCount === "number") {
    return video.webkitAudioDecodedByteCount > 0;
  }
  return null;
}

/* Play Facebook's separate audio track in lockstep with the muted-by-nature video. */
function attachSound(video, url) {
  const audio = preloadedAudio || new Audio();
  preloadedAudio = null;
  audio.preload = "auto";
  if (!audio.src) audio.src = mediaSrc(url);

  const sync = () => {
    if (Number.isFinite(video.currentTime) &&
        Math.abs(audio.currentTime - video.currentTime) > 0.12 && audio.readyState >= 1) {
      try { audio.currentTime = video.currentTime; } catch (_) { /* not seekable yet */ }
    }
  };

  const unlock = () => {
    audio.muted = true;
    let promise;
    try {
      promise = audio.play();
    } catch (_) {
      audio.muted = video.muted;
      return;
    }
    if (promise) {
      promise.then(() => {
        audio.pause();
        audio.muted = video.muted;
      }).catch(() => {
        audio.muted = video.muted;
      });
    }
  };
  const copy = () => {
    audio.volume = video.volume;
    audio.muted = video.muted;
    audio.playbackRate = video.playbackRate;
  };
  let playRequest = null;
  let timer = null;
  const ensureOwnership = () => {
    if (separateAudio) return;
    timer = setInterval(() => {
      if (video.paused) return;
      sync();
      if (video.mozHasAudio === true || (video.webkitAudioDecodedByteCount || 0) > 0) stopSound();
    }, 1000);
    separateAudio = {el: audio, timer, start, unlock};
  };
  const showPlayError = () => {
    if (!separateAudio || separateAudio.el !== audio) return;
    stopSound();
    showNote("This video's sound is a separate track — click here to play it.", start);
  };
  const start = () => {
    ensureOwnership();
    copy();
    sync();
    const tryPlay = () => {
      if (playRequest) return;
      try {
        playRequest = audio.play();
      } catch (_) {
        playRequest = null;
        showPlayError();
        return;
      }
      if (playRequest) {
        playRequest.then(() => { playRequest = null; })
          .catch(() => {
            playRequest = null;
            if (separateAudio && separateAudio.el === audio) showPlayError();
          });
      }
    };
    if (!audio.src) audio.src = mediaSrc(url);
    audio.load();
    if (audio.readyState >= 2) {
      tryPlay();
    } else {
      audio.addEventListener("canplay", tryPlay, {once: true});
      setTimeout(() => {
        if (!playRequest) tryPlay();
      }, 1000);
    }
  };

  audio.addEventListener("error", () => {
    console.error("Separate audio track failed to load:", audio.error);
    const label = (PLATFORMS[modalState.row.platform] || PLATFORMS.facebook).label;
    showNote("The sound track couldn't be loaded. Use “Open on " + label + "” to hear it.");
  });
  audio.addEventListener("loadeddata", () => {
    console.log("Separate audio track loaded, duration:", audio.duration);
  });

  video.addEventListener("volumechange", copy);
  video.addEventListener("ratechange", copy);
  video.addEventListener("play", start);
  video.addEventListener("pause", () => audio.pause());
  video.addEventListener("ended", () => audio.pause());
  video.addEventListener("seeking", sync);
  video.addEventListener("seeked", sync);
  audio.addEventListener("loadedmetadata", sync, {once: true});
  audio.addEventListener("playing", sync);

  ensureOwnership();
  if (!video.paused) start();
  return audio;
}

/* Stage rendering */
function drawStage() {
  const r = modalState.row;
  const f = r.media[modalState.i];
  const p = PLATFORMS[r.platform] || PLATFORMS.facebook;
  const stage = $("stage");
  stopVideos(stage);  // a removed <video> can keep playing sound, so stop it first
  showNote("");

  let node;
  if (f.type === "video" && !f.url) {
    // The scraper only returned the cover (TikTok videos not downloaded), so
    // show it like a Facebook video poster instead of an empty <video> element.
    node = el("div", {className: "video-wrap"});
    if (f.thumb) node.append(el("img", {src: mediaSrc(f.thumb), referrerPolicy: "no-referrer"}));
    showNote("No video file was stored for this post. Re-run tracking, or click Open on " + p.label + ".");
  } else if (f.type === "video") {
    node = el("video", {controls: true, playsInline: true, preload: "auto", poster: f.thumb ? mediaSrc(f.thumb) : ""});
    node.muted = false;
    node.onerror = () => showNote("Video link expired. Re-run tracking or click Open on " + p.label + ".");
    // Some Facebook videos are served video-only: their sound lives in a separate
    // DASH track. Detect that once playback has started, then sync that track.
    let tries = 0;
    const checkSound = () => {
      if (node.paused || node.muted) return;
      if (node.currentTime < 0.5) {  // still buffering on a slow connection
        if (tries++ < 8) setTimeout(checkSound, 800);
        return;
      }
      const hasAudio = audioStatus(node);
      if (hasAudio === true) { stopSound(); return; }
      if (f.audio) {
        if (!separateAudio) attachSound(node, f.audio);
        separateAudio.start();
      } else if (r.platform === "facebook") {
        showNote("This video is video-only — " + p.label +
          " keeps the soundtrack separate, and no audio track was included. Use “Open on " +
          p.label + "” to hear it.");
      }
    };
    node.onplaying = () => { setTimeout(checkSound, 2000); };
    node.addEventListener("volumechange", () => { if (!node.muted) setTimeout(checkSound, 600); });
    if (f.audio) preloadSound(f.audio);  // in case the video file itself is silent
    node.src = mediaSrc(f.url);
    node.load();  // force the browser to start loading the video source

    // Video container
    const wrap = el("div", {className: "video-wrap"});
    wrap.append(node);

    if (f.audio) {
      const unlockSound = () => {
        if (!separateAudio) attachSound(node, f.audio);
        separateAudio.unlock();
      };
      wrap.addEventListener("pointerdown", unlockSound);
      wrap.addEventListener("keydown", unlockSound);
    }

    node = wrap;
  } else {
    node = el("img", {src: mediaSrc(f.url), referrerPolicy: "no-referrer"});
    node.onerror = () => showNote("Image link expired. Re-run tracking or click Open on " + p.label + ".");
  }
  stage.replaceChildren(node);

  if (r.media.length > 1) {
    stage.append(
      el("span", {className: "counter", textContent: (modalState.i + 1) + " / " + r.media.length}),
      el("button", {className: "nav-btn prev", type: "button", title: "Previous", onclick: () => step(-1)}, icon("left")),
      el("button", {className: "nav-btn next", type: "button", title: "Next", onclick: () => step(1)}, icon("right")));
    [...$("strip").children].forEach((b, i) => {
      b.classList.toggle("on", i === modalState.i);
      if (i === modalState.i) b.scrollIntoView({block: "nearest", inline: "center"});
    });
  }
}

/* Modal events */
$("modal").onclick = e => { if (e.target === $("modal")) closeModal(); };
document.addEventListener("keydown", e => {
  if ($("modal").hidden) return;
  if (e.key === "Escape") closeModal();
  else if (e.key === "ArrowLeft") step(-1);
  else if (e.key === "ArrowRight") step(1);
});




