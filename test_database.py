
import tempfile
import unittest
from pathlib import Path

from main import Database


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.db"
        self.db = Database(str(self.db_path))

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_set_get_and_overwrite(self):
        self.db.set("name", "Felix")
        self.assertEqual(self.db.get("name"), "Felix")

        self.db.set("name", "Updated")
        self.assertEqual(self.db.get("name"), "Updated")

    def test_missing_key(self):
        self.assertIsNone(self.db.get("missing"))

    def test_delete_and_exists(self):
        self.db.set("name", "Felix")
        self.assertTrue(self.db.exists("name"))

        self.assertTrue(self.db.delete("name"))
        self.assertFalse(self.db.exists("name"))

    def test_persistence(self):
        self.db.set("name", "Felix")

        restarted_db = Database(str(self.db_path))
        self.assertEqual(restarted_db.get("name"), "Felix")

    def test_multiple_set_and_get(self):
        self.db.mset([("a", "1"), ("b", "2")])
        self.assertEqual(self.db.mget(["a", "b", "missing"]),
                         ["1", "2", None])

    def test_expiration(self):
        self.db.set("temporary", "hello")
        self.assertTrue(self.db.expire("temporary", 60))
        self.assertGreater(self.db.ttl("temporary"), 0)

    def test_range(self):
        self.db.mset([("cherry", "3"), ("apple", "1"), ("banana", "2")])
        self.assertEqual(
            self.db.range_keys("apple", "cherry"),
            ["apple", "banana", "cherry"]
        )

    def test_transactions(self):
        self.db.begin()
        self.db.set("temporary", "value")
        self.db.abort()
        self.assertIsNone(self.db.get("temporary"))

        self.db.begin()
        self.db.set("saved", "value")
        self.db.commit()
        self.assertEqual(self.db.get("saved"), "value")

    def test_hashes(self):
        self.db.hset("user", "name", "Felix")
        self.db.hset("user", "major", "Cybersecurity")

        self.assertEqual(self.db.hget("user", "name"), "Felix")
        self.assertEqual(
            self.db.hgetall("user"),
            [["name", "Felix"], ["major", "Cybersecurity"]]
        )

    def test_lists(self):
        self.db.lpush("colors", "red")
        self.db.lpush("colors", "blue")
        self.db.rpush("colors", "green")

        self.assertEqual(
            self.db.lrange("colors", 0, -1),
            ["blue", "red", "green"]
        )

    def test_counters(self):
        self.db.set("counter", 10)
        self.assertEqual(self.db.incr("counter"), 11)
        self.assertEqual(self.db.decr("counter"), 10)

    def test_flushdb(self):
        self.db.set("name", "Felix")
        self.db.flushdb()
        self.assertIsNone(self.db.get("name"))


if __name__ == "__main__":
    unittest.main()
