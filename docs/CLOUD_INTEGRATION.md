# Cloud Integration Guide

SURAKSHA follows a strict **no-hallucination discovery policy**: it never claims a cloud provider is connected or invents resources without valid credentials.

## Supported Discovery & Integration Adapters

| Provider | Detection Mechanism | Least-Privilege Permissions Required |
|---|---|---|
| **Local Docker** | `docker ps` CLI against local Docker daemon | Local Docker socket access |
| **AWS (Read-Only)** | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` + `boto3` | `ec2:DescribeInstances`, `rds:DescribeDBInstances`, `s3:ListAllMyBuckets`, `cloudwatch:GetMetricData`, `route53:ListHostedZones`, `eks:ListClusters` |
| **Microsoft Azure** | `AZURE_SUBSCRIPTION_ID`, `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` + `azure-mgmt-resource` | Subscription `Reader` + `Monitoring Reader` |
| **Google Cloud** | `GOOGLE_APPLICATION_CREDENTIALS`, `GCP_PROJECT_ID` + `google-cloud-compute` | `roles/viewer`, `roles/monitoring.viewer`, `roles/cloudsql.viewer` |
| **Kubernetes** | `KUBECONFIG` + `kubernetes` Python client | Read-only `ClusterRole` (`get`, `list` on nodes, pods, deployments, services) |

Live multi-cloud failover orchestration must be independently tested against real cloud sandbox accounts before enabling automated execution.

## Direct Organization Connection Options

1. **1-Click Live Endpoint Onboarding (`POST /api/v1/onboarding/connect-endpoint`)**: Register any live HTTP URL, TCP `host:port`, or DNS domain. The background monitoring scheduler automatically executes probes at the configured `interval_seconds`.
2. **External Alert Webhook Receiver (`POST /api/v1/ingest/alert`)**: Forward alerts from Prometheus Alertmanager, Grafana, Datadog, or CI pipelines using an organization-scoped `X-API-Key: srk_...`.
3. **Read-Only Cloud Resource Sync (`POST /api/v1/discovery/run`)**: When credentials and official SDKs (`boto3`, `kubernetes`, `azure-mgmt-resource`, `google-cloud-compute`) are present, SURAKSHA performs read-only resource discovery (AWS EC2/RDS/EKS, K8s Deployments, Azure Resources, GCP Compute instances). Without credentials, adapters report `unconfigured` without fabricating data.
