from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class BiologicalSex(str, Enum):
    MALE = "M"
    FEMALE = "F"


class SeverityLevel(str, Enum):
    NORMAL = "NORMAL"
    ABNORMAL = "ABNORMAL"
    CRITICAL_PANIC = "CRITICAL_PANIC"


class PatientDemographics(BaseModel):
    patient_id: str = Field(..., description="Unique patient or accession identifier")
    name: Optional[str] = Field(default="Anonymous Patient")
    age: int = Field(..., ge=0, le=130, description="Patient age in years")
    biological_sex: BiologicalSex = Field(..., description="Biological sex: M or F")
    medications: List[str] = Field(default_factory=list, description="Current active medications")


class LabParameterInput(BaseModel):
    name: str
    value: float
    unit: str


class LabReportInput(BaseModel):
    report_id: str
    collected_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat() + "Z")
    demographics: PatientDemographics
    parameters: Dict[str, float] = Field(
        ..., description="Normalized test code -> numeric value mapping (e.g., {'creatinine': 4.2, 'egfr': 14})"
    )
    units: Dict[str, str] = Field(default_factory=dict)
    raw_text_excerpt: Optional[str] = None


class EvaluatedMarker(BaseModel):
    marker_code: str
    display_name: str
    panel: str
    observed_value: float
    unit: str
    reference_low: float
    reference_high: float
    panic_low: Optional[float] = None
    panic_high: Optional[float] = None
    severity: SeverityLevel
    flag_direction: Optional[str] = None  # HIGH, LOW, PANIC_HIGH, PANIC_LOW
    drug_interaction_note: Optional[str] = None


class CrossMarkerSyndrome(BaseModel):
    pattern_name: str
    involved_markers: List[str]
    clinical_significance: str
    urgency: str


class EscalationTicket(BaseModel):
    ticket_id: str
    priority: str  # P1-EMERGENCY, P2-URGENT, ROUTINE
    target_role: str
    created_at: str
    sla_minutes: int
    recommended_actions: List[str]
    webhook_dispatched: bool = False
    webhook_status: str = "SIMULATED_LOCAL"


class AuditLogEntry(BaseModel):
    timestamp: str
    event_type: str
    actor: str
    details: str


class DiagnosticAlertCard(BaseModel):
    report_id: str
    patient: PatientDemographics
    overall_triage_status: str  # EMERGENCY_ESCALATION, ABNORMAL_REVIEW, NORMAL_CLEAR, SAFE_FAIL_MANUAL_REVIEW
    emergency_triage_flag: bool
    clinical_justification: str
    evaluated_markers: List[EvaluatedMarker]
    flagged_critical_anomalies: List[EvaluatedMarker]
    cross_marker_anomalies: List[CrossMarkerSyndrome]
    medication_interactions: List[str]
    escalation_ticket: Optional[EscalationTicket] = None
    audit_trail: List[AuditLogEntry]
    safe_fail_triggered: bool = False
    safe_fail_reason: Optional[str] = None
