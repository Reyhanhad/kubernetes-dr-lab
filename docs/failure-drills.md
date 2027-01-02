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

## Restore from the successful backup

This is a separate recovery exercise. It deletes only the `dr-lab` namespace, then restores it from the successful backup created above. The PV has a `Retain` reclaim policy, so its host data remains on the node.

1. Delete the lab namespace and start a restore with the exact successful backup name:

   ```bash
   RESTORE_NAME="dr-lab-restore-$(date +%Y%m%d%H%M%S)"
   "$MICROK8S" kubectl delete namespace dr-lab --wait=true
   "$VELERO" restore create "$RESTORE_NAME" \
     --from-backup "$RECOVERY_BACKUP" \
     --wait
   ```

   If the CLI wait takes a long time, `Ctrl+C` only stops waiting in the terminal; it does not cancel the restore. Check progress with `"$VELERO" restore get`.

2. Check the PVC and PV. If the PVC is `Pending` and the retained PV is `Released` with a stale `claimRef` to `dr-lab/recovery-data-local`, remove only that old claim reference so Kubernetes can bind the restored PVC:

   ```bash
   "$MICROK8S" kubectl patch pv recovery-data-local \
     --type=json \
     -p='[{"op":"remove","path":"/spec/claimRef"}]'
   "$MICROK8S" kubectl -n dr-lab wait \
     --for=jsonpath='{.status.phase}'=Bound pvc/recovery-data-local \
     --timeout=60s
   ```

   Do not run the patch if the PV is already `Bound` or does not have the stale claim reference. This does not delete the PV or the local files.

3. Verify the restore, pod readiness, and file contents:

   ```bash
   "$VELERO" restore get
   "$MICROK8S" kubectl -n dr-lab wait \
     --for=condition=Ready pod/data-holder-local \
     --timeout=60s
   "$MICROK8S" kubectl -n dr-lab exec data-holder-local -- cat /data/proof.txt
   ```

   Expected result: the restore is `Completed`, the pod is Ready, and the file contains `recovery-proof-2026-12-28`. Kubernetes may recreate `kube-root-ca.crt` when the namespace is created; Velero can report one warning and skip the older backed-up ConfigMap while restoring all lab resources and data.

## What this drill demonstrates

- A deliberately unavailable destination is isolated from the default S3Mock endpoint.
- Velero reports or rejects a backup when its selected destination cannot be reached.
- A later backup to the healthy default location succeeds.
- A successful backup restores the lab pod and its PVC data.
- This tests storage-destination failure handling. It does not simulate node loss or prove the local S3Mock survives loss of its host.

## Local startup and backup readiness

- Start the local `stock-api-s3mock` Docker container before MicroK8s/Velero after a laptop boot. Confirm `default` is `Available` with `"$VELERO" backup-location get` before relying on the schedule. A scheduled backup attempted while the endpoint is stopped can fail with `connect: connection refused` and leave no backup contents in object storage.
- The schedule is daily at 02:00 WIB, but it cannot run while the laptop is off. After bringing services up, a manual backup from the schedule template can verify the current configuration: `"$VELERO" backup create --from-schedule dr-lab-daily --wait`.
- A backup can be `Completed` while still omitting a pod volume if the pod was `Pending`. Inspect `"$VELERO" backup describe BACKUP_NAME --details`; the Pod Volume Backups section must show `Completed` for `dr-lab/data-holder-local` before treating it as a full data recovery point.
- After restoring and later restarting the node, the restored pod can remain in `Init:0/1` because its Velero `restore-wait` init container is still looking for a temporary completion marker. If the matching PodVolumeRestore is already `Completed`, delete only `data-holder-local` and reapply `manifests/lab.yaml`; do not delete the PVC or PV. Then confirm the pod is Ready and `/data/proof.txt` is readable.
