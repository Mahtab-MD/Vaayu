# Project Plan — Vaayu (వాయు)

> Synced from `Toofan_Mitra_Project_Plan.docx` on `2026-12-28`.

## Summary
- **Working Name:** Vaayu (వాయు)
- **One-Line Concept:** A Telugu and English mobile-first web app for post-cyclone recovery in Andhra Pradesh (FastAPI backend + plain HTML/JS frontend; Android APK moved to Future Scope).
- **Target AP Government Department:** **#16 Revenue** (AP State Disaster Management / Cyclone Relief — confirmed on official 37-department poster).

## Problem Statement
After a cyclone, families in coastal Andhra Pradesh may not know what relief applies to their loss, which documents to carry, where to report, or what happens next. Typed forms are difficult for people with limited literacy, and power and mobile networks can fail. Tenant farmers face an added difficulty because they often lack land records.

## Why It Matters (Verified Stats from Plan)
- **89.21%** of people in present-day Andhra Pradesh speak Telugu as their mother tongue (Census 2011).
- **67.35%** state literacy rate (Census 2011) — reading and typing should not be required.
- **Cyclone Arnab (2026):** damaged ~3.25 lakh hectares of crops.
- **Cyclone Murasu (2026):** affected ~1.86 lakh farmers.
- **Cyclone Montha (2025):** estimated state loss of ₹6,384 crore.

## Target Users
- Farmers (including tenant farmers without land records)
- Aquaculture farmers and fishermen
- Families with damaged houses or lost livestock
- Family members and volunteers filing on behalf of others
- Officials reviewing village/sector damage reports

## Proposed Solution & 9 Sector Modules
Citizens speak about cyclone damage in Telugu or English (or tap picture buttons). The agent asks one clear question at a time, reads back details for confirmation, generates a Report ID + damage slip (with photos/GPS), explains next steps (documents, office, helpline), and pushes the report to an official dashboard grouped by village and sector.

| Module | What the Person Reports | What the App Provides |
|---|---|---|
| **Agriculture** *(build first)* | Crop, area, waterlogging, owned or leased land | Report and relief guidance |
| **Aquaculture** | Pond flooding, saline water, stock loss | Report and next steps |
| **Fisheries** | Damaged or lost boats and nets | Report and relief guidance |
| **Livestock** | Animals injured or lost | Report and relief guidance |
| **Housing** | Type of house and extent of damage | Report and relief guidance |
| **Water supply** | Unsafe water or broken supply | Report and helpline |
| **Roads & infrastructure** | Blocked roads, damaged bridges, fallen trees | Location-tagged report |
| **Electricity & communication** | Power cuts, fallen poles, no signal | Location-tagged report |
| **Health & relief** | Medical need, food or shelter shortage | Report and emergency numbers |

## User Journey
1. Choose Telugu or English and select a sector.
2. Describe the damage by voice or with picture buttons.
3. Answer one question at a time about location and damage.
4. Hear the details read back, correct if needed, and confirm.
5. Receive next steps (documents, office, helpline) + a Report ID and damage slip with photos & location.
6. Track status under **My Reports** (`Received` → `Under review` → `Closed`).

## Offline Use & Official Dashboard
- **Offline:** Picture buttons, photos, GPS, and a voice note save locally and upload when connectivity returns. Pre-recorded safety guidance plays offline. *(AI voice conversation requires internet; helpline calls require phone signal.)*
- **Official Dashboard:** Reports grouped by village and sector; urgent cases and possible duplicates highlighted; demo official status updates (`Received`, `Under review`, `Closed`); top reported problems summary.

## Safety, Regulatory & Privacy Guardrails (Key for Regulatory Ease Rubric)
- Does **not** approve/pay claims, dispatch rescue teams, or replace official warnings.
- Saved report is **not** an official claim; for crop loss, directs farmers to call **155251** as soon as possible.
- For immediate danger, directs the citizen to **112** or **1070**.
- Relief guidance always says **"may be eligible"** — never promises an amount or payout date.
- **No Aadhaar or bank details** collected. Explicit consent requested before recording.
- All demonstrations use sample data.

## 19-Hour Build Plan
- **Hours 0–2:** Conversation scripts, checked relief info, and sample data
- **Hours 2–7:** Telugu & English voice flow, completed first for **Agriculture**
- **Hours 7–11:** Remaining 8 sector modules using the same template
- **Hours 11–14:** Offline saving + reconnect upload, then Official Dashboard
- **Hours 14–17:** Testing with local speech, noise, and clean install
- **Hours 17–19:** YouTube demo video (with English subtitles & team voiceover), submission build/APK, 1–4 slide deck, and rehearsal

## 3-Minute Demo Flow (Aligned to Main Stage 30s / 30s / 90s / 30s)
- **0:00–0:30 (Problem):** Post-cyclone reporting gap in coastal AP (literacy, connectivity, tenant farmers).
- **0:30–1:30 (Solution + Live Demo Part 1):** Sample tenant farmer reports flooded paddy in Telugu → confirmation readback → damage slip + Report ID + next steps (`155251`).
- **1:30–2:00 (Live Demo Part 2):** Quick tour of the other 8 sector modules.
- **2:00–2:25 (Live Demo Part 3):** Report appears on Official Dashboard (village/sector grouping) and status updates to `Under review`.
- **2:25–2:50 (Live Demo Part 4):** Offline report saved without internet and uploaded on reconnect.
- **2:50–3:00 (Impact & Future Scope):** Scaling across AP districts, future phone line/SMS for basic phones, and official integration.

## Risks, Fallbacks & What to Cut First
- **Mic/Wi-Fi issues during live demo:** Keep the text-input fallback (`/api/text`) and offline mock mode (`MOCK=1`) ready.
- **LLM `429`/timeout:** Use the env-driven fallback chain (`gemini-helium` → `gemini-3.1-flash-lite` → `gemini-3.5-flash-lite` → Groq).
- **Cut first if behind schedule:** Implement Agriculture + 2–3 high-impact sectors (Housing, Fisheries, Health) deeply first and keep the rest template-driven; prioritize working voice + slip + dashboard over native APK packaging if short on time.
