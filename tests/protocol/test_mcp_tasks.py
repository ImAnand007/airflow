import threading

from runtime.mcp.enums import TaskStatus
from runtime.mcp.tasks import TaskRecord, TaskTable


def test_a_new_task_is_running_and_can_be_read_by_id() -> None:
    table = TaskTable()

    record = table.create("open the notes")

    assert record == TaskRecord("task-1", "open the notes", TaskStatus.RUNNING)
    assert table.get("task-1") == record


def test_finishing_a_task_records_its_status_and_result() -> None:
    table = TaskTable()
    record = table.create("open the notes")

    table.finish(record.identifier, TaskStatus.DONE, "the note is open")

    assert table.get(record.identifier) == TaskRecord("task-1", "open the notes", TaskStatus.DONE, "the note is open")


def test_finishing_an_unknown_task_is_ignored() -> None:
    table = TaskTable()

    table.finish("task-9", TaskStatus.DONE, "x")

    assert table.all() == []


def test_an_unknown_task_reads_as_none() -> None:
    assert TaskTable().get("task-1") is None


def test_tasks_are_listed_oldest_first() -> None:
    table = TaskTable()
    first = table.create("one")
    second = table.create("two")

    assert [record.identifier for record in table.all()] == [first.identifier, second.identifier]


def test_the_table_drops_the_oldest_task_past_its_limit() -> None:
    table = TaskTable(limit=2)
    table.create("one")
    table.create("two")
    table.create("three")

    assert [record.text for record in table.all()] == ["two", "three"]


def test_the_table_is_safe_under_concurrent_creates() -> None:
    table = TaskTable(limit=1000)

    def create_many() -> None:
        for _ in range(50):
            table.create("task")

    workers = [threading.Thread(target=create_many) for _ in range(8)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()

    assert len(table.all()) == 400
    assert len({record.identifier for record in table.all()}) == 400
