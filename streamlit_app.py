import io
import json
import os
import streamlit as st
from app.agent import AUDIT_LOG_PATH, ClinicalAnomalyAgent
from app.models import LabReportInput

st.set_page_config(
    page_title="Clinical Lab Anomaly & Escalation Agent",
    page_icon="🩺",
    layout="wide",
)

st.title("🩺 Clinical Lab Report Anomaly Detector & Escalation Agent")
st.caption("Automated CBC, LFT & KFT Triage • Age/Sex Reference Mapping • Cross-Marker Syndrome Detection • Drug-Lab Pharmacovigilance")

with st.sidebar:
    st.header("⚙️ Agent Configuration")
    webhook_url = st.text_input("Slack / Webhook URL (Optional)", placeholder="https://hooks.slack.com/services/...")
    api_key = st.text_input("OpenAI API Key (Optional for LLM narrative)", type="password")
    st.divider()
    st.markdown("**Clinical Coverage:**")
    st.markdown("""- **CBC:** Hemoglobin, WBC, Platelets
- **KFT:** Creatinine, Urea, eGFR, Potassium
- **LFT:** ALT, AST, Total Bilirubin, Albumin""")
    st.markdown("""**Safety Guardrails:**
- Age & Biological Sex bounds
- Multi-marker AKI / Hepatotoxicity / Cytopenia rules
- Safe-Fail routing on missing demographics or unreadable scans""")

agent = ClinicalAnomalyAgent(webhook_url=webhook_url or None, openai_api_key=api_key or None)


def render_alert_card(card):
    st.divider()
    if card.safe_fail_triggered:
        st.error(f"🛡️ SAFE-FAIL GUARDRAIL TRIGGERED — {card.overall_triage_status}")
    elif card.emergency_triage_flag:
        st.error(f"🚨 EMERGENCY TRIAGE FLAG ACTIVE — {card.overall_triage_status}")
    elif card.overall_triage_status == "ABNORMAL_REVIEW":
        st.warning(f"⚠️ ABNORMAL VALUES DETECTED — {card.overall_triage_status}")
    else:
        st.success(f"✅ NORMAL REPORT — {card.overall_triage_status}")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Report ID", card.report_id)
    col2.metric("Patient", f"{card.patient.patient_id} ({card.patient.age}y / {card.patient.biological_sex.value})")
    col3.metric("Panic Breaches", len(card.flagged_critical_anomalies))
    col4.metric("Cross-Marker Syndromes", len(card.cross_marker_anomalies))

    st.subheader("📋 Clinical Risk Justification")
    st.info(card.clinical_justification)

    if card.escalation_ticket:
        t = card.escalation_ticket
        with st.container(border=True):
            st.markdown(f"### 🎫 Escalation Ticket: `{t.ticket_id}` | Priority: **{t.priority}**")
            st.markdown(f"**Routed To:** {t.target_role} | **Response SLA:** {t.sla_minutes} mins | **Dispatch Status:** `{t.webhook_status}`")
            st.markdown("**Recommended Clinical Actions:**")
            for act in t.recommended_actions:
                st.markdown(f"- {act}")

    if card.cross_marker_anomalies:
        st.subheader("🔗 Complex Cross-Marker Syndromes Detected")
        for syn in card.cross_marker_anomalies:
            st.warning(f"**{syn.pattern_name}** ({syn.urgency}): {syn.clinical_significance}")

    if card.medication_interactions:
        st.subheader("💊 Drug-Induced Lab Abnormality Alerts (Extra Credit)")
        for note in card.medication_interactions:
            st.warning(note)

    if card.evaluated_markers:
        st.subheader("🧪 Parameter-by-Parameter Evaluation (Age & Sex Adjusted)")
        rows = []
        for m in card.evaluated_markers:
            rows.append({
                "Panel": m.panel,
                "Biomarker": m.display_name,
                "Observed": f"{m.observed_value} {m.unit}",
                "Ref Range": f"{m.reference_low} – {m.reference_high} {m.unit}",
                "Panic Threshold": f"<{m.panic_low}" if m.panic_low and not m.panic_high else (f">{m.panic_high}" if m.panic_high and not m.panic_low else f"<{m.panic_low} or >{m.panic_high}"),
                "Status": m.severity.value,
                "Direction": m.flag_direction or "—",
            })
        st.dataframe(rows, use_container_width=True)

    with st.expander("📜 Immutable Compliance Audit Trail", expanded=True):
        for entry in card.audit_trail:
            st.markdown(f"- `{entry.timestamp}` | **{entry.event_type}** (*{entry.actor}*): {entry.details}")

    with st.expander("🔍 Raw Structured JSON Output"):
        st.json(card.model_dump())


tab1, tab2, tab3, tab4 = st.tabs([
    "1️⃣ Preset Clinical Scenarios",
    "2️⃣ Upload Lab PDF Report",
    "3️⃣ Raw Lab JSON Input",
    "4️⃣ Audit Log Ledger",
])

with tab1:
    st.markdown("Select a realistic pathology case to test end-to-end anomaly detection, cross-marker correlation, drug interactions, and safe-fail behavior:")
    scenario_map = {
        "Case A: Acute Kidney Injury + Panic Hyperkalemia (68M on Lisinopril & Ibuprofen)": "sample_data/critical_aki_hyperkalemia.json",
        "Case B: Severe Thrombocytopenia + Pancytopenia (42F on Heparin)": "sample_data/critical_pancytopenia.json",
        "Case C: Drug-Induced Hepatotoxicity (54M on Atorvastatin & Acetaminophen)": "sample_data/abnormal_liver_dili.json",
        "Case D: Healthy Routine Checkup (29F)": "sample_data/normal_routine.json",
        "Case E: Safe-Fail Test — Missing Biological Sex / Corrupted Input": "sample_data/safe_fail_invalid.json",
    }
    choice = st.selectbox("Choose Sample Case", list(scenario_map.keys()))
    filepath = scenario_map[choice]
    with open(filepath, "r", encoding="utf-8") as f:
        sample_payload = json.load(f)

    st.code(json.dumps(sample_payload, indent=2), language="json")
    if st.button("🚀 Run Clinical Triage Agent on Selected Case", type="primary"):
        try:
            report_obj = LabReportInput(**sample_payload)
            result_card = agent.analyze_json_report(report_obj)
        except Exception as exc:
            result_card = agent.build_safe_fail_card(
                sample_payload.get("report_id", "INVALID-JSON"),
                f"Schema validation failure ({str(exc)}). Missing or malformed demographics/biomarkers.",
            )
        render_alert_card(result_card)

with tab2:
    st.markdown("Upload a multi-parameter pathology PDF report (CBC / LFT / KFT). Sample PDFs are available in `sample_data/`.")
    uploaded_pdf = st.file_uploader("Upload Pathology Report (.pdf)", type=["pdf"])
    if uploaded_pdf is not None:
        if st.button("📄 Parse & Analyze PDF Report", type="primary"):
            card = agent.analyze_pdf_report(io.BytesIO(uploaded_pdf.read()), fallback_report_id=uploaded_pdf.name)
            render_alert_card(card)

with tab3:
    st.markdown("Paste raw LIS (Laboratory Information System) JSON payload:")
    with open("sample_data/critical_aki_hyperkalemia.json", "r", encoding="utf-8") as f:
        default_json = f.read()
    raw_json_input = st.text_area("Lab Report JSON", value=default_json, height=300)
    if st.button("⚡ Evaluate Raw JSON", type="primary"):
        try:
            data = json.loads(raw_json_input)
            report_obj = LabReportInput(**data)
            card = agent.analyze_json_report(report_obj)
        except Exception as exc:
            card = agent.build_safe_fail_card("RAW-JSON-ERR", f"Invalid JSON payload: {str(exc)}")
        render_alert_card(card)

with tab4:
    st.markdown("Persistent audit log (`logs/clinical_audit.jsonl`) tracking every ingestion, validation, safe-fail, and escalation event:")
    if os.path.exists(AUDIT_LOG_PATH):
        with open(AUDIT_LOG_PATH, "r", encoding="utf-8") as f:
            entries = [json.loads(line) for line in f if line.strip()]
        st.json(list(reversed(entries[-20:])))
    else:
        st.info("No audit records logged yet. Run a report in Tabs 1–3 to generate audit entries.")
