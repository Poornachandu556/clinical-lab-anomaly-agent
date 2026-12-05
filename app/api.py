import io
import json
import os
from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.agent import AUDIT_LOG_PATH, ClinicalAnomalyAgent
from app.models import DiagnosticAlertCard, LabReportInput

app = FastAPI(
    title="Clinical Lab Report Anomaly Detector & Escalation Agent",
    description="Ziroverse FDE Round 3 — Multi-parameter CBC/LFT/KFT clinical triage & panic escalation API.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

agent = ClinicalAnomalyAgent()


@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "clinical-lab-anomaly-agent"}


@app.post("/analyze/json", response_model=DiagnosticAlertCard)
def analyze_json(report: LabReportInput):
    return agent.analyze_json_report(report)


@app.post("/analyze/pdf", response_model=DiagnosticAlertCard)
async def analyze_pdf(file: UploadFile = File(...)):
    content = await file.read()
    return agent.analyze_pdf_report(io.BytesIO(content), fallback_report_id=file.filename or "PDF-UPLOAD")


@app.get("/audit-logs")
def get_audit_logs(limit: int = 25):
    if not os.path.exists(AUDIT_LOG_PATH):
        return {"logs": []}
    with open(AUDIT_LOG_PATH, "r", encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    return {"logs": list(reversed(lines[-limit:]))}
