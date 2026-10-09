#!/usr/bin/env python3

# /// script
# requires-python = ">=3.13"
# dependencies = [
#   "pyarrow",
# ]
# ///

# Copyright 2025 Columnar Technologies Inc.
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

"""
TPC-H Data Generator and Arrow Converter
Generates TPC-H data using tpchgen-cli and converts to Arrow format
"""

import argparse
import os
import shutil
import subprocess
import tempfile

import pyarrow as pa
import pyarrow.csv as pv
import pyarrow.ipc as ipc


def check_tpchgen_cli():
    """Check if tpchgen-cli is installed"""
    if not shutil.which("tpchgen-cli"):
        raise RuntimeError(
            "tpchgen-cli not found. Install with: cargo install tpchgen-cli"
        )


def generate_tbl_data(scale: float, base_path: str, scale_suffix: str):
    """Generate TPC-H TBL files using tpchgen-cli"""
    print(f"Generating TPC-H data at scale {scale}")

    tbl_dir = os.path.join(base_path, "tbl", scale_suffix)
    os.makedirs(tbl_dir, exist_ok=True)

    # Run tpchgen-cli to generate only lineitem table
    cmd = ["tpchgen-cli", "-s", str(scale), "-o", tbl_dir, "--tables", "lineitem"]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        if result.stderr:
            print(f"stderr: {result.stderr}")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(
            f"tpchgen-cli failed: {e}\nOutput: {e.stdout}\nError: {e.stderr}"
        )


def get_tpch_schemas():
    """Define TPC-H table schemas"""
    schemas = {}

    # This is intentionally a driver-portable interchange schema rather than the
    # canonical TPC-H SQL schema (BIGINT, DECIMAL, and DATE). Some benchmark
    # paths—notably turbodbc and DuckDB through pyodbc—cannot ingest Arrow
    # decimal128 values directly. These common-denominator Arrow types avoid
    # adding conversion work that would distort the measured ingest time.
    schemas["lineitem"] = {
        "l_orderkey": pa.int32(),
        "l_partkey": pa.int32(),
        "l_suppkey": pa.int32(),
        "l_linenumber": pa.int32(),
        "l_quantity": pa.float64(),
        "l_extendedprice": pa.float64(),
        "l_discount": pa.float64(),
        "l_tax": pa.float64(),
        "l_returnflag": pa.string(),
        "l_linestatus": pa.string(),
        "l_shipdate": pa.string(),
        "l_commitdate": pa.string(),
        "l_receiptdate": pa.string(),
        "l_shipinstruct": pa.string(),
        "l_shipmode": pa.string(),
        "l_comment": pa.string(),
    }

    return schemas


def convert_tbl_to_arrow(tbl_path: str, arrow_path: str, schema: dict):
    """Convert a TBL file to Arrow format"""
    column_names = list(schema.keys())

    # Preprocess TBL file to remove trailing delimiters
    with tempfile.NamedTemporaryFile(mode="w", suffix=".csv") as temp_file:
        temp_path = temp_file.name
        with open(tbl_path, "r") as tbl_file:
            for line in tbl_file:
                line = line.strip()
                if line:
                    # Remove trailing | if present
                    if line.endswith("|"):
                        line = line[:-1]
                    temp_file.write(line + "\n")

        temp_file.flush()  # Ensure data is written before reading

        # ReadOptions and ConvertOptions with null handling
        read_opts = pv.ReadOptions(
            block_size=1 << 20,
            column_names=column_names,  # Specify column names since TBL has no header
        )
        parse_opts = pv.ParseOptions(delimiter="|")
        convert_opts = pv.ConvertOptions(
            column_types=schema,
            null_values=["", "NULL", "\\N"],
            strings_can_be_null=True,
        )

        # Read the preprocessed file into a Table
        table = pv.read_csv(
            temp_path,
            read_options=read_opts,
            parse_options=parse_opts,
            convert_options=convert_opts,
        )

        # Write out as Arrow IPC Stream format
        with ipc.new_stream(arrow_path, table.schema) as writer:
            writer.write_table(table)


def convert_all_tbl_to_arrow(base_path: str, scale_suffix: str):
    """Convert all TBL files to Arrow format"""
    tbl_dir = os.path.join(base_path, "tbl", scale_suffix)
    arrow_dir = os.path.join(base_path, "arrow", scale_suffix)

    os.makedirs(arrow_dir, exist_ok=True)

    schemas = get_tpch_schemas()

    for table_name, schema in schemas.items():
        tbl_path = os.path.join(tbl_dir, f"{table_name}.tbl")
        arrow_path = os.path.join(arrow_dir, f"{table_name}.arrows")

        # Check if TBL file exists
        if not os.path.exists(tbl_path):
            print(
                f"Warning: TBL file does not exist for table {table_name}: {tbl_path}"
            )
            continue

        # Check if Arrow file already exists and is newer than TBL file
        if os.path.exists(arrow_path):
            arrow_mtime = os.path.getmtime(arrow_path)
            tbl_mtime = os.path.getmtime(tbl_path)
            if arrow_mtime > tbl_mtime:
                print(f"Arrow file is up to date, skipping: {table_name}")
                continue

        convert_tbl_to_arrow(tbl_path, arrow_path, schema)


def main():
    parser = argparse.ArgumentParser(
        description="Generate TPC-H data and convert to Arrow format"
    )
    parser.add_argument(
        "--scale",
        type=float,
        required=True,
        help="TPC-H scale factor (0.1, 1, 3, 5, 10, etc.)",
    )

    args = parser.parse_args()
    base_path = "./tpch-data"

    # Create scale suffix for directory naming (sf0.01, sf1, sf10, etc.)
    # Remove trailing zeros and decimal point for cleaner names
    if args.scale == int(args.scale):
        scale_suffix = f"sf{int(args.scale)}"
    else:
        scale_suffix = f"sf{args.scale}"

    os.makedirs(base_path, exist_ok=True)

    # Check dependencies and generate TBL data
    check_tpchgen_cli()
    generate_tbl_data(args.scale, base_path, scale_suffix)

    convert_all_tbl_to_arrow(base_path, scale_suffix)

    print(f"\nData generated successfully in {base_path}/arrow/{scale_suffix}/")


if __name__ == "__main__":
    main()
