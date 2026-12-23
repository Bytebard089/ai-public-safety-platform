import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dataclasses import asdict
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from detector import analyze
from graph_intel import analyze_reports
from geo_intel import load_demo_heatmap, compute_heatmap, GeoPoint

app = FastAPI(title="Scam Shield API", version="0.2.0")
BASE_DIR = Path(__file__).resolve().parent

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ──────────────────────────────────────────────────────────────────────────────
# Request / Response models
# ──────────────────────────────────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    text: str


class ReportRequest(BaseModel):
    text: str
    verdict: str
    reason: str


class AlertRequest(BaseModel):
    contact_name: str
    verdict: str
    reason: str = ""


class GraphReport(BaseModel):
    id: str
    city: str = ""
    text: str


class GraphAnalyzeRequest(BaseModel):
    reports: list[GraphReport]


class IntelPackageRequest(BaseModel):
    case_id: str = ""
    analysis: dict = {}
    clusters: list = []
    transcript: str = ""


class GeoReportItem(BaseModel):
    id: str
    city: str
    severity: str = "medium"
    text: str = ""


class GeoRequest(BaseModel):
    reports: list[GeoReportItem]


# ──────────────────────────────────────────────────────────────────────────────
# Core routes (unchanged)
# ──────────────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "version": "0.2.0"}


@app.post("/analyze")
def analyze_transcript(req: AnalyzeRequest):
    if not req.text or not req.text.strip():
        return {"error": "text is required"}
    result = analyze(req.text)
    payload = asdict(result)
    payload["flags"] = [asdict(f) if not isinstance(f, dict) else f for f in result.flags]
    return payload


@app.post("/report")
def generate_report(req: ReportRequest):
    draft = (
        "CYBERCRIME INCIDENT REPORT — DRAFT\n"
        "(Prepared for submission to cybercrime.gov.in or nearest police station. "
        "Review and edit before submitting — this is a draft only.)\n\n"
        f"Reported risk level: {req.verdict.upper()}\n"
        f"System assessment: {req.reason}\n\n"
        "Description of incident (as provided by citizen):\n"
        f"{req.text}\n\n"
        "Recommended next steps:\n"
        "1. Do not make any payment or share OTP/bank details.\n"
        "2. Block the number and do not rejoin any video call.\n"
        "3. Report at https://cybercrime.gov.in or call 1930 (national cybercrime helpline).\n"
        "4. Inform a trusted family member or local police station.\n"
    )
    return {"draft": draft}


@app.get("/graph/demo")
def graph_demo():
    with open(BASE_DIR / "data" / "fraud_reports.json") as f:
        reports = json.load(f)["reports"]
    result = analyze_reports(reports)
    return {
        "n_reports": result.n_reports,
        "n_entities": result.n_entities,
        "clusters": result.clusters,
        "image_base64": result.image_base64,
    }


@app.post("/graph/analyze")
def graph_analyze(req: GraphAnalyzeRequest):
    reports = [r.model_dump() for r in req.reports]
    result = analyze_reports(reports)
    return {
        "n_reports": result.n_reports,
        "n_entities": result.n_entities,
        "clusters": result.clusters,
        "image_base64": result.image_base64,
    }


@app.post("/alert")
def send_alert(req: AlertRequest):
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_ALERT_CHAT_ID")

    if not bot_token or not chat_id:
        return {
            "status": "simulated",
            "message": f"Alert simulated: {req.contact_name} would be notified of a "
                       f"{req.verdict} risk call. Set TELEGRAM_BOT_TOKEN and "
                       f"TELEGRAM_ALERT_CHAT_ID to send a real alert.",
        }

    import requests
    text = (
        f"⚠️ Scam Shield alert\n"
        f"Risk level: {req.verdict.upper()}\n"
        f"{req.reason}\n"
        f"Notifying: {req.contact_name}"
    )
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=10,
        )
        r.raise_for_status()
        return {"status": "sent", "message": f"Real Telegram alert sent to {req.contact_name}."}
    except requests.exceptions.RequestException:
        return {"status": "error", "message": "Telegram alert failed to send — check bot token and chat ID."}


# ──────────────────────────────────────────────────────────────────────────────
# NEW: Geospatial Intelligence
# ──────────────────────────────────────────────────────────────────────────────

@app.get("/geo/heatmap")
def geo_heatmap_demo():
    """
    Returns geospatial density data for the demo fraud report dataset.
    Points are weighted by severity and boosted for reports that are
    members of a detected fraud ring (shared infrastructure).
    """
    result = load_demo_heatmap(BASE_DIR / "data")
    return {
        "total_reports": result.total_reports,
        "cities_monitored": result.cities_monitored,
        "hotspot_city": result.hotspot_city,
        "points": [
            {
                "city": p.city,
                "lat": p.lat,
                "lon": p.lon,
                "density": p.density,
                "report_count": p.report_count,
                "severity_breakdown": p.severity_breakdown,
                "in_cluster": p.in_cluster,
            }
            for p in result.points
        ],
    }


@app.post("/geo/analyze")
def geo_analyze(req: GeoRequest):
    """Compute heatmap for a custom set of reports supplied by the caller."""
    reports = [r.model_dump() for r in req.reports]
    result = compute_heatmap(reports)
    return {
        "total_reports": result.total_reports,
        "cities_monitored": result.cities_monitored,
        "hotspot_city": result.hotspot_city,
        "points": [
            {
                "city": p.city,
                "lat": p.lat,
                "lon": p.lon,
                "density": p.density,
                "report_count": p.report_count,
                "severity_breakdown": p.severity_breakdown,
                "in_cluster": p.in_cluster,
            }
            for p in result.points
        ],
    }


# ──────────────────────────────────────────────────────────────────────────────
# NEW: Intelligence Package — structured export
# ──────────────────────────────────────────────────────────────────────────────

@app.post("/intel-package")
def build_intel_package(req: IntelPackageRequest):
    """
    Produces a structured, deterministic intelligence package that helps a
    citizen file a report. It is a draft summary, not certified evidence.

    Design principle: the package is NEVER generative — every field is derived
    from inputs the citizen provided or from the deterministic rule/graph layers.
    The LLM reason string is included verbatim and labelled as 'AI-assisted
    summary, not independently verified'. This keeps rule output and AI output clearly apart.
    """
    case_id = req.case_id or f"SS-{uuid.uuid4().hex[:8].upper()}"
    now = datetime.now(timezone.utc).isoformat()

    # Extract entity list from flags
    entities_in_flags = []
    for flag in req.analysis.get("flags", []):
        entities_in_flags.append({
            "type": flag.get("category", "unknown"),
            "phrase": flag.get("phrase", ""),
        })

    # Only include rings that share a phone, account, UPI ID or case number
    # with this transcript; unrelated rings would be false evidence.
    transcript_lower = req.transcript.lower()
    matching = [
        c for c in req.clusters
        if any(str(e).lower() in transcript_lower for e in c.get("shared_entities", []) if e)
    ]
    cluster_summary = []
    for i, c in enumerate(matching):
        cluster_summary.append({
            "ring_id": f"RING-{i + 1:02d}",
            "linked_reports": c.get("report_ids", []),
            "shared_entities": c.get("shared_entities", []),
            "cities": c.get("cities", []),
            "cluster_size": c.get("cluster_size", 0),
        })

    package = {
        "schema_version": "1.0",
        "package_id": f"PKG-{uuid.uuid4().hex[:12].upper()}",
        "case_id": case_id,
        "generated_at": now,
        "generated_by": "Scam Shield v0.2.0 — AI-assisted detection (rule + LLM hybrid)",
        "legal_notice": (
            "This package is produced by an automated system and is intended to "
            "assist, not replace, human investigation. All AI-assisted fields are "
            "clearly labelled. Rule-based flags are deterministic and auditable. "
            "Use it as a draft when reporting at cybercrime.gov.in; it is not certified evidence."
        ),
        "mha_advisory": "https://cybercrime.gov.in",
        "helpline": "1930",
        "detection_result": {
            "risk_score": req.analysis.get("score", 0),
            "verdict": req.analysis.get("verdict", "unknown"),
            "rule_score": req.analysis.get("rule_score", 0),
            "llm_score": req.analysis.get("llm_score"),
            "llm_available": req.analysis.get("llm_available", False),
            "ai_reason_string": req.analysis.get("reason", ""),
            "ai_reason_label": (
                "AI-assisted summary — not independently verified"
                if req.analysis.get("llm_available")
                else "Rule-based summary"
            ),
            "flags": entities_in_flags,
        },
        "transcript": {
            "text": req.transcript,
            "char_count": len(req.transcript),
        },
        "fraud_ring_intelligence": cluster_summary,
        "recommended_actions": [
            "Do not make any payment or share OTP/bank details.",
            "Block the number and do not rejoin any video call.",
            "Report at https://cybercrime.gov.in or call 1930.",
            "Inform a trusted family member or local police station.",
            "Preserve call logs, screenshots, and transaction receipts as evidence.",
        ],
    }
    return package
