# Backup failure drills

These drills exercise the Velero backup path while keeping the workload and its persistent data intact. They are intentionally manual because stopping S3Mock interrupts every client using that endpoint.

## Before starting

- Run this only when the S3Mock endpoint on port `9090` belongs to this lab and no other project is using it.
- Confirm the `dr-lab` pod is Ready and its proof file is present:

  ```bash
  kubectl -n dr-lab get pod data-holder-local
  kubectl -n dr-lab exec data-holder-local -- cat /data/proof.txt
  ```

- Confirm the backup location is healthy and note the current backup list:

  ```bash
  velero backup-location get
  velero backup get
  ```

Do not delete the namespace or the persistent volume during these drills.

## Drill: object storage unavailable

Set the endpoint to the current address of this lab's S3Mock. Keep the variables in the same terminal session for the whole drill:

```bash
S3MOCK_URL="http://192.168.1.48:9090"
```

1. Find the S3Mock container that publishes port `9090` and set its exact name:

   ```bash
   docker ps --filter publish=9090 --format 'table {{.Names}}\t{{.Ports}}'
   S3MOCK_CONTAINER="replace-with-the-container-name"
   ```

2. Stop only that container:

   ```bash
   docker stop "$S3MOCK_CONTAINER"
   ```

3. Start a uniquely named backup scoped to the lab namespace. Keep the name in `DRILL_BACKUP` for the checks below:

   ```bash
   DRILL_BACKUP="dr-lab-storage-outage-$(date +%Y%m%d%H%M%S)"
   velero backup create "$DRILL_BACKUP" --include-namespaces dr-lab --wait
   ```

4. Inspect the result and the Velero server logs:

   ```bash
   velero backup describe "$DRILL_BACKUP" --details
   kubectl -n velero logs deploy/velero --since=10m
   ```

   Expected result: the backup does not reach `Completed`; its details or Velero logs show a connection or upload error. The exact phase and error text can vary by Velero version.

5. Restart S3Mock and wait for its endpoint to respond:

   ```bash
   docker start "$S3MOCK_CONTAINER"
   curl -fsS "$S3MOCK_URL/" >/dev/null
   velero backup-location get
   ```

   The `default` backup location should return to `Available`. If it remains unavailable, inspect the Velero logs before retrying.

6. Create a fresh backup after storage is healthy:

   ```bash
   RECOVERY_BACKUP="dr-lab-storage-recovered-$(date +%Y%m%d%H%M%S)"
   velero backup create "$RECOVERY_BACKUP" --include-namespaces dr-lab --wait
   velero backup describe "$RECOVERY_BACKUP" --details
   ```

   Expected result: the new backup reaches `Completed`, and the `dr-lab` pod volume backup is completed. The failed backup is not considered a recovery point.

## What this drill demonstrates

- A failed upload should be visible in the named Velero backup and its logs.
- Restoring object storage availability does not turn a failed backup into a valid recovery point; make a new backup and verify it.
- The workload and local PV remain available during this particular failure. This does not simulate node loss or prove that the local S3Mock survives loss of the host.

## Cleanup

Keep the failed backup object as evidence until its output has been recorded. If you later remove it, delete only the exact drill backup after confirming its name:

```bash
velero backup get
velero backup delete "$DRILL_BACKUP" --confirm
```

Do not use a wildcard or delete a scheduled backup as part of cleanup.
