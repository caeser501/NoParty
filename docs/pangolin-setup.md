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
     is the laptop itself - see the Pangolin docs:
     <https://docs.pangolin.net/manage/sites/install-site> and
     <https://docs.pangolin.net/manage/sites/install-newt>):

     ```powershell
     newt --id <NEWT_ID> --secret <NEWT_SECRET> --endpoint https://app.pangolin.net
     ```

     or with the Pangolin CLI:

     ```powershell
     pangolin up site --id <NEWT_ID> --secret <NEWT_SECRET> --endpoint https://app.pangolin.net
     ```

     On Windows Newt can also be installed as a service - see the Pangolin
     docs linked above for the service setup instructions.

   - Docker alternative (Linux host - `--network host` lets the connector
     reach `localhost` on the laptop):

     ```bash
     docker run -d --name newt --restart unless-stopped --network host \
       fosrl/newt --id <NEWT_ID> --secret <NEWT_SECRET> \
       --endpoint https://app.pangolin.net
     ```

     (On Docker Desktop for Windows/macOS, `--network host` is not available;
     prefer the native binary above, or use `host.docker.internal` as the
     resource target if your setup supports it.)
3. Keep the connector running while you play.

## 2. Create a Pangolin resource for NoParty

In the Pangolin dashboard add a **Resource**:

- **Protocol:** `HTTP` (Pangolin terminates HTTPS on the public domain)
- **Full domain:** e.g. `noparty.example.com` (a domain you control in
  Pangolin)
- **Target:** add a target on your laptop's Newt **site** with method
  `http`, host/IP `localhost` (or `127.0.0.1`), port `8080` - i.e.
  `http://localhost:8080` (if Newt runs as a Docker container on Linux,
  the host-network setup above keeps this reachable)
- **Authentication:** phones should not have to log in to a Pangolin
  account just to buzz. Make the resource publicly accessible (no-auth /
  bypass auth) or grant the relevant role to everyone playing; otherwise
  phones are redirected to a login page and the WebSocket join fails.
  **Security note:** the 4-character room code is only a party shortcut;
  Pangolin (and its CrowdSec brute-force protection) provides the actual
  access control when the game is reachable from the internet. NoParty only
  throttles repeated wrong-code guesses per connection, so many players
  sharing one NAT/tunnel IP are not affected.

## 3. Start NoParty with the public URL

NoParty reads optional defaults from `config.json` next to the executable
(or in the current directory during development):

```json
{
  "session": "sessions/testgame",
  "port": 8080,
  "public_url": "https://noparty.example.com",
  "single_screen": false,
  "no_audio_check": false,
  "auto_start_tunnel": false
}
```

Relative `session` paths resolve from the config file's folder. Launch flags
(`--public-url`, `--port`, `--session`, `--single-screen`, `--no-audio-check`)
override the config file. `auto_start_tunnel` (default `false`) starts
`pangolin up site` with the app and stops that tunnel process on exit; the
moderator panel also has a manual **Start/Stop tunnel** toggle. If the
`pangolin` CLI is missing or exits, NoParty logs it and keeps running
locally. The same URL can still be passed directly on the command line:

```powershell
.\.venv\Scripts\python.exe run.py --session sessions/testgame --public-url https://noparty.example.com
```

- The lobby QR code and primary join URL use the public URL (with
  `?room=CODE`).
- The laptop's LAN URL is still shown as a **Local fallback** for phones on
  the same Wi-Fi.
- If your local port differs, pass `--port 9000` to NoParty and point the
  Pangolin target at port `9000` instead.

## 4. Verify from a phone

Open `https://noparty.example.com` (or scan the lobby QR) from a phone on
mobile data: you should see the NoParty join page, enter the room code and
pick a team. Then buzz once to confirm the WebSocket path works through the
tunnel.

## Notes / troubleshooting

- **WebSockets:** the buzzer socket is `/buzzersocket`; the web app
  auto-selects `wss://` when the page is opened over HTTPS, so no mixed
  content should appear. If a proxy blocks WebSockets, make sure the resource
  is plain HTTP proxy (not a static file rule) and does not strip the
  `Upgrade`/`Connection` headers.
- **LAN direct play** still works without Pangolin: phones on the same
  network can scan the fallback URL/QR part of the lobby screen. Plain HTTP
  LAN fallback is unencrypted - use it on trusted networks only. Windows
  Defender may ask to allow Python on private networks the first time the
  buzzer server starts - allow private networks.
- **No inbound ports:** Newt connects outbound to your Pangolin server, so
  the laptop does not need a public IP or port forwarding.
- **Troubleshooting:** check `latest.log` on the laptop; a normal start logs
  `buzzer server listening on :8080`.
