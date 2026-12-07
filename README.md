# Simple Key-Value Store

A persistent key-value database implemented in Python. The project uses an append-only log to store database operations and rebuilds its in-memory index when the program starts.

## Features

 atabase supports the following commands:

| Command | Description |
|---|---|
| `SET` / `GET` | Store and retrieve values |
| `DEL` / `EXISTS` | Delete keys and check whether they exist |
| `MSET` / `MGET` | Store and retrieve multiple key-value pairs |
| `EXPIRE` / `TTL` | Set expiration times and check remaining time |
| `RANGE` | Retrieve keys within a specified range |
| `BEGIN` / `COMMIT` / `ABORT` | Manage transactions |
| `HSET` / `HGET` / `HGETALL` | Store and retrieve hash fields |
| `LPUSH` / `RPUSH` / `LRANGE` | Add and retrieve list elements |
| `INCR` / `DECR` | Increase or decrease numeric values |
| `FLUSHDB` | Remove all stored database entries |

## Project Structure

- `main.py` - Database implementation and command-line interface
- `test_database.py` - Automated tests for database functionality.
- `data.db` - Append-only storage file, gets created automatically when the database runs
- `.github/workflows/ci.yml` - GitHub Actions workflow for automated linting and testing.

## Requirements

- Python 3.13 or later
- Ruff for code linting


## Running the Database

From the project directory, run:

```bash
python main.py
```

Enter database commands one per line. For example:

```text
SET name YourName
GET name
EXISTS name
INCR visits
GET visits
EXIT
```
where "YourName" can be whatever name you chose.
The database saves operations to `data.db`, allowing stored data to be recovered when the program is restarted.

## Running Tests

Run the automated test suite with:

```bash
python -m unittest -v
```

Run the code linter with:

```bash
ruff check main.py test_database.py
```

## Continuous Integration

GitHub Actions automatically runs Ruff and the unit tests when changes are pushed to the `main` branch or a pull request is opened against it.