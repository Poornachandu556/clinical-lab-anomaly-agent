import re
from typing import Dict, Optional, Tuple
try:
    import pdfplumber
except ImportError:
    pdfplumber = None
from pypdf import PdfReader
from app.models import BiologicalSex, LabReportInput, PatientDemographics

MARKER_ALIASES = {
    "hemoglobin": [r"hemoglobin", r"\bhgb\b", r"\bhb\b"],
    "wbc": [r"white blood cell(?:s| count)?", r"\bwbc\b", r"total leucocyte count", r"\btlc\b"],
    "platelets": [r"platelet(?:s| count)?", r"\bplt\b"],
    "creatinine": [r"serum creatinine", r"\bcreatinine\b"],
    "urea": [r"blood urea(?: nitrogen)?", r"\burea\b", r"\bbun\b"],
    "egfr": [r"estimated gfr", r"\begfr\b", r"\bgfr\b"],
    "potassium": [r"serum potassium", r"\bpotassium\b", r"\bk\+\b"],
    "alt": [r"\balt\b", r"\bsgpt\b", r"alanine aminotransferase"],
    "ast": [r"\bast\b", r"\bsgot\b", r"aspartate aminotransferase"],
    "total_bilirubin": [r"total bilirubin", r"bilirubin[\s,]+total", r"\bt\.?\s*bilirubin\b"],
    "albumin": [r"serum albumin", r"\balbumin\b"],
}


class SafeParseError(Exception):
    """Raised when a report lacks mandatory safety fields (demographics or valid numeric markers)."""


def extract_text_from_pdf(pdf_bytes_or_path) -> str:
    text_chunks = []
    if pdfplumber is not None:
        with pdfplumber.open(pdf_bytes_or_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text_chunks.append(page_text)
    else:
        reader = PdfReader(pdf_bytes_or_path)
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text_chunks.append(page_text)
    return "\n".join(text_chunks).strip()


def parse_demographics_from_text(text: str) -> Tuple[Optional[str], Optional[int], Optional[BiologicalSex], list]:
    pid_match = re.search(r"(?:Patient\s*ID|Accession|MRN)\s*[:\-]\s*([A-Za-z0-9\-_]+)", text, re.IGNORECASE)
    patient_id = pid_match.group(1).strip() if pid_match else None

    age_match = re.search(r"(?:Age)\s*[:\-]\s*(\d{1,3})\s*(?:yrs?|years?|y)?", text, re.IGNORECASE)
    age = int(age_match.group(1)) if age_match else None

    sex_match = re.search(r"(?:Sex|Gender)\s*[:\-]\s*(Male|Female|M|F)\b", text, re.IGNORECASE)
    sex = None
    if sex_match:
        raw_sex = sex_match.group(1).upper()
        sex = BiologicalSex.MALE if raw_sex.startswith("M") else BiologicalSex.FEMALE

    meds = []
    med_match = re.search(r"(?:Medications|Current Meds|Drugs)\s*[:\-]\s*(.+)", text, re.IGNORECASE)
    if med_match:
        raw_meds = med_match.group(1).strip()
        if raw_meds.lower() not in ("none", "nil", "n/a", "-"):
            meds = [m.strip() for m in raw_meds.split(",") if m.strip()]

    return patient_id, age, sex, meds


def parse_lab_pdf_text(text: str, report_id: str = "PDF-AUTO") -> LabReportInput:
    if not text or len(text.strip()) < 20:
        raise SafeParseError(
            "Unreadable or empty PDF document (possibly a scanned image without OCR text layer). Escalating to manual pathology review."
        )

    patient_id, age, sex, meds = parse_demographics_from_text(text)
    if age is None or sex is None:
        raise SafeParseError(
            f"Missing mandatory patient demographics (Age={age}, Biological Sex={sex}). Cannot safely apply age/sex-adjusted reference intervals."
        )

    parameters: Dict[str, float] = {}
    for canonical_name, patterns in MARKER_ALIASES.items():
        for pat in patterns:
            # Match parameter label followed by optional separators and a numeric value
            regex = rf"(?:{pat})\s*[:\-|\s]\s*([<>]?\d+(?:\.\d+)?)"
            m = re.search(regex, text, re.IGNORECASE)
            if m:
                raw_num = m.group(1).lstrip("<>")
                try:
                    parameters[canonical_name] = float(raw_num)
                    break
                except ValueError:
                    continue

    if not parameters:
        raise SafeParseError(
            "No recognized CBC, LFT, or KFT numeric biomarkers could be extracted from the report."
        )

    rep_match = re.search(r"(?:Report\s*ID)\s*[:\-]\s*([A-Za-z0-9\-_]+)", text, re.IGNORECASE)
    resolved_report_id = rep_match.group(1).strip() if rep_match else report_id

    return LabReportInput(
        report_id=resolved_report_id,
        demographics=PatientDemographics(
            patient_id=patient_id or "UNKNOWN-PID",
            age=age,
            biological_sex=sex,
            medications=meds,
        ),
        parameters=parameters,
        raw_text_excerpt=text[:600],
    )
