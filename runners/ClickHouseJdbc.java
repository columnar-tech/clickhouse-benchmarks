// Copyright 2026 Columnar Technologies Inc.
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

import helpers.BenchmarkHelpers;
import helpers.BenchmarkHelpers.DriverInfo;
import helpers.BenchmarkHelpers.OperationResult;
import helpers.JdbcHelpers;

import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.DriverManager;
import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Properties;

public final class ClickHouseJdbc {
    private static final String TABLE_NAME = "lineitem";
    private static final int BATCH_SIZE = 10_000;
    private static final int FETCH_SIZE = 100_000;
    private static final String INSERT_SQL =
            "INSERT INTO `lineitem` VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)";

    private ClickHouseJdbc() {}

    public static void main(String[] args) throws Exception {
        int iterations =
                Integer.parseInt(BenchmarkHelpers.getEnvOrDefault("BENCHMARK_ITERATIONS", "1"));
        String benchmarkMode = BenchmarkHelpers.getEnvOrDefault("BENCHMARK_MODE", "all").toLowerCase();
        String scaleFactor = BenchmarkHelpers.requireEnv("BENCHMARK_SCALE_FACTOR");
        Path filePath =
                Path.of(
                        "/benchmarking/tpch-data/arrow",
                        "sf" + scaleFactor,
                        TABLE_NAME + ".arrows");
        if (!Files.exists(filePath)) {
            throw new IllegalArgumentException("Arrow file not found: " + filePath);
        }

        Properties properties = new Properties();
        properties.setProperty(
                "user", BenchmarkHelpers.getEnvOrDefault("CLICKHOUSE_USERNAME", "default"));
        properties.setProperty(
                "password", BenchmarkHelpers.getEnvOrDefault("CLICKHOUSE_PASSWORD", ""));

        // This driver currently requires LZ4 for native compressed HTTP responses.
        properties.setProperty("clickhouse_setting_network_compression_method", "LZ4");

        String jdbcUrl =
                BenchmarkHelpers.getEnvOrDefault(
                        "CLICKHOUSE_JDBC_URL", "jdbc:ch:http://clickhouse:8123/default");
        List<Map<String, Object>> measurements = new ArrayList<>();

        Class.forName("com.clickhouse.jdbc.ClickHouseDriver");
        try (Connection connection = DriverManager.getConnection(jdbcUrl, properties)) {
            DriverInfo driverInfo = JdbcHelpers.getDriverInfo(connection);
            Map<String, Object> benchmarkRun = benchmarkRun(driverInfo, scaleFactor);
            Long datasetSize = null;

            if (benchmarkMode.equals("query")) {
                OperationResult result = ingest(connection, filePath);
                datasetSize = result.rowCount();
            } else if (benchmarkMode.equals("all") || benchmarkMode.equals("ingest")) {
                for (int iteration = 0; iteration < iterations; iteration++) {
                    OperationResult result = ingest(connection, filePath);
                    if (datasetSize == null) {
                        datasetSize = result.rowCount();
                    }
                    measurements.add(measurement("ingest", result));
                }
            }

            if (benchmarkMode.equals("all") || benchmarkMode.equals("query")) {
                for (int iteration = 0; iteration < iterations; iteration++) {
                    OperationResult result =
                            JdbcHelpers.queryAllRowsAsArrow(
                                    connection, "SELECT * FROM `" + TABLE_NAME + "`", FETCH_SIZE);
                    measurements.add(measurement("query", result));
                }
            }

            benchmarkRun.put("dataset_size", datasetSize);
            Map<String, Object> output = new LinkedHashMap<>();
            output.put("benchmark_run", benchmarkRun);
            output.put("measurements", measurements);
            System.out.println(BenchmarkHelpers.toJson(output));
        }
    }

    private static OperationResult ingest(Connection connection, Path filePath)
            throws Exception {
        return JdbcHelpers.ingestArrowFile(
                connection,
                filePath,
                "TRUNCATE TABLE `" + TABLE_NAME + "`",
                INSERT_SQL,
                BATCH_SIZE);
    }

    private static Map<String, Object> benchmarkRun(
            DriverInfo driverInfo, String scaleFactor) {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("language", "java");
        result.put("driver_name", driverInfo.driverName());
        result.put("driver_version", driverInfo.driverVersion());
        result.put("driver_manager_name", "java.sql.DriverManager");
        result.put("driver_manager_version", System.getProperty("java.version"));
        result.put("db_name", driverInfo.databaseName());
        result.put("db_engine_version", driverInfo.databaseVersion());
        result.put("dataset_name", "tpch_sf" + scaleFactor);
        result.put("dataset_format", "arrow");
        result.put("run_type", BenchmarkHelpers.getEnvOrDefault("BENCHMARK_RUN_TYPE", "local"));
        Map<String, Object> runMetadata = new LinkedHashMap<>();
        runMetadata.put("git_sha", System.getenv("BENCHMARK_GIT_SHA"));
        result.put("run_metadata", runMetadata);
        result.put("db_config", null);
        return result;
    }

    private static Map<String, Object> measurement(String name, OperationResult result) {
        Map<String, Object> measurement = new LinkedHashMap<>();
        measurement.put("measurement_name", name);
        measurement.put("timestamp", Instant.now().toString());

        List<Map<String, Object>> values = new ArrayList<>();
        values.add(measurementValue(result.durationSeconds(), "seconds"));
        values.add(measurementValue(result.rowCount(), "rows"));
        measurement.put("values", values);
        return measurement;
    }

    private static Map<String, Object> measurementValue(Object value, String unit) {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("value", value);
        result.put("unit", unit);
        return result;
    }
}
