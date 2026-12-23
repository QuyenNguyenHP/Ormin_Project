# Ormin stability check • 23 December 2026

The backend, Modbus collector and delivery worker were running at inspection. The enabled five-minute timer triggers a one-shot service. Its last run at 09:15 SGT exited successfully. The service is idle between runs.

## Deployment

Upstream main and local HEAD were 5f79b06. The device remained on 2be5390 with modified and untracked files. Of 26 changed Firmware paths, 24 matched by SHA-256, including all changed application code, tests, logo and stability deployment files. Firmware/README.md and backend/config/settings.json differed. The latter differs in admin_credentials and data_collector. The served page referenced the new logo and its JavaScript returned HTTP 200, modified 21 December at 15:57:58 SGT. The production bundle was not independently rebuilt. Preserve device configuration before reconciling Git.

## Test results

508 records from 21 December 15:00:22 to 23 December 09:15:00 SGT. The first interval was 277.45 seconds and the longest was 300.08 seconds. No gaps, reboots, backend restarts or monitor errors. All 507 HMI checks returned HTTP 200 with mean latency 3.43 ms and maximum 9.7 ms. The initial record omitted HMI.

Each of 507 intervals recorded ten successful snapshots. In total, 5,070 snapshots inserted 3,853,200 rows with zero read failures, outages or storage failures. All 845 packages were sent and archived with zero recorded delivery failures. These counters confirm SCP success only. The CSV counts balance with four initially queued plus 5,070 created minus 5,071 sent leaving three queued. No pending batches.

## Follow-up

1. Check heatsink contact, airflow and fan operation. CPU averaged 83.35 °C at 7.06% busy and peaked at 87 °C. Throttling appeared in 92 of 508 readings, including 18 of the last 72. The soft temperature limit appeared in 331 readings. No sampled undervoltage. At 09:19 the live reading was 82.9 °C. No fan RPM reading was exposed. Sample counts do not establish exact time throttled.
2. The backend logged a default admin password warning at startup. Verify whether it has since been changed.
3. Root was 92.1% used with 19.1 GB available. The separate encrypted home volume holding the database had 198.7 GB available. The database grew from 1.10 to 1.76 GB, about 374 MB/day during this window. RAM usage stayed between 32.92% and 36.41%.
4. Wi-Fi stayed up but reported 41,906 receive drops. No corresponding SCP failures were recorded.

The raw firmware.jsonl matched the device SHA-256 digest 17a55336e400c705e6ab411bd3b6ab860bf7ef2c4a4a698be2a9a6a193787a88. The JSON array is for dashboard import. The CSV uses Singapore time.
