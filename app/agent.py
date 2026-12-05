import json
import os
import uuid
from datetime import datetime
from typing import Optional
import urllib.request

from app.clinical_rules import detect_cross_marker_syndromes, evaluate_parameters
from app.models import (
    AuditLogEntry,
    BiologicalSex,
    DiagnosticAlertCard,
    EscalationTicket,
    LabReportInput,
    PatientDemographics,
    SeverityLevel,
)
from app.pdf_parser import SafeParseError, extract_text_from_pdf, parse_lab_pdf_text

AUDIT_LOG_PATH = os.path.join("logs", "clinical_audit.jsonl")


class ClinicalAnomalyAgent:
    """
    Clinical Lab Report Anomaly Detector and Escalation Agent.
    Combines deterministic clinical rules (age/sex adjusted reference ranges, panic thresholds,
    cross-marker syndrome detection, drug-lab interaction checks) with optional LLM clinical synthesis
    and webhook escalation + immutable audit logging.
    """

    def __init__(self, webhook_url: Optional[str] = None, openai_api_key: Optional[str] = None):
        self.webhook_url = webhook_url or os.getenv("ESCALATION_WEBHOOK_URL")
        self.openai_api_key = openai_api_key or os.getenv("OPENAI_API_KEY")

    def _now(self) -> str:
        return datetime.utcnow().isoformat() + "Z"

    def _write_audit_file(self, card: DiagnosticAlertCard) -> None:
        os.makedirs(os.path.dirname(AUDIT_LOG_PATH), exist_ok=True)
        record = {
            "logged_at": self._now(),
            "report_id": card.report_id,
            "patient_id": card.patient.patient_id,
            "triage_status": card.overall_triage_status,
            "emergency_flag": card.emergency_triage_flag,
            "ticket_id": card.escalation_ticket.ticket_id if card.escalation_ticket else None,
            "audit_trail": [entry.model_dump() for entry in card.audit_trail],
        }
        with open(AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

    def _dispatch_webhook(self, ticket: EscalationTicket, report_id: str, summary: str) -> tuple[bool, str]:
        if not self.webhook_url:
            return False, "SIMULATED_WEBHOOK_DISPATCHED (Set ESCALATION_WEBHOOK_URL for live Slack/Email POST)"
        payload = {
            "text": f"🚨 [{ticket.priority}] Lab Escalation Ticket {ticket.ticket_id} | Report: {report_id}\n"
                    f"Target: {ticket.target_role} (SLA: {ticket.sla_minutes}m)\n"
                    f"Clinical Summary: {summary}"
        }
        try:
            req = urllib.request.Request(
                self.webhook_url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                return 200 <= resp.status < 300, f"HTTP_{resp.status}"
        except Exception as exc:
            return False, f"WEBHOOK_ERROR: {str(exc)}"

    def _generate_clinical_narrative(
        self,
        report: LabReportInput,
        critical_markers: list,
        abnormal_markers: list,
        syndromes: list,
        med_notes: list,
    ) -> str:
        # Optional LLM enhancement if OPENAI_API_KEY is configured
        if self.openai_api_key:
            try:
                from openai import OpenAI

                client = OpenAI(api_key=self.openai_api_key)
                prompt = (
                    f"Patient: {report.demographics.age}yo {report.demographics.biological_sex.value}, "
                    f"Meds: {report.demographics.medications}. "
                    f"Critical Panic Markers: {[m.model_dump() for m in critical_markers]}. "
                    f"Abnormal Markers: {[m.model_dump() for m in abnormal_markers]}. "
                    f"Cross-Marker Syndromes: {[s.model_dump() for s in syndromes]}. "
                    f"Drug Notes: {med_notes}. "
                    "Provide a concise 3-sentence clinical risk justification for the duty pathologist and ER triage coordinator."
                )
                completion = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a clinical pathology decision-support specialist."},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0.1,
                    max_tokens=180,
                )
                return completion.choices[0].message.content.strip()
            except Exception:
                pass  # Fall back cleanly to deterministic clinical justification

        parts = []
        if critical_markers:
            crit_str = ", ".join(
                f"{m.display_name} = {m.observed_value} {m.unit} ({m.flag_direction})" for m in critical_markers
            )
            parts.append(f"PANIC THRESHOLD BREACH: {crit_str}. Immediate physician notification required.")
        if syndromes:
            syn_str = "; ".join(f"{s.pattern_name}: {s.clinical_significance}" for s in syndromes)
            parts.append(f"Multi-marker correlation: {syn_str}")
        if not critical_markers and abnormal_markers:
            abn_str = ", ".join(f"{m.display_name} ({m.observed_value} {m.unit}, {m.flag_direction})" for m in abnormal_markers)
            parts.append(f"Non-panic out-of-range values detected: {abn_str}.")
        if med_notes:
            parts.append("Pharmacovigilance check: " + " ".join(med_notes))
        if not parts:
            return "All evaluated CBC, LFT, and KFT parameters lie within age- and biological-sex-adjusted reference intervals."
        return " ".join(parts)

    def build_safe_fail_card(self, report_id: str, reason: str, raw_excerpt: Optional[str] = None) -> DiagnosticAlertCard:
        now = self._now()
        audit = [
            AuditLogEntry(timestamp=now, event_type="INGESTION_ATTEMPT", actor="IngestionParser", details=f"Received report {report_id}"),
            AuditLogEntry(timestamp=now, event_type="SAFE_FAIL_TRIGGERED", actor="SafetyGuardrail", details=reason),
            AuditLogEntry(
                timestamp=now,
                event_type="ROUTED_TO_SUPERVISOR",
                actor="EscalationRouter",
                details="Routed incomplete/ambiguous report to Duty Pathologist manual verification queue.",
            ),
        ]
        ticket = EscalationTicket(
            ticket_id=f"TKT-SAFE-{uuid.uuid4().hex[:6].upper()}",
            priority="P2-URGENT",
            target_role="Duty Pathologist (Manual Verification Queue)",
            created_at=now,
            sla_minutes=15,
            recommended_actions=[
                "Manually inspect source lab report / requisition form",
                "Verify patient age, biological sex, and specimen integrity before releasing results",
            ],
            webhook_dispatched=False,
            webhook_status="QUEUED_MANUAL_REVIEW",
        )
        card = DiagnosticAlertCard(
            report_id=report_id,
            patient=PatientDemographics(patient_id="UNVERIFIED", age=0, biological_sex=BiologicalSex.FEMALE),
            overall_triage_status="SAFE_FAIL_MANUAL_REVIEW",
            emergency_triage_flag=False,
            clinical_justification=f"SAFE FAIL GUARDRAIL ACTIVATED: {reason} Automated clinical scoring halted to prevent false-negative triage.",
            evaluated_markers=[],
            flagged_critical_anomalies=[],
            cross_marker_anomalies=[],
            medication_interactions=[],
            escalation_ticket=ticket,
            audit_trail=audit,
            safe_fail_triggered=True,
            safe_fail_reason=reason,
        )
        self._write_audit_file(card)
        return card

    def analyze_json_report(self, report: LabReportInput) -> DiagnosticAlertCard:
        audit = [
            AuditLogEntry(
                timestamp=self._now(),
                event_type="REPORT_PARSED",
                actor="IngestionEngine",
                details=f"Parsed {len(report.parameters)} biomarkers for Patient {report.demographics.patient_id} ({report.demographics.age}y/{report.demographics.biological_sex.value}).",
            )
        ]

        # Safety check: negative or physically impossible values
        for k, v in report.parameters.items():
            if v < 0:
                return self.build_safe_fail_card(
                    report.report_id,
                    f"Physically impossible negative lab value detected ({k}={v}). Suspected LIS transcription error.",
                )

        if not report.parameters:
            return self.build_safe_fail_card(
                report.report_id,
                "Lab report contains zero valid biomarkers.",
            )

        evaluated, med_notes = evaluate_parameters(
            report.parameters, report.demographics, report.units
        )
        if not evaluated:
            return self.build_safe_fail_card(
                report.report_id,
                "None of the submitted parameter codes matched known CBC/LFT/KFT clinical schemas.",
            )

        syndromes = detect_cross_marker_syndromes(evaluated)
        critical_markers = [m for m in evaluated if m.severity == SeverityLevel.CRITICAL_PANIC]
        abnormal_markers = [m for m in evaluated if m.severity == SeverityLevel.ABNORMAL]

        emergency_flag = bool(critical_markers) or any(s.urgency == "CRITICAL" for s in syndromes)

        if critical_markers or syndromes or abnormal_markers:
            audit.append(
                AuditLogEntry(
                    timestamp=self._now(),
                    event_type="ANOMALY_FLAGGED",
                    actor="ClinicalRulesEngine",
                    details=f"Flagged {len(critical_markers)} panic markers, {len(abnormal_markers)} abnormal markers, and {len(syndromes)} cross-marker syndromes.",
                )
            )

        justification = self._generate_clinical_narrative(
            report, critical_markers, abnormal_markers, syndromes, med_notes
        )

        audit.append(
            AuditLogEntry(
                timestamp=self._now(),
                event_type="CLINICAL_VALIDATED",
                actor="DiagnosticValidator",
                details=f"Cross-checked age/sex bounds and {len(report.demographics.medications)} active medications.",
            )
        )

        ticket: Optional[EscalationTicket] = None
        if emergency_flag:
            triage_status = "EMERGENCY_ESCALATION"
            actions = [
                "Immediate verbal read-back call to Hospital Emergency Triage Coordinator & Attending Physician",
                "Repeat stat sample verification if pre-analytical hemolysis/clotting suspected",
            ]
            if any(m.marker_code == "potassium" and m.severity == SeverityLevel.CRITICAL_PANIC for m in critical_markers):
                actions.append("Obtain immediate 12-lead ECG and initiate hyperkalemia cardioprotective protocol")
            if any(m.marker_code in ("creatinine", "egfr") for m in critical_markers):
                actions.append("Hold nephrotoxic medications / RAAS blockers and consult Nephrology")
            if any(m.marker_code == "platelets" and m.severity == SeverityLevel.CRITICAL_PANIC for m in critical_markers):
                actions.append("Institute bleeding precautions and prepare platelet transfusion crossmatch")

            ticket = EscalationTicket(
                ticket_id=f"TKT-EMERG-{uuid.uuid4().hex[:6].upper()}",
                priority="P1-EMERGENCY",
                target_role="Hospital Emergency Triage Coordinator & Duty Pathologist",
                created_at=self._now(),
                sla_minutes=5,
                recommended_actions=actions,
            )
            dispatched, status_msg = self._dispatch_webhook(ticket, report.report_id, justification)
            ticket.webhook_dispatched = dispatched
            ticket.webhook_status = status_msg

            audit.append(
                AuditLogEntry(
                    timestamp=self._now(),
                    event_type="ESCALATED_TO_SUPERVISOR",
                    actor="EscalationDispatcher",
                    details=f"Created {ticket.ticket_id} (P1-EMERGENCY, SLA 5m) -> {ticket.target_role} [{status_msg}].",
                )
            )
        elif abnormal_markers or syndromes:
            triage_status = "ABNORMAL_REVIEW"
            ticket = EscalationTicket(
                ticket_id=f"TKT-WARN-{uuid.uuid4().hex[:6].upper()}",
                priority="P2-URGENT",
                target_role="Duty Pathologist",
                created_at=self._now(),
                sla_minutes=30,
                recommended_actions=[
                    "Review out-of-range markers against patient clinical history",
                    "Append interpretive pathology comment prior to report sign-off",
                ],
                webhook_dispatched=False,
                webhook_status="ROUTED_PATHOLOGIST_DASHBOARD",
            )
            audit.append(
                AuditLogEntry(
                    timestamp=self._now(),
                    event_type="ROUTED_TO_SUPERVISOR",
                    actor="EscalationDispatcher",
                    details=f"Created {ticket.ticket_id} (P2-URGENT) for Duty Pathologist review.",
                )
            )
        else:
            triage_status = "NORMAL_CLEAR"
            audit.append(
                AuditLogEntry(
                    timestamp=self._now(),
                    event_type="AUTO_CLEARED",
                    actor="DiagnosticValidator",
                    details="All biomarkers within normal limits; cleared for standard release.",
                )
            )

        card = DiagnosticAlertCard(
            report_id=report.report_id,
            patient=report.demographics,
            overall_triage_status=triage_status,
            emergency_triage_flag=emergency_flag,
            clinical_justification=justification,
            evaluated_markers=evaluated,
            flagged_critical_anomalies=critical_markers,
            cross_marker_anomalies=syndromes,
            medication_interactions=med_notes,
            escalation_ticket=ticket,
            audit_trail=audit,
        )
        self._write_audit_file(card)
        return card

    def analyze_pdf_report(self, pdf_bytes_or_path, fallback_report_id: str = "PDF-UPLOAD") -> DiagnosticAlertCard:
        try:
            raw_text = extract_text_from_pdf(pdf_bytes_or_path)
            parsed_report = parse_lab_pdf_text(raw_text, report_id=fallback_report_id)
            return self.analyze_json_report(parsed_report)
        except SafeParseError as exc:
            return self.build_safe_fail_card(fallback_report_id, str(exc))
        except Exception as exc:
            return self.build_safe_fail_card(fallback_report_id, f"PDF parsing exception: {str(exc)}")
