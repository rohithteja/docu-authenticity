# Verity · Document authenticity screening

Check demo here: https://docu-authenticity.vercel.app/

Upload a PDF, JPEG, PNG or WebP to inspect a page, locate possible edits and see each contribution to a 0–100 screening score. The app runs on a CPU, either locally or in a hosted Flask function. The model guide is built into the dashboard.

**Quick demo** — Open **Examples → Signed original**, then **Revised invoice**. The first file scores 95. In the revision the visible total increases from EUR 4,860 to EUR 9,860. The signature still validates on the earlier bytes. The revised file scores 15. Expand the evidence and open **File details** to inspect the revision history.

[Two-minute presentation script](INTERVIEW.md) · [Evaluation results](models/metrics.json) · [Test suite](tests/test_pipeline.py)

## Run locally with uv

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) once. Extract the project ZIP or open a checkout, then run this command inside the folder containing `pyproject.toml`.

```bash
uv run --locked app.py
```

Open [the dashboard](http://127.0.0.1:5055/) and keep the terminal open. Stop with Ctrl+C. On macOS you can also double-click **Start Verity.command** after installing uv.

[uv](https://docs.astral.sh/uv/concepts/projects/sync/) manages Python 3.13, the virtual environment and the versions in [uv.lock](uv.lock). Allow network access for the first install. The two locally trained models, OCR runtime with weights, public verification keys, examples and UI assets are available with the base installation. Analysis runs locally without an API key, GPU or frontend build. Tested on macOS with Apple Silicon. Some minimal Linux installations may require system libraries for OpenCV.

**Optional AI image screening** uses a separate 87 MB ONNX model. Run this once before starting the server. It verifies the pinned SHA-256 hash and skips the download when the correct file exists.

```bash
uv run --locked fetch_model.py
```

The optional model is excluded from Git. Without it, the image classifier appears as unavailable. All other checks and the score work as usual.

## Deploy on Vercel

Use the repository root containing [app.py](app.py), [pyproject.toml](pyproject.toml), [uv.lock](uv.lock) and [vercel.json](vercel.json). Select **Flask** and leave the install command, build command and output directory at their defaults. Keep Vercel system environment variables enabled. If retrying an earlier failed deployment, use the new commit and redeploy without the old build cache. Do not install the optional ONNX classifier or training groups during deployment.

The [Flask deployment](https://vercel.com/docs/frameworks/backend/flask) serves assets from `public/static/`. Flask renders the homepage from `templates/` and handles the API. Hosted requests use a **4 MiB** upload cap to stay below the [default Vercel payload limit](https://vercel.com/docs/functions/limitations). Oversized preview sets are reduced after inference. The local cap remains 15 MiB. The hosted version sends documents to the server. Use the fictional samples or non-sensitive files and restrict access before sharing.

### Check the function size

```bash
uv run --locked scripts/check_bundle.py
```

This command downloads the locked Python 3.13 Linux x86-64 wheels into a temporary directory, measures uncompressed bytes and checks a 475 MiB project budget. The [standard Vercel Python function limit](https://vercel.com/docs/functions/runtimes/python) is 500 MB. The measured dependency footprint fell from 652.36 MiB to 447.01 MiB. Including app files and assets gives an estimated 449.94 MiB before platform overhead. Check the actual build log when deploying.

- Headless OpenCV provides the `cv2` API used here. The uv exclusion prevents RapidOCR from also installing the desktop OpenCV distribution. Keep the lockfile and use uv.
- PyMuPDF Lite provides PDF rendering and inspection without the separate layout and LLM packages.
- The CPU ONNX runtime runs the bundled OCR models. The optional 87 MB CapCheck weights stay local. The random forest and JPEG classifier remain available on Vercel.
- The hosted demo has the same scoring policy as the local app. The optional image classifier never contributes points.

## Try the seven cases

All files use the same analysis code as uploads. The server caches built-in examples only. Results below were measured locally. OCR and keypoint matching can vary between platforms.

| Example | Score | What to inspect |
|---|---:|---|
| [Signed original](samples/invoice-original.pdf) | 95 | The local demo certificate covers the file. The signed QR agrees with OCR. |
| [Revised invoice](samples/invoice-revised.pdf) | 15 | An opaque drawing covers an old amount, the font changes and the signed values disagree. |
| [Spliced scan](samples/invoice-splice.jpg) | 38 | A pasted total has a different noise distribution. Compare the heatmap and ELA. |
| [Erased terms](samples/erased-terms.jpg) | 57 | Inpainting removes payment instructions while leaving the QR fields intact. |
| [Duplicated stamp](samples/duplicate-stamp.png) | 58 | Two matching sets of ORB keypoints mark both instances. Direction is unknown. |
| [Re-saved scan](samples/recompressed.jpg) | 80 | The JPEG model detects repeated encoding. A routine re-export has no score penalty. |
| [Watermarked draft](samples/watermark-demo.png) | 80 | A C2PA signature binds a software creation declaration to the image. Its local test issuer is untrusted. Check the visible DRAFT label and the demo marker. |

**Inspect the methods.** Each evidence row gives the tool, observation, contribution and short explanation. The **Methods** tab shows the techniques selected for this file, including abstentions and unavailable models. [The coverage checklist](COVERAGE.md) maps all 24 topics to code, examples and limitations.

**Compare two documents.** Open the signed original. In **File details**, select **Use this page**. Open the revised invoice. Its overall layout is almost unchanged, but SHA-256 flags different file bytes. The browser keeps only the reference name, page number, digest and coarse layout vector until cleared or reloaded. Comparison is informational.

Use the download icon to save any example and upload it again under a different name. The API receives the bytes without a filename. **Export report** saves JSON with page number, SHA-256, metadata, contributions and normalized candidate boxes. Treat the report as sensitive since it can contain document values. Report coordinates use top-left origin and fractional x, y, width and height.

## How a request moves through the system

1. [Flask](app.py) limits the body to 15 MiB locally or 4 MiB on Vercel and processes one request at a time under a lock. Uploaded files remain in memory. The UI resends the file when switching pages.
2. [The analysis pipeline](analysis.py) inspects the actual bytes, renders one PDF page or decodes a still image, compares OCR with PDF text, then selects the applicable tests. A page score includes file-wide signature checks. It does not summarize unviewed pages.
3. [Vision routines](vision.py) compute features and candidate areas. [Provenance routines](provenance.py) validate available credentials, payloads and check digits.
4. [The browser](public/static/app.js) presents the combined evidence and the score. The heatmap uses softened candidate strengths. The binary mask uses unsmoothed candidate areas. The original preview shows their bounding boxes.

| Method | Input and job | Limits |
|---|---|---|
| Random forest trained here | 48 trees, 10 features per 32 × 32 tile. Predicts background, splice or inpainting. | Designed for light, noisy scans. Abstains on most digital pages, dark photos and flat graphics. |
| [JPEG logistic regression](jpeg_model.py) | Classifies aligned single versus double compression using ten AC histograms and final quantization steps. | Runs on native-size JPEGs at least 128 px per side within the inference size cap. Other grids and codecs are outside training. |
| PP-OCRv3 through RapidOCR | Reads visible pixels. Checks extracted tokens, overpainted numbers and QR claims. | Token overlap ignores reading order. OCR errors can mimic discrepancies. |
| PyMuPDF | Counts objects, streams and layers. Reads fonts and metadata. Finds overlapping numeric runs separated by a covering drawing. Compares six invoice label positions. | A reference page can also be compared using cosine similarity of 16 × 20 ink-density grids. A flattened edit may leave no recoverable history. Invisible OCR layers are common. |
| ORB and Hamming matching | Groups similar keypoints by displacement. Marks both matching hulls for at least 12 consistent matches. | Repeating logos can match. Small or rotated copies may be missed. |
| JPEG and noise diagnostics | Q90 recompression difference, Gaussian residual, block-grid measurements and gaps in one AC histogram on full-size JPEGs. | Edges are bright. Histogram gaps are weak evidence of double compression. Resizing changes these signals. |
| [CapCheck ViT-B/16](https://huggingface.co/onnx-community/ai-image-detection-ONNX) | Optional pretrained whole-image classifier. RGB 224 × 224, normalized to −1…1, ONNX Runtime. | CIFAKE training domain differs from documents. Output is informational. Localized edits cannot be attributed to an AI tool from this signal. |
| pyHanko and SHA-256 | Checks PDF signature integrity, signed byte coverage and demo certificate trust. Reads up to eight recent xref revisions and six signatures. | Offline demo trust only. No revocation service or policy adjudication. A standalone hash needs a trusted reference for comparison. |
| C2PA SDK and metadata | Reads embedded Content Credentials and active source declarations offline. Checks selected EXIF fields, an allow-list of XMP fields and AI-related terms. Distinguishes declared generation from declared compositing when present. | Missing provenance has zero weight. Declarations can be incomplete. External manifests are disabled. |
| Watermarks | Searches text for visible label candidates. Reads the project's LSB test tag and checks for the public Stable Diffusion v1 signal in the native image. | Fragile tag, no issuer protection or proprietary AI watermark verification. The draft is programmatically rendered. |
| ZXing and Ed25519 | Verifies the demo QR signature and looks for the signed ID and total in OCR. | A matching QR can be copied. OCR match checks presence only. |
| ZXing and [py2ddoc](https://pypi.org/project/py2ddoc/) | Attempts verification of supported French 2D-Doc payloads against bundled keys for the declared authority. | Limited offline key set. Missing keys mean unknown. Printed content, current trust and revocation are unchecked. |
| TD3 MRZ | Validates standard second-line passport check digits with repeating 7, 3, 1 weights. | No identity verification. Other MRZ formats, extended numbers and OCR correction are outside scope. |

## Score policy

The index starts at **75** and is clamped to 0–100. These policy weights are hand-set. They have no calibrated probability interpretation. Missing credentials, template differences, C2PA state, metadata and the AI classifier are informational.

| Finding | Points |
|---|---:|
| Locally trusted PDF signature over full file | +15 |
| Signed demo QR values appear in OCR | +5 |
| PDF signature integrity or coverage failure | −32 |
| Later changes outside a signed revision | −16 |
| Covered numeric replacement confirmed by OCR / unconfirmed | −24 / −17 |
| Font change at replacement | −6 |
| Signed QR mismatch / invalid signature | −14 / −16 |
| Qualifying scan cluster / copy-move match | −23 / −22 |
| TD3 check digit failure | −6 |

Only the first decoded barcode contributes points. Signature evidence is per inspected signature. Flags can be correlated. Below 40 is high risk, 40–69 needs review, and 70 or higher stays unverified unless a trusted signature covers the file. A blank image can score 75. Never treat a score as approval, a fraud determination or proof of truth.

## Train and evaluate

```bash
uv run --locked python -m unittest discover -s tests -v
uv run --locked --group train train.py
uv run --locked --group train train_jpeg.py
uv run --locked --group lint ruff check .
```

[Training](train.py) generates 100 training and 30 held-out synthetic documents with disjoint random seeds, randomized numeric rows, scan noise, JPEG recompression, pasted regions and Telea inpainting. Each document includes both edits. The majority class in a tile provides the label. The split happens before tiling. Training exports data-only JSON trees and checks predictions against scikit-learn.

The held-out set contains **9,600 tiles** including 855 manipulated tiles. Combined edit ranking achieved **0.993 AUROC** and **0.960 average precision**. The table shows three-class argmax predictions before the UI's region filters.

| Actual / predicted | Background | Splice | Inpaint |
|---|---:|---:|---:|
| Background | 8,724 | 13 | 8 |
| Splice | 100 | 278 | 26 |
| Inpaint | 56 | 5 | 390 |

The detector adds the two edit votes, excludes decoded barcode tiles and requires four connected tiles above 0.65 covering less than a quarter of the grid. A strong result on this generator says little about unfamiliar scanners. Real-document false-positive rates, document scores, AI detection and pixel-level mask quality remain unevaluated. Next, hold out issuers and devices, include genuine clean scans and harmless edits, measure recall at a fixed review budget, and report mask IoU and calibration separately.

[The JPEG experiment](train_jpeg.py) uses 240 training pairs and 60 separate test pairs. Each source produces both a single-save and a double-save scan at the same final quality. The logistic model achieved **0.904 AUROC**. At a 0.5 cutoff it classified 60/60 single saves and 40/60 double saves correctly. High-quality first saves can be hard to distinguish from single compression. Recompression is informational and does not imply tampering.

To regenerate the fictional examples, run `uv run --locked --group fixtures examples.py`. This replaces the samples **and both public trust fixtures** with a new matching set. Private keys are ephemeral. Restart the server after changing examples or models.

## API and deployment boundaries

```bash
curl -H 'Content-Type: application/octet-stream' --data-binary @samples/invoice-revised.pdf \
  'http://127.0.0.1:5055/api/analyze?page=0' > /tmp/verity-result.json
```

The query parameter is zero-based. API responses include five data URLs for local display. JPEG, PNG and WebP uploads have a 20 MP limit and are downscaled to a maximum side of 1,600 for inference. Use ordinary, trusted demonstration files. This prototype uses native parsers. Local startup uses the Flask development server. Before exposing it to untrusted input, isolate parsing in workers, enforce CPU and memory budgets, implement access controls, define retention and review policies, and deploy a managed trust store.

## References and asset credits

- [CompVis reference generator](https://github.com/CompVis/stable-diffusion/blob/main/scripts/txt2img.py) and [the public watermark format](https://github.com/ShieldMnt/invisible-watermark/blob/main/imwatermark/maxDct.py) define the marker and decoding convention.
- [IPTC Digital Source Type](https://cv.iptc.org/newscodes/digitalsourcetype/) defines the generation and editing declarations.
- [C2PA SDK configuration](https://opensource.contentauthenticity.org/docs/tasks/settings/) documents offline manifest settings.
- [France Titres technical specification](https://pub.ants.gouv.fr/2D-DOC/DOCUMENTATION/04_Specifications_Techniques/V1/V3.3.9/FranceTitres_DCAT_2D-DOC_V1_04_Specifications_Techniques.pdf) describes the 2D-Doc format.
- [ICAO Doc 9303](https://www.icao.int/Security/FAL/TRIP/PublishingImages/Pages/Publications/Doc%209303%20Machine%20Readable%20Travel%20Documents%20%20%28Unedited%208th%20Edition%29.pdf) describes travel document check digits.
- [Inter license](public/static/inter-LICENSE.txt) and [Lucide license](public/static/lucide-LICENSE.txt) cover the bundled interface assets.
