"""AI & Predictive Intelligence module using IsolationForest and statistical z-score baselines."""

import numpy as np
from sklearn.ensemble import IsolationForest
from sqlalchemy.orm import Session

from backend.app.db.models import Incident, MetricSample, Service
from backend.app.services.calibration import get_or_create_calibration
from backend.app.services.dependency import analyze_topology

AI_LIMITATIONS = [
    "Statistical anomaly detection and IsolationForest require sufficient baseline history (>= 8 samples per service).",
    "Predictive insights are advisory only and never automatically authorize high-risk failover operations.",
    "No predictive accuracy guarantee is claimed without workload-specific historical benchmarking.",
]


def analyze_anomalies_and_recommendations(db: Session, org_id: str) -> dict:
    """Detect metric anomalies via calibrated IsolationForest/z-score and correlate root causes."""
    cal = get_or_create_calibration(db, org_id)
    services = db.query(Service).filter(Service.organization_id == org_id).order_by(Service.slug).all()
    topology = analyze_topology(db, org_id)
    open_incidents = (
        db.query(Incident)
        .filter(Incident.organization_id == org_id, Incident.status.in_(["open", "acknowledged", "investigating"]))
        .all()
    )

    anomalies = []
    forecasts = []

    for svc in services:
        samples = (
            db.query(MetricSample)
            .filter(MetricSample.organization_id == org_id, MetricSample.service_id == svc.id)
            .order_by(MetricSample.observed_at.asc())
            .limit(100)
            .all()
        )
        latencies = [float(s.latency_ms) for s in samples if s.latency_ms is not None]
        err_rates = [float(s.error_rate_pct) for s in samples]

        if len(latencies) >= 8:
            features = np.array([[latencies[i], err_rates[i] if i < len(err_rates) else 0.0] for i in range(len(latencies))])
            model = IsolationForest(contamination=cal.isolation_contamination, random_state=42)
            preds = model.fit_predict(features)
            latest_is_anomaly = int(preds[-1]) == -1
            mean_lat = float(np.mean(latencies[:-1]))
            std_lat = float(np.std(latencies[:-1])) or 1.0
            z_score = round((latencies[-1] - mean_lat) / std_lat, 2)
            method = "IsolationForest + Z-score"
            confidence = round(min(0.92, 0.5 + len(latencies) * 0.015), 2)
        elif len(latencies) >= 3:
            mean_lat = float(np.mean(latencies[:-1]))
            std_lat = float(np.std(latencies[:-1])) or 1.0
            z_score = round((latencies[-1] - mean_lat) / std_lat, 2)
            latest_is_anomaly = abs(z_score) >= cal.z_score_threshold or (err_rates and err_rates[-1] > 10.0)
            method = "Statistical Z-score baseline"
            confidence = 0.48
        else:
            mean_lat = latencies[-1] if latencies else 0.0
            z_score = 0.0
            latest_is_anomaly = svc.status in ("down", "degraded")
            method = "Rule-based status fallback"
            confidence = 0.35

        if latest_is_anomaly or svc.status in ("down", "degraded"):
            anomalies.append(
                {
                    "service_id": svc.id,
                    "slug": svc.slug,
                    "name": svc.name,
                    "status": svc.status,
                    "latest_latency_ms": latencies[-1] if latencies else None,
                    "baseline_latency_ms": round(mean_lat, 2),
                    "z_score": z_score,
                    "method": method,
                    "confidence": confidence,
                    "evidence": f"Observed status={svc.status}, latency={latencies[-1] if latencies else 'N/A'}ms vs baseline {round(mean_lat, 1)}ms (n={len(latencies)}).",
                }
            )

        if len(latencies) >= 4:
            slope = float(np.polyfit(np.arange(len(latencies)), np.array(latencies), 1)[0])
            trend = "rising" if slope > 5.0 else "falling" if slope < -5.0 else "stable"
            forecasts.append(
                {
                    "service_slug": svc.slug,
                    "latency_trend": trend,
                    "slope_ms_per_sample": round(slope, 2),
                    "sample_count": len(latencies),
                }
            )

    # Root-cause candidate correlation
    spof_slugs = {s["slug"] for s in topology["single_points_of_failure"]}
    root_cause_candidates = []
    for inc in open_incidents:
        svc = next((s for s in services if s.id == inc.service_id), None)
        if not svc:
            continue
        node = next((n for n in topology["nodes"] if n["id"] == svc.id), None)
        upstream_unhealthy = [
            s.slug
            for s in services
            if node and s.slug in node.get("depends_on", []) and s.status in ("down", "degraded")
        ]
        root_cause_candidates.append(
            {
                "incident_id": inc.id,
                "incident_title": inc.title,
                "suspected_root_cause": upstream_unhealthy[0] if upstream_unhealthy else svc.slug,
                "is_spof": svc.slug in spof_slugs,
                "confidence": 0.78 if upstream_unhealthy else 0.62,
                "evidence": (
                    f"Upstream dependency {upstream_unhealthy} is unhealthy."
                    if upstream_unhealthy
                    else f"No unhealthy upstream dependencies for {svc.slug}; failure appears localized."
                ),
            }
        )

    recommendations = []
    for a in anomalies:
        recommendations.append(
            {
                "target": a["slug"],
                "action": f"Assess recovery readiness and inspect recent latency/error spikes on {a['slug']}.",
                "requires_human_approval": True,
                "confidence": a["confidence"],
                "evidence": a["evidence"],
            }
        )

    return {
        "anomalies": anomalies,
        "forecasts": forecasts,
        "root_cause_candidates": root_cause_candidates,
        "recommendations": recommendations,
        "limitations": AI_LIMITATIONS,
    }
