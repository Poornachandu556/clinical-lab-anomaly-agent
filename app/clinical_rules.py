from typing import Dict, List, Optional, Tuple
from app.models import (
    BiologicalSex,
    CrossMarkerSyndrome,
    EvaluatedMarker,
    PatientDemographics,
    SeverityLevel,
)

# Age- and sex-adjusted clinical reference & panic thresholds for CBC, LFT, and KFT
REFERENCE_RANGES = {
    # Complete Blood Count (CBC)
    "hemoglobin": {
        "display_name": "Hemoglobin",
        "panel": "Complete Blood Count (CBC)",
        "unit": "g/dL",
        "ranges": {
            "M": {"low": 13.5, "high": 17.5, "panic_low": 7.0, "panic_high": 20.0},
            "F": {"low": 12.0, "high": 15.5, "panic_low": 7.0, "panic_high": 20.0},
        },
    },
    "wbc": {
        "display_name": "White Blood Cell Count (WBC)",
        "panel": "Complete Blood Count (CBC)",
        "unit": "x10^3/uL",
        "ranges": {
            "ALL": {"low": 4.5, "high": 11.0, "panic_low": 2.0, "panic_high": 30.0},
        },
    },
    "platelets": {
        "display_name": "Platelet Count",
        "panel": "Complete Blood Count (CBC)",
        "unit": "x10^3/uL",
        "ranges": {
            "ALL": {"low": 150.0, "high": 450.0, "panic_low": 50.0, "panic_high": 1000.0},
        },
    },
    # Kidney Function Tests (KFT)
    "creatinine": {
        "display_name": "Serum Creatinine",
        "panel": "Kidney Function Test (KFT)",
        "unit": "mg/dL",
        "ranges": {
            "M": {"low": 0.74, "high": 1.35, "panic_low": None, "panic_high": 4.0},
            "F": {"low": 0.59, "high": 1.04, "panic_low": None, "panic_high": 4.0},
        },
    },
    "urea": {
        "display_name": "Blood Urea / BUN",
        "panel": "Kidney Function Test (KFT)",
        "unit": "mg/dL",
        "ranges": {
            "ALL": {"low": 7.0, "high": 20.0, "panic_low": None, "panic_high": 100.0},
        },
    },
    "egfr": {
        "display_name": "Estimated GFR (eGFR)",
        "panel": "Kidney Function Test (KFT)",
        "unit": "mL/min/1.73m2",
        "ranges": {
            "ALL": {"low": 60.0, "high": 120.0, "panic_low": 15.0, "panic_high": None},
        },
    },
    "potassium": {
        "display_name": "Serum Potassium (K+)",
        "panel": "Kidney Function Test (KFT)",
        "unit": "mmol/L",
        "ranges": {
            "ALL": {"low": 3.5, "high": 5.1, "panic_low": 2.8, "panic_high": 6.2},
        },
    },
    # Liver Function Tests (LFT)
    "alt": {
        "display_name": "ALT (SGPT)",
        "panel": "Liver Function Test (LFT)",
        "unit": "U/L",
        "ranges": {
            "M": {"low": 7.0, "high": 55.0, "panic_low": None, "panic_high": 500.0},
            "F": {"low": 7.0, "high": 45.0, "panic_low": None, "panic_high": 500.0},
        },
    },
    "ast": {
        "display_name": "AST (SGOT)",
        "panel": "Liver Function Test (LFT)",
        "unit": "U/L",
        "ranges": {
            "M": {"low": 8.0, "high": 48.0, "panic_low": None, "panic_high": 500.0},
            "F": {"low": 8.0, "high": 43.0, "panic_low": None, "panic_high": 500.0},
        },
    },
    "total_bilirubin": {
        "display_name": "Total Bilirubin",
        "panel": "Liver Function Test (LFT)",
        "unit": "mg/dL",
        "ranges": {
            "ALL": {"low": 0.1, "high": 1.2, "panic_low": None, "panic_high": 12.0},
        },
    },
    "albumin": {
        "display_name": "Serum Albumin",
        "panel": "Liver Function Test (LFT)",
        "unit": "g/dL",
        "ranges": {
            "ALL": {"low": 3.5, "high": 5.0, "panic_low": 1.5, "panic_high": None},
        },
    },
}

# Drug-induced lab abnormality knowledge base (Extra Credit)
MEDICATION_INTERACTION_RULES = [
    {
        "drugs": ["lisinopril", "enalapril", "ramipril", "losartan", "telmisartan", "spironolactone"],
        "markers": ["potassium", "creatinine", "egfr"],
        "direction": "HIGH",
        "note": "RAAS inhibitor / potassium-sparing agent can induce hyperkalemia and acute serum creatinine elevation / eGFR drop.",
    },
    {
        "drugs": ["ibuprofen", "diclofenac", "naproxen", "ketorolac", "aspirin", "celecoxib"],
        "markers": ["creatinine", "urea", "egfr", "hemoglobin"],
        "direction": "ANY",
        "note": "NSAID exposure associated with prostaglandin-mediated renal hypoperfusion (elevated creatinine/urea) or occult GI blood loss (low hemoglobin).",
    },
    {
        "drugs": ["atorvastatin", "rosuvastatin", "simvastatin", "acetaminophen", "paracetamol", "isoniazid", "methotrexate", "valproate"],
        "markers": ["alt", "ast", "total_bilirubin"],
        "direction": "HIGH",
        "note": "Potential drug-induced hepatocellular injury (DILI); correlate transaminase/bilirubin rise with medication timing.",
    },
    {
        "drugs": ["heparin", "enoxaparin", "linezolid", "chemotherapy", "valproate", "trimethoprim"],
        "markers": ["platelets", "wbc", "hemoglobin"],
        "direction": "LOW",
        "note": "Medication linked to myelosuppression or immune-mediated thrombocytopenia (e.g., Heparin-Induced Thrombocytopenia - HIT).",
    },
]


def get_adjusted_range(marker_code: str, demographics: PatientDemographics) -> Optional[dict]:
    meta = REFERENCE_RANGES.get(marker_code)
    if not meta:
        return None
    sex_key = demographics.biological_sex.value
    bounds = dict(meta["ranges"].get(sex_key) or meta["ranges"].get("ALL"))

    # Age adjustments (e.g., pediatric hemoglobin/creatinine or geriatric eGFR baseline shifts)
    if demographics.age < 12:
        if marker_code == "hemoglobin":
            bounds["low"] = 11.5
            bounds["high"] = 15.5
        elif marker_code == "creatinine":
            bounds["low"] = 0.30
            bounds["high"] = 0.70
            bounds["panic_high"] = 2.5
    elif demographics.age >= 65:
        if marker_code == "hemoglobin" and sex_key == "M":
            bounds["low"] = 12.5
        elif marker_code == "egfr":
            bounds["low"] = 50.0  # Physiological age-related GFR decline, panic remains 15.0

    return {
        "display_name": meta["display_name"],
        "panel": meta["panel"],
        "unit": meta["unit"],
        **bounds,
    }


def check_medication_interaction(
    marker_code: str, direction: Optional[str], medications: List[str]
) -> Optional[str]:
    if not medications or not direction:
        return None
    norm_meds = [m.strip().lower() for m in medications]
    is_high = "HIGH" in direction
    is_low = "LOW" in direction

    for rule in MEDICATION_INTERACTION_RULES:
        if marker_code in rule["markers"]:
            matched_drugs = [
                med for med in norm_meds if any(trigger in med for trigger in rule["drugs"])
            ]
            if matched_drugs:
                if (
                    rule["direction"] == "ANY"
                    or (rule["direction"] == "HIGH" and is_high)
                    or (rule["direction"] == "LOW" and is_low)
                ):
                    return f"Medication Alert ({', '.join(matched_drugs)}): {rule['note']}"
    return None


def evaluate_parameters(
    parameters: Dict[str, float],
    demographics: PatientDemographics,
    custom_units: Dict[str, str],
) -> Tuple[List[EvaluatedMarker], List[str]]:
    evaluated: List[EvaluatedMarker] = []
    med_notes: List[str] = []

    for code, val in parameters.items():
        norm_code = code.strip().lower()
        ref = get_adjusted_range(norm_code, demographics)
        if not ref:
            continue

        severity = SeverityLevel.NORMAL
        direction = None

        if ref["panic_low"] is not None and val <= ref["panic_low"]:
            severity = SeverityLevel.CRITICAL_PANIC
            direction = "PANIC_LOW"
        elif ref["panic_high"] is not None and val >= ref["panic_high"]:
            severity = SeverityLevel.CRITICAL_PANIC
            direction = "PANIC_HIGH"
        elif val < ref["low"]:
            severity = SeverityLevel.ABNORMAL
            direction = "LOW"
        elif val > ref["high"]:
            severity = SeverityLevel.ABNORMAL
            direction = "HIGH"

        drug_note = check_medication_interaction(norm_code, direction, demographics.medications)
        if drug_note and drug_note not in med_notes:
            med_notes.append(drug_note)

        evaluated.append(
            EvaluatedMarker(
                marker_code=norm_code,
                display_name=ref["display_name"],
                panel=ref["panel"],
                observed_value=val,
                unit=custom_units.get(norm_code, ref["unit"]),
                reference_low=ref["low"],
                reference_high=ref["high"],
                panic_low=ref["panic_low"],
                panic_high=ref["panic_high"],
                severity=severity,
                flag_direction=direction,
                drug_interaction_note=drug_note,
            )
        )

    return evaluated, med_notes


def detect_cross_marker_syndromes(evaluated: List[EvaluatedMarker]) -> List[CrossMarkerSyndrome]:
    by_code = {m.marker_code: m for m in evaluated}
    syndromes: List[CrossMarkerSyndrome] = []

    # 1. Acute Kidney Injury (AKI) / Renal Failure Triad: Creatinine + eGFR + Urea
    creat = by_code.get("creatinine")
    egfr = by_code.get("egfr")
    urea = by_code.get("urea")
    k_ion = by_code.get("potassium")

    if creat and egfr and creat.observed_value > creat.reference_high and egfr.observed_value < egfr.reference_low:
        involved = ["creatinine", "egfr"]
        detail = f"Elevated Creatinine ({creat.observed_value} {creat.unit}) paired with reduced eGFR ({egfr.observed_value} {egfr.unit})"
        if urea and urea.observed_value > urea.reference_high:
            involved.append("urea")
            detail += f" and uremia (Urea: {urea.observed_value} {urea.unit})"
        if k_ion and k_ion.observed_value > k_ion.reference_high:
            involved.append("potassium")
            detail += f" complicated by hyperkalemia (K+: {k_ion.observed_value} {k_ion.unit}) — arrhythmogenic risk"
        urgency = "CRITICAL" if (
            creat.severity == SeverityLevel.CRITICAL_PANIC
            or egfr.severity == SeverityLevel.CRITICAL_PANIC
            or (k_ion and k_ion.severity == SeverityLevel.CRITICAL_PANIC)
        ) else "HIGH"
        syndromes.append(
            CrossMarkerSyndrome(
                pattern_name="Acute Kidney Injury (AKI) / Azotemia Pattern",
                involved_markers=involved,
                clinical_significance=detail + ".",
                urgency=urgency,
            )
        )

    # 2. Hepatocellular Injury / Cholestatic Decompensation: ALT + AST + Bilirubin / Albumin
    alt = by_code.get("alt")
    ast = by_code.get("ast")
    bili = by_code.get("total_bilirubin")
    alb = by_code.get("albumin")

    if alt and ast and alt.observed_value > alt.reference_high and ast.observed_value > ast.reference_high:
        involved = ["alt", "ast"]
        detail = f"Concurrent transaminitis (ALT {alt.observed_value} {alt.unit}, AST {ast.observed_value} {ast.unit})"
        if bili and bili.observed_value > bili.reference_high:
            involved.append("total_bilirubin")
            detail += f" with hyperbilirubinemia ({bili.observed_value} {bili.unit}) — Hy's Law hepatotoxicity signal"
        if alb and alb.observed_value < alb.reference_low:
            involved.append("albumin")
            detail += f" and hypoalbuminemia ({alb.observed_value} {alb.unit}) indicating synthetic liver dysfunction"
        urgency = "CRITICAL" if any(
            by_code[c].severity == SeverityLevel.CRITICAL_PANIC for c in involved
        ) else "HIGH"
        syndromes.append(
            CrossMarkerSyndrome(
                pattern_name="Acute Hepatocellular Injury / Liver Dysfunction",
                involved_markers=involved,
                clinical_significance=detail + ".",
                urgency=urgency,
            )
        )

    # 3. Pancytopenia / Bicytopenia Hemorrhagic & Sepsis Risk: Platelets + Hemoglobin + WBC
    plt = by_code.get("platelets")
    hb = by_code.get("hemoglobin")
    wbc = by_code.get("wbc")

    low_lines = []
    if plt and plt.observed_value < plt.reference_low:
        low_lines.append(("platelets", f"Platelets {plt.observed_value} {plt.unit}"))
    if hb and hb.observed_value < hb.reference_low:
        low_lines.append(("hemoglobin", f"Hemoglobin {hb.observed_value} {hb.unit}"))
    if wbc and wbc.observed_value < wbc.reference_low:
        low_lines.append(("wbc", f"WBC {wbc.observed_value} {wbc.unit}"))

    if len(low_lines) >= 2:
        involved = [x[0] for x in low_lines]
        desc = ", ".join(x[1] for x in low_lines)
        urgency = "CRITICAL" if any(
            by_code[c].severity == SeverityLevel.CRITICAL_PANIC for c in involved
        ) else "HIGH"
        syndromes.append(
            CrossMarkerSyndrome(
                pattern_name="Multi-Lineage Cytopenia (Bicytopenia / Pancytopenia)",
                involved_markers=involved,
                clinical_significance=f"Concurrent suppression across hematologic cell lines ({desc}) — evaluate for acute hemorrhage, marrow suppression, or sepsis.",
                urgency=urgency,
            )
        )

    return syndromes
