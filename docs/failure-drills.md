# Backup failure drills

This drill proves that Velero reports an unavailable backup destination, then verifies that normal backups still work. It uses a dedicated test `BackupStorageLocation` pointed at a closed local port. It never stops or edits the default S3Mock endpoint.

## Before starting

Run from the repository root. The MicroK8s wrapper and Velero CLI are not assumed to be on `PATH`:

```bash
MICROK8S=/var/lib/snapd/snap/bin/microk8s
VELERO="$PWD/bin/velero"
export KUBECONFIG="$PWD/.secrets/kubeconfig"
```

Confirm the workload and its existing proof file are healthy, and that the default backup location is available:

```bash
"$MICROK8S" kubectl -n dr-lab get pod data-holder-local
"$MICROK8S" kubectl -n dr-lab exec data-holder-local -- cat /data/proof.txt
"$VELERO" backup-location get
```

Do not continue if the pod is not `1/1 Running`, the proof file cannot be read, or `default` is not `Available`. Do not delete the namespace, PVC, or PV.

## Drill: an unavailable backup destination

1. Apply the isolated test location:

   ```bash
   "$MICROK8S" kubectl apply -f manifests/failure-drill-storage.yaml
   "$VELERO" backup-location get
   ```

   The `dr-lab-failure-drill` location should become `Unavailable`. Its endpoint is `127.0.0.1:1` from inside the Velero pod, so it cannot reach S3Mock or another project.

2. Try a uniquely named backup using only that test location:

   ```bash
   DRILL_BACKUP="dr-lab-unavailable-store-$(date +%Y%m%d%H%M%S)"
   "$VELERO" backup create "$DRILL_BACKUP" \
     --include-namespaces dr-lab \
     --storage-location dr-lab-failure-drill \
     --wait
   ```

   Expected result: Velero rejects the request or the backup fails. Inspect what was recorded:

   ```bash
   "$VELERO" backup get
   "$MICROK8S" kubectl -n velero logs deploy/velero --since=10m
   ```

   The exact CLI error and backup phase may vary. A backup using this test location is not a recovery point.

3. Keep any failed test backup as evidence, remove the isolated test location, and confirm the default location is still healthy:

   ```bash
   "$MICROK8S" kubectl delete -f manifests/failure-drill-storage.yaml
   "$VELERO" backup-location get
   ```

   The default location should remain `Available` throughout. Do not delete a scheduled or successful backup during cleanup.

4. Prove the normal path still works with a fresh backup to `default`:

   ```bash
   RECOVERY_BACKUP="dr-lab-store-recovered-$(date +%Y%m%d%H%M%S)"
   "$VELERO" backup create "$RECOVERY_BACKUP" \
     --include-namespaces dr-lab \
     --storage-location default \
     --wait
   "$VELERO" backup describe "$RECOVERY_BACKUP" --details
   ```

   Expected result: the backup reaches `Completed`, and its pod-volume backup for `data-holder-local` also completes.

## What this drill demonstrates

- A deliberately unavailable destination is isolated from the default S3Mock endpoint.
- Velero reports or rejects a backup when its selected destination cannot be reached.
- A later backup to the healthy default location succeeds.
- This tests storage-destination failure handling. It does not simulate node loss or prove the local S3Mock survives loss of its host.
