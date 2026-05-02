# High-Risk Patient Early Warning System — v2

## What's New in v2

### Hospital Dashboard (`index.html`)
- 🔍 **Search** patients by name, ID, or disease type
- 👁 **View Details** — drill into any patient's full record in a modal
- ✏️ **Update Health Data** — edit vitals and symptoms for any patient; risk auto-recalculates
- ➕ **Add New Patient** — fill out a form to register a new patient with initial health readings
- 📊 **Daily Capacity Bar** — shows how many of the 20 daily appointment slots are filled

### Patient Portal (`patient-portal.html`)
- 🔐 **Login by name + phone number** — patients authenticate without a password
- ❤️ **Health Overview** — see their current risk score, vitals, status, and AI summary
- 📅 **Appointment Info** — next appointment date with remaining slot count
- 💬 **Report Symptoms** — patients submit symptoms + vitals; risk score updates in real-time

### Backend (`app.py`)
- `POST /update_health` — hospital updates a patient's vitals
- `POST /add_patient` — adds a new patient to the system
- `POST /patient_symptoms` — patient self-reports symptoms (updates risk & appointment)

---

## Quick Start

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Run the backend
```bash
python app.py
```
Flask runs at: `http://localhost:5000`

### 3. Open the hospital dashboard
```
index.html         ← open in browser (double-click or Live Server)
```

### 4. Open the patient portal
```
patient-portal.html  ← open in browser (or click "Patient Portal" button in dashboard)
```

---

## Patient Portal Login

Patients log in with:
- **Full Name** (as registered in PATIENT_MASTER)
- **Phone Number** (last 10 digits must match the Contact field)

---

## Google Sheets Write Access (Optional)

By default, new patients and health updates are stored **in-memory** (they reset when the server restarts). To persist changes to Google Sheets:

1. Create a Google Cloud project and enable the Sheets API
2. Generate an OAuth2 access token with `https://www.googleapis.com/auth/spreadsheets` scope
3. Set `SHEETS_WRITE_TOKEN = "Bearer <your_token>"` in `app.py`

---

## API Endpoints

| Method | Endpoint            | Description                                     |
|--------|---------------------|-------------------------------------------------|
| GET    | /patients           | Returns sorted patient risk list                |
| GET    | /health             | Backend health check                            |
| POST   | /add_patient        | Add new patient + initial health data           |
| POST   | /update_health      | Hospital updates patient vitals                 |
| POST   | /patient_symptoms   | Patient self-reports symptoms; returns updated record |

### POST /add_patient body
```json
{
  "patient_id": "P020",
  "name": "Ravi Kumar",
  "age": "54",
  "gender": "Male",
  "contact": "+91 98765 43210",
  "disease_type": "Dialysis",
  "heart_rate": "88",
  "temperature": "37.2",
  "blood_pressure": "130/85",
  "fatigue_level": "5",
  "missed_medication": "No",
  "symptoms": "Mild swelling in legs"
}
```

### POST /update_health body
```json
{
  "patient_id": "P001",
  "heart_rate": "125",
  "temperature": "38.5",
  "blood_pressure": "145/92",
  "fatigue_level": "9",
  "missed_medication": "Yes",
  "symptoms": "Chest pain, shortness of breath"
}
```

### POST /patient_symptoms body
```json
{
  "patient_id": "P001",
  "symptoms": "Nausea and dizziness since morning",
  "heart_rate": "105",
  "temperature": "37.8",
  "blood_pressure": "128/82",
  "fatigue_level": "7",
  "missed_medication": "No"
}
```

---

## Risk Scoring

| Factor              | Points |
|---------------------|--------|
| Temperature > 38°C  | +30    |
| Heart Rate > 120 bpm| +25    |
| Fatigue Level > 8   | +20    |
| Missed Medication   | +15    |

| Score Range | Status   | Action                  | Next Appt  |
|-------------|----------|-------------------------|------------|
| 0–40        | Stable   | Routine follow-up        | +7 days    |
| 41–70       | Warning  | Visit within 2 days      | +2 days    |
| 71–100      | Critical | Immediate hospital visit | +1 day     |

---

## Architecture

```
index.html          ──(fetch every 2s)──►  Flask app.py
patient-portal.html ──(fetch/post)──────►      │
                                               │
                                   ┌───────────┼───────────┐
                           Google Sheets API   │       Gemini API
                         (PATIENT_MASTER,      │    (AI Explanation)
                          LIVE_HEALTH_DATA,    │
                          VISIT_HISTORY,       │
                          AI_OUTPUT)           │
                                               │
                                     In-memory store
                                   (additions/overrides
                                    when Sheets write
                                    token not set)
```

## Daily Capacity
- Hospital accommodates **20 patients per day**
- Capacity bar shown in hospital dashboard
- Patient portal shows remaining slots for their appointment day
