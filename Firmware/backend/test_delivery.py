import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from data_collector import delivery


class DeliveryTests(unittest.TestCase):
    def test_zip_schedule_is_independent_of_upload_retries(self):
        with patch.object(delivery, "process_queue") as process, patch.object(
            delivery, "time"
        ) as clock:
            clock.monotonic.side_effect = [0, 0, 4, 64, 70, 120, 120, 125]
            clock.sleep.side_effect = [None, None, StopIteration]
            with tempfile.TemporaryDirectory() as directory, self.assertRaises(StopIteration):
                delivery.worker(Path(directory), {"zip_interval_minutes": 2})
            self.assertEqual([call.args[2] for call in process.call_args_list], [False, False, True])
            self.assertEqual([call.args[0] for call in clock.sleep.call_args_list], [60, 50, 60])

    def test_overdue_csv_packs_immediately_on_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "inbox").mkdir()
            snapshot = root / "inbox" / "sample.csv"
            snapshot.touch()
            os.utime(snapshot, (1, 1))
            settings = {"zip_interval_minutes": 3}
            with patch.object(delivery, "process_queue") as process, patch.object(
                delivery.time, "sleep", side_effect=StopIteration
            ), self.assertRaises(StopIteration):
                delivery.worker(root, settings)
            process.assert_called_once_with(root, settings, True)

    def test_reject_unsafe_destinations_and_ports(self):
        for changes in ({"primary": "-oProxyCommand=x"}, {"primary_port": 65536},
                        {"recipient": ""}):
            with self.assertRaises(ValueError):
                delivery.validate({**delivery.DEFAULTS, **changes})

    @unittest.skipUnless(shutil.which("gpg"), "GPG is required")
    def test_single_server_retries_upload_then_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inbox = root / "inbox"
            inbox.mkdir()
            (inbox / "modbus_data_20261221_055652.csv").write_text("test")
            (inbox / "unfinished.part").write_text("partial")
            recipient = "test@example.invalid"
            settings = dict(delivery.DEFAULTS, enabled=True, recipient=recipient,
                            archive_directory=str(root / "sent"))
            execute = delivery.execute
            attempts = []

            def local_transfer(command, stage):
                if command[0] == "gpg":
                    return execute(command, stage)
                attempts.append(command[-1])
                if len(attempts) == 1:
                    raise RuntimeError("server unavailable")

            with patch.dict(os.environ, GNUPGHOME=directory), patch.object(
                delivery, "execute", side_effect=local_transfer
            ):
                subprocess.run(["gpg", "--batch", "--passphrase", "", "--quick-generate-key",
                                recipient, "rsa2048", "sign,encr", "1d"], check=True, capture_output=True)
                with self.assertRaisesRegex(RuntimeError, "server unavailable"):
                    delivery.process_queue(root, settings, True)
                encrypted = next((root / "pending").glob("*/*.asc"))
                self.assertEqual(encrypted.name, "modbus_data_20261221_055652.asc")
                result = subprocess.run(["gpg", "--batch", "--status-fd", "2", "--decrypt", encrypted],
                                        check=True, capture_output=True)
                self.assertIn(b"[GNUPG:] VALIDSIG", result.stderr)
                original = encrypted.read_bytes()
                self.assertFalse((root / "sent").exists())
                with patch.object(delivery, "archive_encrypted", side_effect=OSError("disk full")):
                    with self.assertRaisesRegex(OSError, "disk full"):
                        delivery.process_queue(root, settings, False)
                self.assertTrue(encrypted.exists())
                delivery.process_queue(root, settings, False)
                self.assertEqual((root / "sent" / encrypted.name).read_bytes(), original)
                target = settings["primary"] + "/" + encrypted.name
                self.assertEqual(attempts, [target, target])
                events = delivery.status(root)["events"]
                self.assertEqual([e["stage"] for e in events if e["state"] == "ok"],
                                 ["ZIP", "GPG", "SCP", "ARCHIVE"])
                self.assertTrue(any(e["message"].startswith("scp -B") for e in events))
                self.assertTrue(any(e["message"].startswith("gpg --batch") for e in events))
                self.assertFalse(any((root / "pending").iterdir()))
                archive = next((root / "archive").glob("*/*.zip"))
                self.assertEqual(archive.stem, encrypted.stem)
                self.assertEqual(archive.read_bytes(), result.stdout)
                with ZipFile(archive) as package:
                    self.assertEqual(package.namelist(), ["modbus_data_20261221_055652.csv"])
                    self.assertEqual(package.read("modbus_data_20261221_055652.csv"), b"test")
