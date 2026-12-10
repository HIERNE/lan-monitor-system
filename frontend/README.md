# LAN Monitor Desktop and Web UI

The React UI supports two modes:

- Electron Desktop connects directly to the Admin TCP service over TLS on port `9001`.
- Browser development uses Vite and the optional FastAPI service on port `8000`.

## Run the Desktop app

The Server must have `TCP_TLS_CERTFILE` and `TCP_TLS_KEYFILE` configured and be running:

```powershell
python -m backend.server.main
```

In another terminal:

```powershell
cd frontend
npm ci
npm run desktop
```

The default server address is `127.0.0.1:9001`. For a remote server, set `<host>:9001` in the app settings. The Server certificate SAN must match that host, and the public CA at `../certs/ca.crt` must be the CA that signed it. Replace the public CA before packaging if using a different CA; never include a CA or Server private key.

To package a Windows installer:

```powershell
npm run desktop:windows
```

The output is written to `release/`.

## Run in a browser

Start FastAPI in another terminal:

```powershell
python -m uvicorn backend.api.main:app --host 0.0.0.0 --port 8000
```

Then start Vite:

```powershell
cd frontend
npx vite --host 0.0.0.0
```

Open `http://localhost:5173`. Vite proxies `/api` and `/ws` to `127.0.0.1:8000`. Configure `VITE_API_BASE_URL` and `CORS_ORIGINS` when the API is on another host. Do not run `backend.server.main` and FastAPI simultaneously with both using TCP Agent port `9000`.
