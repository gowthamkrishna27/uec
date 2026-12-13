# UNITE ESPORTS COMMUNITY (UEC)

Official web platform for **Unite Esports Community (UEC)** — featuring tournament registration, encrypted E-Ticket passes with PDF download, Razorpay checkout with concurrent slot holds, automated Room ID & Password release (Dashboard + WhatsApp), an Admin Command Center, and a real-time **OBS Studio Stream Overlay**.

---

## Start the Backend Locally

The FastAPI server serves both the REST/WebSocket API (`/api/*`, `/ws/*`) and the static frontend (`frontend/`).

### 1. First-Time Setup (Create Virtual Environment & Install Dependencies)

From the project root (`c:\work\projests\UEC-landing page`):

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Copy the environment template and fill in your credentials as needed (leave optional keys blank for local SQLite development):

```powershell
Copy-Item backend\.env.example backend\.env
```

### 2. Run the Backend Server

#### Windows (PowerShell)
```powershell
backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

#### With auto-reload during development
```powershell
backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

#### Alternative (running inside `backend/` folder, same as `render.yaml`)
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe asgi:app --host 127.0.0.1 --port 8000
```

Once started, open:
- **Public Site:** http://127.0.0.1:8000/index.html
- **Tournaments & E-Ticket Passes:** http://127.0.0.1:8000/tournaments.html
- **Admin Command Center:** http://127.0.0.1:8000/admin.html
- **OBS Stream Overlay:** http://127.0.0.1:8000/overlay.html
- **Health Check:** http://127.0.0.1:8000/api/health

---

## Environment Configuration (`backend/.env`)

See [backend/.env.example](backend/.env.example) for all available settings:
- **Firebase Auth & Firestore:** `UEC_FIREBASE_API_KEY`, `UEC_FIREBASE_AUTH_DOMAIN`, `UEC_FIREBASE_PROJECT_ID`, `UEC_FIREBASE_SERVICE_ACCOUNT_PATH` (or `UEC_FIREBASE_SERVICE_ACCOUNT_JSON`)
- **Admin Access:** `UEC_ADMIN_EMAILS` (comma-separated Google emails allowed into `admin.html`)
- **Database:** `UEC_DB_BACKEND=auto` (`firestore` when Firebase service account is configured, otherwise local `sqlite` at `backend/uec.db`)
- **Razorpay:** `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`
- **WhatsApp Room Alerts (optional):** `UEC_WHATSAPP_PHONE_NUMBER_ID`, `UEC_WHATSAPP_ACCESS_TOKEN`, `UEC_WHATSAPP_TEMPLATE_NAME` (or `UEC_WHATSAPP_WEBHOOK_URL`)

---

## OBS Studio Stream Overlay

1. Open **Admin → Broadcast → Stream Overlay**.
2. Select your tournament and click **Copy** next to the **OBS Browser Source URL** (`1920 × 1080`).
3. In OBS Studio, add a **Browser** source, paste the URL, and set **Width `1920`** / **Height `1080`**.
4. Use **Import Approved Squads**, adjust kills/placement points, switch scenes (`Standings Board`, `Live In-Game HUD`, `#1 Winner Banner`, `Hide`), and click **Save & Push Live** to update OBS in real time via `/ws/overlay`.

---

## Running Tests

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_app.py -v
```

---

## Deployment

- **Backend (Render):** Configured in [render.yaml](render.yaml) (`rootDir: backend`, `startCommand: uvicorn asgi:app --host 0.0.0.0 --port $PORT --proxy-headers`).
- **Frontend (Cloudflare Pages):** Deploy `frontend/` and inject your backend URL into `frontend/js/uec-config.js` via `UEC_API_BASE`.

---

## Multi-Backend Load Balancing & Failover

To avoid cold-start stalls or single-instance slowdowns across free backend tiers:

1. Deploy two or more backend instances pointing to the same **Cloud Firestore** database (`UEC_DB_BACKEND=firestore`) and sharing the **exact same** `UEC_SESSION_SECRET`, `UEC_ALLOW_ORIGINS`, and `UEC_ROOM_ENCRYPTION_KEY` environment variables.
2. In [frontend/js/uec-config.js](frontend/js/uec-config.js) (or via your Cloudflare Pages `UEC_API_BASE` build variable), list multiple comma-separated URLs or set `window.UEC_API_BASES`:
   ```js
   window.UEC_API_BASES = [
     'https://uec-backend-1.onrender.com',
     'https://uec-backend-2.onrender.com'
   ];
   window.UEC_LB_STRATEGY = 'latency'; // 'latency' | 'round-robin' | 'failover'
   ```
3. [frontend/js/uec-balancer.js](frontend/js/uec-balancer.js) automatically probes `/api/health`, routes traffic to the fastest healthy server, places failing (`502`/`503`/`504` or unreachable) nodes on a `30s` cooldown, and retries on the next healthy node.
