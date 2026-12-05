# Clinical Lab Report Anomaly Detector and Escalation Agent

Built for **Ziroverse Technologies — Ziro FDE @ Campus (Round 3: AI Agent Development)**.

## Overview
Diagnostic pathology centres process hundreds of multi-parameter blood reports daily. This AI agent ingests **PDF pathology reports** or **raw LIS JSON payloads** containing **Complete Blood Count (CBC)**, **Liver Function Tests (LFT)**, and **Kidney Function Tests (KFT)**, evaluates biomarkers against **age- and biological-sex-adjusted reference & panic thresholds**, detects **multi-marker clinical syndromes**, cross-references **active patient medications** for drug-induced lab abnormalities, dispatches **high-priority escalation tickets**, and records an immutable **compliance audit log**.

## Architecture & Key Capabilities
1. **Multi-Format Ingestion (`app/pdf_parser.py`)**: Extracts structured patient demographics and biomarkers from pathology PDFs via `pdfplumber` or validates raw LIS JSON via `Pydantic`.
2. **Age & Sex Adjusted Reference Mapping (`app/clinical_rules.py`)**: Evaluates 11 core biomarkers across CBC (Hemoglobin, WBC, Platelets), KFT (Creatinine, Urea, eGFR, Potassium), and LFT (ALT, AST, Total Bilirubin, Albumin) with pediatric/geriatric and male/female reference shifts.
3. **Cross-Marker Syndrome Detection**:
   - **Acute Kidney Injury (AKI) Triad**: Elevated Creatinine + reduced eGFR + elevated Urea (+ hyperkalemia arrhythmia alert).
   - **Hepatocellular Injury / Hy's Law Signal**: Concurrent ALT/AST elevation + hyperbilirubinemia / hypoalbuminemia.
   - **Multi-Lineage Cytopenia**: Concurrent suppression of Platelets, Hemoglobin, and/or WBC.
4. **Drug-Induced Lab Abnormality Check (Extra Credit)**: Cross-references flagged markers against patient medications (e.g., RAAS inhibitors causing hyperkalemia/creatinine rise, NSAIDs causing azotemia, statins/acetaminophen causing transaminitis, heparin/linezolid causing thrombocytopenia).
5. **Emergency Escalation & Audit Trail (`app/agent.py`)**: Generates `P1-EMERGENCY` tickets (5-minute SLA) with Slack/Webhook dispatch support and logs every lifecycle step (`REPORT_PARSED` -> `ANOMALY_FLAGGED` -> `CLINICAL_VALIDATED` -> `ESCALATED_TO_SUPERVISOR`) to `logs/clinical_audit.jsonl`.
6. **Safe-Fail Guardrail**: Halts automated clinical scoring and routes to a manual pathology review queue whenever mandatory demographics (age/biological sex) are missing, PDFs are unreadable/un-OCR'd scans, or impossible negative values appear.

## Quickstart: Run Locally

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Launch the Interactive Streamlit Demo App
```bash
streamlit run streamlit_app.py
```

### 3. (Optional) Launch the FastAPI REST Microservice
```bash
uvicorn app.api:app --reload --port 8000
```
Open Swagger docs at `http://127.0.0.1:8000/docs` to test `/analyze/json`, `/analyze/pdf`, and `/audit-logs`.

### 4. Run Automated Tests
```bash
pytest -v
```
