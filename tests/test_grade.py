from factory.harness.grade import grade

F2P = ["t::a", "t::b", "t::c", "t::d"]
P2P = ["old::x", "old::y"]


def results(**outcomes):
    return {"tests": {k.replace("__", "::"): v for k, v in outcomes.items()}}


def test_all_pass_is_one():
    r = results(t__a="passed", t__b="passed", t__c="passed", t__d="passed", old__x="passed", old__y="passed")
    assert grade(r, F2P, P2P)["reward"] == 1.0


def test_partial_feature_share():
    r = results(t__a="passed", t__b="failed", t__c="passed", old__x="passed", old__y="passed")
    assert grade(r, F2P, P2P)["reward"] == 0.5


def test_any_regression_is_zero():
    r = results(t__a="passed", t__b="passed", t__c="passed", t__d="passed", old__x="passed", old__y="failed")
    assert grade(r, F2P, P2P)["reward"] == 0.0


def test_missing_regression_counts_as_failure():
    r = results(t__a="passed", t__b="passed", t__c="passed", t__d="passed", old__x="passed")
    assert grade(r, F2P, P2P)["reward"] == 0.0


def test_no_results_is_zero():
    assert grade(None, F2P, P2P)["reward"] == 0.0


def test_skipped_feature_test_does_not_count():
    r = results(t__a="skipped", t__b="passed", t__c="passed", t__d="passed", old__x="passed", old__y="passed")
    assert grade(r, F2P, P2P)["reward"] == 0.75
