/* =========================================================
   SecureDoc AI - frontend logic (vanilla JavaScript)
   Document text is always inserted with textContent, never innerHTML,
   so content from uploaded files can't inject HTML/JS.
   ========================================================= */
(function () {
  "use strict";

  const CATS = ["MOBILE", "EMAIL", "AADHAAR", "PAN", "PIN", "DOB"];
  const CAT_LABELS = { MOBILE: "Mobile", EMAIL: "Email", AADHAAR: "Aadhaar-like", PAN: "PAN-like", PIN: "PIN code", DOB: "Date of birth" };
  const css = getComputedStyle(document.documentElement);
  const CAT_COLORS = {
    MOBILE: css.getPropertyValue("--c-mobile").trim(), EMAIL: css.getPropertyValue("--c-email").trim(),
    AADHAAR: css.getPropertyValue("--c-aadhaar").trim(), PAN: css.getPropertyValue("--c-pan").trim(),
    PIN: css.getPropertyValue("--c-pin").trim(), DOB: css.getPropertyValue("--c-dob").trim(),
  };
  const STATUS_LABELS = { uploaded: "Uploaded", detected: "Detected", masked: "Masked", no_text: "No text", failed: "Failed" };
  const SVGNS = "http://www.w3.org/2000/svg";

  // ------------------------------------------------------------ helpers
  const $ = (sel, root = document) => root.querySelector(sel);

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "text") node.textContent = v;
      else if (k === "class") node.className = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    }
    (Array.isArray(children) ? children : [children]).forEach((c) => {
      if (c === null || c === undefined) return;
      node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return node;
  }

  function svg(tag, attrs = {}, children = []) {
    const node = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "text") node.textContent = v; else node.setAttribute(k, v);
    }
    children.forEach((c) => c && node.appendChild(c));
    return node;
  }

  async function api(url, options = {}) {
    let res;
    try {
      res = await fetch(url, Object.assign({ headers: { Accept: "application/json" } }, options));
    } catch (e) {
      throw new Error("Cannot reach the SecureDoc AI server. Is it running?");
    }
    let body = null;
    try { body = await res.json(); } catch (e) { /* non-JSON */ }
    if (!res.ok || !body || body.success === false) {
      const msg = body && body.error ? body.error.message : `Request failed (HTTP ${res.status})`;
      const err = new Error(msg); err.status = res.status; throw err;
    }
    return body;
  }

  const postJSON = (url, data) => api(url, {
    method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify(data),
  });

  function fmtDate(iso) {
    if (!iso) return "–";
    const d = new Date(iso.replace(" ", "T"));
    if (isNaN(d)) return iso;
    return d.toLocaleString(undefined, { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  }
  function fmtBytes(n) {
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / 1024 / 1024).toFixed(2)} MB`;
  }
  const num = (n) => Number(n || 0).toLocaleString();

  function showGlobalError(msg) {
    const box = $("#globalAlert");
    if (!box) return;
    box.textContent = msg; box.classList.remove("hidden");
  }

  function statusBadge(status) {
    return el("span", { class: `badge ${status}`, text: STATUS_LABELS[status] || status });
  }
  function catTag(cat, count) {
    return el("span", { class: "cat-tag", "data-cat": cat, text: count === undefined ? CAT_LABELS[cat] : `${CAT_LABELS[cat]} · ${count}` });
  }
  function fileIcon(type) {
    const wrap = el("div", { class: `file-icon ${type}` });
    wrap.appendChild(svg("svg", { width: 18, height: 18, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 1.8, "stroke-linecap": "round", "stroke-linejoin": "round" }, [
      svg("path", { d: "M14 3H7a2 2 0 00-2 2v14a2 2 0 002 2h10a2 2 0 002-2V8z" }), svg("path", { d: "M14 3v5h5" }),
    ]));
    return wrap;
  }

  // ------------------------------------------------------------ shell
  function initShell() {
    const sidebar = $("#sidebar"), scrim = $("#scrim"), btn = $("#menuBtn");
    const close = () => { sidebar.classList.remove("open"); scrim.classList.remove("show"); };
    if (btn) btn.addEventListener("click", () => { sidebar.classList.add("open"); scrim.classList.add("show"); });
    if (scrim) scrim.addEventListener("click", close);

    const pill = $("#dbStatus");
    api("/api/health").then((r) => {
      pill.classList.add("ok"); $(".txt", pill).textContent = `${r.data.backend} connected`;
    }).catch((e) => {
      pill.classList.add("bad"); $(".txt", pill).textContent = "Database offline";
      pill.title = e.message;
    });
  }

  // ------------------------------------------------------------ charts (SVG)
  function emptyChart(container, text) {
    container.replaceChildren(el("div", { class: "chart-empty", text }));
  }

  function barChart(container, counts) {
    const total = CATS.reduce((s, c) => s + (counts[c] || 0), 0);
    if (!total) return emptyChart(container, "No detections yet. Upload a document to see category statistics.");
    const max = Math.max(...CATS.map((c) => counts[c] || 0));
    const W = Math.max(container.clientWidth || 560, 280), rowH = 40, labelW = W < 400 ? 96 : 118, valueW = 44, H = CATS.length * rowH;
    const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Detections by category" });
    CATS.forEach((c, i) => {
      const v = counts[c] || 0, y = i * rowH;
      const barMax = W - labelW - valueW;
      const w = max ? Math.max((v / max) * barMax, v ? 6 : 0) : 0;
      const g = svg("g", {}, [
        svg("title", { text: `${CAT_LABELS[c]}: ${v}` }),
        svg("text", { x: 0, y: y + rowH / 2 + 5, "font-size": 13, "font-weight": 600, fill: "#4f4870", text: CAT_LABELS[c] }),
        svg("rect", { x: labelW, y: y + 9, width: barMax, height: rowH - 18, rx: 8, fill: "#f1eefc" }),
        svg("rect", { x: labelW, y: y + 9, width: w, height: rowH - 18, rx: 8, fill: CAT_COLORS[c] }),
        svg("text", { x: W, y: y + rowH / 2 + 5, "font-size": 13.5, "font-weight": 800, fill: "#1e1638", "text-anchor": "end", text: num(v) }),
      ]);
      root.appendChild(g);
    });
    container.replaceChildren(root);
  }

  function donutChart(container, counts) {
    const total = CATS.reduce((s, c) => s + (counts[c] || 0), 0);
    if (!total) return emptyChart(container, "Category share appears after the first detection.");
    const R = 70, SW = 22, C = 2 * Math.PI * R, size = 2 * (R + SW);
    const root = svg("svg", { viewBox: `0 0 ${size} ${size}`, width: 190, height: 190, role: "img", "aria-label": "Category share" });
    root.style.width = "190px"; root.style.flex = "none";
    root.appendChild(svg("circle", { cx: size / 2, cy: size / 2, r: R, fill: "none", stroke: "#f1eefc", "stroke-width": SW }));
    let offset = 0;
    CATS.forEach((c) => {
      const v = counts[c] || 0; if (!v) return;
      const len = (v / total) * C;
      const gap = total === v ? 0 : 2;
      root.appendChild(svg("circle", {
        cx: size / 2, cy: size / 2, r: R, fill: "none", stroke: CAT_COLORS[c], "stroke-width": SW,
        "stroke-dasharray": `${Math.max(len - gap, 0.5)} ${C}`, "stroke-dashoffset": -offset,
        transform: `rotate(-90 ${size / 2} ${size / 2})`,
      }, [svg("title", { text: `${CAT_LABELS[c]}: ${v} (${((v / total) * 100).toFixed(1)}%)` })]));
      offset += len;
    });
    root.appendChild(svg("text", { x: size / 2, y: size / 2 - 2, "text-anchor": "middle", "font-size": 28, "font-weight": 800, fill: "#1e1638", text: num(total) }));
    root.appendChild(svg("text", { x: size / 2, y: size / 2 + 18, "text-anchor": "middle", "font-size": 11.5, "font-weight": 600, fill: "#847da3", text: "items" }));
    const legend = el("ul", { class: "donut-legend" });
    CATS.forEach((c) => {
      const v = counts[c] || 0;
      legend.appendChild(el("li", { "data-cat": c }, [el("span", { class: "sw" }), CAT_LABELS[c],
        el("b", { text: `${((v / total) * 100).toFixed(0)}%` })]));
    });
    container.replaceChildren(root, legend);
  }

  function columnChart(container, daily) {
    if (!daily || !daily.length) return emptyChart(container, "Activity appears once documents are processed.");
    const W = Math.max(container.clientWidth || 560, 280), H = 230, padB = 28, padT = 20, padL = 28;
    const max = Math.max(...daily.map((d) => d.documents), 1);
    const slot = (W - padL) / daily.length, bw = Math.min(42, slot * 0.55);
    const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Documents processed per day" });
    const defs = svg("defs", {}, [svg("linearGradient", { id: "colGrad", x1: 0, y1: 0, x2: 0, y2: 1 }, [
      svg("stop", { offset: "0%", "stop-color": "#6d28d9" }), svg("stop", { offset: "100%", "stop-color": "#4338ca" })])]);
    root.appendChild(defs);
    const ticks = Math.min(max, 4);
    for (let i = 0; i <= ticks; i++) {
      const val = Math.round((max / ticks) * i), y = H - padB - (val / max) * (H - padB - padT);
      root.appendChild(svg("line", { x1: padL, x2: W, y1: y, y2: y, stroke: "#eeeaf9", "stroke-width": 1 }));
      root.appendChild(svg("text", { x: padL - 8, y: y + 4, "text-anchor": "end", "font-size": 11, fill: "#847da3", text: val }));
    }
    daily.forEach((d, i) => {
      const h = (d.documents / max) * (H - padB - padT);
      const x = padL + i * slot + (slot - bw) / 2, y = H - padB - h;
      const dt = new Date(d.date + "T00:00:00");
      const label = isNaN(dt) ? d.date : dt.toLocaleDateString(undefined, { day: "2-digit", month: "short" });
      root.appendChild(svg("g", {}, [
        svg("title", { text: `${label}: ${d.documents} document(s), ${d.pii} PII item(s)` }),
        svg("rect", { x, y, width: bw, height: Math.max(h, 2), rx: 7, fill: "url(#colGrad)" }),
        svg("text", { x: x + bw / 2, y: y - 6, "text-anchor": "middle", "font-size": 12, "font-weight": 700, fill: "#1e1638", text: d.documents }),
        svg("text", { x: x + bw / 2, y: H - 8, "text-anchor": "middle", "font-size": 11, fill: "#847da3", text: label }),
      ]));
    });
    container.replaceChildren(root);
  }

  // ------------------------------------------------------------ dashboard
  async function initDashboard() {
    try {
      const { data } = await api("/api/dashboard");
      $("#kpiDocs").textContent = num(data.total_documents);
      $("#kpiDocsSub").textContent = Object.entries(data.by_file_type).map(([k, v]) => `${v} ${k.toUpperCase()}`).join(" · ") || "No uploads yet";
      $("#kpiPii").textContent = num(data.total_pii);
      $("#kpiPiiSub").textContent = data.total_documents ? `${(data.total_pii / data.total_documents).toFixed(1)} per document on average` : " ";
      $("#kpiMasked").textContent = num(data.masked_documents);
      $("#kpiMaskedSub").textContent = data.total_documents ? `${Math.round((data.masked_documents / data.total_documents) * 100)}% of all documents` : " ";
      $("#kpiWithPii").textContent = num(data.documents_with_pii);
      $("#kpiWithPiiSub").textContent = data.total_documents ? `${Math.round((data.documents_with_pii / data.total_documents) * 100)}% contained sensitive data` : " ";
      barChart($("#categoryChart"), data.by_category);
      donutChart($("#donutChart"), data.by_category);
      columnChart($("#dailyChart"), data.daily);
      renderRecent($("#recentList"), data.recent, "No documents yet. Upload your first file.");
    } catch (e) {
      showGlobalError(e.message);
      ["#categoryChart", "#donutChart", "#dailyChart"].forEach((s) => emptyChart($(s), "Data unavailable"));
      $("#recentList").replaceChildren(el("li", { class: "muted", text: "Data unavailable" }));
    }
  }

  function renderRecent(list, docs, emptyText) {
    list.replaceChildren();
    if (!docs.length) { list.appendChild(el("li", { class: "muted", text: emptyText })); return; }
    docs.forEach((d) => {
      const type = (d.original_filename.split(".").pop() || "").toLowerCase();
      list.appendChild(el("li", {}, [
        el("a", { class: "row-link", href: `/result/${d.id}` }, [
          fileIcon(type),
          el("div", { class: "grow" }, [el("span", { class: "name", text: d.original_filename }),
            el("span", { class: "meta", text: `${fmtDate(d.uploaded_at)} · ${d.total_pii} PII` })]),
        ]),
        statusBadge(d.status),
      ]));
    });
  }

  // ------------------------------------------------------------ upload
  function initUpload() {
    const maxMB = Number(document.body.dataset.maxMb || 10);
    const input = $("#fileInput"), dz = $("#dropzone"), btn = $("#processBtn"), err = $("#uploadError");
    let file = null;

    const setError = (msg) => { err.textContent = msg; err.classList.toggle("hidden", !msg); };
    const setStep = (name, state, text) => {
      const li = $(`#steps li[data-step="${name}"]`);
      li.classList.remove("running", "done", "error");
      if (state) li.classList.add(state);
      $(".step-state", li).textContent = text;
    };
    const resetSteps = () => ["upload", "detect", "mask"].forEach((s) => setStep(s, null, "Waiting"));

    function choose(f) {
      setError(""); $("#resultSummary").classList.add("hidden"); resetSteps();
      file = null; btn.disabled = true; $("#fileCard").classList.add("hidden");
      if (!f) return;
      const ext = (f.name.split(".").pop() || "").toLowerCase();
      if (!["pdf", "txt"].includes(ext) || f.name.indexOf(".") === -1) return setError("Unsupported file type. Only PDF and TXT files are allowed.");
      if (f.size === 0) return setError("The file is empty (0 bytes).");
      if (f.size > maxMB * 1024 * 1024) return setError(`File is too large. Maximum size is ${maxMB} MB.`);
      file = f;
      $("#fileName").textContent = f.name;
      $("#fileMeta").textContent = `${ext.toUpperCase()} · ${fmtBytes(f.size)} · ready to scan`;
      $("#fileCard").classList.remove("hidden");
      btn.disabled = false;
    }

    input.addEventListener("change", () => choose(input.files[0]));
    $("#clearFile").addEventListener("click", () => { input.value = ""; choose(null); });
    ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("drag"); }));
    ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("drag"); }));
    dz.addEventListener("drop", (e) => { if (e.dataTransfer.files.length) choose(e.dataTransfer.files[0]); });

    $("#uploadForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!file) return;
      btn.disabled = true; setError(""); resetSteps();
      let step = "upload", docId = null;
      try {
        setStep("upload", "running", "Uploading…");
        const fd = new FormData(); fd.append("file", file);
        const up = await api("/api/upload", { method: "POST", body: fd });
        docId = up.data.document_id;
        $("#fileMeta").textContent = `Uploaded · document #${docId}`;
        setStep("upload", "done", "Uploaded");

        step = "detect"; setStep("detect", "running", "Scanning…");
        const det = await postJSON("/api/detect", { document_id: docId });
        if (det.data.status === "no_text") {
          setStep("detect", "error", "No text");
          setStep("mask", null, "Skipped");
          return showSummary(docId, det.data, null, det.message);
        }
        setStep("detect", "done", `${det.data.total} found`);

        step = "mask"; setStep("mask", "running", "Masking…");
        const mk = await postJSON("/api/mask", { document_id: docId });
        setStep("mask", "done", "Protected");
        showSummary(docId, det.data, mk.data, null);
      } catch (ex) {
        setStep(step, "error", "Failed");
        setError(ex.message);
        if (docId) $("#fileMeta").textContent = `Document #${docId} · processing failed`;
      } finally {
        btn.disabled = !file;
      }
    });

    function showSummary(docId, det, mask, warning) {
      const box = $("#resultSummary");
      box.classList.remove("hidden", "warn");
      const chips = $("#rsChips"); chips.replaceChildren();
      const note = $("#rsNote");
      $("#rsView").href = `/result/${docId}`;
      if (warning) {
        box.classList.add("warn");
        $("#rsTitle").textContent = "No extractable text";
        $("#rsText").textContent = warning;
        $("#rsDownload").classList.add("hidden");
        note.classList.add("hidden");
        return;
      }
      $("#rsTitle").textContent = det.total ? "Document protected" : "No sensitive information found";
      $("#rsText").textContent = det.total
        ? `${det.total} sensitive item(s) detected and masked. The original file is preserved unchanged.`
        : "The scan found no supported PII. A protected copy was still generated for download.";
      CATS.forEach((c) => { if (det.by_category[c]) chips.appendChild(catTag(c, det.by_category[c])); });
      $("#rsDownload").classList.remove("hidden");
      $("#rsDownload").href = mask.download_url;
      note.textContent = mask.note || ""; note.classList.toggle("hidden", !mask.note);
    }
  }

  // ------------------------------------------------------------ results
  async function initResult() {
    const docId = document.body.dataset.docId;
    if (!docId) return showPicker();
    try {
      const { data } = await api(`/api/documents/${docId}?include_preview=1`);
      renderResult(data);
    } catch (e) {
      showEmpty(e.status === 404 ? "Document not found" : "Could not load results", e.message);
    }
  }

  function showEmpty(title, text) {
    $("#emptyTitle").textContent = title; $("#emptyText").textContent = text;
    $("#emptyState").classList.remove("hidden"); $("#resultView").classList.add("hidden");
  }

  async function showPicker() {
    try {
      const { data } = await api("/api/documents");
      const docs = data.filter((d) => ["detected", "masked"].includes(d.status));
      if (!docs.length) return showEmpty("No results yet", "Upload a document to see detection results here.");
      $("#docPicker").classList.remove("hidden");
      renderRecent($("#pickerList"), docs.slice(0, 20), "");
    } catch (e) { showEmpty("Could not load documents", e.message); }
  }

  function renderResult(d) {
    if (d.status === "no_text") return showEmpty("No extractable text", `“${d.original_filename}” is empty or is a scanned/image-only PDF, so there is nothing to detect.`);
    if (d.status === "failed") return showEmpty("Processing failed", d.error_message || "This document could not be processed.");

    $("#resultView").classList.remove("hidden");
    $("#docName").textContent = d.original_filename;
    $("#docMeta").textContent = `Document #${d.id} · ${d.file_type.toUpperCase()} · ${fmtBytes(d.file_size_bytes)}`
      + (d.page_count ? ` · ${d.page_count} page(s)` : "") + ` · uploaded ${fmtDate(d.uploaded_at)}`;
    $("#docStatus").replaceWith(Object.assign(statusBadge(d.status), { id: "docStatus" }));
    $("#rTotal").textContent = num(d.total_pii);
    $("#rTotalSub").textContent = d.status === "uploaded" ? "Not scanned yet" : `Status: ${STATUS_LABELS[d.status]}`;
    $("#pdfNote").classList.toggle("hidden", d.file_type !== "pdf");

    const counts = $("#catCounts"); counts.replaceChildren();
    CATS.forEach((c) => counts.appendChild(el("div", { class: "cat-count", "data-cat": c }, [
      el("span", { text: CAT_LABELS[c] }), el("strong", { text: num(d.by_category[c]) })])));

    // actions
    const dl = $("#downloadBtn"), mb = $("#maskBtn");
    if (d.downloadable) { dl.href = `/api/download/${d.id}`; dl.classList.remove("disabled"); mb.classList.add("hidden"); }
    else { dl.removeAttribute("href"); dl.classList.add("disabled"); mb.classList.remove("hidden"); }
    mb.onclick = async () => {
      mb.disabled = true; $("span", mb).textContent = "Processing…";
      try {
        await postJSON("/api/detect", { document_id: d.id });
        await postJSON("/api/mask", { document_id: d.id });
        window.location.reload();
      } catch (e) { showGlobalError(e.message); mb.disabled = false; $("span", mb).textContent = "Mask now"; }
    };

    // previews
    const legend = $("#legend"); legend.replaceChildren();
    CATS.forEach((c) => { if (d.by_category[c]) legend.appendChild(catTag(c, d.by_category[c])); });
    if (!legend.children.length) legend.appendChild(el("span", { class: "muted", text: d.status === "uploaded" ? "Run a scan to highlight sensitive items" : "No sensitive items detected" }));

    if (d.preview) {
      $("#truncNote").classList.toggle("hidden", !d.preview.truncated);
      renderHighlighted($("#originalPreview"), d.preview.original_text, d.preview.spans, false);
      renderHighlighted($("#maskedPreview"), d.preview.masked_text, d.preview.spans, true);
    } else {
      $("#originalPreview").textContent = "Preview is available after the document is scanned.";
      $("#maskedPreview").textContent = "—";
    }

    // detection table (masked values only)
    const tb = $("#detTable"); tb.replaceChildren();
    if (!d.detections.length) tb.appendChild(el("tr", {}, el("td", { colspan: 5, class: "muted", text: "No sensitive items detected." })));
    d.detections.forEach((x, i) => tb.appendChild(el("tr", {}, [
      el("td", { text: i + 1 }), el("td", {}, catTag(x.category)),
      el("td", { class: "mono", text: x.masked_value }),
      el("td", {}, el("span", { class: `conf ${x.confidence}`, text: x.confidence })),
      el("td", { class: "muted", text: `chars ${x.start_offset}–${x.end_offset}` }),
    ])));
  }

  /** Build highlighted text safely. For masked text, offsets shift by the
   *  length difference between each original and masked value. */
  function renderHighlighted(pre, text, spans, masked) {
    pre.replaceChildren();
    if (!text.trim()) { pre.textContent = "(empty)"; return; }
    let cursor = 0, shift = 0;
    const sorted = spans.slice().sort((a, b) => a.start - b.start);
    for (const s of sorted) {
      const origLen = s.end - s.start;
      const start = masked ? s.start + shift : s.start;
      const end = masked ? start + s.masked_value.length : s.end;
      if (start < cursor || end > text.length) break;
      pre.appendChild(document.createTextNode(text.slice(cursor, start)));
      pre.appendChild(el("mark", { "data-cat": s.category, title: CAT_LABELS[s.category], text: text.slice(start, end) }));
      cursor = end;
      if (masked) shift += s.masked_value.length - origLen;
    }
    pre.appendChild(document.createTextNode(text.slice(cursor)));
  }

  // ------------------------------------------------------------ history
  async function initHistory() {
    const body = $("#historyBody"), search = $("#historySearch"), filter = $("#statusFilter");
    let docs = [];
    try { docs = (await api("/api/documents")).data; }
    catch (e) {
      showGlobalError(e.message);
      body.replaceChildren(el("tr", {}, el("td", { colspan: 7, class: "muted", text: "History unavailable." })));
      return;
    }
    function render() {
      const q = search.value.trim().toLowerCase(), st = filter.value;
      const rows = docs.filter((d) => (!q || d.original_filename.toLowerCase().includes(q)) && (!st || d.status === st));
      $("#historyCount").textContent = `${rows.length} of ${docs.length} document(s)`;
      body.replaceChildren();
      if (!rows.length) {
        body.appendChild(el("tr", {}, el("td", { colspan: 7, class: "muted", text: docs.length ? "No documents match your filters." : "No documents yet. Upload one to get started." })));
        return;
      }
      rows.forEach((d) => {
        const cats = el("div", { class: "mini-cats" });
        CATS.forEach((c) => { if (d.by_category[c]) cats.appendChild(catTag(c, d.by_category[c])); });
        if (!cats.children.length) cats.appendChild(el("span", { class: "muted", text: "—" }));
        const actions = el("div", { class: "actions" }, [
          el("a", { class: "btn btn-outline btn-sm", href: `/result/${d.id}`, text: "View" }),
          d.downloadable ? el("a", { class: "btn btn-primary btn-sm", href: `/api/download/${d.id}`, text: "Download" }) : null,
        ]);
        body.appendChild(el("tr", {}, [
          el("td", { class: "mono", text: `#${d.id}` }),
          el("td", {}, el("div", { class: "doc-cell" }, [fileIcon(d.file_type), el("div", {}, [
            el("strong", { text: d.original_filename }),
            el("span", { class: "muted", text: `${d.file_type.toUpperCase()} · ${fmtBytes(d.file_size_bytes)}` })])])),
          el("td", { class: "muted", text: fmtDate(d.uploaded_at) }),
          el("td", {}, el("strong", { text: num(d.total_pii) })),
          el("td", {}, cats),
          el("td", {}, statusBadge(d.status)),
          el("td", {}, actions),
        ]));
      });
    }
    search.addEventListener("input", render);
    filter.addEventListener("change", render);
    render();
  }

  // ------------------------------------------------------------ boot
  document.addEventListener("DOMContentLoaded", () => {
    initShell();
    const page = document.body.dataset.page;
    if (page === "dashboard") initDashboard();
    else if (page === "upload") initUpload();
    else if (page === "result") initResult();
    else if (page === "history") initHistory();
  });
})();
