import pytest

from app.services.json_files import append_record, latest_records, read_object, records, write_object


def test_job_update(tmp_path):
    path = tmp_path / "jobs" / "job.json"
    assert read_object(path) is None
    write_object(path, {"state": "в очереди"})
    assert read_object(path) == {"state": "в очереди"}
    write_object(path, {"state": "готово"})
    assert read_object(path) == {"state": "готово"}
    assert not path.with_suffix(".json.tmp").exists()


@pytest.mark.parametrize("data", [b"{", b"[]", b"null", b"\xff"])
def test_unreadable_job(tmp_path, data):
    path = tmp_path / "job.json"
    path.write_bytes(data)
    assert read_object(path) is None
    assert path.read_bytes() == data


def test_manifest_with_interrupted_entry(tmp_path):
    path = tmp_path / "manifest.jsonl"
    assert latest_records(path, "record_key") == {}
    first = {"record_key": "a", "revision": 1}
    last = {"record_key": "a", "revision": 2}
    append_record(path, first)
    with path.open("a", encoding="utf-8") as stream:
        stream.write('{"record_key":\nnull\n[]\n')
    append_record(path, {"sha256": "b"})
    append_record(path, last)
    assert latest_records(path, "record_key") == {"a": last}
    assert latest_records(path, "sha256") == {"b": {"sha256": "b"}}
    assert list(records(path.read_text(encoding="utf-8").splitlines())) == [first, {"sha256": "b"}, last]
