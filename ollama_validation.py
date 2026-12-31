"""Run authenticated, synthetic test requests against a real, local Ollama daemon."""
import os
import test_public_release as base
from public_smem.public_server import configured_engine

if os.getenv("SMEM_LOCAL_BACKEND") != "ollama" and os.getenv("SMEM_LOCAL_MODEL_PROFILE") != "qwen-small":
    raise SystemExit("Select SMEM_LOCAL_BACKEND=ollama first")

process, engine = configured_engine()
if process is not None:
    import atexit
    from public_smem.local_model_runtime import stop_model
    atexit.register(stop_model, process)
assert engine is not None
fixture = base.PublicTests()
fixture.setUp()
try:
    app = base.create_app(fixture.issuer, fixture.resource, "review-client", fixture.store,
                          fixture.verifier, model_engine=engine)
    with base.TestClient(base.make_http_app(app), base_url="https://testserver") as client:
        fixture.client = client
        assert fixture.rpc("tools/list").status_code == 401
        fixture.ok("memory_remember", {"text": "The synthetic review project is called Orion.", "ns":"test"})
        probes = [
            ("Alice has two apples and buys three more. How many apples does she have?", False, "5"),
            ("Which is larger, 8 or 3? Answer briefly.", False, "8"),
            ("What is the name of the synthetic review project?", True, "Orion"),
            ("Ravi has 14 books and gives away 6. How many books remain?", False, "8"),
        ]
        failures = []
        for i, (query, use_memory, expected) in enumerate(probes):
            result = fixture.ok("brain_query", {"message":query + (" Reply only with the number." if not use_memory else " Reply only with the name."), "ns":"test", "include_memory":use_memory})
            assert result["provider"] == engine.provider_prefix + engine.model
            answer = result["reply"].strip().rstrip(".!")
            passed = answer.casefold() == expected.casefold()
            print("REAL_OLLAMA", i, result["provider"], repr(answer), "expected", expected, "PASS" if passed else "REVIEW", flush=True)
            if not passed:
                failures.append(i)
        if failures:
            raise SystemExit(f"Review required for cases {failures}")
finally:
    fixture.doCleanups()
