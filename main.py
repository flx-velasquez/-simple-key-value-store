import copy
import json
import os
import sys
import time


class Database:
    """Persistent key-value database using an append-only log"""

    def __init__(self, filename="data.db"):
        self.filename = filename

        # each entry is [key, value, expiration_timestamp]
        # list used instead of a built-in dictionary
        self.entries = []

        self.transaction = False
        self.pending = []
        self.snapshot = None

        # Create the storage file if it does not already exist.
        open(self.filename, "a", encoding="utf-8").close()
        self.load_database()

    def find_index(self, key):
        for i, entry in enumerate(self.entries):
            if entry[0] == key:
                return i
        return -1

    def get_entry(self, key):
        index = self.find_index(key)

        if index == -1:
            return None

        entry = self.entries[index]

        # remove expired keys
        if entry[2] is not None and entry[2] <= time.time():
            self.write_record({"op": "DEL", "key": key})
            return None

        return entry


    def apply_record(self, record):
        operation = record["op"]

        if operation == "SET":
            key = record["key"]
            value = record["value"]
            expiry = record.get("expiry")

            index = self.find_index(key)

            if index == -1:
                self.entries.append([key, value, expiry])
            else:
                self.entries[index] = [key, value, expiry]

        elif operation == "DEL":
            index = self.find_index(record["key"])
            if index != -1:
                self.entries.pop(index)

        elif operation == "FLUSHDB":
            self.entries.clear()



    def write_record(self, record):
        """Apply a change and persist it to the append-only log."""

        if self.transaction:
            self.pending.append(record)
            self.apply_record(record)
        else:
            with open(self.filename, "a", encoding="utf-8") as file:
                file.write(json.dumps(record) + "\n")
                file.flush()
                os.fsync(file.fileno())

            self.apply_record(record)

    def load_database(self):
        """Replay the log to rebuild the in-memory index."""

        with open(self.filename, "r", encoding="utf-8") as file:
            for line in file:
                try:
                    record = json.loads(line)
                    self.apply_record(record)
                except (json.JSONDecodeError, KeyError, TypeError):
                    continue

    def set(self, key, value):
        self.write_record({
            "op": "SET",
            "key": key,
            "value": value,
            "expiry": None
        })


    def get(self, key):
        entry = self.get_entry(key)
        if entry is None:
            return None
        return entry[1]

    def delete(self, key):
        existed = self.get_entry(key) is not None
        self.write_record({"op": "DEL", "key": key})
        return existed

    def exists(self, key):
        return self.get_entry(key) is not None

    def mset(self, pairs):
        for key, value in pairs:
            self.set(key, value)

    def mget(self, keys):
        return [self.get(key) for key in keys]


    def expire(self, key, seconds):
        entry = self.get_entry(key)
        if entry is None:
            return False

        self.write_record({
            "op": "SET",
            "key": key,
            "value": entry[1],
            "expiry": time.time() + seconds
        })
        return True

 
    def ttl(self, key):
        entry = self.get_entry(key)

        if entry is None:
            return -2

        if entry[2] is None:
            return -1

        return max(0, int(entry[2] - time.time() + 0.999))


    def range_keys(self, start, end):
        results = []
        for entry in list(self.entries):
            if (self.get_entry(entry[0]) is not None
                and start <= entry[0] <= end):
                results.append(entry[0])

        return sorted(results)


    def begin(self):
        if self.transaction:
            return False

        self.snapshot = copy.deepcopy(self.entries)
        self.pending = []
        self.transaction = True
        return True


    def commit(self):
        if not self.transaction:
            return False

        with open(self.filename, "a", encoding="utf-8") as file:
            file.writelines(json.dumps(record) + "\n" for record in self.pending)
            file.flush()
            os.fsync(file.fileno())

        self.pending = []
        self.snapshot = None
        self.transaction = False
        return True


    def abort(self):
        if not self.transaction:
            return False

        self.entries = self.snapshot
        self.pending = []
        self.snapshot = None
        self.transaction = False
        return True

    def hset(self, name, field, value):
        entry = self.get_entry(name)

        if entry is None:
            fields = []
        elif isinstance(entry[1], list) and entry[1][0] == "__HASH__":
            fields = copy.deepcopy(entry[1][1])
        else:
            return False

        updated = False
        for item in fields:
            if item[0] == field:
                item[1] = value
                updated = True
                break

        if not updated:
            fields.append([field, value])

        self.set(name, ["__HASH__", fields])
        return True

    def hget(self, name, field):
        entry = self.get_entry(name)

        if entry is None or not (
            isinstance(entry[1], list) and entry[1][0] == "__HASH__"
        ):
            return None

        for item in entry[1][1]:
            if item[0] == field:
                return item[1]

        return None

    def hgetall(self, name):
        entry = self.get_entry(name)

        if entry is None or not (
            isinstance(entry[1], list) and entry[1][0] == "__HASH__"
        ):
            return []

        return entry[1][1]

    def lpush(self, key, value):
        return self.list_push(key, value, left=True)

    def rpush(self, key, value):
        return self.list_push(key, value, left=False)

    def list_push(self, key, value, left):
        entry = self.get_entry(key)

        if entry is None:
            items = []
        elif isinstance(entry[1], list) and entry[1][0] == "__LIST__":
            items = copy.deepcopy(entry[1][1])
        else:
            return False

        if left:
            items.insert(0, value)
        else:
            items.append(value)

        self.set(key, ["__LIST__", items])
        return True

    def lrange(self, key, start, stop):
        entry = self.get_entry(key)

        if entry is None or not (
            isinstance(entry[1], list) and entry[1][0] == "__LIST__"
        ):
            return []

        items = entry[1][1]

        if stop < 0:
            stop = len(items) + stop

        return items[max(0, start):stop + 1]

    def incr(self, key):
        value = self.get(key)

        if value is None:
            value = 0

        try:
            value = int(value) + 1
        except (ValueError, TypeError):
            return None

        self.set(key, value)
        return value

    def decr(self, key):
        value = self.get(key)

        if value is None:
            value = 0

        try:
            value = int(value) - 1
        except (ValueError, TypeError):
            return None

        self.set(key, value)
        return value

    def flushdb(self):
        self.write_record({"op": "FLUSHDB"})


def display(value):
    if value is None:
        return "(nil)"
    return str(value)

                                                            #RUN DATABASE
def run():
    database = Database()

    for line in sys.stdin:
        line = line.strip()

        if not line:
            continue

        parts = line.split()
        command = parts[0].upper()
        args = parts[1:]

        try:
            if command == "EXIT":
                break

            elif command == "SET" and len(args) >= 2:
                database.set(args[0], " ".join(args[1:]))
                print("OK")

            elif command == "GET" and len(args) == 1:
                print(display(database.get(args[0])))

            elif command == "DEL" and len(args) == 1:
                print(1 if database.delete(args[0]) else 0)

            elif command == "EXISTS" and len(args) == 1:
                print(1 if database.exists(args[0]) else 0)

            elif command == "MSET" and len(args) >= 2 and len(args) % 2 == 0:
                pairs = []
                for i in range(0, len(args), 2):
                    pairs.append((args[i], args[i + 1]))
                database.mset(pairs)
                print("OK")

            elif command == "MGET" and len(args) >= 1:
                for value in database.mget(args):
                    print(display(value))

            elif command == "EXPIRE" and len(args) == 2:
                print(1 if database.expire(args[0], int(args[1])) else 0)

            elif command == "TTL" and len(args) == 1:
                print(database.ttl(args[0]))

            elif command == "RANGE" and len(args) == 2:
                for key in database.range_keys(args[0], args[1]):
                    print(key)

            elif command == "BEGIN" and not args:
                print("OK" if database.begin() else "ERR")

            elif command == "COMMIT" and not args:
                print("OK" if database.commit() else "ERR")

            elif command == "ABORT" and not args:
                print("OK" if database.abort() else "ERR")

            elif command == "HSET" and len(args) >= 3:
                print("OK" if database.hset(
                    args[0], args[1], " ".join(args[2:])
                ) else "ERR")

            elif command == "HGET" and len(args) == 2:
                print(display(database.hget(args[0], args[1])))

            elif command == "HGETALL" and len(args) == 1:
                for field, value in database.hgetall(args[0]):
                    print(f"{field} {value}")

            elif command in ("LPUSH", "RPUSH") and len(args) >= 2:
                value = " ".join(args[1:])
                if command == "LPUSH":
                    success = database.lpush(args[0], value)
                else:
                    success = database.rpush(args[0], value)
                print("OK" if success else "ERR")

            elif command == "LRANGE" and len(args) == 3:
                for value in database.lrange(
                    args[0], int(args[1]), int(args[2])
                ):
                    print(value)

            elif command == "INCR" and len(args) == 1:
                print(display(database.incr(args[0])))

            elif command == "DECR" and len(args) == 1:
                print(display(database.decr(args[0])))

            elif command == "FLUSHDB" and not args:
                database.flushdb()
                print("OK")

            else:
                print("ERR")

        except (ValueError, IndexError, TypeError):
            print("ERR")


if __name__ == "__main__":
    run()