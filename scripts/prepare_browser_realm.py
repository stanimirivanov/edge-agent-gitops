"""Generate private settings for the pinned backend's synthetic realm."""

import json
import runpy
import secrets
import sys
from pathlib import Path


def main(backend: Path, scratch: Path) -> None:
    source = runpy.run_path(str(backend / "scripts/gateway_keycloak/fixture.py"))
    seed = json.loads((scratch / "outcome.json").read_bytes())
    origin = "https://browser-proof.test:8443"
    issuer = f"https://keycloak-proof.test:9443/realms/{source['REALM']}"
    fixture = {
        "redirect_uri": origin + "/browser/v1/session/callback",
        "login_secret": secrets.token_hex(24),
        "introspection_secret": secrets.token_hex(24),
        "username": "gateway-fixture",
        "password": secrets.token_hex(24),
    }
    postgres_password = secrets.token_hex(24)
    postgres = f"postgresql://edgeagent:{postgres_password}@127.0.0.1:5432/edgeagent"
    settings = {
        "ISSUER": issuer,
        "INTROSPECTION_URL": issuer + "/protocol/openid-connect/token/introspect",
        "API_AUDIENCE": source["API"],
        "LOGIN_CLIENT_ID": source["LOGIN"],
        "INTROSPECTION_CLIENT_ID": source["API"],
        "LOGIN_CLIENT_SECRET": fixture["login_secret"],
        "INTROSPECTION_CLIENT_SECRET": fixture["introspection_secret"],
        "SUBJECTS": json.dumps([source["SUBJECT"]]),
        "RESEARCH_SCHEMA": seed["researchSchema"],
        "MARKET_DATA_ROOT": seed["marketRoot"],
        "RESEARCH_DATABASE_URL": postgres,
        "MARKET_DATA_DATABASE_URL": postgres,
    }
    env = {f"EDGEAGENT_GATEWAY_BROWSER_{key}": value for key, value in settings.items()}
    env.update(
        POSTGRES_PASSWORD=postgres_password,
        EDGEAGENT_POSTGRES_URL=postgres,
        EDGEAGENT_PROJECTOR_SCHEMA=seed["projectorSchema"],
    )
    (scratch / "settings.env").write_text("".join(f"{key}={value}\n" for key, value in env.items()))
    (scratch / "realm.json").write_text(json.dumps(source["make_realm"](fixture, 45)))
    (scratch / "browser.json").write_text(
        json.dumps(
            {
                "origin": origin,
                "issuer": issuer,
                "outcome": seed["outcome"],
                "username": fixture["username"],
                "password": fixture["password"],
                "certificate": str(scratch / "tls.crt"),
            }
        )
    )


if __name__ == "__main__":
    main(*(Path(argument) for argument in sys.argv[1:]))
