"""AI & Risk Calibration and Reproducible Benchmark Engine."""

import json
import numpy as np
from sklearn.ensemble import IsolationForest
from sqlalchemy.orm import Session

from backend.app.db.base import utc_now
from backend.app.db.models import IntelligenceCalibration
from backend.app.services.audit import write_audit


def get_or_create_calibration(db: Session, org_id: str) -> IntelligenceCalibration:
    """Return organization AI calibration parameters, creating defaults if absent."""
    cal = db.query(IntelligenceCalibration).filter(IntelligenceCalibration.organization_id == org_id).first()
    if not cal:
        cal = IntelligenceCalibration(
            organization_id=org_id,
            isolation_contamination=0.12,
            z_score_threshold=2.5,
        )
        db.add(cal)
        db.flush()
    return cal


def update_calibration(
    db: Session,
    *,
    org_id: str,
    actor: str,
    isolation_contamination: float,
    z_score_threshold: float,
) -> dict:
    """Persist tuned anomaly detection hyperparameters for an organization."""
    cal = get_or_create_calibration(db, org_id)
    cal.isolation_contamination = isolation_contamination
    cal.z_score_threshold = z_score_threshold
    cal.updated_at = utc_now()
    db.flush()
    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="intelligence.calibration_updated",
        resource_type="intelligence_calibration",
        resource_id=cal.id,
        details={"isolation_contamination": isolation_contamination, "z_score_threshold": z_score_threshold},
    )
    return serialize_calibration(cal)


def run_anomaly_benchmark(db: Session, *, org_id: str, actor: str) -> dict:
    """Benchmark IsolationForest + Z-score detector on reproducible labeled telemetry traces."""
    cal = get_or_create_calibration(db, org_id)

    rng = np.random.default_rng(42)
    # 40 normal samples (latency ~45ms, error_rate ~0.1%)
    normal_lat = rng.normal(loc=45.0, scale=6.0, size=40).clip(10.0, 90.0)
    normal_err = rng.uniform(0.0, 0.4, size=40)
    normal_labels = np.zeros(40, dtype=int)

    # 10 labeled anomalies (latency spikes, error bursts, gradual saturation)
    anom_lat = np.array([320.0, 480.0, 950.0, 1400.0, 2600.0, 190.0, 220.0, 3100.0, 750.0, 1800.0])
    anom_err = np.array([2.0, 6.0, 12.0, 25.0, 45.0, 18.0, 22.0, 80.0, 9.0, 35.0])
    anom_labels = np.ones(10, dtype=int)

    all_lat = np.concatenate([normal_lat, anom_lat])
    all_err = np.concatenate([normal_err, anom_err])
    y_true = np.concatenate([normal_labels, anom_labels])

    features = np.column_stack([all_lat, all_err])
    model = IsolationForest(contamination=cal.isolation_contamination, random_state=42)
    if_preds = (model.fit_predict(features) == -1).astype(int)

    mean_lat = float(np.mean(normal_lat))
    std_lat = float(np.std(normal_lat)) or 1.0
    z_scores = (all_lat - mean_lat) / std_lat
    z_preds = ((np.abs(z_scores) >= cal.z_score_threshold) | (all_err > 10.0)).astype(int)

    y_pred = np.maximum(if_preds, z_preds)

    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))

    precision = round(tp / max(1, tp + fp), 4)
    recall = round(tp / max(1, tp + fn), 4)
    f1 = round((2 * precision * recall) / max(1e-9, precision + recall), 4)
    fpr = round(fp / max(1, fp + tn), 4)

    result = {
        "dataset": "reproducible_synthetic_50_sample_suite",
        "samples_total": 50,
        "parameters": {
            "isolation_contamination": cal.isolation_contamination,
            "z_score_threshold": cal.z_score_threshold,
        },
        "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "precision": precision,
        "recall": recall,
        "f1_score": f1,
        "false_positive_rate": fpr,
        "note": "Measured on reproducible synthetic baseline + fault patterns; calibrate further against live workload telemetry.",
    }
    cal.last_benchmark_f1 = f1
    cal.last_benchmark_json = json.dumps(result)
    cal.updated_at = utc_now()
    db.flush()

    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="intelligence.benchmark_executed",
        resource_type="intelligence_calibration",
        resource_id=cal.id,
        details={"f1_score": f1, "precision": precision, "recall": recall},
    )
    return result


def serialize_calibration(cal: IntelligenceCalibration) -> dict:
    return {
        "isolation_contamination": cal.isolation_contamination,
        "z_score_threshold": cal.z_score_threshold,
        "last_benchmark_f1": cal.last_benchmark_f1,
        "last_benchmark": json.loads(cal.last_benchmark_json or "{}"),
        "updated_at": cal.updated_at.isoformat(),
    }
