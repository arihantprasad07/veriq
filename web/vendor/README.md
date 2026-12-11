VerIQ bundles jsQR 1.4.0 as a local UMD script. The scanner prefers the browser's `BarcodeDetector` API and uses jsQR as its QR decoding fallback. Both files are served locally, so camera decoding does not depend on a CDN or network access to a third party.

Camera access still requires permission and a secure context (HTTPS or localhost). Phone camera use is unverified until tested on a phone. Manual registration-ID and token entry remain available if camera access or QR decoding fails.
