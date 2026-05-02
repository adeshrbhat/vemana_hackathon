from flask import Flask, jsonify, request
from flask_cors import CORS
import requests
from datetime import datetime, timedelta
import random

app = Flask(__name__)
CORS(app)

# ─── Configuration ────────────────────────────────────────────────────────────
GOOGLE_SHEETS_API_KEY = "AIzaSyD4R9UEyA4KhgTVlsGtNfgawC6j4VNImhE"
SHEET_ID = "1nbpS_AKDd-u7qOfcAeb8FmmJIWNrn07CAu-CXaKEqzY"
GEMINI_API_KEY = "AIzaSyAAfAS7JBD_fkCbY1BEYzLjYsffBJgms2g"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}"

SHEETS_BASE = f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET_ID}/values"
SHEETS_APPEND = f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET_ID}/values"

# Google Sheets OAuth token (set this if you want write access)
# For read-only operations the API key is sufficient.
# For append/write you need OAuth2. Without it, writes will be simulated in-memory.
SHEETS_WRITE_TOKEN = None   # e.g. "Bearer ya29.xxx..."

# ─── In-memory override store (used when Sheets write is not configured) ──────
# Keys are patient_id, values are health dicts
_health_overrides: dict = {}
_patient_additions: list = []

MAX_DAILY_CAPACITY = 20


# ─── Fetch from Google Sheets ─────────────────────────────────────────────────
def fetch_sheet(sheet_name):
    url = f"{SHEETS_BASE}/{sheet_name}?key={GOOGLE_SHEETS_API_KEY}"
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        rows = resp.json().get("values", [])
        if len(rows) < 2:
            return []
        headers = rows[0]
        return [dict(zip(headers, row + [""] * (len(headers) - len(row)))) for row in rows[1:]]
    except Exception as e:
        print(f"[SHEETS ERROR] {sheet_name}: {e}")
        return []


def append_to_sheet(sheet_name, row_values):
    """Append a row to a Google Sheet using OAuth token if available."""
    if not SHEETS_WRITE_TOKEN:
        print(f"[SHEETS WRITE] No OAuth token — skipping append to {sheet_name}")
        return False
    url = f"{SHEETS_APPEND}/{sheet_name}:append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS"
    headers = {"Authorization": SHEETS_WRITE_TOKEN, "Content-Type": "application/json"}
    payload = {"values": [row_values]}
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=10)
        resp.raise_for_status()
        return True
    except Exception as e:
        print(f"[SHEETS WRITE ERROR] {sheet_name}: {e}")
        return False


# ─── Risk Calculation (Deterministic) ─────────────────────────────────────────
def calculate_risk(health):
    score = 0
    reasons = []

    try:
        temp = float(health.get("Temperature", 0) or 0)
        if temp > 38:
            score += 30
            reasons.append(f"High Fever ({temp}°C)")
    except (ValueError, TypeError):
        pass

    try:
        hr = float(health.get("Heart_Rate", 0) or 0)
        if hr > 120:
            score += 25
            reasons.append(f"Elevated Heart Rate ({int(hr)} bpm)")
    except (ValueError, TypeError):
        pass

    try:
        fatigue = float(health.get("Fatigue_Level", 0) or 0)
        if fatigue > 8:
            score += 20
            reasons.append(f"Severe Fatigue (Level {int(fatigue)})")
    except (ValueError, TypeError):
        pass

    missed = str(health.get("Missed_Medication", "")).strip().lower()
    if missed in ("yes", "true", "1"):
        score += 15
        reasons.append("Missed Medication")

    score = min(score, 100)

    if score <= 40:
        status = "Stable"
        next_action = "Routine follow-up"
    elif score <= 70:
        status = "Warning"
        next_action = "Visit within 2 days"
    else:
        status = "Critical"
        next_action = "Immediate hospital visit"

    return score, status, reasons, next_action


# ─── Gemini Explanation ───────────────────────────────────────────────────────
def get_ai_explanation(symptoms, reasons):
    reason_str = ", ".join(reasons) if reasons else "None detected"
    symptom_str = symptoms or "Not reported"
    prompt = (
        f"Patient symptoms: {symptom_str}. "
        f"Detected risk factors: {reason_str}. "
        f"Explain the patient's condition, severity, and recommended next action clearly in 2-3 sentences."
    )
    payload = {"contents": [{"parts": [{"text": prompt}]}]}
    try:
        resp = requests.post(GEMINI_URL, json=payload, timeout=15)
        resp.raise_for_status()
        return resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as e:
        print(f"[GEMINI ERROR] {e}")
        if reasons:
            return f"Patient presents with {reason_str.lower()}. Monitoring and timely intervention are advised based on current risk indicators."
        return "Patient data analyzed. Continue routine monitoring as per medical protocol."


# ─── Next Appointment ─────────────────────────────────────────────────────────
def next_appointment(status):
    today = datetime.today()
    if status == "Critical":
        delta = 1
    elif status == "Warning":
        delta = 2
    else:
        delta = 7
    return (today + timedelta(days=delta)).strftime("%Y-%m-%d")


# ─── Build patient result dict ────────────────────────────────────────────────
def build_patient_result(p, health):
    pid = p.get("Patient_ID", "").strip()
    name = p.get("Name", "Unknown").strip()
    disease = p.get("Disease_Type", "Unknown").strip()
    contact = p.get("Contact", "").strip()
    age = p.get("Age", "").strip()
    gender = p.get("Gender", "").strip()

    symptoms = health.get("Symptoms", "Not reported")
    score, status, reasons, next_action = calculate_risk(health)
    ai_explanation = get_ai_explanation(symptoms, reasons)

    return {
        "patient_id": pid,
        "name": name,
        "type": disease,
        "contact": contact,
        "age": age,
        "gender": gender,
        "risk": score,
        "status": status,
        "reason": ", ".join(reasons) if reasons else "No critical flags",
        "next_action": next_action,
        "next_appointment": next_appointment(status),
        "ai_explanation": ai_explanation,
        "vitals": {
            "heart_rate": health.get("Heart_Rate", "N/A"),
            "temperature": health.get("Temperature", "N/A"),
            "blood_pressure": health.get("Blood_Pressure", "N/A"),
            "fatigue_level": health.get("Fatigue_Level", "N/A"),
        }
    }


# ─── Main GET /patients Endpoint ──────────────────────────────────────────────
@app.route("/patients")
def get_patients():
    patients_raw = fetch_sheet("PATIENT_MASTER")
    health_raw = fetch_sheet("LIVE_HEALTH_DATA")

    # Build lookup: patient_id → latest health entry
    health_map = {}
    for entry in health_raw:
        pid = entry.get("Patient_ID", "").strip()
        ts = entry.get("Timestamp", "")
        if pid:
            if pid not in health_map or ts > health_map[pid].get("Timestamp", ""):
                health_map[pid] = entry

    # Apply in-memory overrides (from update_health / patient_symptoms)
    for pid, override in _health_overrides.items():
        health_map[pid] = override

    results = []
    seen_pids = set()

    for p in patients_raw:
        pid = p.get("Patient_ID", "").strip()
        if not pid or pid in seen_pids:
            continue
        seen_pids.add(pid)
        health = health_map.get(pid, {})
        results.append(build_patient_result(p, health))

    # Add in-memory added patients
    for p in _patient_additions:
        pid = p.get("Patient_ID", "").strip()
        if pid and pid not in seen_pids:
            seen_pids.add(pid)
            health = _health_overrides.get(pid, {
                "Heart_Rate": p.get("Heart_Rate", ""),
                "Temperature": p.get("Temperature", ""),
                "Blood_Pressure": p.get("Blood_Pressure", ""),
                "Fatigue_Level": p.get("Fatigue_Level", ""),
                "Missed_Medication": p.get("Missed_Medication", "No"),
                "Symptoms": p.get("Symptoms", ""),
            })
            results.append(build_patient_result(p, health))

    results.sort(key=lambda x: x["risk"], reverse=True)
    for i, r in enumerate(results, 1):
        r["priority_rank"] = i

    return jsonify(results)


# ─── POST /update_health — Hospital updates a patient's health data ────────────
@app.route("/update_health", methods=["POST"])
def update_health():
    data = request.get_json(force=True)
    pid = (data.get("patient_id") or "").strip()
    if not pid:
        return jsonify({"error": "patient_id required"}), 400

    health_entry = {
        "Patient_ID": pid,
        "Timestamp": datetime.now().isoformat(),
        "Heart_Rate": data.get("heart_rate", ""),
        "Temperature": data.get("temperature", ""),
        "Blood_Pressure": data.get("blood_pressure", ""),
        "Fatigue_Level": data.get("fatigue_level", ""),
        "Missed_Medication": data.get("missed_medication", "No"),
        "Symptoms": data.get("symptoms", ""),
    }

    # Store in memory
    _health_overrides[pid] = health_entry

    # Try to persist to Google Sheets
    ts = health_entry["Timestamp"]
    entry_id = f"H{pid}{datetime.now().strftime('%H%M%S')}"
    append_to_sheet("LIVE_HEALTH_DATA", [
        entry_id, pid, ts,
        health_entry["Heart_Rate"], health_entry["Blood_Pressure"],
        health_entry["Temperature"], health_entry["Fatigue_Level"],
        health_entry["Symptoms"], health_entry["Missed_Medication"]
    ])

    return jsonify({"success": True, "patient_id": pid})


# ─── POST /patient_symptoms — Patient self-reports symptoms ───────────────────
@app.route("/patient_symptoms", methods=["POST"])
def patient_symptoms():
    data = request.get_json(force=True)
    pid = (data.get("patient_id") or "").strip()
    if not pid:
        return jsonify({"error": "patient_id required"}), 400

    health_entry = {
        "Patient_ID": pid,
        "Timestamp": datetime.now().isoformat(),
        "Heart_Rate": data.get("heart_rate", ""),
        "Temperature": data.get("temperature", ""),
        "Blood_Pressure": data.get("blood_pressure", ""),
        "Fatigue_Level": data.get("fatigue_level", ""),
        "Missed_Medication": data.get("missed_medication", "No"),
        "Symptoms": data.get("symptoms", ""),
    }
    _health_overrides[pid] = health_entry

    # Try Sheets write
    ts = health_entry["Timestamp"]
    entry_id = f"PS{pid}{datetime.now().strftime('%H%M%S')}"
    append_to_sheet("LIVE_HEALTH_DATA", [
        entry_id, pid, ts,
        health_entry["Heart_Rate"], health_entry["Blood_Pressure"],
        health_entry["Temperature"], health_entry["Fatigue_Level"],
        health_entry["Symptoms"], health_entry["Missed_Medication"]
    ])

    # Also log to AI_OUTPUT
    score, status, reasons, next_action = calculate_risk(health_entry)
    ai_exp = get_ai_explanation(health_entry["Symptoms"], reasons)
    appt = next_appointment(status)
    append_to_sheet("AI_OUTPUT", [pid, score, status, ", ".join(reasons), "", next_action, appt])

    # Fetch all patients to return updated record
    patients_raw = fetch_sheet("PATIENT_MASTER")
    p_rec = next((p for p in patients_raw if p.get("Patient_ID","").strip() == pid), None)

    # Also check in-memory additions
    if not p_rec:
        p_rec = next((p for p in _patient_additions if p.get("Patient_ID","").strip() == pid), None)

    if not p_rec:
        return jsonify({"error": "Patient not found"}), 404

    result = build_patient_result(p_rec, health_entry)

    # Re-rank (approximate — full rank requires all patients)
    all_res = requests.get(f"http://localhost:5000/patients", timeout=5)
    if all_res.ok:
        all_patients = all_res.json()
        match = next((x for x in all_patients if x["patient_id"] == pid), result)
        return jsonify(match)

    return jsonify(result)


# ─── POST /add_patient — Hospital adds a new patient ─────────────────────────
@app.route("/add_patient", methods=["POST"])
def add_patient():
    data = request.get_json(force=True)
    pid  = (data.get("patient_id") or "").strip()
    name = (data.get("name") or "").strip()
    disease = (data.get("disease_type") or "").strip()

    if not pid or not name or not disease:
        return jsonify({"error": "patient_id, name, disease_type required"}), 400

    today = datetime.today().strftime("%Y-%m-%d")

    patient_row = {
        "Patient_ID": pid,
        "Name": name,
        "Age": data.get("age", ""),
        "Gender": data.get("gender", ""),
        "Contact": data.get("contact", ""),
        "Disease_Type": disease,
        "Registration_Date": today,
        # Extra health fields stored for in-memory use
        "Heart_Rate": data.get("heart_rate", ""),
        "Temperature": data.get("temperature", ""),
        "Blood_Pressure": data.get("blood_pressure", ""),
        "Fatigue_Level": data.get("fatigue_level", ""),
        "Missed_Medication": data.get("missed_medication", "No"),
        "Symptoms": data.get("symptoms", ""),
    }

    # Store in memory
    _patient_additions.append(patient_row)

    # Health data into override map
    _health_overrides[pid] = {
        "Patient_ID": pid,
        "Timestamp": datetime.now().isoformat(),
        "Heart_Rate": patient_row["Heart_Rate"],
        "Temperature": patient_row["Temperature"],
        "Blood_Pressure": patient_row["Blood_Pressure"],
        "Fatigue_Level": patient_row["Fatigue_Level"],
        "Missed_Medication": patient_row["Missed_Medication"],
        "Symptoms": patient_row["Symptoms"],
    }

    # Try Sheets write
    append_to_sheet("PATIENT_MASTER", [
        pid, name, patient_row["Age"], patient_row["Gender"],
        patient_row["Contact"], disease, today
    ])
    ts = datetime.now().isoformat()
    entry_id = f"H{pid}00"
    append_to_sheet("LIVE_HEALTH_DATA", [
        entry_id, pid, ts,
        patient_row["Heart_Rate"], patient_row["Blood_Pressure"],
        patient_row["Temperature"], patient_row["Fatigue_Level"],
        patient_row["Symptoms"], patient_row["Missed_Medication"]
    ])

    return jsonify({"success": True, "patient_id": pid})


# ─── GET /health — Health check ───────────────────────────────────────────────
@app.route("/health")
def health_check():
    return jsonify({"status": "ok", "timestamp": datetime.now().isoformat()})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
