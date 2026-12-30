# Present Verity in two minutes

Open [the analyzer](http://127.0.0.1:5055/) and choose **Examples → Signed original** before screen sharing. If the server is stopped, double-click **Start Verity.command** on the prepared Mac.

## 0:00–0:25 · Start with a business question

> An invoice arrives with a valid signature. Should a reviewer trust the amount on screen? I built a local prototype to show which parts of the document we can verify and where a reviewer should look.

Show **95/100**. Expand **Signed file intact** and **Signed QR matches**. Explain that the issuer and trust store are fictional. The QR signs the invoice reference and amount only.

## 0:25–1:00 · Show a contradiction

Choose **Revised invoice**. Point to the red rectangle, then expand **Changes after signing** and **Signed QR mismatch**.

> The PDF still contains 4,860 euros. A later drawing hides it and another font displays 9,860. OCR reads that new amount. The old signature is intact for the revision it covers. The issuer's QR still says 4,860. I would pause processing and ask the issuer to confirm the amount.

Open **File details** to show three revisions, the change in producer and the SHA-256 fingerprint. The score starts at 75. Subtract 24 for replacement, 16 for partial signature coverage, 14 for the QR conflict and 6 for the font change. That gives **15**. The clean file earned 20 positive points that the revision no longer qualifies for.

## 1:00–1:35 · Show where machine learning earns its place

Choose **Erased terms** and click **Heatmap**, then **Mask**.

> Flattening a page can remove PDF editing history. Here the invoice number and amount still match the QR, but the payment instructions are gone. A random forest looks for unusual noise and compression across small tiles. It flags this smooth patch. We can inspect it, but the model cannot recover the missing words or establish intent.

Choose **Spliced scan** to show the opposite case, where a pasted amount adds noise. If time permits, **Duplicated stamp** shows a different method. ORB finds two matching groups of visual features. It cannot say which stamp came first.

## 1:35–2:00 · Explain evaluation and limits

Open **Model guide**.

> I trained 48 trees on synthetic scans and split by document before creating tiles. The held-out tile AUROC was 0.993. One useful failure is that the model confused QR texture with edits. Decoded barcode regions now go through a separate verification step. For deployment, I would evaluate unseen issuers, scanners and benign re-exports, then choose a threshold based on review capacity and missed fraud.

The score is a hand-set triage rule. Avoid describing it as a probability or quoting the tile AUROC as an accuracy figure. The model's actual three-class confusion matrix is in [the README](README.md#train-and-evaluate).

## Two optional demonstrations

- **Compare a reference.** In the signed original, choose **File details → Use this page**. Open the revised invoice. SHA-256 changes while the page layout remains nearly identical. Clear the reference, then show **Methods** to explain why the scan model abstained on a digital PDF.
- **Explain provenance.** Open **Watermarked draft**. The C2PA credential has a valid signature but an untrusted demo signer. Explain the difference between binding a claim to a file and deciding whether to rely on its issuer. The draft is programmatically rendered.

## Likely follow-ups

**What did you train?** The random forest classifies tiles. A separate logistic regression distinguishes single and double JPEG compression. It reached 0.904 AUROC on synthetic held-out pairs and missed 20 of the 60 double saves at a 0.5 threshold. Both are reproducible through the training scripts. PP-OCRv3 and the optional CapCheck vision transformer are pretrained. ORB, signature validation, hash comparison, PDF paint-order inspection and the score calculation use algorithms or rules.

**Why use a random forest?** It is fast on a laptop and handles interactions between local noise, edges and compression. If annotated real masks were available, compare it with a segmentation network on the same held-out devices. Measure localization IoU separately from review precision.

**Where could graph ML help?** The prototype already checks spatial relationships using rules. A next experiment could represent labels, values, OCR boxes, PDF runs and signed claims as nodes with typed edges such as “overlaps”, “belongs to” and “signed by”. Compare simple rules against a graph model on unseen layouts. Keep the signature validator deterministic. This is a proposed extension.

**What would you change for an enterprise deployment?** Run parsers inside isolated workers, pin model versions, record evidence and decisions with restricted access, monitor drift by issuer, provide a human review queue and verify certificates against a managed trust policy. A bank should control payment authorization independently.

**Can this prove AI use?** The classifier is a weak global signal for a different image domain. A Content Credential can contain a signed source declaration. A proprietary invisible watermark requires its own compatible reader. The prototype checks a local test tag and the public Stable Diffusion v1 watermark. It cannot identify the editor of an arbitrary patch.

## Version courte en français

> Une facture peut conserver une signature valide sur une ancienne version alors que le montant visible a changé. Ici, le montant signé est de 4 860 euros. La reconnaissance optique de caractères lit 9 860 euros. L’outil localise la modification et donne au contrôleur les éléments nécessaires pour demander une confirmation à l’émetteur.
>
> Pour les documents numérisés, j’ai entraîné une forêt aléatoire sur des exemples synthétiques. Elle repère des incohérences de bruit et de compression. Le score sert à hiérarchiser les contrôles. Il ne représente pas une probabilité de fraude. Avant une mise en production, je mesurerais les faux positifs sur de vrais documents provenant de plusieurs émetteurs.

| English | Français |
|---|---|
| Signed revision | Version signée |
| Overwritten amount | Montant recouvert puis remplacé |
| Text layer | Couche de texte |
| Image splicing | Collage d’une zone provenant d’une autre image |
| Inpainting | Effacement et reconstitution d’une zone |
| Tampering heatmap | Carte thermique des modifications suspectes |
| Certificate chain | Chaîne de certificats |
| False-positive rate | Taux de faux positifs |
