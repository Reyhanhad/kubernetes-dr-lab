# Kubernetes Backup and Disaster Recovery Lab

Hands-on lab for backing up and restoring Kubernetes resources and persistent data with Velero.

## Why this project

A running application is not enough if its cluster objects or persistent data disappear. This lab practices a complete recovery path: create known data, back it up outside the namespace, delete the workload, restore it, and verify the data.

## Lab boundaries

- Cluster: existing single-node MicroK8s.
- Backup controller: Velero.
- Backup destination: S3-compatible object storage, initially a local lab endpoint.
- Persistent volume data: Velero File System Backup using the node-agent and a static Kubernetes `local` PV. Kubernetes `hostPath` volumes are skipped by Velero pod-volume backup.
- Recovery exercise: delete only the lab namespace and restore it from a backup.

This proves recovery from accidental namespace/workload deletion. A local S3-compatible service on the same computer does not protect against loss of that computer; remote object storage can be a later extension.

## Recovery flow

```text
Kubernetes API objects + PVC files
              |
            Velero
              |
     S3-compatible bucket
              |
   delete lab namespace
              |
      restore with Velero
              |
 verify Pod, PVC, and saved data
```

## Planned milestones

1. Check MicroK8s and choose a reachable S3-compatible endpoint.
2. Install a pinned Velero CLI/server and configure its object-storage plugin.
3. Deploy the sample workload and write a recognizable record to its PVC.
4. Create and inspect a Velero backup.
5. Delete the lab namespace, restore from backup, and verify the record.
6. Schedule daily backups with an explicit retention period.
7. Document recovery time, failure cases, and the limits of this single-node lab.

## Current setup

- MicroK8s Kubernetes `v1.35.6` on node `kirkarch`.
- Velero CLI/server `v1.18.4`; this Velero minor is listed as tested on Kubernetes `v1.35.0`.
- AWS object storage plugin `v1.14.0` for the S3-compatible endpoint.
- S3Mock endpoint `http://192.168.1.48:9090`, bucket `kubernetes-dr-lab`.
- Velero node-agent uses `/var/lib/kubelet`, which is the host's symlink to the MicroK8s Snap kubelet directory.
- Velero BackupStorageLocation `default` is `Available`.
- Static local storage uses StorageClass `dr-lab-local` with `kubernetes.io/no-provisioner`; its PV is pinned to node `kirkarch` and host path `/var/local/kubernetes-dr-lab-data`.

The S3Mock access key and secret key are dummy lab credentials (`foo` / `bar`). The MicroK8s kubeconfig and Velero credential file live under ignored `.secrets/` with mode `600`; never commit those files.

## Recovery drill result

Backup `dr-lab-local-pv` completed with 0 errors and 0 warnings. Its Kopia Pod Volume Backup completed for `dr-lab/data-holder-local` (26 bytes). The `dr-lab` namespace was deleted and restored; the pod became Ready and `/data/proof.txt` returned `recovery-proof-2026-12-28`.

Velero reported one namespace warning because Kubernetes recreated `kube-root-ca.crt` automatically before Velero could restore the backed-up ConfigMap. The restored workload, PVC, and file data succeeded. This drill proves namespace recovery on the same node. It does not prove recovery after losing `kirkarch` or its local disk; the local S3Mock is also on the same computer.

## Failure drills

The manual [backup failure drills](docs/failure-drills.md) guide tests an isolated unavailable Velero storage location, then verifies a fresh backup through the default location. It does not stop S3Mock or delete the lab namespace or persistent volume.

The latest failure drill used backup `dr-lab-store-recovered-20270101221246`: the unavailable test location was rejected as `FailedValidation`, the default location remained `Available`, and the fresh backup completed with all six resources and a 26-byte Kopia Pod Volume Backup. Restoring that backup completed with 0 errors; the pod became Ready and `/data/proof.txt` contained `recovery-proof-2026-12-28`. Kubernetes had already recreated `kube-root-ca.crt`, so Velero reported one expected namespace warning and skipped the backed-up ConfigMap. The retained local PV needed its stale claim reference cleared before the restored PVC could bind; the runbook documents that conditional repair.

## Scheduled backups

`manifests/schedule.yaml` defines a daily 02:00 Asia/Jakarta backup of only `dr-lab`, with a seven-day TTL. `skipImmediately: true` prevents a backup from firing just because the schedule is first applied. The cluster and S3Mock must be running at schedule time; this local setup does not back up while the laptop is off. A schedule-derived backup completed after S3Mock was started, with its 26-byte Kopia volume backup. An earlier attempt failed because S3Mock was stopped during laptop startup; another completed while the restored pod was `Pending` and therefore omitted its volume. Always inspect scheduled backup details, including Pod Volume Backups, before treating one as a recovery point.

## CI validation

GitHub Actions runs on pushes and pull requests targeting `main`. It lints YAML and checks the manifest contract: local PV/PVC wiring, pod volume-backup annotation, backup namespace scope, schedule time, seven-day retention, and an isolated non-default failure target. The workflow needs no cluster credentials or repository secrets.

Changes to `main` must go through a pull request. The `Lint and validate manifests` check must pass and the branch must be up to date before merging.

## Sample workload

`manifests/lab.yaml` creates an isolated namespace, a static local PV/PVC, and a non-root pod that keeps the volume mounted. Before applying it, create `/var/local/kubernetes-dr-lab-data` on the MicroK8s node and set it writable by UID/GID `10001` (the pod's `fsGroup`). The data itself is created during the exercise so we can prove it survived restore.

## Safety

All destructive commands in this lab must target only the `dr-lab` namespace and explicitly named Velero backups. Do not use a cluster-wide delete for the recovery drill.
