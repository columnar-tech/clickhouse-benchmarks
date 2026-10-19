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

import subprocess
from pathlib import Path

import pytest

BENCHMARK_DIR = Path(__file__).parent


@pytest.mark.slow
@pytest.mark.local
@pytest.mark.clickhouse
def test_clickhouse_connect(clickhouse_services, compose_command, record_result):
    result = subprocess.run(
        [
            *compose_command,
            "exec",
            "-T",
            "clickhouse-runner",
            "bash",
            "-c",
            "uv run --no-sync runners/clickhouse-connect.py",
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=BENCHMARK_DIR,
    )
    record_result(result.stdout)


@pytest.mark.slow
@pytest.mark.local
@pytest.mark.clickhouse
@pytest.mark.adbc
def test_clickhouse_adbc(clickhouse_services, compose_command, record_result):
    result = subprocess.run(
        [
            *compose_command,
            "exec",
            "-T",
            "clickhouse-runner",
            "bash",
            "-c",
            "uv run --no-sync runners/adbc-clickhouse.py",
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=BENCHMARK_DIR,
    )
    record_result(result.stdout)


@pytest.mark.slow
@pytest.mark.local
@pytest.mark.clickhouse
@pytest.mark.odbc
def test_clickhouse_pyodbc(
    clickhouse_services, compose_command, clickhouse_odbc_query_mode, record_result
):
    result = subprocess.run(
        [
            *compose_command,
            "exec",
            "-T",
            "clickhouse-runner",
            "bash",
            "-c",
            "uv run --no-sync runners/pyodbc-clickhouse.py",
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=BENCHMARK_DIR,
    )
    record_result(result.stdout)


@pytest.mark.slow
@pytest.mark.local
@pytest.mark.clickhouse
@pytest.mark.odbc
def test_clickhouse_turbodbc(
    clickhouse_services, compose_command, clickhouse_odbc_query_mode, record_result
):
    result = subprocess.run(
        [
            *compose_command,
            "exec",
            "-T",
            "clickhouse-runner",
            "bash",
            "-c",
            "uv run --no-sync runners/turbodbc-clickhouse.py",
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=BENCHMARK_DIR,
    )
    record_result(result.stdout)


@pytest.mark.slow
@pytest.mark.local
@pytest.mark.clickhouse
@pytest.mark.odbc
def test_clickhouse_arrowodbc(
    clickhouse_services, compose_command, clickhouse_odbc_query_mode, record_result
):
    result = subprocess.run(
        [
            *compose_command,
            "exec",
            "-T",
            "clickhouse-runner",
            "bash",
            "-c",
            "uv run --no-sync runners/arrowodbc-clickhouse.py",
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=BENCHMARK_DIR,
    )
    record_result(result.stdout)


@pytest.mark.slow
@pytest.mark.local
@pytest.mark.clickhouse
@pytest.mark.jdbc
def test_clickhouse_jdbc(clickhouse_services, compose_command, record_result):
    result = subprocess.run(
        [
            *compose_command,
            "exec",
            "-T",
            "clickhouse-runner",
            "bash",
            "-c",
            (
                "mkdir -p /tmp/clickhouse-jdbc-classes && "
                "javac -cp '/opt/clickhouse-jdbc/*' "
                "-d /tmp/clickhouse-jdbc-classes "
                "/benchmarking/helpers/BenchmarkHelpers.java "
                "/benchmarking/helpers/JdbcHelpers.java runners/ClickHouseJdbc.java && "
                "java --add-opens=java.base/java.nio=ALL-UNNAMED "
                "-cp '/tmp/clickhouse-jdbc-classes:"
                "/opt/clickhouse-jdbc/*' ClickHouseJdbc"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=BENCHMARK_DIR,
    )
    record_result(result.stdout)


@pytest.mark.slow
@pytest.mark.local
@pytest.mark.clickhouse
@pytest.mark.adbc
def test_clickhouse_adbc_java(clickhouse_services, compose_command, record_result):
    result = subprocess.run(
        [
            *compose_command,
            "exec",
            "-T",
            "clickhouse-runner",
            "bash",
            "-c",
            (
                "mkdir -p /tmp/clickhouse-adbc-classes && "
                "javac -cp '/opt/clickhouse-jdbc/*' "
                "-d /tmp/clickhouse-adbc-classes "
                "/benchmarking/helpers/BenchmarkHelpers.java "
                "/benchmarking/helpers/AdbcHelpers.java runners/ClickHouseAdbc.java && "
                "java --add-opens=java.base/java.nio=ALL-UNNAMED "
                "-Darrow.adbc.driver.jni.library.path="
                "/opt/clickhouse-jdbc "
                "-cp '/tmp/clickhouse-adbc-classes:"
                "/opt/clickhouse-jdbc/*' ClickHouseAdbc"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=BENCHMARK_DIR,
    )
    record_result(result.stdout)
