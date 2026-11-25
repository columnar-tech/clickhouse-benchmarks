# Copyright 2026 Columnar Technologies Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import clickhouse_connect
import pyarrow as pa
import pyarrow.ipc as ipc

sys.path.append(str(Path(__file__).parent / "../helpers"))
import common_helpers


class _Chunks:
    def __init__(self):
        self.parts = []

    def write(self, data):
        self.parts.append(bytes(data))
        return len(data)

    def flush(self):
        pass

    @property
    def closed(self):
        return False

    def take(self):
        data, self.parts = b"".join(self.parts), []
        return data


def _arrow_stream(reader):
    sink = _Chunks()
    options = ipc.IpcWriteOptions(compression="lz4")
    with ipc.new_stream(
        pa.PythonFile(sink, mode="w"), reader.schema, options=options
    ) as writer:
        for batch in reader:
            writer.write_batch(batch)
            yield sink.take()
    tail = sink.take()
    if tail:
        yield tail


def ingest_arrow_file(client, file_path, table_name):
    client.command(f"TRUNCATE TABLE `{table_name}`")

    with open(file_path, "rb") as file:
        reader = ipc.open_stream(file)

        start_time = time.monotonic()
        result = client.raw_insert(
            table_name, reader.schema.names, _arrow_stream(reader), fmt="ArrowStream"
        )
        ingest_time = time.monotonic() - start_time

    return ingest_time, result.written_rows


def query_all_rows(client, table_name):
    row_count = 0
    start_time = time.monotonic()
    with client.query_arrow_stream(f"SELECT * FROM `{table_name}`") as stream:
        for batch in stream:
            row_count += batch.num_rows
        query_time = time.monotonic() - start_time

    return query_time, row_count


def main():
    iterations = int(os.getenv("BENCHMARK_ITERATIONS", "1"))
    benchmark_mode = os.getenv("BENCHMARK_MODE", "all").lower()

    scale_factor = os.getenv("BENCHMARK_SCALE_FACTOR")
    if not scale_factor:
        raise RuntimeError("BENCHMARK_SCALE_FACTOR environment variable must be set")

    file_path = (
        Path(__file__).resolve().parent.parent
        / "tpch-data"
        / "arrow"
        / f"sf{scale_factor}"
        / "lineitem.arrows"
    )
    if not file_path.exists():
        raise FileNotFoundError(f"Arrow file not found: {file_path}")

    table_name = file_path.stem
    client = clickhouse_connect.get_client(
        host=os.getenv("CLICKHOUSE_HOST", "clickhouse"),
        port=int(os.getenv("CLICKHOUSE_PORT", "8123")),
        username=os.getenv("CLICKHOUSE_USERNAME", "default"),
        password=os.getenv("CLICKHOUSE_PASSWORD", ""),
        database=os.getenv("CLICKHOUSE_DATABASE", "default"),
    )

    results_json = {
        "benchmark_run": {
            "language": "python",
            "driver_name": "clickhouse-connect",
            "driver_version": clickhouse_connect.__version__,
            "driver_manager_name": None,
            "driver_manager_version": None,
            "db_name": "ClickHouse",
            "db_engine_version": client.server_version,
            "dataset_name": f"tpch_sf{scale_factor}",
            "dataset_format": "arrow",
            "run_type": os.getenv("BENCHMARK_RUN_TYPE", "local"),
            "run_metadata": {"git_sha": common_helpers.get_git_sha()},
            "db_config": None,
        },
        "measurements": [],
    }

    dataset_size = None
    if benchmark_mode == "query":
        _, dataset_size = ingest_arrow_file(client, file_path, table_name)
    elif benchmark_mode in ("all", "ingest"):
        for _ in range(iterations):
            ingest_time, ingest_rows = ingest_arrow_file(client, file_path, table_name)
            if dataset_size is None:
                dataset_size = ingest_rows
            results_json["measurements"].append(
                {
                    "measurement_name": "ingest",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "values": [
                        {"value": ingest_time, "unit": "seconds"},
                        {"value": ingest_rows, "unit": "rows"},
                    ],
                }
            )

    if benchmark_mode in ("all", "query"):
        for _ in range(iterations):
            query_time, row_count = query_all_rows(client, table_name)
            results_json["measurements"].append(
                {
                    "measurement_name": "query",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "values": [
                        {"value": query_time, "unit": "seconds"},
                        {"value": row_count, "unit": "rows"},
                    ],
                }
            )

    results_json["benchmark_run"]["dataset_size"] = dataset_size
    client.close()

    print(json.dumps(results_json))


if __name__ == "__main__":
    main()
