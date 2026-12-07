import copy
import json
import os
import sys
import time


class Database:
    """Persistent key-value database using an append-only log"""

    def __init__(self, filename="data.db"):
        self.filename = filename

        # entries stored as [key, value, expiration_timestamp]
        # lists used for indexing instead of built-in dictionary
        self.entries = []

        # transaction state tracked separetly from the stored entries
        self.transaction = False
        self.pending = []
        self.snapshot = None

        # create the storage file if it doesn't already exist.
        open(self.filename, "a", encoding="utf-8").close()
        # rebuild the in-memory index by replaying the log
        self.load_database()

    def find_index(self, key):
        # search for the key in the entries list and return its index, or -1 if not found
        for i, entry in enumerate(self.entries):
            if entry[0] == key:
                return i
            # return -1 if the key is not found in the entries list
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

            # add new keys or replace existing entries with the latest value
            if index == -1:
                self.entries.append([key, value, expiry])
            else:
                self.entries[index] = [key, value, expiry]

        elif operation == "DEL":
            index = self.find_index(record["key"])
            # remove the entry from the list if it exists
            if index != -1:
                self.entries.pop(index)

        elif operation == "FLUSHDB":
            # clear all stored entries without removing sotrage files
            self.entries.clear()


    
    def write_record(self, record):
        """Save a database operation and update the in-memory index."""

        # During a transaction, hold changes until COMMIT is called.
        if self.transaction:
            self.pending.append(record)
            self.apply_record(record)
        else:
            # Append each operation to the log so it can be replayed later.
            with open(self.filename, "a", encoding="utf-8") as file:
                file.write(json.dumps(record) + "\n")
                file.flush()
                os.fsync(file.fileno())

            self.apply_record(record)

    def load_database(self):
        """Rebuild the in-memory index by replaying the append-only log."""

        with open(self.filename, "r", encoding="utf-8") as file:
            for line in file:
                try:
                    record = json.loads(line)
                    self.apply_record(record)
                except (json.JSONDecodeError, KeyError, TypeError):
                    # Skip malformed records so one bad line does not stop recovery.
                    continue

    def set(self, key, value):
        """Add a key or replace its existing value."""

        self.write_record({
            "op": "SET",
            "key": key,
            "value": value,
            "expiry": None
        })

    def get(self, key):
        """Return the value associated with a key."""

        entry = self.get_entry(key)
        if entry is None:
            return None
        return entry[1]

    def delete(self, key):
        """Remove a key and report whether it existed."""

        existed = self.get_entry(key) is not None
        self.write_record({"op": "DEL", "key": key})
        return existed

    def exists(self, key):
        """Check whether a key is currently stored."""

        return self.get_entry(key) is not None

    def mset(self, pairs):
        """Store multiple key-value pairs."""

        for key, value in pairs:
            self.set(key, value)

    def mget(self, keys):
        """Return the values associated with multiple keys."""

        return [self.get(key) for key in keys]

    def expire(self, key, seconds):
        """Set an expiration time for an existing key."""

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
        """Return the remaining lifetime of a key in seconds."""

        entry = self.get_entry(key)

        if entry is None:
            return -2

        if entry[2] is None:
            return -1

        return max(0, int(entry[2] - time.time() + 0.999))

    def range_keys(self, start, end):
        """Return keys within the specified lexicographic range."""

        results = []

        for entry in list(self.entries):
            key = entry[0]

            if (self.get_entry(key) is not None
                    and (not start or start <= key)
                    and (not end or key <= end)):
                results.append(key)

        return sorted(results)

    
    def begin(self):
        """Start a transaction and save the current database state."""

        if self.transaction:
            return False

        # Keep a copy so ABORT can restore the original entries.
        self.snapshot = copy.deepcopy(self.entries)
        self.pending = []
        self.transaction = True
        return True

    def commit(self):
        """Write all pending transaction operations to the log."""

        if not self.transaction:
            return False

        # Save the queued operations together before ending the transaction.
        with open(self.filename, "a", encoding="utf-8") as file:
            file.writelines(json.dumps(record) + "\n" for record in self.pending)
            file.flush()
            os.fsync(file.fileno())

        self.pending = []
        self.snapshot = None
        self.transaction = False
        return True

    def abort(self):
        """Cancel a transaction and restore the saved database state."""

        if not self.transaction:
            return False

        self.entries = self.snapshot
        self.pending = []
        self.snapshot = None
        self.transaction = False
        return True


    
    def hset(self, name, field, value):
        """Add or update a field in a hash."""

        entry = self.get_entry(name)

        if entry is None:
            # Create a new hash when the key does not exist.
            fields = []
        elif isinstance(entry[1], list) and entry[1][0] == "__HASH__":
            # Copy existing fields so updates do not modify stored data directly.
            fields = copy.deepcopy(entry[1][1])
        else:
            # Do not overwrite a key that stores a different data type.
            return False

        updated = False

        # Replace the value if the field already exists.
        for item in fields:
            if item[0] == field:
                item[1] = value
                updated = True
                break

        # Add the field when it was not found.
        if not updated:
            fields.append([field, value])

        # Store the updated hash using its identifying marker.
        self.set(name, ["__HASH__", fields])
        return True

    def hget(self, name, field):
        """Retrieve the value associated with a hash field."""

        entry = self.get_entry(name)

        if entry is None or not (
            isinstance(entry[1], list) and entry[1][0] == "__HASH__"
        ):
            return None

        # Search the hash fields for the requested field name.
        for item in entry[1][1]:
            if item[0] == field:
                return item[1]

        return None

    def hgetall(self, name):
        """Return all fields and values stored in a hash."""

        entry = self.get_entry(name)

        if entry is None or not (
            isinstance(entry[1], list) and entry[1][0] == "__HASH__"
        ):
            return []

        return entry[1][1]

    def lpush(self, key, value):
        """Insert a value at the beginning of a list."""
        return self.list_push(key, value, left=True)

    def rpush(self, key, value):
        """Insert a value at the end of a list."""
        return self.list_push(key, value, left=False)

    def list_push(self, key, value, left):
        """Add an item to either end of a stored list."""

        entry = self.get_entry(key)

        if entry is None:
            # Start with an empty list when the key does not exist.
            items = []
        elif isinstance(entry[1], list) and entry[1][0] == "__LIST__":
            # Copy the existing items before making changes.
            items = copy.deepcopy(entry[1][1])
        else:
            # Do not replace a key containing another data type.
            return False

        # LPUSH inserts at the beginning; RPUSH appends at the end.
        if left:
            items.insert(0, value)
        else:
            items.append(value)

        # Save the updated list with its identifying marker.
        self.set(key, ["__LIST__", items])
        return True

    def lrange(self, key, start, stop):
        """Return a selected range of items from a list."""

        entry = self.get_entry(key)

        if entry is None or not (
            isinstance(entry[1], list) and entry[1][0] == "__LIST__"
        ):
            return []

        items = entry[1][1]

        # Convert a negative ending index into its position from the start.
        if stop < 0:
            stop = len(items) + stop

        # Include the ending index in the returned range.
        return items[max(0, start):stop + 1]

    def lpop(self, key):
        """Remove and return the first item in a stored list."""

        entry = self.get_entry(key)

        if entry is None or not (
            isinstance(entry[1], list) and entry[1][0] == "__LIST__"
        ):
            return None

        items = copy.deepcopy(entry[1][1])

        if not items:
            return None

        value = items.pop(0)
        self.set(key, ["__LIST__", items])

        return value
    
    def incr(self, key):
        """Increase a stored numeric value by one."""

        value = self.get(key)

        # Treat a missing key as zero before incrementing.
        if value is None:
            value = 0

        try:
            value = int(value) + 1
        except (ValueError, TypeError):
            # Return None when the existing value is not numeric.
            return None

        self.set(key, value)
        return value

    def decr(self, key):
        """Decrease a stored numeric value by one."""

        value = self.get(key)

        # Treat a missing key as zero before decrementing.
        if value is None:
            value = 0

        try:
            value = int(value) - 1
        except (ValueError, TypeError):
            # Return None when the existing value is not numeric.
            return None

        self.set(key, value)
        return value


    def flushdb(self):
        self.write_record({"op": "FLUSHDB"})


def display(value):
        """Convert database values into CLI output."""
        if value is None:
            return "(nil)"
        return str(value)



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
                value = database.get(args[0])
                if value is not None:
                    print(value)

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
                start = "" if args[0] == '""' else args[0]
                end = "" if args[1] == '""' else args[1]

                for key in database.range_keys(start, end):
                    print(key)

                print("END")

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

            elif command == "LPOP" and len(args) == 1:
                print(display(database.lpop(args[0])))        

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