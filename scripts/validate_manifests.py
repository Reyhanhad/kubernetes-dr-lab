#!/usr/bin/env python3
"""Validate the safety and recovery contract of the lab manifests."""

from pathlib import Path
import sys

import yaml


ROOT = Path(__file__).resolve().parents[1]


def load_documents(path: str) -> list[dict]:
    with (ROOT / path).open(encoding="utf-8") as stream:
        documents = [doc for doc in yaml.safe_load_all(stream) if doc]
    if not all(isinstance(doc, dict) for doc in documents):
        raise ValueError(f"{path}: every YAML document must be an object")
    return documents


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def validate_lab() -> None:
    docs = load_documents("manifests/lab.yaml")
    by_kind_name = {(doc.get("kind"), doc.get("metadata", {}).get("name")): doc for doc in docs}
    require(("Namespace", "dr-lab") in by_kind_name, "lab manifest must define only the dr-lab namespace")
    require(len(docs) == 5, "lab manifest must contain Namespace, StorageClass, PV, PVC, and Pod")

    storage_class = by_kind_name.get(("StorageClass", "dr-lab-local"), {})
    require(storage_class.get("provisioner") == "kubernetes.io/no-provisioner", "local StorageClass must be static")
    require(storage_class.get("volumeBindingMode") == "WaitForFirstConsumer", "local StorageClass must wait for pod placement")

    pv = by_kind_name.get(("PersistentVolume", "recovery-data-local"), {})
    pv_spec = pv.get("spec", {})
    require(pv_spec.get("storageClassName") == "dr-lab-local", "PV must use dr-lab-local")
    require(pv_spec.get("local", {}).get("path") == "/var/local/kubernetes-dr-lab-data", "PV local path changed")
    require(pv_spec.get("persistentVolumeReclaimPolicy") == "Retain", "PV must retain data when its claim is removed")

    pvc = by_kind_name.get(("PersistentVolumeClaim", "recovery-data-local"), {})
    require(pvc.get("metadata", {}).get("namespace") == "dr-lab", "PVC must stay in dr-lab")
    require(pvc.get("spec", {}).get("volumeName") == "recovery-data-local", "PVC must bind the intended static PV")

    pod = by_kind_name.get(("Pod", "data-holder-local"), {})
    pod_spec = pod.get("spec", {})
    require(pod.get("metadata", {}).get("namespace") == "dr-lab", "pod must stay in dr-lab")
    require(pod.get("metadata", {}).get("annotations", {}).get("backup.velero.io/backup-volumes") == "data", "pod must opt in its data volume to Velero file backup")
    require(pod_spec.get("securityContext", {}).get("runAsNonRoot") is True, "pod must run as a non-root user")
    mounts = pod_spec.get("containers", [{}])[0].get("volumeMounts", [])
    require(any(mount.get("name") == "data" and mount.get("mountPath") == "/data" for mount in mounts), "pod must mount data at /data")
    volumes = pod_spec.get("volumes", [])
    require(any(volume.get("name") == "data" and volume.get("persistentVolumeClaim", {}).get("claimName") == "recovery-data-local" for volume in volumes), "pod must mount the recovery PVC")


def validate_schedule() -> None:
    docs = load_documents("manifests/schedule.yaml")
    require(len(docs) == 1, "schedule manifest must contain one resource")
    schedule = docs[0]
    require(schedule.get("apiVersion") == "velero.io/v1" and schedule.get("kind") == "Schedule", "expected a Velero v1 Schedule")
    require(schedule.get("metadata", {}).get("namespace") == "velero", "Schedule must be created in Velero's namespace")
    spec = schedule.get("spec", {})
    require(spec.get("schedule") == "CRON_TZ=Asia/Jakarta 0 2 * * *", "schedule must run daily at 02:00 Asia/Jakarta")
    require(spec.get("skipImmediately") is True, "new schedule must skip its first immediate run")
    template = spec.get("template", {})
    require(template.get("includedNamespaces") == ["dr-lab"], "scheduled backup must include only dr-lab")
    require(template.get("storageLocation") == "default", "scheduled backup must use the configured default storage location")
    require(template.get("ttl") == "168h", "scheduled backups must expire after seven days")
    require(spec.get("useOwnerReferencesInBackup") is False, "deleting the Schedule must not garbage-collect its backups")


def validate_failure_drill_storage() -> None:
    docs = load_documents("manifests/failure-drill-storage.yaml")
    require(len(docs) == 1, "failure drill manifest must contain one BackupStorageLocation")
    location = docs[0]
    require(location.get("apiVersion") == "velero.io/v1" and location.get("kind") == "BackupStorageLocation", "failure drill must define a Velero v1 BackupStorageLocation")
    require(location.get("metadata", {}).get("name") == "dr-lab-failure-drill", "failure drill location must have its dedicated name")
    require(location.get("metadata", {}).get("namespace") == "velero", "failure drill location must stay in the velero namespace")
    spec = location.get("spec", {})
    require(spec.get("default") is False, "failure drill location must never be the default")
    require(spec.get("objectStorage", {}).get("bucket") == "kubernetes-dr-lab", "failure drill must use the lab bucket name")
    config = spec.get("config", {})
    require(config.get("region") == "us-east-1", "failure drill region must match the lab location")
    require(config.get("s3ForcePathStyle") == "true", "failure drill must preserve path-style access")
    require(config.get("s3Url") == "http://127.0.0.1:1", "failure drill endpoint must be an isolated closed local port")


def main() -> int:
    try:
        validate_lab()
        validate_schedule()
        validate_failure_drill_storage()
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"Manifest validation failed: {error}", file=sys.stderr)
        return 1
    print("Manifest validation passed: local PV/PVC, workload, backup scope, schedule, retention, and isolated failure target are consistent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
