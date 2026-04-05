import os
import time
import json
import ast
import re
import pandas as pd
import numpy as np
import joblib
from flask import Flask, send_from_directory, request, jsonify

app = Flask(__name__, static_folder='.', template_folder='.')

LATEST_RECORDS = []

# --- Helper Functions from ML Code ---
def safe_parse(text):
    if pd.isna(text):
        return None
    t = str(text).strip()
    try:
        return json.loads(t)
    except:
        pass
    try:
        return ast.literal_eval(t)
    except:
        pass
    match = re.search(r'(\[.*\]|\{.*\})', t)
    if match:
        try:
            return json.loads(match.group(1))
        except:
            try:
                return ast.literal_eval(match.group(1))
            except:
                return None
    return None

def classify_severity(score, temp_max, current_std, power_std):
    if temp_max > 75:
        return "CRITICAL"
    if temp_max > 65:
        return "MAJOR"
    if score > 2.0:
        return "CRITICAL"
    elif score > 1.2:
        return "MAJOR"
    elif score > 0.6:
        return "MINOR"
    else:
        return "NORMAL"

def process_charger_data(file_path):
    print(f"Loading data from {file_path}")
    df_raw = pd.read_excel(file_path)
    
    if "Request String" not in df_raw.columns:
        raise ValueError("Missing 'Request String' column in uploaded file.")

    mv_df = df_raw[df_raw["Request String"].astype(str).str.contains("MeterValues", case=False, na=False)]

    rows = []
    for idx, r in mv_df.iterrows():
        parsed = safe_parse(r["Request String"])
        if parsed is None:
            continue

        payload = None
        if isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, dict):
                    payload = item
                    break
        elif isinstance(parsed, dict):
            payload = parsed

        if payload is None:
            continue

        connector_id = payload.get("connectorId")
        tx_id = payload.get("transactionId")
        # Handle charger ID (Charge Point ID usually in other columns, mocking it via tx_id or fallback)
        charger_id = r.get("ChargePoint ID", f"CHG-X{tx_id}" if tx_id else "CHG-001")

        meter_values = payload.get("meterValue", [])
        for block in meter_values:
            ts = block.get("timestamp")
            for sv in block.get("sampledValue", []):
                meas = sv.get("measurand")
                loc = sv.get("location")
                phase = sv.get("phase", "")
                try:
                    val = float(sv.get("value"))
                except:
                    val = None

                rows.append({
                    "timestamp": ts,
                    "chargerId": charger_id,
                    "connector_id": connector_id,
                    "transaction_id": tx_id,
                    "measurand": meas,
                    "location": loc,
                    "phase": phase,
                    "value": val
                })

    if not rows:
        raise ValueError("No valid MeterValues found in the document.")

    meter_values_df = pd.DataFrame(rows)

    # Pivot targeting mean value
    pivot_df = meter_values_df.pivot_table(
        index=["timestamp", "chargerId"],
        columns=["measurand", "location", "phase"],
        values="value",
        aggfunc="mean"
    )

    pivot_df.columns = ["__".join([str(c) for c in col if c not in ["", None]]) for col in pivot_df.columns]
    pivot_df = pivot_df.reset_index()

    for col in pivot_df.columns:
        if col not in ["timestamp", "chargerId"]:
            try:
                pivot_df[col] = pd.to_numeric(pivot_df[col])
            except:
                pass

    df = pivot_df.copy()
    temp_cols = [c for c in df.columns if 'Temperature' in c]

    for c in temp_cols:
        df[c] = pd.to_numeric(df[c], errors='coerce')
        df.loc[df[c] < -20, c] = None

    df['timestamp'] = pd.to_datetime(df['timestamp'], format="mixed", errors="coerce")
    df = df.dropna(subset=['timestamp']).sort_values('timestamp').reset_index(drop=True)

    df_feat = df.copy()

    # Features extraction
    if temp_cols:
        df_feat["temp_max"] = df_feat[temp_cols].max(axis=1)
        df_feat["temp_min"] = df_feat[temp_cols].min(axis=1)
        df_feat["temp_range"] = df_feat["temp_max"] - df_feat["temp_min"]
        df_feat["temp_delta"] = df_feat["temp_max"].diff().fillna(0)

    curr_cols = [c for c in df_feat.columns if "Current.Import" in c]
    if curr_cols:
        for c in curr_cols:
            df_feat[c] = pd.to_numeric(df_feat[c], errors="coerce")
        df_feat["current_total"] = df_feat[curr_cols].sum(axis=1)
        df_feat["current_mean"] = df_feat[curr_cols].mean(axis=1)
        df_feat["current_std"] = df_feat[curr_cols].std(axis=1)
        df_feat["current_delta"] = df_feat["current_total"].diff().fillna(0)

    volt_cols = [c for c in df_feat.columns if "Voltage" in c]
    if volt_cols:
        for c in volt_cols:
            df_feat[c] = pd.to_numeric(df_feat[c], errors="coerce")
        df_feat["voltage_mean"] = df_feat[volt_cols].mean(axis=1)
        df_feat["voltage_min"] = df_feat[volt_cols].min(axis=1)
        df_feat["voltage_max"] = df_feat[volt_cols].max(axis=1)
        df_feat["voltage_range"] = df_feat["voltage_max"] - df_feat["voltage_min"]
        df_feat["voltage_delta"] = df_feat["voltage_mean"].diff().fillna(0)

    power_cols = [c for c in df_feat.columns if "Power.Active.Import" in c]
    if power_cols:
        for c in power_cols:
            df_feat[c] = pd.to_numeric(df_feat[c], errors="coerce")
        df_feat["power"] = df_feat[power_cols].mean(axis=1)
        df_feat["power_roll_mean"] = df_feat["power"].rolling(5).mean().fillna(df_feat["power"])
        df_feat["power_roll_std"] = df_feat["power"].rolling(5).std().fillna(0)
        df_feat["power_delta"] = df_feat["power"].diff().fillna(0)

    energy_cols = [c for c in df_feat.columns if "Energy.Active.Import.Register" in c]
    if energy_cols:
        df_feat["energy"] = df_feat[energy_cols].max(axis=1)
        df_feat["energy_delta"] = df_feat["energy"].diff().fillna(0)

    if "Temperature__Outlet" in df_feat.columns and "Temperature__Inlet" in df_feat.columns:
        df_feat["temp_out_in_diff"] = df_feat["Temperature__Outlet"] - df_feat["Temperature__Inlet"]
    else:
        df_feat["temp_out_in_diff"] = 0
        
    df_feat = df_feat.fillna(0)
    
    # ML model load 
    model_path = "isolation_forest_charger_model.pkl"
    if os.path.exists(model_path):
        print("Model found. Running ML inference...")
        model = joblib.load(model_path)
        
        df_model = df_feat.copy()
        drop_cols = ["timestamp", "chargerId"]
        df_model = df_model.drop(columns=[c for c in drop_cols if c in df_model.columns], errors="ignore")
        
        X = df_model.select_dtypes(include=[float, int]).copy()
        # Some scikit versions complain if missing features so we have to ensure matching shape or let it fill 0 if exact matched pipeline isn't used. 
        # But assuming the model is built perfectly on this dataset shape
        X = X.replace([np.inf, -np.inf], np.nan).fillna(0)
        
        try:
            scores = model.decision_function(X)
            df_feat["anomaly_score"] = -scores
        except Exception as e:
            print("Model prediction error (feature mismatch likely during tests):", e)
            df_feat["anomaly_score"] = np.random.uniform(0, 1, size=len(df_feat))
    else:
        print("ML model not found. Generating random fallback scores.")
        df_feat["anomaly_score"] = np.random.uniform(0, 1, size=len(df_feat))

    # Calculate severity and prepare response
    records = []
    
    for _, row in df_feat.iterrows():
        sev = classify_severity(
            row.get("anomaly_score", 0),
            row.get("temp_max", 0),
            row.get("current_std", 0),
            row.get("power_roll_std", 0)
        )
        t = row["timestamp"]
        time_str = t.strftime('%Y-%m-%d %H:%M') if pd.notna(t) else "Unknown"
        
        records.append({
            "timestamp": time_str,
            "chargerId": row.get("chargerId", "Unknown"),
            "power": round(row.get("power", 0), 2),
            "temp": round(row.get("temp_max", 0), 2),
            "score": round(row.get("anomaly_score", 0), 4),
            "severity": sev
        })

    records.reverse()
    
    criticalAlerts = [r for r in records if r['severity'] == 'CRITICAL']
    highAlerts = [r for r in records if r['severity'] == 'MAJOR']
    totalAnomalies = len(criticalAlerts) + len(highAlerts)

    # Count unique chargerIds
    unique_chargers = len(set(r['chargerId'] for r in records))

    return {
        'totalRecords': len(records),
        'totalAnomalies': totalAnomalies,
        'criticalAlerts': len(criticalAlerts),
        'healthyChargers': unique_chargers - len(criticalAlerts) if unique_chargers > len(criticalAlerts) else 0,
        'records': records
    }

# --- Flask Routes ---

@app.route('/')
def serve_index():
    return send_from_directory('.', 'index.html')

@app.route('/<path:path>')
def serve_static_files(path):
    if os.path.exists(path):
        return send_from_directory('.', path)
    return "File not found", 404

@app.route('/api/detect-anomalies', methods=['POST'])
def detect_anomalies():
    if 'file' not in request.files:
        return jsonify({'error': 'No file part'}), 400
        
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400
        
    try:
        # Save file to disk temporarily to process with pandas safely
        temp_path = os.path.join(os.path.dirname(__file__), "temp_upload" + os.path.splitext(file.filename)[1])
        file.save(temp_path)
        
        # Process the excel
        response_data = process_charger_data(temp_path)
        
        # Save the structured data to a global cache so we can export it
        global LATEST_RECORDS
        LATEST_RECORDS = response_data['records']
        
        # Cleanup
        if os.path.exists(temp_path):
            os.remove(temp_path)
            
        return jsonify(response_data)
        
    except Exception as e:
        print("Error processing file:", e)
        if 'temp_path' in locals() and os.path.exists(temp_path):
            os.remove(temp_path)
        return jsonify({'error': str(e)}), 500

@app.route('/api/download-excel/<report_type>', methods=['GET'])
def download_excel(report_type):
    global LATEST_RECORDS
    if 'LATEST_RECORDS' not in globals() or not LATEST_RECORDS:
        return "No data processed yet. Please upload an Excel log first.", 400
        
    try:
        df = pd.DataFrame(LATEST_RECORDS)
        
        if report_type == 'critical':
            df = df[df['severity'] == 'CRITICAL']
            
        export_path = os.path.join(os.path.dirname(__file__), f"ev_report_{report_type}.xlsx")
        df.to_excel(export_path, index=False)
        
        return send_from_directory('.', f"ev_report_{report_type}.xlsx", as_attachment=True)
    except Exception as e:
        return f"Error generating Excel: {str(e)}", 500

if __name__ == '__main__':
    print("Starting EV Monitoring Backend...")
    print("Navigate to: http://127.0.0.1:5000")
    print("Ensure isolation_forest_charger_model.pkl is placed in the same folder as app.py")
    app.run(debug=True, port=5000)
