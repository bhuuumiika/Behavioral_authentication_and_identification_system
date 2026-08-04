"""
Uses the shared `client` fixture from tests/conftest.py (already present in
this project) — it builds a real app via `create_app()` with `get_db` and
`require_internal_api_key` overridden for test isolation. These tests only
exercise the evaluation router, which doesn't touch the database, but reuse
the fixture for consistency with the rest of the test suite and to prove
the router is actually wired into `create_app()`.
"""
from __future__ import annotations

import io

from app.evaluation.datasets import generate_synthetic_dataset


def _make_cmu_style_csv(n_subjects: int = 3, reps_per_subject: int = 8) -> str:
    header = "subject,sessionIndex,rep,H.a,H.b,H.c,DD.a.b,DD.b.c,UD.a.b,UD.b.c"
    rows = [header]
    for s in range(n_subjects):
        base = 0.08 + s * 0.03
        for r in range(reps_per_subject):
            jitter = 0.001 * (r % 3)
            rows.append(
                f"s{s:03d},1,{r},"
                f"{base+jitter:.4f},{base+0.01+jitter:.4f},{base+0.02+jitter:.4f},"
                f"{0.15+jitter:.4f},{0.16+jitter:.4f},"
                f"{0.05+jitter:.4f},{0.06+jitter:.4f}"
            )
    return "\n".join(rows)


def test_list_algorithms(client):
    resp = client.get("/api/evaluation/algorithms")
    assert resp.status_code == 200
    body = resp.json()
    assert "isolation_forest" in body["algorithms"]
    assert "statistical_profile" in body["algorithms"]


def test_run_synthetic_evaluation(client):
    resp = client.post(
        "/api/evaluation/run",
        json={
            "algorithm": "isolation_forest",
            "synthetic": {
                "n_subjects": 5,
                "samples_per_subject": 20,
                "separation": 4.0,
                "noise_std": 0.5,
                "random_state": 3,
            },
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["algorithm"] == "isolation_forest"
    assert body["dataset_source"] == "synthetic"
    assert body["n_subjects"] == 5
    assert len(body["per_subject"]) == 5
    assert "mean_eer" in body["aggregate_metrics"]


def test_run_evaluation_unknown_algorithm_returns_400(client):
    resp = client.post("/api/evaluation/run", json={"algorithm": "not_real"})
    assert resp.status_code == 400


def test_upload_dataset_and_run_against_it(client):
    csv_text = _make_cmu_style_csv(n_subjects=4, reps_per_subject=10)
    upload_resp = client.post(
        "/api/evaluation/dataset/upload",
        files={"file": ("cmu_sample.csv", io.BytesIO(csv_text.encode("utf-8")), "text/csv")},
    )
    assert upload_resp.status_code == 200
    upload_body = upload_resp.json()
    assert upload_body["n_subjects"] == 4
    dataset_id = upload_body["dataset_id"]

    run_resp = client.post(
        "/api/evaluation/run",
        json={"algorithm": "statistical_profile", "dataset_id": dataset_id},
    )
    assert run_resp.status_code == 200
    run_body = run_resp.json()
    assert run_body["dataset_source"] == "cmu_keystroke_csv"
    assert run_body["n_subjects"] == 4


def test_run_evaluation_unknown_dataset_id_returns_404(client):
    resp = client.post(
        "/api/evaluation/run", json={"algorithm": "isolation_forest", "dataset_id": "not-a-real-id"}
    )
    assert resp.status_code == 404


def test_upload_dataset_bad_csv_returns_400(client):
    resp = client.post(
        "/api/evaluation/dataset/upload",
        files={"file": ("bad.csv", io.BytesIO(b"not,a,valid,header\n1,2,3,4\n"), "text/csv")},
    )
    assert resp.status_code == 400
