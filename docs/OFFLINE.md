# Offline scanning behavior

When a staff member signs in, the scanner downloads the paginated roster and stores it in IndexedDB. If IndexedDB is unavailable, the current session uses memory for the roster and localStorage for the queue when available. The roster refreshes every five minutes while connected. A local-only debug switch can simulate a connection loss without a phone.

An offline QR payload is decoded for its attendee ID and expiry, but its signature is **not verified on the device**. The HMAC key never leaves KMS, and verification requires a KMS call. The scanner therefore checks the cached roster and queues an eligible entry as provisional. The blue result means “not yet verified”; it is not cryptographic authorization to enter. Expired, unknown, already checked-in, or queued attendees are shown as red or amber using the available local data.

When the device reconnects, queued requests are sent in order using their original request IDs. A queued item remains stored until the server returns a business result. The sync report separates accepted entries from duplicates or invalid entries. If two gates scanned the same person while disconnected, both devices may provisionally admit them. When they synchronize, the first request to reach the server wins and the later result is flagged with the original server time and gate. Assigning attendees to one gate reduces this risk; otherwise organizers should review the sync report and audit trail.

An alternative design would sign passes with an asymmetric KMS key and distribute a public verification key to scanners. That allows offline signature checks without exposing the private key and avoids one KMS verification call per scan. It requires safe public-key distribution and rotation; a disconnected device also cannot learn that a pass or key has been revoked. This project does not implement that alternative.

The manual registration-ID and token fields work when camera decoding is unavailable. Camera QR decoding uses the browser's `BarcodeDetector` when supported. A vendored jsQR decoder is not included because npm was unavailable in the implementation environment.
