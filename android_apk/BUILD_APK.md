# Build Vaayu as an Android `.apk`

Vaayu already ships with everything Android needs for a standalone app:
- `static/manifest.json` (`display: "standalone"`, shortcuts, theme `#0B3D5C`)
- `static/icons/icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, `apple-touch-icon.png`
- `static/sw.js` (`vaayu-v15` offline cache)

---

## Option A — Fastest `.apk` (2 Minutes, No Android Studio): PWABuilder

> **Important:** Do **not** use a free `ngrok-free.app` URL with PWABuilder because ngrok's `"Visit Site"` warning page blocks automated manifest checks. Use a clean HTTPS URL (e.g., Render.com, Railway.app, or Hugging Face / Fly.io).

1. **Deploy Vaayu to Render (free tier):**
   - Push your repo to GitHub (**confirm `.env` is excluded!**).
   - On [render.com](https://render.com) → **New → Web Service** → connect repo.
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn server:app --host 0.0.0.0 --port $PORT`
   - Add your environment variables from `.env` in Render's **Environment** tab (never commit `.env`).
   - Wait for your clean `https://<your-app>.onrender.com` URL.
2. **Generate the `.apk`:**
   - Open [pwabuilder.com](https://www.pwabuilder.com) and paste `https://<your-app>.onrender.com`.
   - Click **Start** → **Package For Stores** → **Android** → **Generate Package**.
   - Download the `.zip` → inside you get a ready-to-install **`.apk`** file to sideload onto any Android phone!

---

## Option B — Local Command-Line `.apk` Build (Bubblewrap TWA)

Requires **Node.js**, **Java 17 (JDK)**, and **Android SDK**.

1. Edit `android_apk/twa-manifest.json` and replace `REPLACE_WITH_YOUR_DEPLOYED_DOMAIN.onrender.com` with your real HTTPS domain (no `https://` in `host`).
2. Run:
   ```powershell
   npm install -g @bubblewrap/cli
   Set-Location 'C:\Users\Mahtab&minhaj\Downloads\Desktop\Agentron_Hackathon\android_apk'
   bubblewrap update
   bubblewrap build
   ```
3. Output: `app-release-signed.apk` in `android_apk/`. Transfer it to your Android phone and tap to install (enable *Install unknown apps* once).

---

## Option C — Instant Phone Demo Without Building an `.apk`

If you just want a real home-screen icon on your phone for the hackathon demo:
1. Run `.\scripts\start_ngrok.ps1 -Port 8001` (or open your Render HTTPS URL).
2. Open the link in **Chrome on Android** → tap **`Visit Site`** (if ngrok) → tap **`Install App`** in Vaayu's top bar.
3. Chrome installs **Vaayu** with its shield icon directly into your Android app drawer & home screen in **standalone fullscreen mode** (behaves like an APK).
