# Copyright 2026 Columnar Technologies Inc.
# SPDX-License-Identifier: Apache-2.0

import json
import os
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent


def pytest_addoption(parser):
    parser.addoption("--scale", default="1", help="TPC-H scale factor")
    parser.addoption("--iterations", default=1, type=int, help="Benchmark iterations")
    parser.addoption("--run-type", default="local", help="Run type recorded in results")
    parser.addoption(
        "--mode", default="all", choices=("all", "ingest", "query"),
        help="Benchmark mode (default: all)",
    )
    parser.addoption(
        "--driver-path", default=None,
        help="Path to a built Linux amd64 ClickHouse ADBC shared library (.so)",
    )


@pytest.fixture(scope="session")
def benchmark_env(request):
    try:
        scale = Decimal(request.config.getoption("--scale"))
    except InvalidOperation as error:
        raise pytest.UsageError("--scale must be a positive number") from error
    if not scale.is_finite() or scale <= 0:
        raise pytest.UsageError("--scale must be a positive finite number")
    iterations = request.config.getoption("--iterations")
    if iterations < 1:
        raise pytest.UsageError("--iterations must be positive")
    os.environ.update(
        BENCHMARK_SCALE_FACTOR=format(scale.normalize(), "f"),
        BENCHMARK_ITERATIONS=str(iterations),
        BENCHMARK_RUN_TYPE=request.config.getoption("--run-type"),
        BENCHMARK_MODE=request.config.getoption("--mode"),
    )
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT,
        text=True, capture_output=True, check=False,
    )
    if result.returncode == 0:
        os.environ["BENCHMARK_GIT_SHA"] = result.stdout.strip()


@pytest.fixture(scope="session")
def generate_data(benchmark_env):
    subprocess.run(
        [sys.executable, str(REPO_ROOT / "tpch-data/generate_data.py"),
         "--scale", os.environ["BENCHMARK_SCALE_FACTOR"]],
        cwd=REPO_ROOT, check=True,
    )


@pytest.fixture(scope="session")
def compose_command(request, benchmark_env):
    command = ["docker", "compose", "-f", str(REPO_ROOT / "compose.yaml")]
    driver_path = request.config.getoption("--driver-path")
    if not driver_path:
        yield command
        return

    library = Path(driver_path).expanduser().resolve()
    if not library.is_file():
        raise pytest.UsageError(f"--driver-path must point to a built .so file: {library}")
    with tempfile.TemporaryDirectory(prefix="clickhouse-adbc-") as directory:
        mount = Path(directory) / "drivers"
        mount.mkdir()
        shutil.copy2(library, mount / library.name)
        (mount / "clickhouse.toml").write_text(
            '[Driver]\nshared = "' + f"/root/.config/adbc/drivers/{library.name}" + '"\n'
        )
        override = Path(directory) / "compose.override.json"
        override.write_text(json.dumps({
            "services": {"clickhouse-runner": {"volumes": [{
                "type": "bind", "source": str(mount),
                "target": "/root/.config/adbc/drivers", "read_only": True,
            }]}}
        }))
        yield [*command, "-f", str(override)]


@pytest.fixture
def clickhouse_odbc_query_mode(benchmark_env):
    if os.environ["BENCHMARK_MODE"].lower() != "query":
        pytest.skip("ClickHouse ODBC benchmarks support --mode query only")


@pytest.fixture(scope="module")
def clickhouse_services(generate_data, compose_command):
    try:
        subprocess.run(
            [*compose_command, "up", "-d", "--build", "--wait"],
            cwd=REPO_ROOT, check=True,
        )
        subprocess.run(
            [*compose_command, "exec", "-T", "clickhouse", "clickhouse-client", "--multiquery"],
            input=(REPO_ROOT / "db-setup/create_lineitem.sql").read_text(),
            text=True, cwd=REPO_ROOT, check=True,
        )
        yield
    finally:
        subprocess.run([*compose_command, "down"], cwd=REPO_ROOT, check=True)


@pytest.fixture(scope="session")
def record_result():
    return lambda stdout: print(stdout, end="" if stdout.endswith("\n") else "\n")
