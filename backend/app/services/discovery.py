"""Infrastructure discovery engine for local Docker and read-only multi-cloud adapters."""

import importlib
import importlib.util
import json
import os
import re
import subprocess

from sqlalchemy.orm import Session

from backend.app.db.base import utc_now
from backend.app.db.models import CloudIntegration, Service
from backend.app.services.audit import write_audit

CLOUD_ADAPTER_SPECS = {
    "aws": {
        "sdk_module": "boto3",
        "required_env": ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"],
        "iam_permissions": [
            "ec2:DescribeInstances",
            "rds:DescribeDBInstances",
            "s3:ListAllMyBuckets",
            "cloudwatch:GetMetricData",
            "route53:ListHostedZones",
            "eks:ListClusters",
        ],
    },
    "azure": {
        "sdk_module": "azure.mgmt.resource",
        "required_env": ["AZURE_SUBSCRIPTION_ID", "AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET"],
        "iam_permissions": ["Reader role on target subscription", "Monitoring Reader"],
    },
    "gcp": {
        "sdk_module": "google.cloud.compute_v1",
        "required_env": ["GOOGLE_APPLICATION_CREDENTIALS", "GCP_PROJECT_ID"],
        "iam_permissions": ["roles/viewer", "roles/monitoring.viewer", "roles/cloudsql.viewer"],
    },
    "kubernetes": {
        "sdk_module": "kubernetes",
        "required_env": ["KUBECONFIG"],
        "iam_permissions": ["get/list on nodes, pods, deployments, services (read-only ClusterRole)"],
    },
}


def inspect_cloud_adapter(provider: str) -> dict:
    """Inspect real SDK availability and credential readiness without inventing resources."""
    spec = CLOUD_ADAPTER_SPECS.get(provider)
    if not spec:
        return {"provider": provider, "sdk_installed": False, "credentials_present": False, "status": "unsupported"}

    sdk_installed = importlib.util.find_spec(spec["sdk_module"].split(".")[0]) is not None
    missing_env = [var for var in spec["required_env"] if not os.getenv(var)]
    credentials_present = len(missing_env) == 0

    if not credentials_present:
        status = "unconfigured"
        message = f"Missing credentials ({', '.join(missing_env)}). No live resources discovered."
    elif not sdk_installed:
        status = "sdk_missing"
        message = f"Credentials present, but optional SDK '{spec['sdk_module']}' is not installed."
    else:
        status = "ready_for_read_only_sync"
        message = "Read-only adapter credentials and SDK detected."

    return {
        "provider": provider,
        "sdk_installed": sdk_installed,
        "credentials_present": credentials_present,
        "missing_env": missing_env,
        "required_permissions": spec["iam_permissions"],
        "status": status,
        "message": message,
    }


def _safe_slug(prefix: str, raw: str) -> str:
    clean = re.sub(r"[^a-z0-9-]+", "-", raw.lower()).strip("-")
    base = f"{prefix}-{clean}" if clean else prefix
    return base[:60]


def _upsert_discovered_service(
    db: Session,
    *,
    org_id: str,
    slug: str,
    name: str,
    provider: str,
    kind: str,
    region: str,
    status: str,
    metadata: dict,
) -> Service:
    now = utc_now()
    clean_slug = slug[:60]
    svc = db.query(Service).filter(Service.organization_id == org_id, Service.slug == clean_slug).first()
    if not svc:
        svc = Service(
            organization_id=org_id,
            slug=clean_slug,
            name=name[:120],
            provider=provider,
            kind=kind,
            environment="production",
            region=region[:60],
            owner_team=f"{provider}-discovered",
            criticality="high" if kind in ("database", "cluster") else "medium",
            status=status,
            is_simulated=False,
            probe_type="none",
            latency_ms=5.0 if status == "healthy" else None,
            metadata_json=json.dumps(metadata),
        )
        db.add(svc)
    else:
        svc.status = status
        svc.is_simulated = False
        svc.metadata_json = json.dumps(metadata)
        svc.updated_at = now
    return svc


def _sync_aws_resources(db: Session, org_id: str) -> list[dict]:
    """Read-only AWS EC2, RDS, and EKS resource discovery using boto3."""
    boto3 = importlib.import_module("boto3")
    region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "us-east-1"
    discovered: list[dict] = []

    ec2 = boto3.client("ec2", region_name=region)
    for resv in ec2.describe_instances().get("Reservations", []):
        for inst in resv.get("Instances", []):
            iid = inst["InstanceId"]
            state = inst.get("State", {}).get("Name", "unknown")
            tags = {t["Key"]: t["Value"] for t in inst.get("Tags", [])}
            name = tags.get("Name") or iid
            status = "healthy" if state == "running" else "down"
            _upsert_discovered_service(
                db,
                org_id=org_id,
                slug=f"aws-ec2-{iid.lower()}",
                name=f"AWS EC2: {name}",
                provider="aws",
                kind="compute",
                region=region,
                status=status,
                metadata={"instance_id": iid, "instance_type": inst.get("InstanceType"), "state": state},
            )
            discovered.append({"slug": f"aws-ec2-{iid.lower()}", "kind": "ec2", "state": state})

    rds = boto3.client("rds", region_name=region)
    for db_inst in rds.describe_db_instances().get("DBInstances", []):
        db_id = db_inst["DBInstanceIdentifier"]
        db_status = db_inst.get("DBInstanceStatus", "unknown")
        multi_az = bool(db_inst.get("MultiAZ", False))
        status = "healthy" if db_status == "available" else "degraded"
        _upsert_discovered_service(
            db,
            org_id=org_id,
            slug=f"aws-rds-{db_id.lower()}",
            name=f"AWS RDS: {db_id}",
            provider="aws",
            kind="database",
            region=region,
            status=status,
            metadata={"engine": db_inst.get("Engine"), "status": db_status, "multi_az": multi_az},
        )
        discovered.append({"slug": f"aws-rds-{db_id.lower()}", "kind": "rds", "state": db_status, "multi_az": multi_az})

    eks = boto3.client("eks", region_name=region)
    for cluster_name in eks.list_clusters().get("clusters", []):
        cluster_status = "ACTIVE"
        try:
            desc = eks.describe_cluster(name=cluster_name).get("cluster", {})
            cluster_status = desc.get("status", "ACTIVE")
        except Exception:
            pass
        svc_status = "healthy" if cluster_status == "ACTIVE" else "degraded"
        slug = _safe_slug("aws-eks", cluster_name)
        _upsert_discovered_service(
            db,
            org_id=org_id,
            slug=slug,
            name=f"AWS EKS: {cluster_name}",
            provider="aws",
            kind="cluster",
            region=region,
            status=svc_status,
            metadata={"cluster": cluster_name, "eks_status": cluster_status},
        )
        discovered.append({"slug": slug, "kind": "eks", "state": cluster_status})

    return discovered


def _sync_kubernetes_resources(db: Session, org_id: str) -> list[dict]:
    """Read-only Kubernetes Deployment discovery using official kubernetes client."""
    k8s = importlib.import_module("kubernetes")
    k8s.config.load_kube_config(config_file=os.getenv("KUBECONFIG"))
    apps = k8s.client.AppsV1Api()
    discovered: list[dict] = []
    for dep in apps.list_deployment_for_all_namespaces().items:
        ns = dep.metadata.namespace
        name = dep.metadata.name
        ready = dep.status.ready_replicas or 0
        desired = dep.spec.replicas or 0
        status = "healthy" if ready >= desired and desired > 0 else ("degraded" if ready > 0 else "down")
        slug = f"k8s-{ns}-{name}".lower().replace("_", "-")
        _upsert_discovered_service(
            db,
            org_id=org_id,
            slug=slug,
            name=f"K8s {ns}/{name}",
            provider="kubernetes",
            kind="deployment",
            region="k8s-cluster",
            status=status,
            metadata={"namespace": ns, "ready": ready, "desired": desired},
        )
        discovered.append({"slug": slug, "kind": "deployment", "ready": ready, "desired": desired})
    return discovered


def _sync_azure_resources(db: Session, org_id: str) -> list[dict]:
    """Read-only Azure Resource, Storage SKU redundancy, and Resource Health discovery."""
    az_id = importlib.import_module("azure.identity")
    az_res = importlib.import_module("azure.mgmt.resource")
    sub_id = os.environ["AZURE_SUBSCRIPTION_ID"]
    cred = az_id.DefaultAzureCredential()
    client = az_res.ResourceManagementClient(cred, sub_id)
    discovered: list[dict] = []

    # Optional deep storage redundancy inspection (LRS vs ZRS/GRS)
    storage_skus: dict[str, str] = {}
    if importlib.util.find_spec("azure.mgmt.storage") is not None:
        try:
            az_stor = importlib.import_module("azure.mgmt.storage")
            sc = az_stor.StorageManagementClient(cred, sub_id)
            for acct in sc.storage_accounts.list():
                sku_name = getattr(getattr(acct, "sku", None), "name", "unknown")
                storage_skus[acct.name] = str(sku_name)
        except Exception:
            pass

    for res in client.resources.list():
        slug = _safe_slug("az", res.name)
        res_kind = res.type.split("/")[-1].lower()
        prov_state = getattr(res, "provisioning_state", None) or "Succeeded"
        svc_status = "healthy" if str(prov_state).lower() in ("succeeded", "running", "active") else "degraded"
        meta: dict = {"azure_id": res.id, "type": res.type, "provisioning_state": prov_state}
        if res.name in storage_skus:
            sku = storage_skus[res.name]
            meta["storage_sku"] = sku
            meta["single_region_lrs_risk"] = "LRS" in sku.upper()
        _upsert_discovered_service(
            db,
            org_id=org_id,
            slug=slug,
            name=f"Azure: {res.name}",
            provider="azure",
            kind=res_kind,
            region=res.location or "azure",
            status=svc_status,
            metadata=meta,
        )
        discovered.append({"slug": slug, "type": res.type, **({"storage_sku": storage_skus[res.name]} if res.name in storage_skus else {})})
    return discovered


def _sync_gcp_resources(db: Session, org_id: str) -> list[dict]:
    """Read-only GCP Compute Engine instance discovery using google-cloud-compute."""
    g_compute = importlib.import_module("google.cloud.compute_v1")
    project_id = os.environ["GCP_PROJECT_ID"]
    client = g_compute.InstancesClient()
    discovered: list[dict] = []
    for zone, resp in client.aggregated_list(project=project_id):
        for inst in getattr(resp, "instances", []) or []:
            status = "healthy" if inst.status == "RUNNING" else "down"
            slug = f"gcp-{inst.name}".lower().replace("_", "-")
            _upsert_discovered_service(
                db,
                org_id=org_id,
                slug=slug,
                name=f"GCP GCE: {inst.name}",
                provider="gcp",
                kind="compute",
                region=zone.replace("zones/", ""),
                status=status,
                metadata={"status": inst.status},
            )
            discovered.append({"slug": slug, "state": inst.status})
    return discovered


def discover_local_docker(db: Session, *, org_id: str, actor: str) -> dict:
    """Discover actually running local Docker containers via Docker CLI without fabricating entries."""
    now = utc_now()
    integration = (
        db.query(CloudIntegration)
        .filter(CloudIntegration.organization_id == org_id, CloudIntegration.provider == "local-docker")
        .first()
    )

    try:
        proc = subprocess.run(
            ["docker", "ps", "-a", "--format", "{{json .}}"],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
    except Exception as exc:
        if integration:
            integration.status = "unavailable"
            integration.last_error = str(exc)
            integration.last_sync_at = now
        return {"provider": "local-docker", "status": "unavailable", "discovered": [], "error": str(exc)}

    if proc.returncode != 0:
        err = proc.stderr.strip() or "Docker daemon unreachable"
        if integration:
            integration.status = "unavailable"
            integration.last_error = err
            integration.last_sync_at = now
        return {"provider": "local-docker", "status": "unavailable", "discovered": [], "error": err}

    discovered = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        cname = item.get("Names", "container").split(",")[0]
        slug = _safe_slug("docker", cname)
        is_up = str(item.get("State", "")).lower() == "running" or "Up" in item.get("Status", "")
        _upsert_discovered_service(
            db,
            org_id=org_id,
            slug=slug,
            name=f"Container: {cname}",
            provider="local-docker",
            kind="container",
            region="localhost",
            status="healthy" if is_up else "down",
            metadata={"image": item.get("Image"), "ports": item.get("Ports"), "container_id": item.get("ID")},
        )
        discovered.append({"slug": slug, "name": cname, "image": item.get("Image"), "state": item.get("Status")})

    if integration:
        integration.status = "connected"
        integration.last_error = None
        integration.last_sync_at = now

    write_audit(
        db,
        organization_id=org_id,
        actor=actor,
        action="discovery.local_docker_completed",
        resource_type="cloud_integration",
        resource_id=integration.id if integration else None,
        details={"discovered_count": len(discovered)},
    )
    return {"provider": "local-docker", "status": "connected", "discovered": discovered}


def run_provider_discovery(db: Session, *, org_id: str, provider: str, actor: str) -> dict:
    """Execute discovery for local Docker or real read-only cloud adapters when configured."""
    if provider == "local-docker":
        return discover_local_docker(db, org_id=org_id, actor=actor)

    inspection = inspect_cloud_adapter(provider)
    integration = (
        db.query(CloudIntegration)
        .filter(CloudIntegration.organization_id == org_id, CloudIntegration.provider == provider)
        .first()
    )

    if inspection["status"] != "ready_for_read_only_sync":
        if integration:
            integration.status = inspection["status"]
            integration.last_sync_at = utc_now()
            integration.last_error = inspection["message"]
        write_audit(
            db,
            organization_id=org_id,
            actor=actor,
            action="discovery.provider_inspected",
            resource_type="cloud_integration",
            resource_id=integration.id if integration else None,
            details={"provider": provider, "status": inspection["status"]},
        )
        return inspection

    sync_fn_map = {
        "aws": _sync_aws_resources,
        "kubernetes": _sync_kubernetes_resources,
        "azure": _sync_azure_resources,
        "gcp": _sync_gcp_resources,
    }
    try:
        discovered = sync_fn_map[provider](db, org_id)
        if integration:
            integration.status = "connected"
            integration.last_error = None
            integration.last_sync_at = utc_now()
        write_audit(
            db,
            organization_id=org_id,
            actor=actor,
            action="discovery.cloud_sync_completed",
            resource_type="cloud_integration",
            resource_id=integration.id if integration else None,
            details={"provider": provider, "discovered_count": len(discovered)},
        )
        return {**inspection, "status": "connected", "discovered": discovered}
    except Exception as exc:
        if integration:
            integration.status = "error"
            integration.last_error = str(exc)
            integration.last_sync_at = utc_now()
        return {**inspection, "status": "error", "discovered": [], "error": str(exc)}
