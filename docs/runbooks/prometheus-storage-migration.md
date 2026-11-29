# Prometheus persistent storage migration v1

Planned 2026-11-29. Docker Desktop, namespace ops-platform. Existing deployment
has no TSDB volume; working directory /prometheus and storage.tsdb.path=data/.
Running image prom/prometheus:v3.13.1, UID/GID 65534. Observed five completed
blocks and about 143 MiB overall. Operator copied five blocks off-cluster and
verified 20 files by SHA-256 before mutation. WAL/head are intentionally
excluded; recent samples may be lost. Do not claim a complete snapshot.

## Stage and validate before cutover

- Review exact current context, manifests, and live deployment. Use a separate
  reviewed checkout. Preserve current config/deployment and verified backup
  outside Git. No credential values or private hostnames in this public repo.
- Validate candidate config with promtool of the running version. Retention is
  configured under storage.tsdb.retention (30d, 15GB), not deprecated flags.
  The local-path storage class requests 20Gi; this is not a filesystem quota.
  Storage class has Delete reclaim policy and no volume expansion. Do not
  delete PVC/PV. Monitor actual free space. Retain independent backups.
- Apply ONLY persistentvolumeclaim.yaml and the temporary pod under
  kubernetes/maintenance/prometheus-restore-pod.yaml. Wait for Bound and Ready;
  WaitForFirstConsumer means the PVC may remain Pending until the pod schedules.
  The pod is not a Prometheus server, has no API token, runs UID/GID 65534,
  and mounts the PVC at /restore. Verify the mount is writable and initially
  empty. Stop on unexpected contents, ownership or scheduling failure.
- Copy verified completed blocks to /restore, checking every file by SHA-256.
  Use promtool tsdb list /restore to verify block inventory. Keep the original
  backup unchanged. Reinventory source before cutover; if blocks were compacted,
  use a new independently verified non-overlapping complete block set rather
  than blindly appending overlapping blocks. No WAL/head/lock/query files.
- Obtain separate explicit cutover approval. Delete only the maintenance pod
  and wait for its termination before the new writer mounts the PVC. Apply the
  reviewed ConfigMap and deployment, then observe rollout/readiness and logs.
  The Recreate strategy prevents two Prometheus writers during normal updates.
  No manual rollback that blindly restores the ephemeral deployment; retain
  PVC and verified backup even if startup fails. The old ephemeral pod cannot
  be recovered after deletion. If necessary, restore old config with the
  PVC-backed deployment, or stage recovery separately.
- Query old historical samples and fresh scrapes, check target health and
  retention settings. Confirm the claim is mounted. Separately approve and
  test pod replacement, then verify historical and recent query results.
  Retention is not backup. Establish a repeatable backup/restore procedure.
- Cross-host scraping and any private target overlay are separate changes
  after this storage migration. Do not expose the admin or lifecycle HTTP API.

No live provisioning or migration acceptance is implied by these manifests.
