VerIQ uses the built-in BarcodeDetector API for QR camera reads when the browser provides it.

No vendored jsQR copy is included because npm was unavailable in the build environment. When BarcodeDetector is unavailable or camera access is denied, use the always-visible registration-ID field or paste the QR token manually.
