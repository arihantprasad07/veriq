# Six-minute local demo

Run these commands from the repository root. The local server uses moto and fake local credentials; it does not contact AWS.

```powershell
.\.venv\Scripts\Activate.ps1
python -m local.server --port 8000 --seed 25
```

On macOS/Linux, activate with `source .venv/bin/activate` and run the same module command. Open `http://127.0.0.1:8000` in a browser. For a phone on the same Wi-Fi or a phone hotspot, run `python -m local.server --host 0.0.0.0 --port 8000 --https`. At startup, the server prints its LAN URL(s); open one on the phone. Camera access requires a secure context, and phone camera behavior has not been tested.

## Phone setup

1. Connect the laptop and phone to the same Wi-Fi, or connect the laptop to the phone's hotspot. Run the server with the HTTPS command above and use a LAN URL printed at startup.
2. On Windows, run `ipconfig` in PowerShell or Command Prompt and find the IPv4 address for the active Wi-Fi or hotspot adapter. Use `https://<that-ip>:8000` if the printed URL is unavailable.
3. If Windows Firewall prompts, allow Python on **Private networks** only. If there is no prompt, open Windows Security → Firewall & network protection → Allow an app through firewall, and allow the Python executable on private networks.
4. The local certificate is self-signed. Android Chrome may show a warning; choose Advanced and continue only for this laptop's local demo. iPhone Safari may show a certificate warning; inspect the certificate details and continue for this local demo if Safari offers that option. If iOS does not offer a continue option, install/trust the local certificate through iOS certificate settings before retrying. The server certificate includes the LAN IPs discovered at startup.
5. Sign in and open Scan. Start camera access and allow permission. Camera behavior is unverified on phones. If camera access or decoding fails, type the attendee's registration ID in the always-visible manual field.

| Time | Actions |
| --- | --- |
| 0:00–0:45 | On Register, enter a name and email, create a pass, and show its QR, registration ID, and download button. |
| 0:45–1:15 | Open Login. Sign in as `scanner1` / `scanner1-demo`, then open Scan and choose a gate. |
| 1:15–2:00 | Scan the new pass once for green success. Scan it again for amber duplicate; show the original time and gate. Scan a changed or forged token for red invalid. |
| 2:00–2:45 | Open Dashboard as `organizer1` / `organizer1-demo`. Show live counts, gate counts, and the audit feed. |
| 2:45–3:15 | As organizer, use the duplicate result's override button, enter `Shared pass reported`, and show the reason in the audit feed. |
| 3:15–4:00 | On the dashboard enable “Simulate notification failure”. Return to Scan and check in another attendee. Entry succeeds while retries run; the local dead-letter list shows the final failure. Turn the switch off. |
| 4:00–5:00 | In Scan's Local debug controls, enable “Simulate offline”. Scan a fresh seeded attendee for blue provisional entry. Disable the switch and show the sync report after the queued check-in reaches the server. |
| 5:00–6:00 | Use a fresh, unscanned seeded QR token and run the concurrent-request check below. Explain that the two returned business results should be one success and one duplicate; the local moto thread test is opt-in because moto is not thread-safe. |

Seeded QR tokens print in the server terminal. Use one that has not yet been checked in for the final race:

```powershell
python scripts/concurrency_check.py --base-url http://127.0.0.1:8000 --qr-token <fresh-token> --local-fake-auth --username scanner1 --password scanner1-demo
```

Stop the server with Ctrl+C. The self-signed HTTPS key and certificate are written under `.local/`, which is git-ignored.
