from evaluation.harness import check_tasks, load_tasks


def test_local_tasks_fail_until_the_gold_fix() -> None:
    report = check_tasks()
    assert [item.task_id for item in report.results] == [task.id for task in load_tasks()]
    assert report.total == 4
    assert report.completed == 4
    assert report.rate == 1.0
