# Vaayu — 9-Sector Guardrail & Research Template (AGENTRON 2026)

> **Goal:** Collect verified Andhra Pradesh facts for all 9 fixed damage sectors so we can lock down `relief_rules.json`, voice prompts, and Damage Slip guardrails with zero unverified claims.
>
> **Strict Guardrail Rules While Researching:**
> - Always use **"may be eligible"** wording — **never** promise payout amounts or payment dates.
> - **Never** add Aadhaar numbers or bank details to the in-app intake flow (only list documents citizens carry to the official office).
> - Include a **source link / portal / GO name** for every document list and helpline number. If something cannot be verified today, mark it `VERIFY`.

---

## Person A — Livelihood & Household Asset Sectors (5 Sectors)

### 1. Agriculture (`agriculture`) — Priority Flagship Demo
- **Official AP Dept & Local Office:** _(e.g., Department of Agriculture / Village Secretariat / VRO / MAO)_
- **Eligibility Wording ("may be eligible"):**
- **Verified Documents — Owner Farmer (+ Source):**
  - [ ]
  - [ ]
- **Verified Documents — Tenant Farmer / CCRC (+ Source):**
  - [ ] _(Verify exact CCRC / lease proof / VRO local verification rule)_
  - [ ]
- **Verified Helplines & 1-Line Safety Action:** _(Verify `155251`)_
- **Urgent (`urgent: true`) Triggers:**
- **2–3 Sector Damage Questions (English + Natural Spoken Telugu):**
  1. EN: / TE:
  2. EN: / TE:
  3. EN: / TE:
- **Spoken Aliases / Local Rural Terms (EN + TE + Tenglish):**

---

### 2. Aquaculture (`aquaculture`)
- **Official AP Dept & Local Office:**
- **Eligibility Wording ("may be eligible"):**
- **Verified Documents (+ Source):**
  - [ ]
  - [ ]
- **Verified Helplines & 1-Line Safety Action:**
- **Urgent (`urgent: true`) Triggers:**
- **2–3 Sector Damage Questions (English + Natural Spoken Telugu):**
  1. EN: / TE:
  2. EN: / TE:
- **Spoken Aliases / Local Rural Terms (EN + TE + Tenglish):** _(Include terms distinguishing ponds/bunds from Fisheries boats/nets)_

---

### 3. Fisheries (`fisheries`)
- **Official AP Dept & Local Office:**
- **Eligibility Wording ("may be eligible"):**
- **Verified Documents (+ Source):** _(Verify boat registration / license / net proof)_
  - [ ]
  - [ ]
- **Verified Helplines & 1-Line Safety Action:**
- **Urgent (`urgent: true`) Triggers:**
- **2–3 Sector Damage Questions (English + Natural Spoken Telugu):**
  1. EN: / TE:
  2. EN: / TE:
- **Spoken Aliases / Local Rural Terms (EN + TE + Tenglish):**

---

### 4. Livestock (`livestock`)
- **Official AP Dept & Local Office:** _(e.g., Animal Husbandry / Veterinary Assistant Surgeon)_
- **Eligibility Wording ("may be eligible"):**
- **Verified Documents (+ Source):** _(Verify veterinary inspection / post-mortem certificate rule)_
  - [ ]
  - [ ]
- **Verified Helplines & 1-Line Safety Action:**
- **Urgent (`urgent: true`) Triggers:**
- **2–3 Sector Damage Questions (English + Natural Spoken Telugu):**
  1. EN: / TE:
  2. EN: / TE:
- **Spoken Aliases / Local Rural Terms (EN + TE + Tenglish):**

---

### 5. Housing (`housing`)
- **Official AP Dept & Local Office:**
- **Eligibility Wording ("may be eligible"):**
- **Verified Documents (+ Source):** _(Verify pucca/kutcha/roof-sheet categories & household proof)_
  - [ ]
  - [ ]
- **Verified Helplines & 1-Line Safety Action:**
- **Urgent (`urgent: true`) Triggers:** _(e.g., collapse, unsafe roof, trapped residents)_
- **2–3 Sector Damage Questions (English + Natural Spoken Telugu):**
  1. EN: / TE:
  2. EN: / TE:
- **Spoken Aliases / Local Rural Terms (EN + TE + Tenglish):**

---

## Person B — Civic Infrastructure, Emergency & Shared Data (4 Sectors + 2 Shared Checks)

### 6. Water Supply (`water_supply`)
- **Official AP Dept & Local Office:** _(e.g., RWS / Gram Panchayat / Municipal Water)_
- **Eligibility Wording ("may be eligible"):**
- **Verified Documents / Verification Info (+ Source):**
  - [ ]
- **Verified Helplines & 1-Line Safety Action:** _(Safe drinking water / boiling guidance)_
- **Urgent (`urgent: true`) Triggers:**
- **2–3 Sector Damage Questions (English + Natural Spoken Telugu):**
  1. EN: / TE:
  2. EN: / TE:
- **Spoken Aliases / Local Rural Terms (EN + TE + Tenglish):**

---

### 7. Roads & Infrastructure (`roads_infra`)
- **Official AP Dept & Local Office:** _(e.g., R&B / Panchayat Raj)_
- **Eligibility Wording ("may be eligible"):**
- **Verified Documents / Verification Info (+ Source):**
  - [ ]
- **Verified Helplines & 1-Line Safety Action:**
- **Urgent (`urgent: true`) Triggers:** _(e.g., village cut off, ambulance route blocked, bridge collapse)_
- **2–3 Sector Damage Questions (English + Natural Spoken Telugu):**
  1. EN: / TE:
  2. EN: / TE:
- **Spoken Aliases / Local Rural Terms (EN + TE + Tenglish):**

---

### 8. Electricity & Communication (`electricity_comm`)
- **Official AP Dept & Local Office:** _(e.g., APEPDCL / Telecom)_
- **Eligibility Wording ("may be eligible"):**
- **Verified Documents / Verification Info (+ Source):**
  - [ ]
- **Verified Helplines & 1-Line Safety Action:** _(Verify APEPDCL `1912` + `1070` / `112`; live-wire safety warning)_
- **Urgent (`urgent: true`) Triggers:** _(e.g., snapped live wire, sparking transformer, fallen pole on road)_
- **2–3 Sector Damage Questions (English + Natural Spoken Telugu):**
  1. EN: / TE:
  2. EN: / TE:
- **Spoken Aliases / Local Rural Terms (EN + TE + Tenglish):**

---

### 9. Health & Relief (`health_relief`)
- **Official AP Dept & Local Office:**
- **Eligibility Wording ("may be eligible"):**
- **Verified Documents (+ Source):** _(Confirm zero documents required for immediate emergency aid)_
  - [ ]
- **Verified Helplines & 1-Line Safety Action:** _(Verify `112`, `1070`, `108`, `104`)_
- **Urgent (`urgent: true`) Triggers:** _(Auto-flagged `urgent: true` by default)_
- **2–3 Sector Damage Questions (English + Natural Spoken Telugu):**
  1. EN: / TE:
  2. EN: / TE:
- **Spoken Aliases / Local Rural Terms (EN + TE + Tenglish):**

---

### Shared Check 1 — Verify the 5 Demo Localities (Official AP Mandal & District)

| Locality | Official Mandal | Official District | Source URL / Reference |
| :--- | :--- | :--- | :--- |
| **Gajuwaka** | | | |
| **Duvvada** | | | |
| **Bheemunipatnam** | | | |
| **Anakapalli** | | | |
| **Kalingapatnam** | | | |

---

### Shared Check 2 — Confirm the 6 Static Offline FAQ Cards (EN + TE + Helplines)

| # | Offline FAQ Topic | Verified 1–2 Line Safety Answer (EN + TE) | Verified Helplines |
| :--- | :--- | :--- | :--- |
| 1 | What to do during a cyclone | | |
| 2 | Broken roof / water leakage | | |
| 3 | Fallen power lines | | |
| 4 | Safe drinking water | | |
| 5 | Crop loss next steps | | |
| 6 | Emergency helpline numbers | | |
