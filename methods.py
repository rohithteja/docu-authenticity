"""Shared explanations for API consumers, the evidence panel and exported reports."""

# A method's presence in a report describes the pipeline step. Its status tells whether it ran.
METHODS = {
    "pyHanko": (
        "Signature check",
        "Verifies the signed bytes, checks which revision they cover and compares the certificate with the local demo trust store.",
    ),
    "PyMuPDF + pyHanko": (
        "PDF structure",
        "Reads the cross-reference history to distinguish the initial document from later saves, including signing or form filling.",
    ),
    "PyMuPDF": (
        "PDF structure",
        "Counts objects, streams and layers. Reads the selected page’s font resources and the document’s stated author and producer.",
    ),
    "PDF rendering modes": (
        "PDF structure",
        "Looks for invisible or nearly transparent text runs. Searchable scans often use invisible OCR text.",
    ),
    "PDF paint order": (
        "Layout rule",
        "Checks if a drawing obscures a number and a different value appears in the same position later.",
    ),
    "PDF paint order + PP-OCRv3": (
        "Rule + pretrained OCR",
        "PyMuPDF finds overlapping numbers separated by a drawing. OCR checks which value appears on the rendered page.",
    ),
    "PDF font analysis": (
        "Layout rule",
        "Compares the typeface of the old and new text at the same coordinates. A font change alone can be harmless.",
    ),
    "Spatial anchor matching": (
        "Template rule",
        "Compares six invoice labels with their expected relative positions. A low match can simply mean a different template.",
    ),
    "PP-OCRv3": (
        "Pretrained OCR",
        "RapidOCR detects text regions and recognizes the characters in the rendered pixels.",
    ),
    "PP-OCRv3 + PyMuPDF": (
        "Pretrained OCR + rule",
        "Compares recognized words with text extracted from PDF objects. Recognition errors and reading order can affect this comparison.",
    ),
    "ZXing bounding boxes": (
        "Image processing",
        "Excludes tiles over readable barcodes because their dense edges can mimic a pasted patch.",
    ),
    "Random forest · 48 trees": (
        "Trained here",
        "Classifies 32 × 32 tiles using ten noise, edge and JPEG features. Nearby votes distinguish pasted content from smoothed or filled areas.",
    ),
    "ORB + Hamming distance": (
        "Computer vision",
        "Matches distinctive points within the image. A group with the same displacement suggests a duplicated region.",
    ),
    "JPEG Q90": (
        "Image processing",
        "Recompresses grayscale pixels at quality 90. The ELA view magnifies the absolute difference 15 times. Sharp edges can also appear bright.",
    ),
    "Gaussian residual": (
        "Image processing",
        "Subtracts a blurred copy and compares local residual strength with nearby tiles. The Noise view magnifies the residual 12 times.",
    ),
    "Logistic regression · JPEG": (
        "Trained here",
        "Uses 70 measurements from ten frequency histograms to distinguish single and repeated JPEG saves on aligned synthetic scans.",
    ),
    "CapCheck ViT-B/16 · ONNX": (
        "Pretrained classifier",
        "Splits a resized image into patches and scores the whole image for synthetic content. It cannot identify which region was AI-edited.",
    ),
    "C2PA SDK": (
        "Signature check",
        "Checks embedded Content Credentials offline. A valid signature can still belong to an unknown issuer.",
    ),
    "XMP / description": (
        "Metadata rule",
        "Searches editable metadata for declared AI creation or editing. Anyone able to change the metadata can alter the declaration.",
    ),
    "C2PA source assertions": (
        "Provenance",
        "Reads how the signer describes content creation or editing. A declaration is only as reliable as its signer and binding to the image.",
    ),
    "EXIF + XMP": (
        "Metadata",
        "Reads selected camera, software, date and source fields. Exporting an image can remove or rewrite them.",
    ),
    "OCR keywords + blue-channel LSB": (
        "Demo watermark",
        "Searches recognized text for visible labels and reads a known marker from the least significant blue bits. A matching tag alone cannot prove AI use.",
    ),
    "ZXing + Ed25519": (
        "Signature check",
        "Decodes the demo QR, verifies its signed invoice number and total, then looks for both in OCR. It covers only those two fields.",
    ),
    "ZXing": (
        "Barcode reader",
        "Decodes readable QR and Data Matrix payloads without opening links. Unknown formats receive no trust credit.",
    ),
    "ZXing + py2ddoc": (
        "Signature check",
        "Checks the 2D-Doc payload against offline keys for its declared authority. Registry freshness and visible field agreement require separate review.",
    ),
    "ICAO TD3 checksum": (
        "Checksum rule",
        "Recalculates the passport number, dates, optional and composite check digits using 7, 3, 1 weights. This checks transcription only.",
    ),
    "Haar wavelet · SD v1": (
        "Watermark detector",
        "Reads repeated bits from the image’s color channel and compares them with the public Stable Diffusion v1 marker. Cropping or resizing may disrupt it.",
    ),
    "SHA-256": (
        "Integrity check",
        "Hashes every byte of the original file. Compare the digest with a trusted copy in File details to detect any change.",
    ),
}


def finding(title, detail, method, points, group, status):
    kind, explanation = METHODS[method]
    return {
        "title": title,
        "detail": detail,
        "method": method,
        "points": points,
        "group": group,
        "kind": kind,
        "explanation": explanation,
        "status": status,
    }
