-- Copyright 2026 Columnar Technologies Inc.
--
-- Licensed under the Apache License, Version 2.0 (the "License");
-- you may not use this file except in compliance with the License.
-- You may obtain a copy of the License at
--
--     http://www.apache.org/licenses/LICENSE-2.0
--
-- Unless required by applicable law or agreed to in writing, software
-- distributed under the License is distributed on an "AS IS" BASIS,
-- WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
-- See the License for the specific language governing permissions and
-- limitations under the License.

DROP TABLE IF EXISTS lineitem;

CREATE TABLE lineitem (
    l_orderkey Int32,
    l_partkey Int32,
    l_suppkey Int32,
    l_linenumber Int32,
    l_quantity Float64,
    l_extendedprice Float64,
    l_discount Float64,
    l_tax Float64,
    l_returnflag String,
    l_linestatus String,
    l_shipdate String,
    l_commitdate String,
    l_receiptdate String,
    l_shipinstruct String,
    l_shipmode String,
    l_comment String
)
ENGINE = MergeTree
ORDER BY tuple();
