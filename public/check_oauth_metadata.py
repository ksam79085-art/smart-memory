"""Credential-free metadata check for the Smart Brain hosted MCP beta.

This does not register an OAuth client, authorize a user, or call memory tools.
It checks only public discovery metadata and an unauthenticated challenge.
"""
import argparse
import json
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

DEFAULT_RESOURCE = "https://smart-memory-production.up.railway.app/mcp"
EXPECTED_SCOPES = {"memory:read", "memory:write", "memory:delete"}

def json_get(url):
    with urlopen(Request(url, headers={"Accept": "application/json"}), timeout=15) as response:
        return json.load(response)

def verify(resource):
    target = urlsplit(resource)
    if (target.scheme != "https" or not target.hostname or target.username or target.password
            or target.fragment or target.query or target.path != "/mcp"):
        raise ValueError("Expected a canonical HTTPS /mcp resource URL")
    public = f"{target.scheme}://{target.netloc}/.well-known/oauth-protected-resource/mcp"
    resource_meta = json_get(public)
    assert resource_meta["resource"] == resource, "Resource mismatch"
    assert EXPECTED_SCOPES.issubset(resource_meta["scopes_supported"]), "Missing memory scopes"
    assert "header" in resource_meta["bearer_methods_supported"], "Bearer header absent"
    issuer = resource_meta["authorization_servers"][0]
    assert urlsplit(issuer).scheme == "https", "Issuer is not HTTPS"
    request = Request(resource, data=b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}',
                      headers={"Accept": "application/json, text/event-stream",
                               "Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(request, timeout=15) as response:
            raise AssertionError(f"Unauthenticated request unexpectedly returned {response.status}")
    except HTTPError as error:
        assert error.code == 401, f"Expected auth challenge, got HTTP {error.code}"
        challenge = error.headers.get("WWW-Authenticate", "")
        assert challenge.startswith("Bearer ") and public in challenge, "Missing resource challenge"
    meta = json_get(issuer.rstrip("/") + "/.well-known/oauth-authorization-server")
    oidc = json_get(issuer.rstrip("/") + "/.well-known/openid-configuration")
    for item in (meta, oidc):
        assert item["issuer"] == issuer, "Issuer mismatch"
        assert "S256" in item.get("code_challenge_methods_supported", []), "PKCE S256 absent"
        assert "authorization_code" in item.get("grant_types_supported", []), "Authorization code absent"
        for endpoint in ("authorization_endpoint", "token_endpoint"):
            assert urlsplit(item[endpoint]).scheme == "https", f"{endpoint} not HTTPS"
    return {
        "discovery_and_unauthenticated_gate": "PASS",
        "resource": resource, "issuer": issuer,
        "scopes": sorted(resource_meta["scopes_supported"]),
        "authorization_code_pkce_s256_advertised": True,
        "issuer_identification_advertised": meta.get("authorization_response_iss_parameter_supported") is True,
        "dcr_advertised": bool(meta.get("registration_endpoint") or oidc.get("registration_endpoint")),
        "cimd_advertised": bool(meta.get("client_id_metadata_document_supported") or oidc.get("client_id_metadata_document_supported")),
        "public_client_enrollment": "NOT VERIFIED",
        "first_time_external_sign_in": "NOT VERIFIED",
    }

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resource", default=DEFAULT_RESOURCE)
    print(json.dumps(verify(parser.parse_args().resource), indent=2))
