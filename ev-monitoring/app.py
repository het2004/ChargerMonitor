import os
import time
import json
import ast
import re
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import pandas as pd
import numpy as np
import joblib
from flask import Flask, send_from_directory, request, jsonify

app = Flask(__name__, static_folder='.', template_folder='.')

LATEST_RECORDS = []

# --- SMTP Config ---
SMTP_HOST = "email-smtp.eu-north-1.amazonaws.com"
SMTP_PORT = 587
SMTP_USER = "AKIAQBGOYV2XKIJHFGOO"
SMTP_PASS = "BAtC/JxU/OBl/PjUISMFsVTaiB8dUfeO6Ryb0RBLMQ1X"
FROM_EMAIL = "hetshah914@gmail.com"
TO_EMAIL   = "hetshah914@gmail.com"  # jis email pe alert bhejni hai

# --- Email Function ---
def send_alert_email(critical_records):
    if not critical_records:
        return

    rows = ""
    for r in critical_records:
        rows += f"""
        <tr>
            <td style="padding:8px 12px; border-bottom:1px solid #2a2a2a;">{r['timestamp']}</td>
            <td style="padding:8px 12px; border-bottom:1px solid #2a2a2a;">{r['chargerId']}</td>
            <td style="padding:8px 12px; border-bottom:1px solid #2a2a2a; color:#ef4444;">{r['temp']}°C</td>
            <td style="padding:8px 12px; border-bottom:1px solid #2a2a2a;">{r['power']} kW</td>
            <td style="padding:8px 12px; border-bottom:1px solid #2a2a2a; font-family:monospace;">{r['score']}</td>
        </tr>"""

    html = f"""
    <html>
    <body style="background:#0a192f; color:#ccd6f6; font-family:Inter,sans-serif; padding:32px;">
        <div style="max-width:680px; margin:0 auto;">
            <div style="background:#ef4444; color:white; padding:20px 28px; border-radius:12px 12px 0 0;">
                <h2 style="margin:0; font-size:22px;">⚠️ Maintenance Required</h2>
                <p style="margin:6px 0 0; opacity:0.9;">{len(critical_records)} charger(s) detected with CRITICAL anomalies</p>
            </div>
            <div style="background:#112240; padding:28px; border-radius:0 0 12px 12px;">
                <table style="width:100%; border-collapse:collapse; font-size:14px;">
                    <thead>
                        <tr style="background:#0a192f; color:#64ffda;">
                            <th style="padding:10px 12px; text-align:left;">Timestamp</th>
                            <th style="padding:10px 12px; text-align:left;">Charger ID</th>
                            <th style="padding:10px 12px; text-align:left;">Temperature</th>
                            <th style="padding:10px 12px; text-align:left;">Power</th>
                            <th style="padding:10px 12px; text-align:left;">Anomaly Score</th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows}
                    </tbody>
                </table>
                <p style="margin-top:24px; color:#8892b0; font-size:13px;">
                    Please inspect these chargers immediately to prevent damage or downtime.
                </p>
            </div>
        </div>
    </body>
    </html>
    """

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"🚨 CRITICAL ALERT: {len(critical_records)} Charger(s) Need Maintenance"
    msg["From"]    = FROM_EMAIL
    msg["To"]      = TO_EMAIL
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(FROM_EMAIL, TO_EMAIL, msg.as_string())
            print(f"✅ Alert email sent for {len(critical_records)} critical chargers")
    except Exception as e:
        print(f"❌ Email send failed: {e}")

# --- Helper Functions ---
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
    
    model_path = "isolation_forest_charger_model.pkl"
    if os.path.exists(model_path):
        print("Model found. Running ML inference...")
        model = joblib.load(model_path)
        
        df_model = df_feat.copy()
        drop_cols = ["timestamp", "chargerId"]
        df_model = df_model.drop(columns=[c for c in drop_cols if c in df_model.columns], errors="ignore")
        
        X = df_model.select_dtypes(include=[float, int]).copy()
        X = X.replace([np.inf, -np.inf], np.nan).fillna(0)
        
        try:
            scores = model.decision_function(X)
            df_feat["anomaly_score"] = -scores
        except Exception as e:
            print("Model prediction error:", e)
            df_feat["anomaly_score"] = np.random.uniform(0, 1, size=len(df_feat))
    else:
        print("ML model not found. Generating random fallback scores.")
        df_feat["anomaly_score"] = np.random.uniform(0, 1, size=len(df_feat))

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

    # ✅ Email bhejo agar critical alerts hain
    send_alert_email(criticalAlerts)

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
        temp_path = os.path.join(os.path.dirname(__file__), "temp_upload" + os.path.splitext(file.filename)[1])
        file.save(temp_path)
        
        response_data = process_charger_data(temp_path)
        
        global LATEST_RECORDS
        LATEST_RECORDS = response_data['records']
        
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
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)