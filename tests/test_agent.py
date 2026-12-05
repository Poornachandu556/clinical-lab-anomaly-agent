import os
from app.agent import ClinicalAnomalyAgent
from app.models import BiologicalSex, LabReportInput, PatientDemographics

agent = ClinicalAnomalyAgent()


def test_critical_aki_and_drug_interaction():
    report = LabReportInput(
        report_id="TEST-001",
        demographics=PatientDemographics(
            patient_id="P1",
            age=68,
            biological_sex=BiologicalSex.MALE,
            medications=["Lisinopril", "Ibuprofen"],
        ),
        parameters={
            "creatinine": 4.8,
            "egfr": 12.0,
            "urea": 110.0,
            "potassium": 6.5,
        },
    )
    card = agent.analyze_json_report(report)
    assert card.emergency_triage_flag is True
    assert card.overall_triage_status == "EMERGENCY_ESCALATION"
    assert len(card.flagged_critical_anomalies) == 4
    assert any("Acute Kidney Injury" in s.pattern_name for s in card.cross_marker_anomalies)
    assert len(card.medication_interactions) >= 1
    assert card.escalation_ticket is not None
    assert card.escalation_ticket.priority == "P1-EMERGENCY"


def test_sex_adjusted_hemoglobin():
    # Hemoglobin 12.5 g/dL is NORMAL for Female (12.0-15.5) but ABNORMAL LOW for Male (13.5-17.5)
    female_rep = LabReportInput(
        report_id="TEST-002F",
        demographics=PatientDemographics(patient_id="PF", age=30, biological_sex=BiologicalSex.FEMALE),
        parameters={"hemoglobin": 12.5},
    )
    male_rep = LabReportInput(
        report_id="TEST-002M",
        demographics=PatientDemographics(patient_id="PM", age=30, biological_sex=BiologicalSex.MALE),
        parameters={"hemoglobin": 12.5},
    )
    f_card = agent.analyze_json_report(female_rep)
    m_card = agent.analyze_json_report(male_rep)
    assert f_card.overall_triage_status == "NORMAL_CLEAR"
    assert m_card.overall_triage_status == "ABNORMAL_REVIEW"


def test_pdf_parsing_and_safe_fail():
    ok_card = agent.analyze_pdf_report("sample_data/sample_critical_report.pdf")
    assert ok_card.emergency_triage_flag is True
    assert ok_card.safe_fail_triggered is False

    fail_card = agent.analyze_pdf_report("sample_data/sample_missing_demographics_safefail.pdf")
    assert fail_card.safe_fail_triggered is True
    assert fail_card.overall_triage_status == "SAFE_FAIL_MANUAL_REVIEW"
