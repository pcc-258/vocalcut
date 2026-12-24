import json
import shutil
import tempfile
import unittest
from pathlib import Path

import storage


def make_item(out_dir: Path, dl_dir: Path, number: int, out_kb: int = 512, dl_kb: int = 128) -> None:
    item_dir = out_dir / f"item_{number}"
    item_dir.mkdir(parents=True)
    source = dl_dir / f"source_{number}.mp4"
    source.write_bytes(b"x" * dl_kb * 1024)
    (item_dir / "meta.json").write_text(json.dumps({
        "title": f"Video {number}",
        "created": 1000 + number,
        "model": "gpu_rocm_fast",
        "duration": 60,
        "aweme_id": str(number),
        "source_file": str(source),
        "outputs": {"video": "vocals.mp4"},
    }), encoding="utf-8")
    (item_dir / "vocals.mp4").write_bytes(b"v" * out_kb * 1024)


class StorageTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vocalcut-test-"))
        self.out = self.tmp / "out"
        self.dl = self.tmp / "downloads"
        self.out.mkdir()
        self.dl.mkdir()
        self._old = (storage.OUT_ROOT, storage.DOWNLOADS, storage.SETTINGS_PATH)
        storage.OUT_ROOT = self.out
        storage.DOWNLOADS = self.dl
        storage.SETTINGS_PATH = self.tmp / "settings.json"
        for number in range(1, 6):
            make_item(self.out, self.dl, number)

    def tearDown(self) -> None:
        storage.OUT_ROOT, storage.DOWNLOADS, storage.SETTINGS_PATH = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_count_limit_keeps_newest_and_removes_old_sources(self) -> None:
        storage.save_settings({"max_items": 2, "max_total_mb": 0})
        summary = storage.cleanup()
        self.assertEqual({i["name"] for i in storage.get_stats()["items"]}, {"item_5", "item_4"})
        self.assertEqual(summary["removed_items_count"], 3)
        self.assertFalse((self.dl / "source_1.mp4").exists())
        self.assertTrue((self.dl / "source_5.mp4").exists())

    def test_size_limit_keeps_newest_even_if_it_alone_exceeds_cap(self) -> None:
        storage.save_settings({"max_items": 0, "max_total_mb": 1})
        storage.cleanup()
        stats = storage.get_stats()
        self.assertEqual([i["name"] for i in stats["items"]], ["item_5"])
        self.assertLessEqual(stats["total_bytes"], 1024 * 1024)

    def test_settings_validation_rejects_negative_values(self) -> None:
        with self.assertRaises(ValueError):
            storage.save_settings({"max_items": -1, "max_total_mb": 10})
        with self.assertRaises(ValueError):
            storage.save_settings({"max_items": 10, "max_total_mb": -5})

    def test_missing_settings_use_defaults(self) -> None:
        self.assertEqual(storage.load_settings(), {"max_items": 100, "max_total_mb": 20480})


if __name__ == "__main__":
    unittest.main()
