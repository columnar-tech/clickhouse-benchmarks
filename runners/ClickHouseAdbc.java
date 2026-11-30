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

import helpers.AdbcHelpers;
import helpers.BenchmarkHelpers;
import helpers.BenchmarkHelpers.DriverInfo;
import helpers.BenchmarkHelpers.OperationResult;

import java.net.URI;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.apache.arrow.adbc.core.AdbcConnection;
import org.apache.arrow.adbc.core.AdbcDatabase;
import org.apache.arrow.adbc.core.AdbcDriver;
import org.apache.arrow.adbc.core.AdbcStatement;
import org.apache.arrow.adbc.driver.jni.JniDriver;
import org.apache.arrow.memory.BufferAllocator;
import org.apache.arrow.memory.RootAllocator;
import org.apache.arrow.vector.ipc.ArrowReader;

public final class ClickHouseAdbc {
    private static final String TABLE_NAME = "lineitem";

    private ClickHouseAdbc() {}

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

        Map<String, Object> parameters = new LinkedHashMap<>();
        JniDriver.PARAM_DRIVER.set(parameters, "clickhouse");
        AdbcDriver.PARAM_URI.set(
                parameters, withLz4Compression(BenchmarkHelpers.requireEnv("CLICKHOUSE_URI")));
        List<Map<String, Object>> measurements = new ArrayList<>();

        try (BufferAllocator allocator = new RootAllocator();
                AdbcDatabase database = new JniDriver(allocator).open(parameters);
                AdbcConnection connection = database.connect()) {
            DriverInfo driverInfo = AdbcHelpers.getDriverInfo(connection);
            Map<String, Object> benchmarkRun = benchmarkRun(driverInfo, scaleFactor);
            Long datasetSize = null;

            if (benchmarkMode.equals("query")) {
                OperationResult result = ingest(connection, allocator, filePath);
                datasetSize = result.rowCount();
            } else if (benchmarkMode.equals("all") || benchmarkMode.equals("ingest")) {
                for (int iteration = 0; iteration < iterations; iteration++) {
                    OperationResult result = ingest(connection, allocator, filePath);
                    if (datasetSize == null) {
                        datasetSize = result.rowCount();
                    }
                    measurements.add(measurement("ingest", result));
                }
            }

            if (benchmarkMode.equals("all") || benchmarkMode.equals("query")) {
                for (int iteration = 0; iteration < iterations; iteration++) {
                    OperationResult result =
                            AdbcHelpers.queryAllRows(
                                    connection, "SELECT * FROM `" + TABLE_NAME + "`");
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

    private static OperationResult ingest(
            AdbcConnection connection, BufferAllocator allocator, Path filePath) throws Exception {
        try (AdbcStatement statement = connection.createStatement()) {
            statement.setSqlQuery("TRUNCATE TABLE `" + TABLE_NAME + "`");
            statement.executeUpdate();
        }
        OperationResult result =
                AdbcHelpers.ingestArrowFile(connection, allocator, filePath, TABLE_NAME);
        if (result.rowCount() >= 0) {
            return result;
        }

        // Like Python ADBC, verify the count outside the timer when the driver returns -1.
        try (AdbcStatement statement = connection.createStatement()) {
            statement.setSqlQuery("SELECT count(*) FROM `" + TABLE_NAME + "`");
            try (AdbcStatement.QueryResult count = statement.executeQuery()) {
                ArrowReader reader = count.getReader();
                if (!reader.loadNextBatch() || reader.getVectorSchemaRoot().getRowCount() != 1) {
                    throw new IllegalStateException("Expected one row from SELECT count(*)");
                }
                long rowCount =
                        ((Number) reader.getVectorSchemaRoot().getVector(0).getObject(0)).longValue();
                return new OperationResult(result.durationSeconds(), rowCount);
            }
        }
    }

    private static String withLz4Compression(String value) {
        // Match the Python ADBC connection's HTTP response compression settings.
        URI uri = URI.create(value);
        List<String> parameters = new ArrayList<>();
        if (uri.getRawQuery() != null) {
            for (String parameter : uri.getRawQuery().split("&")) {
                String key = URLDecoder.decode(parameter.split("=", 2)[0], StandardCharsets.UTF_8);
                if (!key.equals("network_compression_method")
                        && !key.equals("enable_http_compression")
                        && !key.equals("http_zlib_compression_level")) {
                    parameters.add(parameter);
                }
            }
        }
        parameters.add("network_compression_method=LZ4");
        parameters.add("enable_http_compression=1");
        parameters.add("http_zlib_compression_level=0");
        return value.split("[?#]", 2)[0] + "?" + String.join("&", parameters)
                + (uri.getRawFragment() == null ? "" : "#" + uri.getRawFragment());
    }

    private static Map<String, Object> benchmarkRun(
            DriverInfo driverInfo, String scaleFactor) {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("language", "java");
        result.put("driver_name", driverInfo.driverName());
        result.put("driver_version", driverInfo.driverVersion());
        result.put("driver_manager_name", "adbc-driver-jni");
        result.put("driver_manager_version", JniDriver.class.getPackage().getImplementationVersion());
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
