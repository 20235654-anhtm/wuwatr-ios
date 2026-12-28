// P1 – Dynamic PiP test page. One mode per page load (?mode=A|B|C|D).
(() => {
  const W = 1280, H = 480, FPS = 10, AUTO_MS = 3000;
  const LINES = window.LINES;
  const $ = (id) => document.getElementById(id);
  const video = $("video");
  const params = new URLSearchParams(location.search);
  const mode = ["A", "B", "C", "D"].includes(params.get("mode")) ? params.get("mode") : "D";

  const INFO = {
    D: "Video MP4 dựng sẵn, chữ đã nằm trong video (đổi câu mỗi 3 s theo video). Nút đổi câu không tác dụng – chỉ để kiểm tra PiP cơ bản.",
    A: "Vẽ phụ đề lên canvas, canvas.captureStream() → video.srcObject. Hoàn toàn động.",
    B: "Vẽ canvas → mã hoá H.264 bằng WebCodecs → ghép fMP4 → ManagedMediaSource. Hoàn toàn động.",
    C: "Video nền chạy lặp, phụ đề là TextTrack cue (VTTCue) thay đổi bằng JS."
  };

  // ---------- log (persisted so events while in background survive) ----------
  const LOG_KEY = "wuwatr-p1-log";
  const logLines = JSON.parse(localStorage.getItem(LOG_KEY) || "[]");
  const logEl = $("log");
  function hms(d = new Date()) {
    return d.toTimeString().slice(0, 8) + "." + String(d.getMilliseconds()).padStart(3, "0").slice(0, 1);
  }
  function log(msg) {
    const line = `${hms()} [${mode}] [${document.visibilityState[0]}] ${msg}`;
    logLines.push(line);
    while (logLines.length > 500) logLines.shift();
    localStorage.setItem(LOG_KEY, JSON.stringify(logLines));
    logEl.textContent = logLines.slice().reverse().join("\n");
  }
  function status(s) { $("status").textContent = s; }
  logEl.textContent = logLines.slice().reverse().join("\n");

  // ---------- environment ----------
  const feat = {
    requestPictureInPicture: "requestPictureInPicture" in HTMLVideoElement.prototype,
    webkitPresentationMode: "webkitSetPresentationMode" in HTMLVideoElement.prototype,
    captureStream: "captureStream" in HTMLCanvasElement.prototype,
    VideoEncoder: "VideoEncoder" in window,
    ManagedMediaSource: "ManagedMediaSource" in window,
    MediaSource: "MediaSource" in window
  };
  $("env").textContent = navigator.userAgent;
  log("page load. features: " + Object.entries(feat).map(([k, v]) => `${k}=${v ? "Y" : "N"}`).join(" "));

  $("mode").value = mode;
  $("modeInfo").textContent = INFO[mode];
  $("mode").addEventListener("change", (e) => { location.search = "?mode=" + e.target.value; });

  // ---------- subtitle state ----------
  let idx = 0, auto = false, autoStart = 0, lastShown = -1, lastChangeAt = Date.now();
  function currentIndex() {
    if (auto) return Math.floor((Date.now() - autoStart) / AUTO_MS) % LINES.length;
    return idx;
  }
  function setIndex(i) {
    idx = ((i % LINES.length) + LINES.length) % LINES.length;
    if (auto) { auto = false; $("auto").checked = false; }
    tick();
  }
  $("btnPrev").onclick = () => setIndex(currentIndex() - 1);
  $("btnNext").onclick = () => setIndex(currentIndex() + 1);
  $("auto").onchange = (e) => {
    auto = e.target.checked;
    if (auto) autoStart = Date.now() - idx * AUTO_MS;
    else idx = currentIndex();
    log("auto=" + auto);
  };

  // ---------- canvas renderer (A, B) ----------
  const canvas = document.createElement("canvas");
  canvas.width = W; canvas.height = H;
  canvas.style.cssText = "position:fixed;left:-9999px;top:0;width:320px;height:120px";
  document.body.appendChild(canvas);
  const ctx = canvas.getContext("2d");
  let frameNo = 0;

  function wrap(text, maxW) {
    const words = text.split(" "), lines = [];
    let cur = "";
    for (const w of words) {
      const t = cur ? cur + " " + w : w;
      if (ctx.measureText(t).width > maxW && cur) { lines.push(cur); cur = w; } else cur = t;
    }
    if (cur) lines.push(cur);
    return lines;
  }
  function draw(i) {
    const L = LINES[i];
    ctx.fillStyle = "#0d0f14"; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = "#f2c14e"; ctx.fillRect(0, 0, W, 6);
    ctx.textBaseline = "top"; ctx.textAlign = "left";
    ctx.font = "26px -apple-system, system-ui, sans-serif";
    ctx.fillStyle = "#7f8794";
    ctx.fillText(`${mode} · #${i + 1}/${LINES.length} · ${hms()} · f${frameNo}`, 28, 22);
    ctx.textAlign = "center";
    ctx.font = "600 34px -apple-system, system-ui, sans-serif";
    ctx.fillStyle = "#f2c14e";
    ctx.fillText(L.who, W / 2, 92);
    ctx.font = "700 50px -apple-system, system-ui, sans-serif";
    ctx.fillStyle = "#ffffff";
    let y = 150;
    for (const l of wrap(L.vi, W - 100).slice(0, 3)) { ctx.fillText(l, W / 2, y); y += 62; }
    ctx.font = "italic 28px -apple-system, system-ui, sans-serif";
    ctx.fillStyle = "#a9b0bb";
    for (const l of wrap(L.en, W - 140).slice(0, 2)) { ctx.fillText(l, W / 2, y + 14); y += 36; }
  }

  // ---------- main ticker ----------
  let lastTick = performance.now();
  function tick() {
    const now = performance.now();
    const gap = now - lastTick;
    lastTick = now;
    if (gap > 1500) log(`ticker gap ${(gap / 1000).toFixed(1)}s (JS bị dừng/throttle)`);
    const i = currentIndex();
    if (i !== lastShown) {
      lastShown = i; lastChangeAt = Date.now();
      if (mode === "C") setCue(i);
      if (document.visibilityState !== "visible") log(`đổi sang câu #${i + 1} khi trang ở nền`);
    }
    if (mode === "A" || mode === "B") {
      draw(i);
      if (mode === "B") encodeFrame();
      frameNo++;
    }
  }

  // ---------- mode C: text track ----------
  let track = null;
  function setCue(i) {
    if (!track) return;
    const L = LINES[i];
    for (const c of Array.from(track.cues || [])) track.removeCue(c);
    const Cue = window.VTTCue || window.TextTrackCue;
    const cue = new Cue(0, 100000, `${L.who}: ${L.vi}\n${L.en}  [#${i + 1} ${hms()}]`);
    track.addCue(cue);
  }

  // ---------- mode B: WebCodecs + (Managed)MediaSource ----------
  let encoder = null, ms = null, sb = null, queue = [], seq = 0, appended = 0, encFrame = 0;
  async function setupB() {
    const MS = window.ManagedMediaSource || window.MediaSource;
    if (!MS) throw new Error("Không có ManagedMediaSource/MediaSource");
    if (!window.VideoEncoder) throw new Error("Không có WebCodecs VideoEncoder");
    ms = new MS();
    log("dùng " + (window.ManagedMediaSource ? "ManagedMediaSource" : "MediaSource"));
    ms.addEventListener("startstreaming", () => log("MMS startstreaming"));
    ms.addEventListener("endstreaming", () => log("MMS endstreaming (hệ thống muốn tạm ngừng nạp dữ liệu)"));
    video.removeAttribute("loop");
    video.disableRemotePlayback = true;
    video.src = URL.createObjectURL(ms);
    await new Promise((res) => ms.addEventListener("sourceopen", res, { once: true }));

    const base = { width: W, height: H, bitrate: 500000, framerate: FPS, avc: { format: "avc" }, latencyMode: "realtime" };
    let config = null;
    for (const codec of ["avc1.42001f", "avc1.42e01f", "avc1.4d001f", "avc1.640028"]) {
      const r = await VideoEncoder.isConfigSupported({ ...base, codec }).catch(() => ({ supported: false }));
      if (r.supported) { config = { ...base, codec }; break; }
    }
    if (!config) throw new Error("VideoEncoder không hỗ trợ H.264 với cấu hình này");
    log("encoder codec " + config.codec);
    encoder = new VideoEncoder({ output: onChunk, error: (e) => log("encoder error: " + e.message) });
    encoder.configure(config);
  }
  function onChunk(chunk, meta) {
    if (!sb) {
      const dc = meta && meta.decoderConfig;
      if (!dc || !dc.description) { log("thiếu decoderConfig.description"); return; }
      sb = ms.addSourceBuffer(`video/mp4; codecs="${dc.codec}"`);
      sb.mode = "segments";
      sb.addEventListener("updateend", pump);
      sb.addEventListener("error", () => log("SourceBuffer error"));
      queue.push(FMP4.initSegment({ width: W, height: H, timescale: 1000, avcC: dc.description }));
    }
    const data = new Uint8Array(chunk.byteLength);
    chunk.copyTo(data);
    queue.push(FMP4.fragment({
      seq: ++seq, baseTime: Math.round(chunk.timestamp / 1000),
      duration: Math.round(1000 / FPS), data, keyframe: chunk.type === "key"
    }));
    pump();
  }
  function pump() {
    if (!sb || sb.updating || ms.readyState !== "open") return;
    const b = video.buffered;
    if (b.length) {
      const end = b.end(b.length - 1);
      if (end - video.currentTime > 1.0) video.currentTime = end - 0.2; // stay near live edge
      if (video.paused && prepared) video.play().catch(() => {});
      if (appended % 200 === 199 && video.currentTime > 10) { appended++; sb.remove(0, video.currentTime - 5); return; }
    }
    const next = queue.shift();
    if (!next) return;
    try { sb.appendBuffer(next); appended++; }
    catch (e) { log("appendBuffer lỗi: " + e.name + " " + e.message); queue.unshift(next); }
  }
  function encodeFrame() {
    if (!encoder || encoder.state !== "configured") return;
    if (encoder.encodeQueueSize > 4) return;
    const frame = new VideoFrame(canvas, { timestamp: Math.round(encFrame * 1e6 / FPS), duration: Math.round(1e6 / FPS) });
    encoder.encode(frame, { keyFrame: encFrame % (FPS * 2) === 0 });
    frame.close();
    encFrame++;
  }

  // ---------- prepare / PiP ----------
  let prepared = false, ticker = null;
  async function prepare() {
    if (prepared) return;
    status("Đang chuẩn bị…");
    try {
      if (mode === "D") {
        video.src = "media/static.mp4";
      } else if (mode === "C") {
        video.src = "media/bg.mp4";
        track = video.addTextTrack("captions", "Tiếng Việt", "vi");
        track.mode = "showing";
      } else if (mode === "A") {
        if (!feat.captureStream) throw new Error("Không có canvas.captureStream");
        draw(currentIndex());
        video.srcObject = canvas.captureStream(FPS);
      } else if (mode === "B") {
        draw(currentIndex());
        await setupB();
      }
      prepared = true;
      lastTick = performance.now();
      ticker = setInterval(tick, 1000 / FPS);
      tick();
      if (mode !== "B") await video.play();
      status("Sẵn sàng – bấm Start PiP");
      log("prepared");
    } catch (e) {
      status("Lỗi: " + e.message);
      log("prepare error: " + e.name + " " + e.message);
    }
  }
  function startPip() {
    if (!prepared) { status("Hãy bấm Chuẩn bị trước"); return; }
    try {
      if (feat.requestPictureInPicture) {
        video.requestPictureInPicture()
          .then(() => log("requestPictureInPicture OK"))
          .catch((e) => { log("requestPictureInPicture lỗi: " + e.name + " " + e.message); status("PiP lỗi: " + e.name); });
      } else if (feat.webkitPresentationMode && video.webkitSupportsPresentationMode("picture-in-picture")) {
        video.webkitSetPresentationMode("picture-in-picture");
        log("webkitSetPresentationMode called");
      } else {
        status("Trình duyệt không hỗ trợ PiP");
        log("PiP unsupported");
      }
    } catch (e) {
      log("startPip exception: " + e.name + " " + e.message);
    }
  }
  $("btnPrepare").onclick = prepare;
  $("btnPip").onclick = startPip;
  const setAutoPip = () => {
    video.autoPictureInPicture = $("autoPip").checked;
    if ($("autoPip").checked) video.setAttribute("autopictureinpicture", ""); else video.removeAttribute("autopictureinpicture");
  };
  $("autoPip").onchange = setAutoPip;
  setAutoPip();

  // ---------- logging of platform events ----------
  for (const ev of ["play", "pause", "waiting", "stalled", "ended", "error", "emptied", "loadedmetadata"]) {
    video.addEventListener(ev, () => log("video " + ev + (ev === "error" && video.error ? ` code=${video.error.code} ${video.error.message}` : "")));
  }
  video.addEventListener("enterpictureinpicture", () => { log("ENTER PiP"); status("Đang PiP"); });
  video.addEventListener("leavepictureinpicture", () => { log("LEAVE PiP"); status("Đã thoát PiP"); });
  video.addEventListener("webkitpresentationmodechanged", () => log("presentationMode=" + video.webkitPresentationMode));
  document.addEventListener("visibilitychange", () => log("visibility=" + document.visibilityState));
  window.addEventListener("pagehide", () => log("pagehide"));
  window.addEventListener("pageshow", (e) => log("pageshow persisted=" + e.persisted));
  document.addEventListener("freeze", () => log("freeze"));
  document.addEventListener("resume", () => log("resume"));

  // heartbeat log every 30 s so freezes in background are visible afterwards
  setInterval(() => {
    log(`heartbeat câu #${currentIndex() + 1} t=${video.currentTime.toFixed(1)} paused=${video.paused} rs=${video.readyState}`);
  }, 30000);

  $("btnCopy").onclick = async () => {
    const text = `wuwatr P1 log\n${navigator.userAgent}\n` + logLines.join("\n");
    try { await navigator.clipboard.writeText(text); status("Đã copy log"); }
    catch { const r = document.createRange(); r.selectNodeContents(logEl); getSelection().removeAllRanges(); getSelection().addRange(r); status("Hãy copy thủ công (đã bôi đen)"); }
  };
  $("btnClear").onclick = () => { logLines.length = 0; localStorage.removeItem(LOG_KEY); logEl.textContent = ""; };
})();
