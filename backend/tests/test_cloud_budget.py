from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from app.cloud_budget import CloudBudget


def test_last_slot_survives_concurrent_requests_and_restart(tmp_path):
    config = SimpleNamespace(audit_dir=tmp_path, azure_read_monthly_limit=1,
                             azure_vision_monthly_limit=3, azure_user_monthly_limit=1)
    budget = CloudBudget(config)
    with ThreadPoolExecutor(4) as pool:
        admitted = list(pool.map(lambda n: budget.reserve("read", str(n), str(n), b"x"), range(4)))
    assert sum(admitted) == 1
    assert not CloudBudget(config).reserve("read", "other", "next", b"x")
    assert budget.reserve("vision", "a", "s1", b"x")
    assert not budget.reserve("vision", "a", "s2", b"new photo")
    assert budget.reserve("vision", "b", "s1", b"x")
    budget.pause("vision", 60)
    assert not budget.reserve("vision", "c", "s3", b"x")
    budget.count_poll()
    assert budget.summary()["resources"]["vision"]["submissions"] == 2
    assert budget.summary()["polls"] == 1


def test_a_repeat_does_not_reserve_another_submission(tmp_path):
    cfg = SimpleNamespace(audit_dir=tmp_path, azure_read_monthly_limit=10,
                          azure_vision_monthly_limit=0, azure_user_monthly_limit=10)
    budget = CloudBudget(cfg)
    assert budget.reserve("read", "a", "s", b"x")
    assert not budget.reserve("read", "a", "s", b"x")
    assert not budget.reserve("vision", "a", "s", b"x")
