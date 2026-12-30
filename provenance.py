"""Offline checks. A local demo trust anchor is scoped to the generated examples."""

import base64
import io
import json
import re

import c2pa
import py2ddoc
import zxingcpp
from asn1crypto import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko_certvalidator import ValidationContext

from vision import MODELS


def revisions(raw):
    """Show at most the last eight cross-reference sections and their stated producer."""
    reader = PdfFileReader(io.BytesIO(raw), strict=False)
    history = {}
    for index in range(max(0, reader.total_revisions - 8), reader.total_revisions):
        view = reader.get_historical_resolver(index).trailer_view
        producer = (
            str(view["/Info"].get("/Producer", "Unknown producer"))[:70]
            if "/Info" in view
            else "Unknown producer"
        )
        count = len(reader.xrefs.explicit_refs_in_revision(index))
        history[f"Revision {index + 1}"] = f"{count} object entries · {producer}"
    return history


def signatures(raw):
    reader = PdfFileReader(io.BytesIO(raw), strict=False)
    ctx = ValidationContext(
        trust_roots=[x509.Certificate.load((MODELS / "demo.der").read_bytes())],
        allow_fetching=False,
    )
    result = []
    for sig in reader.embedded_signatures[:6]:
        status = validate_pdf_signature(sig, signer_validation_context=ctx, skip_diff=True)
        whole = status.coverage.name == "ENTIRE_FILE"
        intact = bool(status.intact and status.valid)
        issuer = str(sig.signer_cert.subject.native.get("common_name", "Unnamed signer"))[:75]
        result.append(
            {
                "issuer": issuer,
                "intact": intact,
                "whole": whole,
                "coverage": status.coverage.name,
                "trusted": bool(status.trusted),
            }
        )
    return result


def xmp_fields(packet):
    """Extract a small allow-list of fields. Never expand user-defined XML entities."""
    fields = {}
    if not packet:
        return fields
    try:
        root = ElementTree.fromstring(packet[:50000])
    except (ElementTree.ParseError, DefusedXmlException, ValueError, LookupError):
        return {"XMP parsing": "Malformed, unsafe or oversized packet"}
    allowed = {
        "CreatorTool",
        "CreateDate",
        "ModifyDate",
        "MetadataDate",
        "Producer",
        "DigitalSourceType",
        "Label",
        "DocumentID",
        "InstanceID",
    }
    for node in root.iter():
        for key, value in [(node.tag, node.text), *node.attrib.items()]:
            local = key.split("}")[-1]
            if local in allowed and value:
                fields["XMP " + local] = value.strip()[:160]
    return fields


def credentials(raw, mime, meta):
    settings = c2pa.Settings.from_dict(
        {
            "verify": {
                "remote_manifest_fetch": False,
                "ocsp_fetch": False,
                "verify_after_reading": True,
            }
        }
    )
    try:
        with c2pa.Reader(mime, io.BytesIO(raw), context=c2pa.Context(settings)) as reader:
            info = json.loads(reader.json())
            active = info.get("manifests", {}).get(info.get("active_manifest"), {})
            sources = [
                action.get("digitalSourceType", "").split("/")[-1]
                for a in active.get("assertions", [])
                if a.get("label", "").startswith("c2pa.actions")
                for action in a.get("data", {}).get("actions", [])
            ]
            status = str(reader.get_validation_state())
            signature = active.get("signature_info", {})
            failures = (
                info.get("validation_results", {}).get("activeManifest", {}).get("failure", [])
            )
            errors = [str(f.get("code", ""))[:80] for f in failures[:6]]
            meta["C2PA state"] = status
            meta["C2PA signer"] = str(signature.get("common_name", "Unknown"))[:100]
            meta["C2PA algorithm"] = str(signature.get("alg", "Unknown"))[:32]
            if errors:
                meta["C2PA issues"] = ", ".join(errors)
            if status == "Valid":
                status = "Manifest integrity valid. Signer trust is unconfirmed"
            elif status == "Trusted":
                status = "Manifest valid under the SDK trust settings"
            elif status == "Invalid":
                status = "Manifest validation failed. Treat source claims as unverified"
            return status, [s[:80] for s in sources if s][:5]
    except c2pa.C2paError as e:
        if "ManifestNotFound" in str(e):
            return "No embedded manifest", []
        return "Could not validate manifest", []


def digit(field):
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return str(
        sum((0 if c == "<" else alphabet.index(c)) * (7, 3, 1)[i % 3] for i, c in enumerate(field))
        % 10
    )


def mrz(text):
    """Standard TD3 passport second line. Extended document numbers are unsupported."""
    for line in text.upper().splitlines():
        s = line.replace(" ", "")
        if not re.fullmatch(
            r"[A-Z0-9<]{9}\d[A-Z<]{3}[0-9<]{6}\d[MF<][0-9<]{6}\d[A-Z0-9<]{14}[0-9<]\d", s
        ):
            continue
        return all(
            [
                digit(s[:9]) == s[9],
                digit(s[13:19]) == s[19],
                digit(s[21:27]) == s[27],
                digit(s[28:42]) == s[42] or s[28:43] == "<" * 15,
                digit(s[:10] + s[13:20] + s[21:43]) == s[43],
            ]
        )
    return None


def read_codes(gray):
    return zxingcpp.read_barcodes(gray)[:8]


def codes(decoded, visible):
    results = []
    for code in decoded:
        data = code.bytes
        if data.startswith(b"DA1|"):
            try:
                payload, signature = data.rsplit(b"|", 1)
                key = Ed25519PublicKey.from_public_bytes((MODELS / "qr.pub").read_bytes())
                key.verify(base64.urlsafe_b64decode(signature), payload)
                _, ref, total = payload.decode().split("|")
            except (ValueError, TypeError, UnicodeError):
                results.append(("invalid", "Malformed demo QR payload."))
                continue
            except InvalidSignature:
                results.append(("invalid", "Demo QR signature verification failed."))
                continue

            def normalize(s):
                return re.sub(r"[^A-Z0-9]", "", s.upper())

            lines = [normalize(line) for line in visible.splitlines()]
            match = any(normalize(total) == line for line in lines) and any(
                normalize(ref) in line for line in lines
            )
            results.append(
                (
                    "match" if match else "conflict" if len(lines) > 5 else "unknown",
                    f"Ed25519 signature valid for {ref} and EUR {total}. "
                    + (
                        "Both values appear in OCR."
                        if match
                        else "OCR did not confirm both values."
                    ),
                )
            )
        elif re.match(rb"DC0[1-4]", data):
            results.append(("2ddoc", verify_seal(data)))
        else:
            results.append(("unknown", f"{code.format} decoded. Unknown issuer or payload."))
    return results


def verify_seal(data, store=None):
    """Check only the signed payload using an offline store. No issuer or date inference."""
    try:
        doc = py2ddoc.TwoDDoc.from_string(data.decode("latin-1"), verify=False)
        label = f"2D-Doc v{doc.version} · authority {doc.ca_id} · certificate {doc.cert_id}."
        if store is None:
            store = py2ddoc.TrustStore.default()
        if not store.get(doc.ca_id):
            return label + " Authority absent from the bundled list. Signature unverified."
        doc.verify(store)
        return (
            label
            + " Payload signature matched an offline key. Current issuer trust and printed fields remain unchecked."
        )
    except (py2ddoc.SignatureError, py2ddoc.CertificateNotFoundError):
        return (
            "2D-Doc candidate. No signature match in the offline key set. Confirm with the issuer."
        )
    except (py2ddoc.TwoDBarcodeError, ValueError, TypeError, OverflowError, OSError):
        return "2D-Doc candidate. Unsupported or incomplete data. Signature unverified."
