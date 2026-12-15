# Recovery Runbook — SURAKSHA Enterprise v3.0

## Standard Recovery Workflow

1. **Detect & Correlate**: Review open incidents (`SEV-1` / `SEV-2`) and inspect active monitoring probes and AI root-cause candidates.
2. **Assess Blast Radius**: Open **Dependency Graph** (`/topology`) and click the failing node to inspect transitive downstream impact.
3. **Run Precondition Assessment**: In **Recovery Center** (`/recovery`), click **Assess Preconditions**. Verify:
   - Standby capacity is ready
   - Replication lag <= policy threshold (default 30s)
   - Verified backup exists within policy RPO window
   - Identity provider is healthy
4. **Approval-Gated Execution**: Obtain authorized approval (`org_admin`, `infra_admin`, or `sre_engineer`) and execute `failover`, `traffic_shift`, or `isolate` with an `idempotency_key`.
5. **Post-Recovery Verification**: Confirm `verification_status == "verified"` and service health restored before incident resolution.
6. **Rollback**: If regression occurs, execute `rollback` using the recorded `fencing_token` audit trail.

> **Important**: Never promise zero downtime or zero data loss. Validate RTO/RPO per workload.
