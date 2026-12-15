"""Reproducible concurrent load & latency benchmark against a running SURAKSHA server."""

import argparse
import asyncio
import statistics
import time
import httpx


async def run_load_test(base_url: str, concurrency: int, total_requests: int) -> dict:
    latencies_ms: list[float] = []
    errors = 0
    sem = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as client:
        async def hit(idx: int):
            nonlocal errors
            async with sem:
                t0 = time.perf_counter()
                try:
                    resp = await client.get("/api/v1/health")
                    if resp.status_code != 200:
                        errors += 1
                except Exception:
                    errors += 1
                finally:
                    latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        t_start = time.perf_counter()
        await asyncio.gather(*(hit(i) for i in range(total_requests)))
        elapsed = time.perf_counter() - t_start

    latencies_ms.sort()
    p50 = statistics.median(latencies_ms)
    p95 = latencies_ms[min(len(latencies_ms) - 1, int(len(latencies_ms) * 0.95))]
    p99 = latencies_ms[min(len(latencies_ms) - 1, int(len(latencies_ms) * 0.99))]
    return {
        "total_requests": total_requests,
        "concurrency": concurrency,
        "duration_sec": round(elapsed, 3),
        "rps": round(total_requests / max(0.001, elapsed), 2),
        "errors": errors,
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "p99_ms": round(p99, 2),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--requests", type=int, default=200)
    args = parser.parse_args()
    print(asyncio.run(run_load_test(args.url, args.concurrency, args.requests)))
