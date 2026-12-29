# Vaayu (వాయు) — 90-Second Demo Video Script & English Subtitles

> **Hackathon Requirement (Phase 2):** Public or Unlisted YouTube link **with team voiceover** (+ English subtitles recommended). Hard cutoff: **Dec 30, 2026, 11:00 AM**.

## Quick Setup Before Recording (2 Minutes)
1. **Reset clean demo data:**
   ```powershell
   Set-Location 'C:\Users\Mahtab&minhaj\Downloads\Desktop\Agentron_Hackathon'
   .\.venv\Scripts\python.exe scripts\reset_demo_data.py --force
   ```
2. **Start server & hard-refresh:** Open `http://127.0.0.1:8001` (or your HTTPS ngrok URL on phone/desktop) and press **`Ctrl+Shift+R`** so `vaayu-v15` loads.
3. **Never show `.env` or type your real `OFFICIAL_CODE` out loud on screen** (mask password box is already built in!).
4. **Have 1 sample damage photo ready** on your desktop (e.g., a roof/paddy storm photo) to show the live watermark!

---

## Beat-by-Beat 90-Second Script

| Time | On-Screen Action | Team Voiceover (Speak Calmly & Clearly) |
|---|---|---|
| **0:00 – 0:12** *(Hook)* | Show **Consent Screen** of Vaayu (`http://127.0.0.1:8001`). Slowly highlight the **"No Aadhaar / Bank details"** + **Sarvam / Google / Groq** DPDP consent box and the **`Install App`** button. | *"After a cyclone hits coastal Andhra Pradesh, power is out, cell towers are down, and families don't know which office to visit or what papers to carry. Meet **Vaayu** — an installable, Telugu-first, offline-ready voice recovery app."* |
| **0:12 – 0:26** *(Voice Q&A)* | Click **Relief Guide** → tap **Agriculture** → **Crop loss (Tenant / leased land farmer)**. Show **CCRC + 155251** + *"may be eligible"* badge. Then click **Ask Vaayu by Voice About This** (or speak in Telugu/English on the Home screen). | *"Citizens never face confusing English forms. Vaayu covers all 9 cyclone sectors and 28 verified sub-cases. Here, a tenant farmer immediately hears exact **CCRC** and **155251** guidance — always using 'may be eligible' wording, with zero fake rupee promises."* |
| **0:26 – 0:44** *(Safety Gate & Slip)* | Show **Active Voice Intake** → filled fields → **Step 5 Readback** (`readback_pending` → `readback_sent`). Click **Confirm & Generate Slip**. Show the **`VY-AP-2026-0007`** Damage Slip with documents, steps, process timeline, and helpline buttons. | *"Our server enforces a strict 6-state confirmation gate: Vaayu reads every detail back verbatim, and nothing is saved until the citizen explicitly says Yes or taps Confirm. The final slip gives clear documents to carry, step-by-step actions, and 1-tap helplines."* |
| **0:44 – 1:06** *(Offline Mode — WOW Moment)* | Toggle **`Demo: Offline`** ON in the top header. Click Play briefly on **Offline Safety Guide Audio** (real Sarvam WAV). Scroll to **Nearest Shelters** → pick **Gajuwaka** → show Top 3 (Shelter, PHC, Secretariat). Scroll to **Offline Vault** → attach photo (show **`VAAYU OFFLINE | ... | #HASH`** watermark) → click **Save Offline Report**. | *"Now watch what happens when the internet dies. Turn on Offline Mode: real cached Telugu safety audio still plays. Our in-browser Haversine finder shows the 3 nearest cyclone shelters, PHCs, and Secretariats. And citizens can record voice notes plus GPS-and-hash watermarked photos locally in IndexedDB."* |
| **1:06 – 1:18** *(2G SMS & QR)* | On **My Reports**, click **Show Volunteer QR** on the saved offline draft. Point at the **Send via 2G SMS** button and the compact `VAAYU|...` packet (≤ 155 chars). | *"No internet to sync? Vaayu compresses the report into a single 155-character 2G SMS packet — and renders a zero-CDN **Volunteer QR Slip** offline so anyone travelling to a signal zone can relay it."* |
| **1:18 – 1:30** *(Official Dashboard & Close)* | Open **Official (demo)** → sign in (masked code). Paste the `VAAYU|...` packet into **Import 2G SMS / QR Packet** → click **Import Report**. Show KPI cards updating + **Urgent / Possible Duplicate** flags. Hold on screen. | *"Officials unlock the protected triage dashboard, scan or paste the packet straight into a tracked ticket, and prioritize Urgent hazards and Possible Duplicates — with **zero Aadhaar or bank data** ever stored. That's **Vaayu** — built for coastal AP."* |

---

## Ready-to-Paste English Subtitles (`vaayu_demo.srt`)

Save the block below as `vaayu_demo.srt` and upload directly in **YouTube Studio → Subtitles → Upload file (With timing)**:

```srt
1
00:00:00,000 --> 00:00:12,000
After a cyclone hits coastal Andhra Pradesh, power is out, cell towers are down, and families do not know which office to visit. Meet Vaayu — an installable, Telugu-first, offline-ready voice recovery app.

2
00:00:12,000 --> 00:00:26,000
Vaayu covers 9 cyclone sectors and 28 verified sub-cases. Here, a tenant farmer gets exact CCRC and 155251 guidance using strict "may be eligible" wording — with zero fake payout promises.

3
00:00:26,000 --> 00:00:44,000
A server-enforced 6-state confirmation gate reads every detail back verbatim before saving. Citizens receive a Damage Slip with carry-to-office documents, steps, timelines, and 1-tap helplines.

4
00:00:44,000 --> 00:01:06,000
When the internet drops, real cached Sarvam safety audio still plays. Our in-browser Haversine finder locates the 3 nearest shelters, PHCs, and Secretariats — and saves voice notes plus GPS/hash-watermarked photos offline.

5
00:01:06,000 --> 00:01:18,000
Every offline draft generates a compact 155-character 2G SMS packet and a zero-CDN Volunteer QR Slip so a helper can relay the report from a signal zone.

6
00:01:18,000 --> 00:01:30,000
Officials import the packet into a protected triage dashboard, flagging urgent hazards and possible duplicates — with zero Aadhaar or bank data stored. That is Vaayu, built for coastal Andhra Pradesh.
```

---

## Final Upload Checklist
- [ ] Upload to YouTube as **Public** or **Unlisted** (NOT Private!).
- [ ] Confirm **team voiceover audio** is clearly audible throughout.
- [ ] Upload `vaayu_demo.srt` English subtitles.
- [ ] Test the YouTube link in an **Incognito browser window** before submitting.
- [ ] Export `docs/vaayu_pitch_deck.html` to PDF (`Ctrl+P` → **Save as PDF**, Landscape, Margins: None, Background Graphics: ON) and confirm **4 pages & ≤ 2 MB**.
