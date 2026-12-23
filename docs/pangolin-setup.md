# Remote buzzers with Pangolin

NoParty runs the buzzer web app and WebSocket server **on the host laptop**
(default port `8080`). To let phones on mobile data join, expose that local
port through your existing Pangolin server using a **site connector** on the
laptop. You do not need to host anything on the Pangolin server itself.

```text
phone (HTTPS/WSS) -> Pangolin public URL -> Newt/Pangolin site connector
                  -> laptop http://localhost:8080 (NoParty)
```

Pangolin proxies WebSocket upgrades over HTTP/HTTPS resources, so the same
resource works for the buzzer page and the live buzzer socket.

## 1. Create a site in Pangolin and connect the laptop

1. In the Pangolin dashboard create (or reuse) a **Newt site** and copy its
   **Newt ID** and **secret**.
2. Run the site connector on the **host laptop**:
   - Native Newt/Pangolin CLI (recommended on Windows/macOS so `localhost`
     is the laptop itself — see the Pangolin docs:
     <https://docs.pangolin.net/manage/sites/install-site>):

     ```powershell
     newt --server https://app.pangolin.net --id <NEWT_ID> --secret <NEWT_SECRET>
     ```

     or with the Pangolin CLI:

     ```powershell
     pangolin up site --id <NEWT_ID> --secret <NEWT_SECRET> --endpoint https://app.pangolin.net
     ```

   - Docker alternative (Linux host or if `localhost` inside the container
     cannot reach the laptop — then use `host.docker.internal:8080` as the
     resource target below):

     ```bash
     docker run -d --name pangolin-site --restart unless-stopped \
       fosrl/pangolin-cli up site \
       --id <NEWT_ID> --secret <NEWT_SECRET> \
       --endpoint https://app.pangolin.net
     ```
3. Keep the connector running while you play.

## 2. Create a Pangolin resource for NoParty

In the Pangolin dashboard add a **Resource**:

- **Protocol:** `HTTP` (Pangolin terminates HTTPS on the public domain)
- **Full domain:** e.g. `noparty.example.com` (a domain you control in
  Pangolin)
- **Target (on the laptop site):** `http://localhost:8080`
  (if Newt runs in Docker, use `http://host.docker.internal:8080`)
- Ensure the resource is reachable by the users/roles who need to buzz (or
  set it public if appropriate for your setup).

Then check `https://noparty.example.com` from a phone on mobile data: you
should see the NoParty join page.

## 3. Start NoParty with the public URL

```powershell
.\.venv\Scripts\python.exe run.py --session sessions/testgame --public-url https://noparty.example.com
```

- The lobby QR code and primary join URL use the public URL (with
  `?room=CODE`).
- The laptop's LAN URL is still shown as a **Local fallback** for phones on
  the same Wi-Fi.
- If your local port differs, pass `--port 9000` to NoParty and point the
  Pangolin resource target at `http://localhost:9000` instead.

## Notes / troubleshooting

- **WebSockets:** the buzzer socket is `/buzzersocket`; the web app
  auto-selects `wss://` when the page is opened over HTTPS, so no mixed
  content should appear. If a proxy blocks WebSockets, make sure the resource
  is plain HTTP proxy (not a static file rule) and does not strip the
  `Upgrade`/`Connection` headers.
- **LAN direct play** still works without Pangolin: phones on the same
  network can scan the fallback URL/QR part of the lobby screen. Windows
  Defender may ask to allow Python on private networks the first time the
  buzzer server starts — allow private networks.
- **No inbound ports:** Newt connects outbound to your Pangolin server, so
  the laptop does not need a public IP or port forwarding.
- **Troubleshooting:** check `latest.log` on the laptop; a normal start logs
  `buzzer server listening on :8080` and the room code.
