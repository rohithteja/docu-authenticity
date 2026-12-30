"""One page per request. Keep the score, evidence and visualisations together."""

import base64
import hashlib
import io
import logging
import re
from functools import lru_cache

import cv2
import numpy as np
import pymupdf as pdf
from PIL import ExifTags, Image, ImageOps
from rapidocr_onnxruntime import RapidOCR

import provenance
from jpeg_model import recompression
from methods import finding
from vision import T, ai_signal, clone_mask, compression, features, predict, sd1_watermark

logger = logging.getLogger(__name__)
MAX_PIXELS = 20_000_000
MAX_SIDE = 1600


class InputError(Exception):
    pass


@lru_cache
def ocr_engine():
    return RapidOCR()


def encode(a, lossless=False, quality=95):
    ext = ".png" if lossless else ".jpg"
    data = cv2.imencode(ext, a, [] if lossless else [cv2.IMWRITE_JPEG_QUALITY, quality])[1]
    return ("data:image/png;base64," if lossless else "data:image/jpeg;base64,") + base64.b64encode(
        data
    ).decode()


def preview_views(images, hosted):
    """Fit the five base64 previews in a buffered response without rescaling inference."""
    # Leave space for metadata, evidence and JSON framing under Vercel's 4.5 MB limit.
    budget = 3_900_000
    max_side = max(images["Original"].shape[:2])
    for limit, quality in [(max_side, 95), (1200, 83), (900, 76), (640, 70)]:
        views = {}
        scale = min(1, limit / max_side)
        for key, image in images.items():
            mask = key == "Mask"
            if scale < 1:
                image = cv2.resize(
                    image,
                    None,
                    fx=scale,
                    fy=scale,
                    interpolation=cv2.INTER_NEAREST if mask else cv2.INTER_AREA,
                )
            views[key] = encode(image, lossless=mask, quality=quality)
            if hosted and sum(map(len, views.values())) > budget:
                break
        else:
            return views
    raise InputError("The previews are too large. Try a smaller image.")


def inspect_pdf(raw, page_no, add, meta):
    with pdf.open(stream=raw, filetype="pdf") as doc:
        if doc.needs_pass:
            raise InputError("This PDF is password protected. Choose an unlocked copy.")
        if not 0 <= page_no < doc.page_count or doc.xref_length() > 50000:
            raise InputError("Page unavailable or PDF object limit exceeded.")
        page = doc[page_no]
        width, height = page.rect.width, page.rect.height
        if min(width, height) <= 0 or max(width, height) / min(width, height) > 12:
            raise InputError("Unsupported page dimensions.")
        scale = min(3, 1400 / max(width, height))
        pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csRGB, alpha=False)
        rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)
        text = page.get_text()[:100000]
        fonts = sorted({f[3] for f in page.get_fonts()})
        revisions = doc.version_count
        meta.update(
            {
                "PDF version": doc.metadata.get("format"),
                "Revisions": revisions,
                "Objects (xref slots)": doc.xref_length() - 1,
                "Streams": sum(doc.xref_is_stream(i) for i in range(1, doc.xref_length())),
                "Optional layers": len(doc.get_ocgs()),
                "Fonts": ", ".join(fonts[:15]) or "None",
                "XMP packet": "Present" if doc.xref_xml_metadata() else "Absent",
            }
        )
        for k in ("title", "author", "producer", "creator", "creationDate", "modDate"):
            if doc.metadata.get(k):
                meta[k.capitalize()] = doc.metadata[k][:180]
        add(
            "PDF objects and metadata",
            f"{meta['Objects (xref slots)']} xref slots, {meta['Streams']} streams, {meta['Optional layers']} optional layers and {len(fonts)} page fonts. See File details for metadata.",
            "PyMuPDF",
        )
        try:
            sigs = provenance.signatures(raw)
            if not sigs:
                add(
                    "No PDF signature",
                    "The PDF has no embedded signature.",
                    "pyHanko",
                    group="Origin",
                )
            for sig in sigs:
                trust = (
                    "Demo certificate trusted locally."
                    if sig["trusted"]
                    else "Signer outside the demo trust store."
                )
                if not sig["intact"] or sig["coverage"] not in ("ENTIRE_REVISION", "ENTIRE_FILE"):
                    add(
                        "Signature integrity issue",
                        "Digest, signature or coverage check failed.",
                        "pyHanko",
                        -32,
                        "Origin",
                    )
                elif not sig["whole"]:
                    add(
                        "Changes after signing",
                        f"{sig['issuer']} signed an earlier revision. The signature is intact but excludes later changes. {trust}",
                        "pyHanko",
                        -16,
                        "Origin",
                    )
                else:
                    add(
                        "Signed file intact",
                        f"{sig['issuer']} signed the entire file. {trust}",
                        "pyHanko",
                        15 if sig["trusted"] else 0,
                        "Origin",
                    )
        except Exception as exc:  # noqa: BLE001 - isolate optional native checks
            logger.warning("PDF check skipped (%s)", type(exc).__name__)
            add(
                "Signature check unavailable",
                "The offline validator could not process this PDF.",
                "pyHanko",
                status="Unavailable",
                group="Origin",
            )
        if revisions > 1:
            try:
                meta.update(provenance.revisions(raw))
            except Exception as exc:  # noqa: BLE001 - isolate optional native checks
                logger.warning("Revision history unavailable (%s)", type(exc).__name__)
        add(
            "Revision history",
            f"Version count: {revisions}. Incremental saves can include signing, form filling or edits.",
            "PyMuPDF + pyHanko",
        )
        traces = page.get_texttrace()
        if len(traces) > 5000:
            raise InputError("Too many text runs to inspect on this page.")
        log = page.get_bboxlog()
        spans = []
        hidden = 0
        for trace in traces:
            box = pdf.Rect(trace["bbox"])
            if trace["type"] == 3 or trace["opacity"] < 0.1:
                hidden += 1
                continue
            value = "".join(chr(c[0]) for c in trace["chars"] if 0 <= c[0] <= 0x10FFFF).strip()
            if box.get_area() and value:
                spans.append((box, value, trace["seqno"], trace["font"]))
        overlays = []
        for i, (rect, old, seq, font) in enumerate(spans[:1000]):
            if not re.search(r"\d", old):
                continue
            for newbox, new, seq2, font2 in spans[i + 1 :]:
                if (
                    old == new
                    or not re.search(r"\d", new)
                    or (rect & newbox).get_area() < 0.45 * min(rect.get_area(), newbox.get_area())
                ):
                    continue
                if any(
                    kind in ("fill-path", "fill-image")
                    and (rect & pdf.Rect(b)).get_area() > 0.6 * rect.get_area()
                    for kind, b in log[seq + 1 : seq2]
                ):
                    area = (rect | newbox) * page.rotation_matrix
                    overlays.append((old[:40], new[:40], font, font2, [v * scale for v in area]))
                    break
            if len(overlays) == 10:
                break
        if hidden:
            add(
                "Invisible text",
                f"{hidden} transparent or invisible text runs. OCR layers often use this technique.",
                "PDF rendering modes",
            )
        if not overlays:
            add(
                "Text and layout",
                f"{len(spans)} visible text runs, {len(fonts)} fonts. No covered numeric replacements found in the inspected runs.",
                "PDF paint order",
            )
        anchors = [
            ("INVOICE", 0.85, 0.08),
            ("BILL TO", 0.11, 0.215),
            ("Description", 0.15, 0.355),
            ("Subtotal", 0.56, 0.59),
            ("Total due", 0.58, 0.695),
            ("PAYMENT TERMS", 0.15, 0.62),
        ]
        hits = 0
        for term, x, y in anchors:
            for r in page.search_for(term)[:20]:
                b = r * page.rotation_matrix
                if (
                    abs((b.x0 + b.x1) / 2 / width - x) < 0.06
                    and abs((b.y0 + b.y1) / 2 / height - y) < 0.05
                ):
                    hits += 1
                    break
        add(
            "Template similarity",
            f"{hits}/6 labels align with the Meridian invoice template. Other layouts are unscored.",
            "Spatial anchor matching",
        )
        packet = doc.get_xml_metadata()[:50000]
        meta.update(provenance.xmp_fields(packet))
        return rgb, doc.page_count, text, overlays, packet


def inspect_image(raw, meta):
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ("JPEG", "PNG", "WEBP") or getattr(im, "is_animated", False):
            raise InputError("Use a PDF or a still PNG, JPG or WebP image.")
        if (
            im.width * im.height > MAX_PIXELS
            or min(im.size) < 64
            or max(im.size) > 12000
            or max(im.size) > 12 * min(im.size)
        ):
            raise InputError(
                "Use an image between 64 pixels per side and 20 megapixels with standard proportions."
            )
        mime = Image.MIME[im.format]
        meta["Original size"] = f"{im.width} × {im.height} px"
        exif = im.getexif()
        meta["EXIF fields"] = len(exif)
        for tag in [271, 272, 305, 306]:
            if tag in exif:
                meta[ExifTags.TAGS[tag]] = str(exif[tag])[:120]
        xmp = im.info.get("xmp", im.info.get("XML:com.adobe.xmp", ""))
        meta["XMP packet"] = "Present" if xmp else "Absent"
        meta.update(provenance.xmp_fields(xmp))
        description = str(xmp)[:50000] + " " + str(im.info.get("Description", ""))[:5000]
        table = None
        if im.format == "JPEG":
            table = im.quantization.get(0)
            meta["Quantization tables"] = len(im.quantization)
        view = ImageOps.exif_transpose(im).convert("RGBA")
        back = Image.new("RGB", view.size, "white")
        back.paste(view, mask=view.getchannel("A"))
        marker = b"DOCU-AI-DEMO-v1"
        bits = np.array(back.crop((0, 0, len(marker) * 8, 1)))[0, :, 2] & 1
        marked = np.packbits(bits).tobytes() == marker
        sd_marker = sd1_watermark(np.asarray(back))
        resized = max(back.size) > MAX_SIDE
        back.thumbnail((MAX_SIDE, MAX_SIDE))
        return np.array(back), mime, description, marked, resized, table, sd_marker


def analyze(raw, page_no=0, *, hosted=False):
    findings, meta = [], {}

    def add(title, detail, method, points=0, group="Structure", status="Ran"):
        findings.append(finding(title, detail, method, points, group, status))

    is_pdf = b"%PDF-" in raw[:1024] and not raw.startswith((b"\xff\xd8", b"\x89PNG", b"RIFF"))
    pages, text, overlays, marked = 1, "", [], False
    if is_pdf:
        mime = "application/pdf"
        rgb, pages, text, overlays, description = inspect_pdf(raw, page_no, add, meta)
    else:
        rgb, mime, description, marked, resized, table, sd_marker = inspect_image(raw, meta)
        add(
            "Image metadata",
            f"{meta['EXIF fields']} EXIF fields. XMP packet {meta['XMP packet'].lower()}. See File details for selected values.",
            "EXIF + XMP",
            group="Origin",
        )
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    if min(h, w) < 64 or max(h, w) > 12 * min(h, w):
        raise InputError("Page too small to analyse.")
    try:
        lines = ocr_engine()(bgr)[0] or []
        visible = "\n".join(line[1] for line in lines)
    except Exception as exc:  # noqa: BLE001 - isolate optional native checks
        logger.warning("OCR unavailable (%s)", type(exc).__name__)
        add(
            "OCR unavailable",
            "The recognition model could not read this page.",
            "PP-OCRv3",
            status="Unavailable",
        )
        lines, visible = [], ""

    def clean(s):
        return re.sub(r"[^a-z0-9]", "", s.lower())

    if text.strip() and visible:
        tokens = {clean(v) for v in text.split() if len(clean(v)) >= 4}
        rendered = clean(visible)
        hits = sum(t in rendered for t in tokens)
        add(
            "Rendered text comparison",
            f"{hits} of {len(tokens)} distinct PDF tokens (4+ characters) also appear in OCR. Recognition errors and invisible layers can cause differences.",
            "PP-OCRv3 + PyMuPDF",
        )
    elif not any(f["title"] == "OCR unavailable" for f in findings):
        add(
            "Rendered text",
            f"{len(lines)} OCR regions. "
            + ("No text layer for comparison." if visible else "No readable OCR output."),
            "PP-OCRv3",
        )
    heat = np.zeros_like(gray)
    if overlays:
        old, new, font, font2, _ = overlays[0]
        confirmed = clean(new) in clean(visible) and clean(old) not in clean(visible)
        detail = f"A later drawing covers “{old}” with “{new}”. "
        detail += "OCR confirms the replacement." if confirmed else "Verify both values visually."
        add("Overwritten amount", detail, "PDF paint order + PP-OCRv3", -24 if confirmed else -17)
        if font != font2:
            add(
                "Font inconsistency",
                f"{font2} replaces {font} at the same position.",
                "PDF font analysis",
                -6,
            )
        for *_, (x1, y1, x2, y2) in overlays:
            cv2.rectangle(heat, (int(x1) - 9, int(y1) - 8), (int(x2) + 9, int(y2) + 8), 255, -1)

    x, ela, noise = features(gray)
    scanned = (
        not (is_pdf and len(text) > 50)
        and 0.65 < float(np.median(x[:, :, 0])) < 8
        and gray.mean() > 145
    )
    decoded = provenance.read_codes(gray)
    if scanned:
        p = predict(x)
        likelihood = 1 - p[:, :, 0]
        # High-contrast finder patterns look anomalous to a paper-texture model.
        for code in decoded:
            pos = code.position
            corners = [pos.top_left, pos.top_right, pos.bottom_left, pos.bottom_right]
            xs, ys = [p.x // T for p in corners], [p.y // T for p in corners]
            likelihood[max(0, min(ys)) : max(ys) + 1, max(0, min(xs)) : max(xs) + 1] = 0
        if decoded:
            add(
                "Barcode region excluded",
                "The tile model skips decoded barcodes. Their payloads are checked separately.",
                "ZXing bounding boxes",
                group="Pixels",
            )
        counts, labels, stats, _ = cv2.connectedComponentsWithStats(
            (likelihood > 0.65).astype("uint8")
        )
        keep = [i for i in range(1, counts) if 4 <= stats[i, 4] < likelihood.size * 0.25]
        selected = np.isin(labels, keep)
        signal = (np.where(selected, likelihood, np.minimum(likelihood, 0.45)) * 255).astype(
            "uint8"
        )
        heat = np.maximum(heat, signal.repeat(T, 0).repeat(T, 1)[:h, :w])
        if keep:
            name = "Splicing" if p[selected, 1].mean() > p[selected, 2].mean() else "Inpainting"
            add(
                name + " pattern",
                f"{int(selected.sum())} tiles show unusual compression or noise. Check the highlighted areas.",
                "Random forest · 48 trees",
                -23,
                "Pixels",
            )
        else:
            add(
                "Local manipulation scan",
                "No cluster reached the scan threshold.",
                "Random forest · 48 trees",
                group="Pixels",
            )
    else:
        add(
            "Scan model abstained",
            "The page falls outside the noisy, light-background scan profile used for training.",
            "Random forest · 48 trees",
            status="Abstained",
            group="Pixels",
        )
    if not is_pdf or not text.strip():
        mask, matches = clone_mask(gray)
        heat = np.maximum(heat, mask)
        add(
            "Copy-move pattern" if matches else "Copy-move check",
            f"{matches} matched features share a displacement. Repeated logos can also match."
            if matches
            else "No consistent group of duplicated keypoints.",
            "ORB + Hamming distance",
            -22 if matches else 0,
            "Pixels",
        )
    add(
        "Error level analysis",
        f"Mean recompression error {ela.mean():.2f} on an 8-bit scale. Inspect the ELA view for local changes.",
        "JPEG Q90",
        group="Pixels",
    )
    add(
        "Noise consistency",
        f"Mean residual {noise.mean():.2f}. The middle 80% of local noise ratios span {np.percentile(x[:, :, 2], 10):.2f}–{np.percentile(x[:, :, 2], 90):.2f}.",
        "Gaussian residual",
        group="Pixels",
    )
    if mime == "image/jpeg":
        vote = None if resized else recompression(gray, table)
        if vote is None:
            detail = "Needs an unscaled JPEG of at least 128 × 128 pixels with a luminance table."
        else:
            dips = compression(gray)
            cue = f" {dips} histogram gaps in the first AC band." if dips is not None else ""
            detail = f"Model favors {'repeated saves' if vote >= 0.5 else 'a single save'} on the original JPEG grid.{cue} An ordinary re-export can produce this pattern."
        add(
            "Double compression",
            detail,
            "Logistic regression · JPEG",
            group="Pixels",
            status="Ran" if vote is not None else "Abstained",
        )
    if not is_pdf:
        ai = None
        try:
            ai = ai_signal(rgb)
            info = (
                f"Synthetic class output {ai:.1%}. Trained on CIFAKE, unreliable for text and scans. Excluded from the score."
                if ai is not None
                else "Optional classifier available in the local edition."
                if hosted
                else "Optional weights missing. Run uv run --locked fetch_model.py."
            )
        except Exception as exc:  # noqa: BLE001 - optional model
            logger.warning("Image classifier unavailable (%s)", type(exc).__name__)
            info = "Model unavailable. Check the local ONNX installation."
        add(
            "AI image screening",
            info,
            "CapCheck ViT-B/16 · ONNX",
            group="Pixels",
            status="Ran" if ai is not None else "Unavailable",
        )
    try:
        state, sources = provenance.credentials(raw, mime, meta)
        add(
            "Content Credentials",
            state
            + (". Source declarations include " + ", ".join(sources) if sources else "")
            + ". Offline check.",
            "C2PA SDK",
            group="Origin",
            status="Unavailable" if state.startswith("Could not") else "Ran",
        )
        for claim, kind in [
            ("compositeWithTrainedAlgorithmicMedia", "AI-assisted editing"),
            ("trainedAlgorithmicMedia", "AI generation"),
        ]:
            if claim in sources:
                add(
                    "AI source declaration",
                    f"{kind} declared by the active manifest. {state}.",
                    "C2PA source assertions",
                    group="Origin",
                )
    except Exception as exc:  # noqa: BLE001 - optional native check
        logger.warning("Manifest check unavailable (%s)", type(exc).__name__)
        add(
            "Content Credentials",
            "Could not inspect the embedded manifest.",
            "C2PA SDK",
            group="Origin",
            status="Unavailable",
        )
    if re.search(
        "trainedAlgorithmicMedia|compositeWithTrainedAlgorithmicMedia|generativeFill|stable diffusion|midjourney",
        description,
        re.IGNORECASE,
    ):
        add(
            "AI editing metadata",
            "An AI generation or editing term appears in metadata. Self-reported and editable.",
            "XMP / description",
            group="Origin",
        )
    words = re.findall(
        r"\b(?:draft|sample|specimen|confidential|void)\b", visible + "\n" + text, re.IGNORECASE
    )
    add(
        "Watermarks",
        (
            "Visible label candidates: " + ", ".join(sorted({s.upper() for s in words})) + ". "
            if words
            else "No known visible label found. "
        )
        + (
            "Demo AI marker detected. This is a test tag only."
            if marked
            else "No demo AI marker detected. This check covers the local test tag only."
        ),
        "OCR keywords + blue-channel LSB",
        group="Origin",
    )
    if not is_pdf:
        add(
            "AI watermark check",
            {
                True: "The complete StableDiffusionV1 bit pattern matched. This marker can be copied.",
                False: "No exact StableDiffusionV1 marker. Many generators use other markers or none.",
                None: "Image too small for three complete repetitions of the test marker.",
            }[sd_marker],
            "Haar wavelet · SD v1",
            group="Origin",
            status="Ran" if sd_marker is not None else "Abstained",
        )
    codes = provenance.codes(decoded, visible)
    for i, (kind, info) in enumerate(codes):
        title, points = {
            "match": ("Signed QR matches", 5),
            "conflict": ("Signed QR mismatch", -14),
            "invalid": ("Invalid QR signature", -16),
            "unknown": ("Barcode detected", 0),
            "2ddoc": ("French 2D-Doc", 0),
        }[kind]
        add(
            title,
            info,
            "ZXing + py2ddoc"
            if kind == "2ddoc"
            else "ZXing + Ed25519"
            if kind != "unknown"
            else "ZXing",
            points if i == 0 else 0,
            "Origin",
        )
    if not codes:
        add("QR and 2D-Doc", "No readable barcode found.", "ZXing", group="Origin")
    valid = provenance.mrz(text + "\n" + visible)
    add(
        "Passport MRZ",
        {
            None: "No supported TD3 line found.",
            True: "All TD3 check digits match.",
            False: "Check digit mismatch. Verify OCR.",
        }[valid],
        "ICAO TD3 checksum",
        -6 if valid is False else 0,
        "Origin",
    )

    add(
        "File fingerprint",
        "A digest was computed for this file. Select a reference in File details to compare.",
        "SHA-256",
        group="Origin",
    )
    # Surface rare, relevant observations ahead of routine informational checks.
    priority = {
        "Content Credentials": "C2PA state" in meta,
        "Watermarks": marked,
        "French 2D-Doc": True,
        "Double compression": True,
        "AI source declaration": True,
        "AI editing metadata": True,
    }
    priority["AI watermark check"] = not is_pdf and sd_marker is True
    findings.sort(
        key=lambda f: (
            0 if f["points"] < 0 else 1 if priority.get(f["title"]) else 2,
            -abs(f["points"]),
        )
    )
    score = max(0, min(100, 75 + sum(f["points"] for f in findings)))
    mask = (heat >= 165).astype("uint8") * 255
    contours = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    boxes = [
        [x / w, y / h, a / w, b / h]
        for x, y, a, b in (
            cv2.boundingRect(c) for c in sorted(contours, key=cv2.contourArea, reverse=True)[:12]
        )
    ]
    shade = cv2.GaussianBlur(heat, (0, 0), 10)
    colors = cv2.applyColorMap(shade, cv2.COLORMAP_TURBO)
    alpha = (0.12 + 0.66 * shade.astype("float32") / 255)[:, :, None]
    overlay = (bgr * (1 - alpha) + colors * alpha).astype("uint8")
    views = preview_views(
        {
            "Original": bgr,
            "Heatmap": overlay,
            "Mask": mask,
            "ELA": np.clip(ela * 15, 0, 255).astype("uint8"),
            "Noise": np.clip(noise * 12, 0, 255).astype("uint8"),
        },
        hosted,
    )
    # This coarse ink map is only for comparing layout, not a reconstruction of text.
    layout = cv2.resize((gray < 190).astype("float32"), (16, 20), interpolation=cv2.INTER_AREA)
    return {
        "layout": np.rint(layout * 255).astype("uint8").ravel().tolist(),
        "score": score,
        "findings": findings,
        "meta": meta,
        "boxes": boxes,
        "views": views,
        "pages": pages,
        "page": page_no + 1,
        "mime": mime,
        "size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
