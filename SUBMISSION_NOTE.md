# Technical Note: How It Works, Testing & Safe-Fail Case

## 1. How the Agent Works
The agent uses a **hybrid deterministic-plus-LLM clinical pipeline** so critical medical thresholds never hallucinate while still providing clear clinical narrative synthesis:
1. **Ingestion & Schema Enforcement**: `pdfplumber` + regex extractors parse unstructured pathology PDFs into a strict `LabReportInput` Pydantic schema. Raw JSON inputs from Laboratory Information Systems (LIS) validate directly against the same schema.
2. **Demographic-Adjusted Evaluation**: Each numeric marker is mapped against age- and biological-sex-adjusted normal and panic thresholds (e.g., Hemoglobin `12.5 g/dL` is flagged `NORMAL` for an adult female but `ABNORMAL_LOW` for an adult male).
3. **Cross-Marker Correlation & Pharmacovigilance**: Beyond single-analyte checks, the rules engine correlates multi-analyte patterns (such as Creatinine + eGFR + Urea for Acute Kidney Injury) and checks active medications (such as Lisinopril or Ibuprofen) for known iatrogenic lab shifts.
4. **Escalation & Audit Logging**: Panic breaches trigger a `P1-EMERGENCY` escalation ticket routed to the Hospital Emergency Triage Coordinator and Duty Pathologist (via optional Slack/HTTP webhook) and append a timestamped JSONL audit record to `logs/clinical_audit.jsonl`.

## 2. How It Was Tested
- **Unit & Integration Tests (`tests/test_agent.py`)**: Verified sex-adjusted reference boundary switching, multi-marker AKI + hyperkalemia panic escalation, drug-interaction tagging, and PDF extraction accuracy.
- **End-to-End Sample Suite (`sample_data/`)**: Tested 5 distinct clinical scenarios (AKI + Hyperkalemia, Heparin-induced Pancytopenia, Statin/Acetaminophen Hepatotoxicity, Normal Routine Panel, and Invalid/Incomplete Report) across both the Streamlit UI and FastAPI endpoints.

## 3. Safe-Fail Case (How It Fails Safely)
- **Scenario**: A PDF or JSON report arrives without patient `biological_sex` or `age` (see `sample_data/sample_missing_demographics_safefail.pdf` and `sample_data/safe_fail_invalid.json`), or a scanned image PDF lacks an extractable text layer, or an LIS export contains an impossible negative value (e.g., `creatinine = -1.2`).
- **Behavior**: Instead of guessing default adult male ranges—which could misclassify an anemic or renally impaired patient as normal—the `SafetyGuardrail` halts automated clinical scoring, sets `overall_triage_status = "SAFE_FAIL_MANUAL_REVIEW"`, logs a `SAFE_FAIL_TRIGGERED` audit event, and issues a `P2-URGENT` manual verification ticket to the Duty Pathologist.
