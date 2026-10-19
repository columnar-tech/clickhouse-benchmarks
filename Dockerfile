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

FROM --platform=linux/amd64 maven:3.10.0-eclipse-temurin-17 AS jdbc-arrow-dependencies

ARG ARROW_JAVA_VERSION=19.0.0
ARG SLF4J_VERSION=2.0.20

COPY jdbc-arrow-pom.xml /tmp/jdbc-arrow-pom.xml
RUN mvn -q -f /tmp/jdbc-arrow-pom.xml \
      -Darrow.version="${ARROW_JAVA_VERSION}" \
      -Dslf4j.version="${SLF4J_VERSION}" \
      -DincludeScope=runtime \
      -DoutputDirectory=/opt/arrow-java \
      org.apache.maven.plugins:maven-dependency-plugin:3.11.0:copy-dependencies

FROM --platform=linux/amd64 ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS adbc-jni-native

# The published JNI binary requires a newer libstdc++ than Debian 12 provides.
# Build the same release against the runner's runtime instead.
COPY --from=jdbc-arrow-dependencies /usr/share/maven /usr/share/maven
COPY --from=jdbc-arrow-dependencies /tmp/jdbc-arrow-pom.xml /tmp/jdbc-arrow-pom.xml
ENV PATH="/usr/share/maven/bin:${PATH}"
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential cmake openjdk-17-jdk wget ca-certificates
ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
RUN ADBC_RELEASE=$(python3 -c "import xml.etree.ElementTree as ET; print(ET.parse('/tmp/jdbc-arrow-pom.xml').findtext('.//{*}adbc.version').split('.')[1])") && \
    wget -q "https://github.com/apache/arrow-adbc/archive/refs/tags/apache-arrow-adbc-${ADBC_RELEASE}.tar.gz" -O /tmp/adbc.tar.gz && \
    mkdir /tmp/adbc && tar -xzf /tmp/adbc.tar.gz --strip-components=1 -C /tmp/adbc && \
    cmake -S /tmp/adbc/c -B /tmp/adbc-c \
      -DCMAKE_BUILD_TYPE=Release -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
      -DCMAKE_INSTALL_PREFIX=/opt/adbc -DCMAKE_INSTALL_LIBDIR=lib \
      -DADBC_DRIVER_MANAGER=ON -DADBC_BUILD_SHARED=OFF -DADBC_BUILD_STATIC=ON \
      -DADBC_BUILD_TESTS=OFF && \
    cmake --build /tmp/adbc-c --parallel 2 && cmake --install /tmp/adbc-c && \
    cmake -S /tmp/adbc/java -B /tmp/adbc-java \
      -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH=/opt/adbc \
      -DCMAKE_INSTALL_PREFIX=/opt/adbc && \
    cmake --build /tmp/adbc-java --parallel 2 && cmake --install /tmp/adbc-java

FROM --platform=linux/amd64 ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS runtime

ARG CLICKHOUSE_ODBC_DRIVER_VERSION=1.5.5
ARG CLICKHOUSE_ODBC_RELEASE=1.5.5.20260810
ARG CLICKHOUSE_JDBC_DRIVER_VERSION=0.10.0
ARG CLICKHOUSE_ADBC_DRIVER_VERSION=0.1.1
ARG DBC_VERSION=0.3.1
ARG SIMDUTF_VERSION=9.2.1
ARG ARROW_CPP_VERSION=24.0.0
ARG PYBIND11_VERSION=3.1.0

COPY --from=jdbc-arrow-dependencies /opt/arrow-java /opt/clickhouse-jdbc
COPY --from=adbc-jni-native /opt/adbc/adbc_driver_jni/x86_64/libadbc_driver_jni.so /opt/clickhouse-jdbc/

ENV DEBIAN_FRONTEND=noninteractive

# Install unixODBC and turbodbc build dependencies.
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
      build-essential \
      cmake \
      gnupg \
      libboost-date-time-dev \
      libboost-dev \
      libboost-locale-dev \
      ninja-build \
      odbcinst \
      openjdk-17-jdk-headless \
      pkg-config \
      unixodbc \
      unixodbc-dev \
      unzip \
      wget && \
    rm -rf /var/lib/apt/lists/*

# Build and install simdutf (required by turbodbc 5.x).
RUN wget -q https://github.com/simdutf/simdutf/archive/refs/tags/v${SIMDUTF_VERSION}.tar.gz -O /tmp/simdutf.tar.gz && \
    tar -C /tmp -xzf /tmp/simdutf.tar.gz && \
    cmake -S /tmp/simdutf-${SIMDUTF_VERSION} -B /tmp/simdutf-build \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
        -DSIMDUTF_TESTS=OFF \
        -DSIMDUTF_BENCHMARKS=OFF && \
    cmake --build /tmp/simdutf-build -j$(nproc) && \
    cmake --install /tmp/simdutf-build && \
    ldconfig && \
    rm -rf /tmp/simdutf*

# Install Arrow C++ development files (required by turbodbc 5.x).
RUN wget -q https://apache.jfrog.io/artifactory/arrow/debian/apache-arrow-apt-source-latest-bookworm.deb \
        -O /tmp/arrow-apt-source.deb && \
    dpkg -i /tmp/arrow-apt-source.deb && \
    rm /tmp/arrow-apt-source.deb && \
    apt-get update && \
    apt-get install -y --no-install-recommends "libarrow-dev=${ARROW_CPP_VERSION}-1" && \
    rm -rf /var/lib/apt/lists/*

# Install pybind11 headers system-wide (required by turbodbc 5.x).
RUN uv pip install --system "pybind11==${PYBIND11_VERSION}" && \
    PYBIND11_INCLUDE=$(python3 -c "import pybind11; print(pybind11.get_include())") && \
    cp -r "$PYBIND11_INCLUDE"/* /usr/local/include/

# Keep turbodbc's source build within constrained Docker memory limits.
RUN printf '%s\n' '#!/bin/sh' 'exec /usr/bin/ninja -j1 "$@"' \
    > /usr/local/bin/ninja-serial && \
    chmod +x /usr/local/bin/ninja-serial
ENV NINJA=/usr/local/bin/ninja-serial

RUN uv tool install "dbc==${DBC_VERSION}" && \
    dbc install "clickhouse=${CLICKHOUSE_ADBC_DRIVER_VERSION}"

# Install and register the official ClickHouse Unicode ODBC driver.
RUN wget -q \
        "https://github.com/ClickHouse/clickhouse-odbc/releases/download/v${CLICKHOUSE_ODBC_RELEASE}/clickhouse-odbc-linux-Clang-UnixODBC-Release.zip" \
        -O /tmp/clickhouse-odbc.zip && \
    unzip -q /tmp/clickhouse-odbc.zip \
        "clickhouse-odbc-${CLICKHOUSE_ODBC_DRIVER_VERSION}-Linux.tar.gz" \
        -d /tmp/clickhouse-odbc && \
    mkdir -p /opt/clickhouse-odbc && \
    tar --strip-components=2 -C /opt/clickhouse-odbc -xzf \
        "/tmp/clickhouse-odbc/clickhouse-odbc-${CLICKHOUSE_ODBC_DRIVER_VERSION}-Linux.tar.gz" \
        "clickhouse-odbc-${CLICKHOUSE_ODBC_DRIVER_VERSION}-Linux/lib" && \
    printf '%s\n' \
        '[ClickHouse ODBC Driver (Unicode)]' \
        'Description=ODBC Driver (Unicode) for ClickHouse' \
        'Driver=/opt/clickhouse-odbc/libclickhouseodbcw.so' \
        'Setup=/opt/clickhouse-odbc/libclickhouseodbcw.so' \
        'UsageCount=1' > /etc/odbcinst.ini && \
    rm -rf /tmp/clickhouse-odbc /tmp/clickhouse-odbc.zip

ENV CLICKHOUSE_ODBC_DRIVER_NAME="ClickHouse ODBC Driver (Unicode)"
ENV CLICKHOUSE_ODBC_DRIVER_VERSION="${CLICKHOUSE_ODBC_DRIVER_VERSION}"
ENV TURBODBC_DRIVER="ClickHouse ODBC Driver (Unicode)"

# Install the official shaded ClickHouse JDBC driver.
# Arrow Java, ADBC JNI, and SLF4J come from the dependency stages.
RUN mkdir -p /opt/clickhouse-jdbc && \
    wget -q \
        "https://repo1.maven.org/maven2/com/clickhouse/clickhouse-jdbc/${CLICKHOUSE_JDBC_DRIVER_VERSION}/clickhouse-jdbc-${CLICKHOUSE_JDBC_DRIVER_VERSION}-all.jar" \
        -O /opt/clickhouse-jdbc/clickhouse-jdbc-all.jar

ENV CLICKHOUSE_JDBC_DRIVER_VERSION="${CLICKHOUSE_JDBC_DRIVER_VERSION}"

WORKDIR /benchmarking

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --group clickhouse --no-dev

ENV PYTHONUNBUFFERED=1

CMD ["/bin/bash"]
