"""Every dashboard breakdown must add up to the same total."""

import json

from fw.dashboard import build_dashboard_data, render_html


def test_breakdowns_agree(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    records = {
        "20261209T090955258_docstrings": {"status": "ok", "applied_at": "x", "tokens_out": 10},
        "20261209T090957001_docstrings": {"status": "ok", "discarded_at": "x", "tokens_out": 500},
        "20261209T100000002_advise": {"status": "ok"},
        "20261211T100000003_review": {"status": "no_providers"},
    }
    for run_id, record in records.items():
        (runs / f"{run_id}.json").write_text(json.dumps({"run_id": run_id, **record}))

    data = build_dashboard_data(tmp_path)

    assert [t["task"] for t in data["by_task"]] == ["docstrings", "advise", "review"]
    for rows in (data["by_task"], data["by_provider"], data["timeline"]):
        key = "count" if "count" in rows[0] else "total"
        assert sum(r[key] for r in rows) == data["total_runs"] == 4
    assert sum(data["outcomes"].values()) == 4
    assert data["outcomes"]["pending"] == 0
    assert data["tokens_out_kept"] == 10
    assert [d["count"] for d in data["timeline"]] == [3, 0, 1]
    assert ">50%<" in render_html(data)
