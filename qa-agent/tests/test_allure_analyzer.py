from app.allure.analyzer import analyze_allure_results


def test_analyze_allure_results_counts_and_recommendations():
    sample = [
        {"name": "t1", "status": "passed"},
        {
            "name": "t2",
            "status": "failed",
            "statusDetails": {"message": "assertion error", "trace": "trace..."},
        },
        {
            "name": "t3",
            "status": "broken",
            "statusDetails": {"message": "null pointer", "flaky": True},
        },
        {"name": "t4", "status": "skipped"},
    ]

    out = analyze_allure_results(sample)

    assert out["statistics"]["total"] == 4
    assert out["statistics"]["passed"] == 1
    assert out["statistics"]["failed"] == 1
    assert out["statistics"]["broken"] == 1
    assert out["statistics"]["skipped"] == 1
    assert out["statistics"]["flaky"] == 1
    assert len(out["failed_tests"]) == 2
    assert len(out["recommendations"]) >= 1
