# Known Limitations — SURAKSHA Enterprise v3.0

1. **Cloud Adapters Require Live Free-Tier / Sandbox Verification**: AWS (`boto3` EC2/RDS MultiAZ/EKS) and Azure (`StorageManagementClient` LRS/GRS + `ResourceManagementClient`) sync paths have been verified locally using mocked SDK test doubles. Live discovery and live cloud failover have **not** yet been tested against a real AWS, Azure, GCP, or Kubernetes account.
2. **Local Simulation Boundary**: The pre-seeded demo services and chaos experiments operate on local simulated state (`is_simulated=True`) and are labeled `SIMULATED` in the UI/API. Live HTTP/TCP/DNS/DB probes and Docker inspection are labeled `LIVE PROBE`.
3. **External OIDC IdP Integration**: OIDC configuration, signed state anti-replay, and JWKS ID-token verification (`email_verified=true`) are verified locally with test doubles; end-to-end authentication with a live Entra ID or Okta tenant has not yet been executed.
4. **Browser E2E Testing**: Frontend component & integration logic is tested with Vitest (`npm test`), and the backend API + database + migrations are tested with Pytest, but automated headless browser E2E tests (Playwright) are not yet included.
5. **AI & Risk Calibration**: Risk weights are engineering heuristics and `IsolationForest` benchmarks run against a 50-sample synthetic fault dataset; live workload calibration is required before production reliance.
6. **Compliance Claims**: Technical controls support auditability, but do not constitute ISO 27001, SOC 2, or RBI certification without an independent third-party assessment.
