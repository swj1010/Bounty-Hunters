"""
Extended tests for request-scoped dependency caching (issue #795).

Adds coverage for:
- Async dependencies with use_cache=True/False
- Cross-request cache isolation
- Request-level cache scoping
- Backward compatibility (default use_cache=True)
"""

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

app = FastAPI()

# ── Async dependency tests ──

async_counter = {"counter": 0}


async def async_dep_counter():
    async_counter["counter"] += 1
    return async_counter["counter"]


async def async_super_dep(count: int = Depends(async_dep_counter)):
    return count


@app.get("/async-counter/")
async def get_async_counter(count: int = Depends(async_dep_counter)):
    return {"counter": count}


@app.get("/async-sub-counter/")
async def get_async_sub_counter(
    subcount: int = Depends(async_super_dep),
    count: int = Depends(async_dep_counter),
):
    return {"counter": count, "subcounter": subcount}


@app.get("/async-sub-counter-no-cache/")
async def get_async_sub_counter_no_cache(
    subcount: int = Depends(async_super_dep),
    count: int = Depends(async_dep_counter, use_cache=False),
):
    return {"counter": count, "subcounter": subcount}


# ── Cross-request isolation tests ──

isolation_counter = {"counter": 0}


async def isolation_dep():
    isolation_counter["counter"] += 1
    return isolation_counter["counter"]


@app.get("/isolation/")
async def get_isolation(count: int = Depends(isolation_dep)):
    return {"counter": count}


# ── Mixed sync/async dependency tests ──

mixed_counter = {"counter": 0}


def sync_mixed_dep():
    mixed_counter["counter"] += 1
    return mixed_counter["counter"]


async def async_mixed_dep():
    mixed_counter["counter"] += 1
    return mixed_counter["counter"]


async def wrapper_dep(
    sync_val: int = Depends(sync_mixed_dep),
    async_val: int = Depends(async_mixed_dep),
):
    return {"sync": sync_val, "async": async_val}


@app.get("/mixed-cache/")
async def get_mixed_cache(
    result: dict = Depends(wrapper_dep),
    sync_again: int = Depends(sync_mixed_dep),
    async_again: int = Depends(async_mixed_dep),
):
    return {"result": result, "sync_again": sync_again, "async_again": async_again}


client = TestClient(app)


# ── Sync tests (unchanged from original) ──

sync_counter_holder = {"counter": 0}


async def dep_counter():
    sync_counter_holder["counter"] += 1
    return sync_counter_holder["counter"]


async def super_dep(count: int = Depends(dep_counter)):
    return count


@app.get("/counter/")
async def get_counter(count: int = Depends(dep_counter)):
    return {"counter": count}


@app.get("/sub-counter/")
async def get_sub_counter(
    subcount: int = Depends(super_dep), count: int = Depends(dep_counter)
):
    return {"counter": count, "subcounter": subcount}


@app.get("/sub-counter-no-cache/")
async def get_sub_counter_no_cache(
    subcount: int = Depends(super_dep),
    count: int = Depends(dep_counter, use_cache=False),
):
    return {"counter": count, "subcounter": subcount}


def test_sync_counter():
    sync_counter_holder["counter"] = 0
    response = client.get("/counter/")
    assert response.status_code == 200, response.text
    assert response.json() == {"counter": 1}


def test_sync_sub_counter():
    sync_counter_holder["counter"] = 0
    response = client.get("/sub-counter/")
    assert response.status_code == 200, response.text
    assert response.json() == {"counter": 1, "subcounter": 1}


def test_sync_sub_counter_no_cache():
    sync_counter_holder["counter"] = 0
    response = client.get("/sub-counter-no-cache/")
    assert response.status_code == 200, response.text
    assert response.json() == {"counter": 2, "subcounter": 1}


# ── Async dependency tests ──

def test_async_counter():
    async_counter["counter"] = 0
    response = client.get("/async-counter/")
    assert response.status_code == 200, response.text
    assert response.json() == {"counter": 1}
    response = client.get("/async-counter/")
    assert response.status_code == 200, response.text
    assert response.json() == {"counter": 2}


def test_async_sub_counter():
    async_counter["counter"] = 0
    response = client.get("/async-sub-counter/")
    assert response.status_code == 200, response.text
    assert response.json() == {"counter": 1, "subcounter": 1}
    response = client.get("/async-sub-counter/")
    assert response.status_code == 200, response.text
    assert response.json() == {"counter": 2, "subcounter": 2}


def test_async_sub_counter_no_cache():
    async_counter["counter"] = 0
    response = client.get("/async-sub-counter-no-cache/")
    assert response.status_code == 200, response.text
    assert response.json() == {"counter": 2, "subcounter": 1}
    response = client.get("/async-sub-counter-no-cache/")
    assert response.status_code == 200, response.text
    assert response.json() == {"counter": 4, "subcounter": 3}


# ── Cross-request cache isolation tests ──

def test_cross_request_isolation():
    """Verify the dependency cache does not leak between requests."""
    isolation_counter["counter"] = 0
    r1 = client.get("/isolation/")
    assert r1.status_code == 200
    assert r1.json() == {"counter": 1}

    r2 = client.get("/isolation/")
    assert r2.status_code == 200
    assert r2.json() == {"counter": 2}

    r3 = client.get("/isolation/")
    assert r3.status_code == 200
    assert r3.json() == {"counter": 3}


# ── Mixed sync/async dependency tests ──

def test_mixed_cache():
    """Verify both sync and async dependencies are cached within a request."""
    mixed_counter["counter"] = 0
    response = client.get("/mixed-cache/")
    assert response.status_code == 200, response.text
    data = response.json()
    # sync_mixed_dep called once, cached when called again
    assert data["sync_again"] == 1, f"Expected cached sync value 1, got {data}"
    # async_mixed_dep called once, cached when called again
    assert data["async_again"] == 2, f"Expected cached async value 2, got {data}"
    assert data["result"] == {"sync": 1, "async": 2}


# ── Default behavior (use_cache implicitly True) ──

@app.get("/default-cache/")
async def get_default_cache(
    first: int = Depends(async_dep_counter),
    second: int = Depends(async_dep_counter),
):
    return {"first": first, "second": second}


def test_default_use_cache_is_true():
    """Verify default use_cache=True behavior (backward compatibility)."""
    async_counter["counter"] = 0
    response = client.get("/default-cache/")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["first"] == data["second"], "Default use_cache should reuse dependency result"
    assert data["first"] == 1
    assert data["second"] == 1
