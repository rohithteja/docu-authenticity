"""Generate fictional exhibits and fresh, disposable local demo keys."""

import base64
import datetime as dt
import io
import shutil
from pathlib import Path

import cv2
import numpy as np
import pymupdf as pdf
import qrcode
from asn1crypto import keys
from asn1crypto import x509 as asn
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
from PIL import Image, PngImagePlugin
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.sign import signers
from pyhanko_certvalidator.registry import SimpleCertificateStore

from demo_credentials import sign_render

ROOT = Path(__file__).parent
OUT = ROOT / "samples"


def sign_pdf(data):
    key = rsa.generate_private_key(65537, 2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Meridian Demo Issuer")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=3650))
        .add_extension(
            x509.KeyUsage(True, True, False, False, False, False, False, False, False), True
        )
        .sign(key, hashes.SHA256())
    )
    (ROOT / "models/demo.der").write_bytes(cert.public_bytes(ser.Encoding.DER))
    signer = signers.SimpleSigner(
        asn.Certificate.load(cert.public_bytes(ser.Encoding.DER)),
        keys.PrivateKeyInfo.load(
            key.private_bytes(ser.Encoding.DER, ser.PrivateFormat.PKCS8, ser.NoEncryption())
        ),
        SimpleCertificateStore(),
    )
    writer = IncrementalPdfFileWriter(io.BytesIO(data))
    return signers.sign_pdf(
        writer, signers.PdfSignatureMetadata(field_name="Issuer"), signer=signer
    ).getvalue()


def qr():
    key = ed25519.Ed25519PrivateKey.generate()
    (ROOT / "models/qr.pub").write_bytes(key.public_key().public_bytes_raw())
    claim = "DA1|INV-2048|4,860.00"
    payload = claim + "|" + base64.urlsafe_b64encode(key.sign(claim.encode())).decode()
    data = io.BytesIO()
    qrcode.make(payload).save(data, format="PNG")
    return data.getvalue()


def rgb(h):
    return tuple(i / 255 for i in bytes.fromhex(h))


def invoice():
    doc = pdf.open()
    p = doc.new_page(width=600, height=700)
    ink, gray, blue = "182B46", "607187", "205AC5"

    def label(x, y, s, size=13, c=ink, bold=False, right=False):
        face = "hebo" if bold else "helv"
        if right:
            x -= pdf.get_text_length(s, fontname=face, fontsize=size)
        p.insert_text((x, y), s, fontname=face, fontsize=size, color=rgb(c))

    def rect(x, y, w, h, c):
        p.draw_rect((x, y, x + w, y + h), fill=rgb(c), color=None)

    for i, c in enumerate([blue, "3481EC", "70B3FC"]):
        x = 43 + 12 * i
        p.draw_polyline([(x, 69), (x + 9, 43), (x + 19, 43), (x + 10, 69)], color=None, fill=rgb(c))
    label(95, 66, "Meridian", 25, ink, True)
    label(556, 65, "INVOICE", 24, ink, True, True)
    label(556, 88, "INV-2048", 13, gray, False, True)
    label(44, 100, "12 rue des Ormes, Paris 75002", 12, gray)
    rect(44, 123, 512, 1, "DFE5ED")
    label(44, 153, "BILL TO", 10, gray, True)
    label(44, 178, "Northwind Studio", 16, ink, True)
    label(44, 199, "8 avenue du Parc, Lyon 69002", 12, gray)
    for i, (a, b) in enumerate(
        [("Issue date", "04 Dec 2026"), ("Due date", "03 Jan 2027"), ("Currency", "EUR")]
    ):
        label(355, 153 + 23 * i, a, 12, gray)
        label(556, 153 + 23 * i, b, 12, ink, True, True)
    rect(44, 231, 512, 36, ink)
    for x, s in [(56, "Description"), (325, "Qty"), (434, "Rate"), (544, "Amount")]:
        label(x, 254, s, 12, "FFFFFF", True, x > 100)
    for i, (s, q, r, a) in enumerate(
        [
            ("Design consultation", "12", "150.00", "1,800.00"),
            ("Interface development", "15", "120.00", "1,800.00"),
            ("Quality assurance", "5", "90.00", "450.00"),
        ]
    ):
        y = 296 + 39 * i
        for x, t in [(56, s), (325, q), (434, r), (544, a)]:
            label(x, y, t, 13, ink, False, x > 100)
        rect(44, y + 13, 512, 1, "E2E8F0")
    for i, (a, b) in enumerate([("Subtotal", "4,050.00"), ("VAT (20%)", "810.00")]):
        label(312, 417 + i * 26, a, 13, gray)
        label(544, 417 + i * 26, b, 13, ink, False, True)
    rect(300, 463, 256, 47, "EEF4FE")
    label(312, 493, "Total due", 16, blue, True)
    label(544, 493, "4,860.00", 20, blue, True, True)
    label(44, 436, "PAYMENT TERMS", 10, gray, True)
    label(44, 459, "Bank transfer within 30 days.", 12)
    label(44, 479, "Reference INV-2048", 12)
    rect(44, 546, 512, 1, "DFE5ED")
    p.insert_image((38, 562, 143, 667), stream=qr())
    label(158, 601, "Digitally signed", 13, ink, True)
    label(158, 622, "Meridian Demo Issuer", 12, gray)
    label(556, 650, "SAMPLE  /  01", 10, gray, True, True)
    doc.set_metadata(
        {"author": "Meridian Demo Issuer", "title": "Invoice INV-2048", "producer": "Demo Billing"}
    )
    return doc


def resave(clean):
    rng = np.random.default_rng(411)
    paper = np.clip(
        clean.astype(float) * 0.94 + rng.normal(0, 5, clean.shape[:2])[:, :, None], 0, 255
    ).astype("uint8")
    buf = io.BytesIO()
    Image.fromarray(paper).save(buf, format="JPEG", quality=65)
    with Image.open(buf) as im:
        im.save(OUT / "recompressed.jpg", quality=94)


def generate():
    doc = invoice()
    original = OUT / "invoice-original.pdf"
    original.write_bytes(sign_pdf(doc.tobytes(deflate=True)))
    edited = OUT / "invoice-revised.pdf"
    shutil.copyfile(original, edited)
    with pdf.open(edited) as update:
        p = update[0]
        p.draw_rect((450, 470, 552, 503), color=None, fill=rgb("EEF4FE"))
        p.insert_text((459, 493), "9,860.00", fontsize=21, fontname="tibo", color=rgb("205AC5"))
        update.set_metadata({**update.metadata, "producer": "Desktop PDF editor"})
        update.saveIncr()

    pix = doc[0].get_pixmap(matrix=pdf.Matrix(2, 2))
    clean = np.frombuffer(pix.samples, np.uint8).reshape(1400, 1200, 3)
    resave(clean)
    rng = np.random.default_rng(108)
    scan = np.clip(
        clean.astype(float) * 0.94 + rng.normal(0, 4.2, clean.shape[:2])[:, :, None], 0, 255
    ).astype("uint8")
    patch = np.full((100, 245, 3), 236, np.uint8)
    cv2.putText(
        patch, "7,500.00", (6, 62), cv2.FONT_HERSHEY_DUPLEX, 1.55, (32, 83, 166), 3, cv2.LINE_AA
    )
    scan[917:1017, 868:1113] = np.clip(
        patch.astype(float) + rng.normal(0, 16, (100, 245, 1)), 0, 255
    )
    Image.fromarray(scan).save(OUT / "invoice-splice.jpg", quality=95)
    rng = np.random.default_rng(42)
    paper = np.clip(
        clean.astype(float) * 0.94 + rng.normal(0, 5.5, clean.shape[:2])[:, :, None], 0, 255
    ).astype("uint8")
    mask = np.zeros(clean.shape[:2], "uint8")
    mask[820:998, 76:537] = 1
    erased = cv2.inpaint(paper, mask, 3, cv2.INPAINT_TELEA)
    Image.fromarray(erased).save(OUT / "erased-terms.jpg", quality=96)
    stamped = clean.copy()
    cv2.circle(stamped, (331, 996), 78, (20, 128, 112), 5, cv2.LINE_AA)
    cv2.putText(
        stamped, "PAID", (268, 1015), cv2.FONT_HERSHEY_DUPLEX, 1.7, (20, 128, 112), 4, cv2.LINE_AA
    )
    stamped[1130:1310, 850:1030] = stamped[906:1086, 241:421]
    Image.fromarray(stamped).save(OUT / "duplicate-stamp.png")
    marked = clean.copy()
    cv2.putText(
        marked, "DRAFT", (648, 1230), cv2.FONT_HERSHEY_DUPLEX, 3.8, (165, 178, 205), 7, cv2.LINE_AA
    )
    bits = np.unpackbits(np.frombuffer(b"DOCU-AI-DEMO-v1", np.uint8))
    marked[0, : len(bits), 2] = (marked[0, : len(bits), 2] & 254) | bits
    info = PngImagePlugin.PngInfo()
    info.add_text("Description", "Demo watermark test on a programmatically rendered invoice.")
    buf = io.BytesIO()
    Image.fromarray(marked).save(buf, format="PNG", pnginfo=info)
    (OUT / "watermark-demo.png").write_bytes(sign_render(buf.getvalue()))


if __name__ == "__main__":
    generate()
