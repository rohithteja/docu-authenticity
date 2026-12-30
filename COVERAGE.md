# Coverage checklist

The analyzer selects checks by file type and page content. Open **Evidence → Methods** for the selected file. Expand a finding under **All checks** for its result and interpretation. The score is a review aid and cannot certify a document.

## Image forensics

| Topic | What runs | Try it and interpret the result |
|---|---|---|
| 1. Error Level Analysis | [JPEG Q90](vision.py) recompression residual | **Spliced scan → ELA**. High contrast also occurs at clean edges. |
| 2. Copy-move forgery detection | ORB keypoints, Hamming matching and shared displacement | **Duplicated stamp**. Both matching regions are marked. The source direction is unknown. |
| 3. Image splicing | [Random forest](train.py) with 48 trees and 10 local features | **Spliced scan**. The pasted amount has different noise from surrounding paper. |
| 4. Inpainting | The same forest has a separate inpaint class trained on synthetic Telea fills | **Erased terms**. It finds unusually smooth tiles. It cannot reconstruct missing text. |
| 5. JPEG artifacts and double compression | [Logistic regression](jpeg_model.py) over 70 frequency features, plus grid and histogram diagnostics | **Re-saved scan**. Aligned JPEG saves only. No score penalty. |
| 6. Noise inconsistency | Gaussian high-pass residual and neighborhood ratios | **Noise** highlights fine texture. Scanning and print patterns also affect noise. |
| 7. Manipulation localization | [Connected components](analysis.py), ORB convex hulls and PDF text boxes | Numbered boxes on **Original** mark candidate areas. |
| 8. Heatmaps and segmentation masks | Relative heat overlay and binary candidate mask | Switch **Heatmap → Mask**. The mask is derived from these checks and has no separate pixel-level evaluation. |
| 9. AI generation and manipulation | Optional CapCheck ViT-B/16 for global image classification, plus AI generation and compositing declarations in C2PA and editable metadata | **Methods → CapCheck** on a raster upload. The classifier has a different training domain. The local edit detectors are agnostic to the editing tool. No reliable attribution to AI for arbitrary patches. |

## PDF and document inspection

| Topic | What runs | Try it and interpret the result |
|---|---|---|
| 10. Objects, streams, layers and fonts | [PyMuPDF](analysis.py) inspects the object table, streams, optional content groups and page font resources | **File details** lists counts and names. These are structural observations. |
| 11. Incremental updates and history | PyMuPDF counts revisions, pyHanko reads the last eight cross-reference sections and stated producers | Compare the two PDFs. Signing itself creates a revision. Rewriting the whole file can erase history. |
| 12. PDF metadata | PDF Info fields and [safe XMP parsing](provenance.py) | **File details** shows available producer, author and date values. These are editable. |
| 13. Text layer versus rendering | PP-OCRv3 reads pixels, PyMuPDF extracts tokens and invisible runs | **Revised invoice → Rendered text comparison**. OCR error and legitimate search layers can cause disagreement. |
| 14. Document tampering | PDF paint order, rendered OCR and signed-field checks | **Revised invoice** reveals the old and new totals. Scope is numeric overlays with an intervening covering drawing. |
| 15. Font and layout inconsistencies | Compare fonts and bounding boxes at overlapping numeric runs | **Font inconsistency** shows the typeface change. General typography anomalies are outside this rule. |
| 16. Template similarity | Six normalized invoice anchors, or [cosine similarity](public/static/app.js) between two page density grids | **File details → Use this page**. Compare any two inputs. Similar page geometry can coexist with contradictory totals. |

## Authenticity and provenance

| Topic | What runs | Try it and interpret the result |
|---|---|---|
| 17. C2PA | [C2PA SDK](provenance.py) validates embedded manifests offline and extracts declared source types | **Watermarked draft** has a [signed example manifest](demo_credentials.py). Remote manifest and OCSP fetching are disabled. |
| 18. Content Credentials | The same C2PA check presents signer, algorithm, source declarations and validation issues | **File details** distinguishes manifest integrity from issuer trust. These are two views of the same evidence. |
| 19. Visible and invisible watermarks | Label search in OCR and text, plus a project-specific least-significant-bit tag | **Watermarked draft** contains DRAFT and a synthetic test tag. Keywords alone do not verify a watermark. |
| 20. AI content watermarking | [Haar chroma detector](vision.py) checks the complete public StableDiffusionV1 pattern at native resolution | The detector has a synthetic bit-grid test. A match can be copied, and absence says nothing about other models or proprietary watermarks. |
| 21. Digital signatures and certificates | pyHanko checks PDF signed bytes, coverage and local demo trust. Ed25519 validates the custom QR payload. | Compare **Signed original** with **Revised invoice**. The embedded PDF trust fixture is a self-signed example. |
| 22. EXIF and XMP | Pillow reads selected EXIF fields. DefusedXML extracts selected XMP properties. | **File details** on a camera image. Missing fields are neutral. |
| 23. Hashing and integrity | SHA-256 over all original bytes, optional comparison against a selected reference | **File details → Use this page** then load another file. Equality is meaningful only if the reference is trustworthy. |
| 24. 2D-Doc, secure QR and MRZ | ZXing, offline py2ddoc signature checks against a bundled key set, Ed25519 demo QR and ICAO TD3 checksums | The invoice demonstrates signed QR. [Tests](tests/test_extensions.py) use disposable keys for the 2D-Doc payload. [TD3 tests](tests/test_pipeline.py) use a sample line. No live government validation, full printed-field verification or identity matching. |

## Evaluation boundaries

The only locally fitted models are the tile random forest and the JPEG classifier. Both training scripts use disjoint synthetic source documents for evaluation. See [training and evaluation](README.md#train-and-evaluate) for the actual metrics. The OCR and optional ViT networks are pretrained. Other rows describe algorithms, parsing, visualizations or integrity checks. Several rows share the same underlying evidence.

[Implementation references and sources](README.md#references-and-asset-credits)
