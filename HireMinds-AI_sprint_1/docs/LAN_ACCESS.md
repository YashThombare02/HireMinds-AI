# Letting teammates use the app over the local network

## What is exposed

| Service | Reachable from | Why |
|---|---|---|
| `web` (nginx, the app) | the whole LAN, port **8080** | this is the app; nginx also proxies `/api` internally |
| `api` (FastAPI) | this PC only (`127.0.0.1:8000`) | teammates do not need it; it would expose the Swagger docs |
| `db` (MySQL) | nothing outside Docker | not published at all |

The browser calls a relative `/api/v1`, so a teammate only ever talks to port 8080 and no CORS setup is needed.
Inside the containers nginx listens on 0.0.0.0:80 and Uvicorn on 0.0.0.0:8000.

## Start

From the `HireMinds-AI_sprint_1` folder:

```powershell
docker compose up -d --build
```

Change the host port with `WEB_PORT` in `.env` (default 8080); the teammate URL then uses that port.

## Find your LAN IP (Windows)

```powershell
Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } | ForEach-Object { $_.IPv4Address.IPAddress }
```

or run `ipconfig` and read "IPv4 Address" under your Wi-Fi or Ethernet adapter (not the `vEthernet`/WSL adapters).
Teammates open `http://<that address>:8080`, for example `http://192.168.1.23:8080`.
Your address can change after a reconnect or reboot; if it does, update `PUBLIC_URL` in `.env` and run `docker compose up -d --no-deps api`.

## Windows Firewall

Windows blocks inbound connections to a new port. Run **once, in PowerShell as Administrator**:

```powershell
New-NetFirewallRule -DisplayName "HireMinds web 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Private
```

This only applies on a network Windows calls **Private**. Check with `Get-NetConnectionProfile`.
If it says **Public** (typical for Wi-Fi you just joined), either switch it to Private, which is the safer choice on a
network you trust:

```powershell
Set-NetConnectionProfile -InterfaceAlias "Wi-Fi" -NetworkCategory Private
```

or add the rule with `-Profile Private,Public`. Do not open it on a network you do not trust. Remove it later with:

```powershell
Remove-NetFirewallRule -DisplayName "HireMinds web 8080"
```

## Verify from another device

1. Join the same Wi-Fi/LAN (not a guest network, which often isolates clients).
2. Open `http://<your LAN IP>:8080`. The landing page should load; log in and open a page.
3. If it times out: the firewall rule or the Public/Private profile is the usual cause; confirm on this PC with
   `Test-NetConnection <your LAN IP> -Port 8080`.

## Before sharing

- Set a unique `SECRET_KEY` in `.env`. Without it the API signs logins with a development key that is public in the repo,
  and anyone on the network could forge a recruiter login.
- The database holds whatever demo accounts you created. Remove them, or use `docker compose down -v` for a clean start.
- Anyone on the network can register an account. That is fine for a team demo; do not leave it running on a shared network.
