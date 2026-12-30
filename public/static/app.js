const $ = (id) => document.getElementById(id);
const icon = (name) =>
  '<svg class="glyph" aria-hidden="true"><use href="/static/icons.svg#' +
  name +
  '"/></svg>';
document
  .querySelectorAll("[data-i]")
  .forEach((i) => (i.outerHTML = icon(i.dataset.i)));
const examples = [
  [
    "invoice-revised.pdf",
    "Revised invoice",
    "PP-OCRv3 + PDF paint order",
    "file-pen-line",
  ],
  [
    "invoice-original.pdf",
    "Signed original",
    "pyHanko + Ed25519",
    "shield-check",
  ],
  [
    "invoice-splice.jpg",
    "Spliced scan",
    "Random forest · pasted total",
    "blend",
  ],
  [
    "erased-terms.jpg",
    "Erased terms",
    "Random forest · inpainting",
    "scan-search",
  ],
  ["recompressed.jpg", "Re-saved scan", "Logistic regression · JPEG", "image"],
  [
    "duplicate-stamp.png",
    "Duplicated stamp",
    "ORB · copy-move matching",
    "stamp",
  ],
  [
    "watermark-demo.png",
    "Watermarked draft",
    "C2PA + OCR + invisible marker",
    "droplet",
  ],
];
const viewIcons = ["image", "layers", "contrast", "scan-line", "waves"];
const viewTips = [
  "Rendered page with candidate areas",
  "Combined manipulation signals",
  "Binary candidate regions",
  "Magnified JPEG recompression error",
  "High-frequency residual",
];
let reference = null;
let current,
  source,
  mode,
  zoom,
  tab,
  loading = false;
const size = (n) =>
  n > 1048576
    ? (n / 1048576).toFixed(1) + " MB"
    : Math.max(1, Math.round(n / 1024)) + " KB";
function make(tag, label, cls) {
  const el = document.createElement(tag);
  if (label != null) el.textContent = label;
  if (cls) el.className = cls;
  return el;
}
function save(url, name) {
  const a = make("a");
  a.href = url;
  a.download = name;
  a.click();
  if (url.startsWith("blob:")) setTimeout(() => URL.revokeObjectURL(url), 2000);
}
function closeMenu() {
  $("examples").hidden = true;
  $("choose").setAttribute("aria-expanded", "false");
}
$("choose").onclick = () => {
  const menu = $("examples");
  if (!menu.hidden) return closeMenu();
  menu.replaceChildren();
  for (const [name, title, subtitle, symbol] of examples) {
    const b = make("button");
    b.innerHTML =
      icon(symbol) +
      "<span>" +
      title +
      "<small>" +
      subtitle +
      "</small></span>";
    if (source === name) b.insertAdjacentHTML("beforeend", icon("check"));
    b.onclick = () => load(name);
    menu.append(b);
  }
  menu.hidden = false;
  $("choose").setAttribute("aria-expanded", "true");
};
document.addEventListener("click", (e) => {
  if (!e.target.closest(".chooser")) closeMenu();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeMenu();
    if ($("viewer").classList.contains("full")) $("expand").click();
  }
});
$("upload").onclick = () => $("uploader").showModal();
$("drop").onclick = () => $("input").click();
$("input").onchange = (e) => {
  if (e.target.files[0]) load(e.target.files[0]);
  e.target.value = "";
};
document.querySelectorAll("dialog").forEach((d) => {
  d.querySelector(".close").onclick = () => d.close();
  d.addEventListener("click", (e) => {
    if (e.target === d) d.close();
  });
});
document.addEventListener("dragover", (e) => {
  e.preventDefault();
  if (!$("uploader").open && !loading) $("drag").hidden = false;
});
document.addEventListener("dragleave", (e) => {
  if (!e.relatedTarget) $("drag").hidden = true;
});
document.addEventListener("drop", (e) => {
  e.preventDefault();
  $("drag").hidden = true;
  if (e.dataTransfer.files[0]) load(e.dataTransfer.files[0]);
});
async function guide(scoring) {
  $("guide").showModal();
  const body = document.querySelector(".guidebody");
  body.scrollTop = scoring ? body.scrollHeight : 0;
  renderMethods($("guideMethods"));
  if (!$("metrics").children.length) {
    const m = await (await fetch("/api/metrics")).json();
    $("metrics").innerHTML =
      "<strong>Held-out synthetic scans</strong><br>" +
      m.train_docs +
      " training documents · " +
      m.test_docs +
      " test documents · " +
      m.test_tiles.toLocaleString("en-US") +
      " test tiles<br>Tile AUROC " +
      m.auroc.toFixed(3) +
      " · Average precision " +
      m.average_precision.toFixed(3) +
      "<br><strong>JPEG recompression</strong><br>" +
      m.jpeg.train_pairs +
      " training pairs · " +
      m.jpeg.test_pairs +
      " test pairs · AUROC " +
      m.jpeg.auroc.toFixed(3) +
      "<br>Both benchmarks use synthetic data. Neither evaluates the overall score.";
    if (scoring) body.scrollTop = body.scrollHeight;
  }
}
$("methods").onclick = () => guide(false);
$("scoreinfo").onclick = () => guide(true);
$("workspace").onclick = () => window.scrollTo(0, 0);
$("saveFile").onclick = () =>
  save(
    source instanceof File ? URL.createObjectURL(source) : "/samples/" + source,
    source.name || source,
  );
$("report").onclick = () => {
  const { views, layout, ...report } = current;
  if (reference) report.comparison = compareReference();
  report.filename = source.name || source;
  report.scoring =
    "Verity v0.2 · 75 + evidence points, clamped to 0–100. Page-level screening only.";
  report.regions =
    "Normalized left, top, width, height. Candidate locations only.";
  save(
    URL.createObjectURL(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
    ),
    "verity-page-" + report.page + ".json",
  );
};
$("expand").onclick = () => {
  const expanded = $("viewer").classList.toggle("full");
  $("expand").innerHTML = icon(expanded ? "shrink" : "expand");
  setZoom(1);
};
$("prev").onclick = () => load(source, current.page - 2);
$("next").onclick = () => load(source, current.page);
$("less").onclick = () => setZoom(zoom - 0.25);
$("more").onclick = () => setZoom(zoom + 0.25);
$("fit").onclick = $("ratio").onclick = () => setZoom(1);
function setZoom(value) {
  zoom = Math.min(4, Math.max(0.5, value));
  $("ratio").textContent = Math.round(zoom * 100) + "%";
  $("less").disabled = zoom <= 0.5;
  $("more").disabled = zoom >= 4;
  fit();
}
function fit() {
  if (!current || !$("image").naturalWidth) return;
  const view = $("scroll"),
    img = $("image"),
    paper = $("paper");
  const ratio = img.naturalWidth / img.naturalHeight;
  const width =
    Math.min(view.clientWidth - 48, (view.clientHeight - 85) * ratio) * zoom;
  paper.style.width = width + "px";
  paper.style.marginTop =
    Math.max(22, (view.clientHeight - 46 - width / ratio) / 2) + "px";
}
new ResizeObserver(fit).observe($("scroll"));
$("image").onload = fit;
function showView(name) {
  mode = name;
  $("views").replaceChildren();
  ["Original", "Heatmap", "Mask", "ELA", "Noise"].forEach((v, i) => {
    const b = make("button");
    b.innerHTML = icon(viewIcons[i]) + v;
    b.title = viewTips[i];
    b.classList.toggle("active", mode === v);
    b.onclick = () => showView(v);
    $("views").append(b);
  });
  const caption = $("viewExplanation");
  caption.hidden = mode === "Original";
  caption.textContent =
    {
      Heatmap:
        "Warmer colors mark stronger signals from PDF overlays, repeated keypoints or scan tiles. Colors are relative.",
      Mask: "White pixels mark candidate areas. Black means no area was selected by the checks that ran.",
      ELA: "Error level analysis · JPEG quality 90. Bright pixels changed most after recompression. Ordinary edges can also glow.",
      Noise:
        "Gaussian residual · Bright pixels differ most from a blurred copy. Look for abrupt texture changes.",
    }[mode] || "";
  $("image").src = current.views[mode];
  $("image").alt = mode + " preview";
  $("boxes").hidden = mode !== "Original";
  $("boxes").replaceChildren();
  current.boxes.forEach(([x, y, w, h], i) => {
    const b = make("div", null, "box");
    Object.assign(b.style, {
      left: x * 100 + "%",
      top: y * 100 + "%",
      width: w * 100 + "%",
      height: h * 100 + "%",
    });
    b.append(make("span", i + 1));
    $("boxes").append(b);
  });
}
function display() {
  const r = current,
    pdf = r.mime === "application/pdf";
  $("dashboard").hidden = false;
  $("filename").textContent = source.name || source;
  $("filedesc").textContent = [
    source instanceof File ? "Uploaded file" : "Example",
    size(r.size),
    pdf
      ? r.pages + (r.pages === 1 ? " page" : " pages")
      : r.meta["Original size"],
  ].join("  ·  ");
  $("fileicon").className = pdf ? "pdf" : "";
  $("fileicon").innerHTML = icon(pdf ? "file-text" : "file-image");
  for (const k of ["prev", "page", "next"]) $(k).hidden = r.pages === 1;
  $("page").textContent = r.page + " / " + r.pages;
  $("prev").disabled = r.page === 1;
  $("next").disabled = r.page === r.pages;
  setZoom(1);
  showView("Original");
  $("scroll").scrollTo(0, 0);
  const flags = r.findings.filter((f) => f.points < 0);
  const trusted = r.findings.some(
    (f) => f.title === "Signed file intact" && f.points > 0,
  );
  const tier = r.score < 40 ? 0 : r.score < 70 ? 1 : trusted ? 2 : 3;
  $("summary").className = ["red", "amber", "green", "unverified"][tier];
  $("score").textContent = r.score;
  $("arc").style.strokeDasharray = r.score + " 100";
  $("verdict").innerHTML =
    icon(
      ["triangle-alert", "circle-alert", "circle-check", "circle-help"][tier],
    ) + ["High risk", "Needs review", "Low risk", "Unverified"][tier];
  const n = flags.length;
  $("reason").textContent = n
    ? n +
      (n === 1 ? " concern" : " concerns") +
      " found. " +
      (r.boxes.length
        ? "Review the highlighted " +
          (r.boxes.length === 1 ? "area" : "areas") +
          " before accepting this " +
          (pdf ? "document." : "image.")
        : "Check the flagged evidence before relying on this file.")
    : trusted
      ? "The signature covers this file. Check the signer and the extracted details before relying on it."
      : "No scored inconsistencies found. The source may still be unverified.";
  tab = reference ? 2 : 0;
  renderList();
}
function compareReference() {
  const dot = (a, b) => a.reduce((v, n, i) => v + n * b[i], 0);
  const a = reference.layout,
    b = current.layout;
  const norm = Math.sqrt(dot(a, a) * dot(b, b));
  return {
    reference: reference.name,
    referencePage: reference.page,
    referenceSHA256: reference.sha256,
    identicalBytes: reference.sha256 === current.sha256,
    layoutSimilarity: norm ? Math.min(1, dot(a, b) / norm) : null,
  };
}
function referencePanel() {
  const wrap = make("section", null, "reference");
  wrap.append(make("strong", "Compare with a reference"));
  if (reference) {
    const comparison = compareReference();
    wrap.append(make("p", reference.name + " · page " + reference.page));
    const pct = comparison.layoutSimilarity;
    wrap.append(
      make(
        "b",
        (comparison.identicalBytes
          ? "Identical file bytes"
          : "Different file bytes") +
          " · " +
          (pct === null
            ? "No layout signal"
            : (pct > 0.999 && pct < 1 ? ">99.9" : (pct * 100).toFixed(1)) +
              "% layout similarity"),
      ),
    );
    wrap.append(
      make(
        "p",
        "SHA-256 compares the complete files. Cosine similarity compares ink density across a 16 × 20 grid on each selected page. Similar layouts can contain different amounts.",
      ),
    );
  } else
    wrap.append(
      make(
        "p",
        "Set this page as a reference, then open another file to compare its SHA-256 hash and page layout. The reference clears on reload.",
      ),
    );
  const set = make("button", reference ? "Replace reference" : "Use this page");
  set.onclick = () => {
    reference = {
      name: source.name || source,
      page: current.page,
      sha256: current.sha256,
      layout: current.layout,
    };
    renderList();
  };
  wrap.append(set);
  if (reference) {
    const clear = make("button", "Clear");
    clear.onclick = () => {
      reference = null;
      renderList();
    };
    wrap.append(clear);
  }
  return wrap;
}
function renderMethods(container) {
  container.replaceChildren();
  if (!current) return;
  const methods = new Map();
  for (const finding of current.findings) {
    if (!methods.has(finding.method)) methods.set(finding.method, finding);
  }
  const rank = (f) =>
    f.status !== "Ran"
      ? 3
      : f.kind === "Trained here"
        ? 0
        : f.kind.toLowerCase().includes("pretrained")
          ? 1
          : 2;
  for (const f of [...methods.values()].sort((a, b) => rank(a) - rank(b))) {
    const row = make("section", null, "method");
    const title = make("strong", f.method);
    const status = make(
      "span",
      f.status === "Ran" ? f.kind : f.status,
      f.status === "Ran" ? "tag" : "tag skipped",
    );
    row.append(title, status, make("p", f.explanation));
    if (f.status !== "Ran") row.append(make("small", f.detail));
    container.append(row);
  }
}
function renderList() {
  const r = current,
    flags = r.findings.filter((f) => f.points < 0);
  $("tabs").replaceChildren();
  ["All checks", "Flagged", "File details", "Methods"].forEach((s, i) => {
    const b = make("button", s, i === tab ? "active" : "");
    if (i === 1) b.append(make("span", flags.length));
    b.onclick = () => {
      tab = i;
      renderList();
    };
    $("tabs").append(b);
  });
  const list = $("list");
  list.replaceChildren();
  list.scrollTop = 0;
  if (tab === 3) {
    renderMethods(list);
    return;
  }
  if (tab === 2) {
    list.append(referencePanel());
    const meta = {
      Format: r.mime,
      Size: size(r.size),
      "SHA-256": r.sha256,
      ...r.meta,
    };
    for (const [k, v] of Object.entries(meta)) {
      const row = make("div", null, "meta");
      row.append(make("span", k), make("strong", v));
      list.append(row);
    }
    return;
  }
  if (tab === 1 && !flags.length)
    list.append(make("p", "No flags for this page.", "empty"));
  const symbols = {
    "Overwritten amount": "file-pen-line",
    "Changes after signing": "signature",
    "Signed QR mismatch": "qr-code",
    "Signed QR matches": "qr-code",
    "Font inconsistency": "type",
    "Signed file intact": "shield-check",
    "Copy-move pattern": "copy",
    Watermarks: "droplet",
    "Splicing pattern": "blend",
    "AI image screening": "cpu",
    "Revision history": "history",
    "Content Credentials": "badge-check",
  };
  (tab === 0 ? r.findings : flags).forEach((f, i) => {
    const d = make(
      "details",
      null,
      f.points < 0 ? "red" : f.points > 0 ? "green" : "neutral",
    );
    const summary = make("summary");
    const name = make("div", f.title, "checkname");
    name.append(
      make("small", f.method + (f.status === "Ran" ? "" : " · " + f.status)),
    );
    const sym = make("span", null, "sym");
    sym.innerHTML = icon(
      symbols[f.title] ||
        { Pixels: "scan-eye", Origin: "fingerprint", Structure: "scan-text" }[
          f.group
        ],
    );
    const points =
      f.points === 0 ? "" : (f.points > 0 ? "+" : "−") + Math.abs(f.points);
    summary.append(sym, name, make("span", points, "points"));
    summary.insertAdjacentHTML("beforeend", icon("chevron-down"));
    const p = make("p", f.detail);
    const explanation = make("span", null, "how");
    explanation.append(
      make("b", f.kind + " · "),
      document.createTextNode(f.explanation),
    );
    p.append(explanation);
    if (!f.points) p.append(make("small", "Informational · no score change"));
    d.append(summary, p);
    d.open = i === 0;
    list.append(d);
  });
}
async function load(file, index = 0) {
  if (loading) return;
  loading = true;
  closeMenu();
  $("uploader").close();
  $("guide").close();
  $("busy").hidden = false;
  $("error").hidden = true;
  try {
    const limit=Number(document.body.dataset.limitMb);
    if(file.size>limit*1024*1024)throw Error("Choose a file up to "+limit+" MB.");
    const res =
      file instanceof File
        ? await fetch("/api/analyze?page=" + index, {
            method: "POST",
            headers: { "Content-Type": "application/octet-stream" },
            body: file,
          })
        : await fetch("/api/example/" + file);
    if(res.status===413)throw Error("Upload too large. Choose a file up to "+limit+" MB.");
    if (!res.headers.get("content-type")?.includes("application/json"))
      throw Error("Analysis unavailable. Check the server and try again.");
    const result = await res.json();
    if (!res.ok) throw Error(result.error || "Analysis failed.");
    source = file;
    current = result;
    display();
  } catch (e) {
    $("error").textContent =
      e.message + (current ? " The previous result is still displayed." : "");
    $("error").hidden = false;
  } finally {
    loading = false;
    $("busy").hidden = true;
  }
}
load(examples[0][0]);
