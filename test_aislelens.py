from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from aislelens import generate, jsonl, read_rows, score, validate


class FactoryTests(unittest.TestCase):
    def test_reproducible_pairs_on_multiple_seeds(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for seed in [42, 99, 701]:
                first, second = root / "a", root / "b"
                self.assertEqual(generate(first, seed, 2), {"verified_images": 12, "verified_pairs": 6})
                self.assertEqual(generate(second, seed, 2), {"verified_images": 12, "verified_pairs": 6})
                self.assertEqual(read_rows(first / "tasks.jsonl"), read_rows(second / "tasks.jsonl"))
                self.assertEqual(read_rows(first / "answers.jsonl"), read_rows(second / "answers.jsonl"))

    def test_rejects_moved_marker_even_when_hash_is_updated(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            generate(root, 42, 1)
            tasks = read_rows(root / "tasks.jsonl")
            path = root / tasks[0]["image"]
            with Image.open(path) as source:
                image = source.copy()
            for y in range(7):
                for x in range(7):
                    position = (56 + 62 * x, 88 + 62 * y)
                    if image.getpixel(position) == (174, 229, 244):
                        image.putpixel(position, (255, 255, 255))
            image.save(path)
            tasks[0]["sha256"] = sha256(path.read_bytes()).hexdigest()
            jsonl(root / "tasks.jsonl", tasks)
            with self.assertRaisesRegex(ValueError, "exactly one marker"):
                validate(root)

    def test_constant_answer_fails_counterfactual_pair(self):
        tasks = [{"id": item, "kind": "reachability"} for item in ("open", "closed")]
        keys = {"open": {"answer": "YES", "pair": "pair"}, "closed": {"answer": "NO", "pair": "pair"}}
        report = score(tasks, keys, {"open": "yes\n", "closed": "YES"})
        self.assertEqual(report["correct"], 1)
        self.assertEqual(report["both_pair_members_correct"], 0)


if __name__ == "__main__":
    unittest.main()
