from copy import deepcopy
from worker_evidence import EXPECTED, accepted


def test_worker_evidence():
    results = {key: {"status": status} for key, status in EXPECTED.items()}
    for key in results:
        if key.endswith("State"):
            results[key].update(before="Enabled", after="Enabled")
    report = {"scope": "disposable_worker_role_kms", "results": results}
    assert accepted(report)
    for key in results:
        bad = deepcopy(report)
        del bad["results"][key]
        assert not accepted(bad)
        bad = deepcopy(report)
        bad["results"][key]["status"] = "unexpected_success"
        assert not accepted(bad)
        if key.endswith("State"):
            bad["results"][key].update(status="verified", after="Disabled")
            assert not accepted(bad)


if __name__ == "__main__":
    test_worker_evidence()
