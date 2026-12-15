# Troubleshooting

- **`401 Authentication required` on API calls**: Register an organization via the Login/Create Organization screen or `POST /api/v1/auth/register`, then pass `Authorization: Bearer <access_token>`.
- **`423 Account temporarily locked`**: 5 consecutive failed logins trigger a 15-minute lockout. Wait 15 minutes or complete a password reset flow.
- **`429 Rate limit exceeded`**: Default limit is `180` requests/minute per IP. Increase `SURAKSHA_RATE_LIMIT_PER_MIN` in `.env` if needed for load testing.
- **Port 8000 already in use**: Stop any existing `uvicorn` process (`lsof -i :8000`) or launch on another port (`uvicorn backend.main:app --port 8001`).
- **Cloud integration shows `unconfigured`**: Export the required provider environment variables documented in [Cloud Integration Guide](CLOUD_INTEGRATION.md) and restart the server.
