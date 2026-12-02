from __future__ import annotations

import yaml

from neuroroute.confidence.calibrate import auc, fit_rows, pick_threshold, write_calibration
from neuroroute.planner.policy import ConfidencePolicy, load_policy


def rows() -> list[dict]:
    """Synthetic attempts: agreement is weakly informative, the verifier strongly."""
    data = []
    for i in range(40):
        correct = i % 3 != 0
        data.append({
            "tier": 1 if i < 20 else 2,
            "correct": correct,
            "components": {
                "agreement": 1.0 if (correct or i % 2) else 0.0,
                "prior": 0.5,
                "format": 1.0,
                "verifier": 0.9 if correct else 0.1,
                "hard_checks": [],
            },
        })  # fmt: skip
    return data


def test_auc_and_threshold() -> None:
    assert auc([0.1, 0.9], [False, True]) == 1.0
    assert auc([0.5, 0.5], [True, True]) == 0.5
    scores, labels = [0.2, 0.5, 0.7, 0.9], [False, True, True, True]
    assert pick_threshold(scores, labels, 0.9) == 0.5
    assert pick_threshold([0.3], [False], 0.9) == 0.99


def test_fit_prefers_informative_verifier() -> None:
    calibration = fit_rows(rows(), ConfidencePolicy())
    assert calibration["confidence"]["verifier_weight"] > 0
    assert calibration["tiers"][1]["verify"] is True
    assert calibration["meta"]["auc"] > 0.9
    thresholds = [calibration["modes"][m]["threshold"] for m in ("cheap", "balanced", "best")]
    assert thresholds == sorted(thresholds)


def test_overlay_is_applied_and_can_be_ignored(tmp_path) -> None:
    calibration = fit_rows(rows(), ConfidencePolicy())
    overlay = write_calibration(calibration, tmp_path / "calibration.yaml")
    assert yaml.safe_load(overlay.read_text())["meta"]["rows"] == 40
    policy = load_policy(calibration=overlay)
    assert policy.modes["balanced"].threshold == calibration["modes"]["balanced"]["threshold"]
    assert policy.tiers[1].verify is True
    assert policy.confidence.verifier_weight == calibration["confidence"]["verifier_weight"]
    assert load_policy(calibration=False).tiers[1].verify is False
