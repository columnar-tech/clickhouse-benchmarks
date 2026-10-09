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
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import adbc_driver_manager
import adbc_driver_manager.dbapi as dbapi

sys.path.append(str(Path(__file__).parent / "../helpers"))
import adbc_helpers as helpers
import common_helpers


def ingest_arrow_file(conn, file_path, table_name):
    with conn.cursor() as cursor:
        cursor.execute(f"TRUNCATE TABLE `{table_name}`")
    ingest_time, rows_ingested = helpers.ingest_arrow_file(
        conn, file_path, table_name, mode="append"
    )

    # The ClickHouse driver currently reports an unknown affected-row count.
    # Keep this verification outside the timed ingest operation.
    if rows_ingested < 0:
        with conn.cursor() as cursor:
            cursor.execute(f"SELECT count(*) FROM `{table_name}`")
            rows_ingested = cursor.fetchone()[0]

    return ingest_time, rows_ingested


def populate_missing_driver_info(conn, driver_info):
    if driver_info["driver_name"] == "unknown":
        driver_info["driver_name"] = "ADBC Driver for ClickHouse"
    if driver_info["db_name"] == "unknown":
        driver_info["db_name"] = "ClickHouse"

    if driver_info["driver_version"] == "unknown":
        manifest_path = Path.home() / ".config/adbc/drivers/clickhouse.toml"
        if manifest_path.exists():
            with open(manifest_path, "rb") as manifest:
                driver_info["driver_version"] = tomllib.load(manifest).get(
                    "version", "unknown"
                )

    if driver_info["db_engine_version"] == "unknown":
        with conn.cursor() as cursor:
            cursor.execute("SELECT version()")
            driver_info["db_engine_version"] = cursor.fetchone()[0]


def main():
    iterations = int(os.getenv("BENCHMARK_ITERATIONS", "1"))
    benchmark_mode = os.getenv("BENCHMARK_MODE", "all").lower()

    uri = os.getenv("CLICKHOUSE_URI")
    if not uri:
        raise RuntimeError("CLICKHOUSE_URI environment variable must be set")

    # This driver currently requires LZ4 for native compressed HTTP responses.
    uri_parts = urlsplit(uri)
    uri_parameters = dict(parse_qsl(uri_parts.query, keep_blank_values=True))
    uri_parameters["network_compression_method"] = "LZ4"
    uri = urlunsplit(uri_parts._replace(query=urlencode(uri_parameters)))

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

    with dbapi.connect(
        driver="clickhouse",
        db_kwargs={"uri": uri},
        autocommit=True,
    ) as conn:
        driver_info = helpers.get_driver_info(conn)
        populate_missing_driver_info(conn, driver_info)
        results_json = {
            "benchmark_run": {
                "language": "python",
                "driver_name": driver_info["driver_name"],
                "driver_version": driver_info["driver_version"],
                "driver_manager_name": "adbc_driver_manager",
                "driver_manager_version": adbc_driver_manager.__version__,
                "db_name": driver_info["db_name"],
                "db_engine_version": driver_info["db_engine_version"],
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
            _, dataset_size = ingest_arrow_file(conn, file_path, table_name)
        elif benchmark_mode in ("all", "ingest"):
            for _ in range(iterations):
                ingest_time, ingest_rows = ingest_arrow_file(
                    conn, file_path, table_name
                )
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
                query_time, row_count = helpers.query_all_rows(
                    conn, table_name, quote_char="`"
                )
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

    print(json.dumps(results_json))


if __name__ == "__main__":
    main()
