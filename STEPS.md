# SmartGrid Analytics: step-by-step guide

Brief: `..\Big Data Project.pdf` (4 tasks: HDFS, MapReduce, HBase, Mahout K-Means).
Same tools and method as the HBase + Mahout lab (`..\lab\workspace\StudentsPerformance`).

## 0. Environment check (done 2026-12-05)

| Tool | Version | Status |
|---|---|---|
| Java runtime for Hadoop (`JAVA_HOME=C:\Java\jre`) | 1.8.0_202 | OK |
| JDK on Path (`javac`) | 21 | OK, compile with `--release 8` |
| Hadoop (`C:\hadoop`) | 3.2.4 | HDFS OK: NameNode + DataNode up, 331 GB free, safe mode off |
| HBase (`C:\hbase`) | 2.5.16-hadoop3 | OK: `list` shows `studentsTab` |
| Mahout (`C:\mahout`) | 0.10.2 jars | OK (launcher is bash-only, use it from Java like the lab) |
| Maven (`C:\maven`) | 3.9.11 | OK (optional) |
| YARN | - | Works only from an **Administrator CMD**. From a normal shell the NodeManager is UNHEALTHY (`nm-local-dir` not writable) and MapReduce jobs hang. |

## 1. Start everything (every work session)

Open **CMD as Administrator**, then:

```
start C:\hadoop\sbin\start-dfs.cmd
start C:\hadoop\sbin\start-yarn.cmd
start C:\hbase\bin\start-hbase.cmd
%JAVA_HOME%\bin\jps
```

`jps` must list: NameNode, DataNode, ResourceManager, NodeManager, HMaster.
Check YARN: `yarn node -list` must show 1 node `RUNNING`. Web UIs: http://localhost:9870 (HDFS), http://localhost:8088 (YARN), http://localhost:16010 (HBase).
If 8088 is taken, stop the Docker container that uses it. Never run `hdfs namenode -format`.

## 2. Project layout

```
big_data_project/
  data/generate_dataset.py         synthetic smart meter data
  data/smartgrid.csv               generated file (144,000 rows, about 5 MB)
  data/meters_profiles.csv         hidden profile per meter (low/medium/high), to check K-Means
  mapreduce/src/smartgrid/mr/      5 MapReduce jobs (Task 2)
  hbase/src/smartgrid/hbase/       SmartGridHBase.java (Task 3)
  mahout/src/smartgrid/mahout/     SmartGridKMeans.java (Task 4)
  scripts/                         run_*.cmd files for the demo
  report/                          screenshots + report
```

## 3. Dataset (about 1 h)

Generate synthetic data with Python (`C:\...\Python313\python.exe` is installed).

- Columns: `Meter_ID,Region,Date,Hour,Consumption_kWh` (header line first).
- 200 meters (`M001`..`M200`), 5 regions (Tunis, Sfax, Sousse, Bizerte, Gabes).
- 30 days x 24 hours = 144,000 rows (about 5 MB).
- Build 3 hidden profiles so K-Means has something to find: low (0.2-1.5 kWh), medium (1-3 kWh), high (3-7 kWh).
- Add a daily curve (peaks at 08:00 and 19:00-21:00) and about 0.5 % anomalies (spikes of 10-15 kWh) for the "unusual patterns" part.
- Fixed random seed, so results are the same at every run.

```
python data\generate_dataset.py
```

## 4. Task 1: HDFS (about 30 min)

```
hdfs dfs -mkdir -p /smartgrid/raw /smartgrid/output /smartgrid/mahout
hdfs dfs -put data\smartgrid.csv /smartgrid/raw/
hdfs dfs -ls -R /smartgrid
hdfs dfs -du -h /smartgrid
hdfs dfs -head /smartgrid/raw/smartgrid.csv
hdfs dfs -tail /smartgrid/raw/smartgrid.csv
hdfs dfs -stat "name=%n size=%b blocksize=%o replication=%r" /smartgrid/raw/smartgrid.csv
hdfs fsck /smartgrid/raw/smartgrid.csv -files -blocks -locations
```

The file (5 MB) fits in one 128 MB block. To **show** several blocks, upload a copy with a 1 MB block size:

```
hdfs dfs -D dfs.blocksize=1048576 -put data\smartgrid.csv /smartgrid/raw/smartgrid_1mb.csv
hdfs fsck /smartgrid/raw/smartgrid_1mb.csv -files -blocks -locations
```

Replication: it is 1 (single node, `dfs.replication=1`). Show the command anyway and explain why it stays 1:
`hdfs dfs -setrep -w 1 /smartgrid/raw/smartgrid.csv`.
Final check: `hdfs dfsadmin -report`.

## 5. Task 2: MapReduce (about 3 h)

One Java class per job, each with Mapper + Reducer + `main` driver. Every mapper skips the header line and splits on `,`.

| # | Job class | Map output | Reduce |
|---|---|---|---|
| 1 | `TotalPerRegion` | (region, kWh) | sum. Reducer can be the combiner |
| 2 | `AvgPerMeter` | (meter, kWh) | sum / count. No plain combiner (average of averages is wrong) |
| 3 | `MaxPerRegion` | (region, kWh) | max. Combiner OK |
| 4 | `CountPerRegion` | (region, 1) | sum. Combiner OK |
| 5 | `PeakHours` | (hour, kWh) | sum per hour, one reducer, keep all hours in a `TreeMap`, write them sorted from highest to lowest in `cleanup()` |

Build (or export a jar from Eclipse like in the lab):

```
for /f "delims=" %i in ('hadoop classpath') do set HCP=%i
javac --release 8 -cp "%HCP%" -d mapreduce\classes mapreduce\src\smartgrid\mr\*.java
jar cf C:\JAR\smartgrid-mr.jar -C mapreduce\classes .
```

Run each job, then read the result:

```
hadoop jar C:\JAR\smartgrid-mr.jar smartgrid.mr.TotalPerRegion /smartgrid/raw/smartgrid.csv /smartgrid/output/total_region
hdfs dfs -cat /smartgrid/output/total_region/part-r-00000
```

Same for `avg_meter`, `max_region`, `count_region`, `peak_hours`. The output folder must not exist: delete it before a re-run with `hdfs dfs -rm -r /smartgrid/output/<name>`.
Sanity check: the sum of `count_region` must equal 144,000.

## 6. Task 3: HBase (about 2 h)

Table `smartgrid`, families `meter` (`meter_id`, `region`) and `consumption` (`date`, `hour`, `value`).
Row key: `M001_2026-11-01_08`. Meter first, so "all measurements of a meter" is a fast prefix scan.

One Java program `SmartGridHBase` with a menu or arguments:

1. `create`: drop and recreate the table.
2. `insert`: read the CSV, one `Put` per row, sent in batches with `BufferedMutator` (144k rows in a few seconds).
3. `meter M001`: `Scan` with `setRowPrefixFilter("M001_")`.
4. `region Tunis`: `SingleColumnValueFilter(meter:region = Tunis)`.
5. `avg`: full scan, sum and count per region in a `HashMap`.
6. `above 5`: values above a threshold. Store `value` as text, and test `> 5` in Java while scanning (a byte filter on text numbers sorts "10" before "5").
7. Extras (brief asks for some): top 10 meters, anomaly list (value above meter average x 3), delete one meter's rows, count rows per region.

Run it the lab way (`HADOOP_CLASSPATH` must include the HBase client jars, copy the line from `..\lab\workspace\StudentsPerformance\run_students.cmd`):

```
hadoop jar C:\JAR\smartgrid-hbase.jar smartgrid.hbase.SmartGridHBase insert data\smartgrid.csv
```

Also show it in the shell for the report:

```
hbase shell
count 'smartgrid'
scan 'smartgrid', {ROWPREFIXFILTER => 'M001_', LIMIT => 5}
get 'smartgrid', 'M001_2026-11-01_08'
```

## 7. Task 4: Mahout K-Means (about 2 h)

Same structure as `StudentsPerformance.java` in the lab.

1. Read the measurements (from HDFS CSV or from HBase).
2. Per meter, compute: average kWh, max kWh, standard deviation, share of night use (00-06h).
3. Write one `NamedVector` per meter (name = meter ID) to a `SequenceFile` at `/smartgrid/mahout/points`.
4. Pick 3 starting centers (low, middle, high average) into `/smartgrid/mahout/clusters/part-00000`.
5. `KMeansDriver.run(conf, points, clusters, output, 0.001, 20, true, 0.0, false)`.
6. Read `/smartgrid/mahout/output/clusteredPoints`, print each cluster: size, mean of each feature, member meters.
7. Name clusters by average consumption: Low / Medium / High. Compare with the hidden profiles from step 3: if they match, the clustering works.

```
hadoop jar C:\JAR\smartgrid-mahout.jar smartgrid.mahout.SmartGridKMeans
hdfs dfs -ls -R /smartgrid/mahout/output
```

## 8. Report and demo (about 2 h)

- One section per task: what, the commands or code, a screenshot of the result, a short explanation.
- Mahout section: a table of the 3 clusters (size, avg, max, std) and what each group means.
- `scripts\demo.cmd` that runs everything in order for the presentation.

## 9. Stop everything

```
C:\hbase\bin\stop-hbase.cmd
C:\hadoop\sbin\stop-yarn.cmd
C:\hadoop\sbin\stop-dfs.cmd
```

If `jps` still shows NameNode or DataNode after that, close their cmd windows.

**Total: about 12 h of work.**
