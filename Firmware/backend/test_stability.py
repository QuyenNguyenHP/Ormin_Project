import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from data_collector import stability


class StabilityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        metrics = patch.object(stability, "METRICS_DIR", directory.name)
        metrics.start()
        self.addCleanup(metrics.stop)

    def test_retries_count_as_one_outage_across_intervals_and_restart(self):
        with patch.object(stability.time, "time", side_effect=[100, 160, 200, 220, 280]):
            stability.record("collector", connected=False, read_failures=1)
            stability.record("collector", connected=False, read_failures=1)
            first = stability.worker_sample(self.root, "collector", {}, 180)
            self.assertEqual(first["total"]["offline_seconds"], 80)
            stability.record("collector", starts=1)
            stability.record("collector", connected=False, read_failures=1)
            stability.record("collector", connected=True, snapshots=1, inserted_rows=760)
        sample = stability.worker_sample(self.root, "collector", {"collector": first}, 300)
        self.assertEqual(sample["total"]["outages"], 1)
        self.assertEqual(sample["total"]["read_failures"], 3)
        self.assertEqual(sample["interval"]["recoveries"], 1)
        self.assertEqual(sample["interval"]["offline_seconds"], 100)
        self.assertEqual(sample["interval"]["inserted_rows"], 760)

    def test_sent_bytes_and_csv_count_are_distinct_from_archive(self):
        batch = self.root / "batch"
        batch.mkdir()
        with ZipFile(batch / "batch.zip", "w") as archive:
            archive.writestr("1.csv", "test")
            archive.writestr("2.csv", "test")
        encrypted = batch / "batch.asc"
        encrypted.write_bytes(b"test")
        stability.record("sender", sent_files=1, file=encrypted)
        sample = stability.worker_sample(self.root, "sender", {}, 100)
        self.assertEqual(sample["total"]["sent_bytes"], 4)
        self.assertEqual(sample["total"]["sent_csv_files"], 2)
        self.assertEqual(sample["total"]["archived"], 0)

    def test_partial_final_record_is_ignored_then_repaired(self):
        path = self.root / "firmware.jsonl"
        path.write_bytes(b'{"id":1}\n{"id":2}\n{"id":')
        with redirect_stdout(io.StringIO()) as output:
            stability.export_json(path)
        self.assertEqual(json.loads(output.getvalue()), [{"id": 1}, {"id": 2}])
        with path.open("a+b") as stream:
            self.assertEqual(stability.last_record(stream), {"id": 2})
        self.assertEqual(path.read_bytes(), b'{"id":1}\n{"id":2}\n')
