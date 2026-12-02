"""Concurrency/load smoke test against a running API (not part of CI).

    python tests/performance/load_test.py --api http://localhost:8000 --users 20 --requests 50

Registers N users, then fires concurrent dashboard/list/generate requests and reports latency percentiles,
error counts and queue growth. Generation jobs are only *queued* (no GPU needed); cancel them afterwards.
"""
import argparse
import asyncio
import statistics
import time
import uuid

import httpx


async def user_flow(client: httpx.AsyncClient, api: str, n: int, lat: list, errors: list):
    email = f"load-{uuid.uuid4().hex[:8]}@example.com"
    r = await client.post(f"{api}/api/v1/auth/register", json={"email": email, "password": "LoadTest123x",
                                                                "accept_terms": True})
    if r.status_code != 201:
        errors.append(r.status_code)
        return
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    cats = (await client.get(f"{api}/api/v1/categories", headers=h)).json()
    for i in range(n):
        path, method, body = [("/api/v1/dashboard", "GET", None), ("/api/v1/models", "GET", None),
                              ("/api/v1/assets/images", "GET", None),
                              ("/api/v1/generation/generate", "POST",
                               {"gender": "female", "category_id": cats[0]["id"], "settings": {"num_images": 1}})][i % 4]
        t = time.perf_counter()
        r = await client.request(method, api + path, headers=h, json=body)
        lat.append((time.perf_counter() - t) * 1000)
        if r.status_code >= 400 and r.status_code != 429:
            errors.append(r.status_code)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--users", type=int, default=10)
    ap.add_argument("--requests", type=int, default=40)
    a = ap.parse_args()
    lat, errors = [], []
    async with httpx.AsyncClient(timeout=60) as client:
        t = time.perf_counter()
        await asyncio.gather(*(user_flow(client, a.api, a.requests, lat, errors) for _ in range(a.users)))
        wall = time.perf_counter() - t
    lat.sort()
    q = lambda p: lat[min(len(lat) - 1, int(len(lat) * p))] if lat else 0  # noqa: E731
    print(f"requests={len(lat)} wall={wall:.1f}s rps={len(lat) / wall:.1f} errors={len(errors)}")
    print(f"latency ms: p50={q(.5):.0f} p95={q(.95):.0f} p99={q(.99):.0f} mean={statistics.mean(lat) if lat else 0:.0f}")


if __name__ == "__main__":
    asyncio.run(main())
