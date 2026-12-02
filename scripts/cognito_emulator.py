"""Provision the local Cognito pool and print its backend configuration."""

import os
from urllib.parse import urlsplit

import boto3

DEFAULT_ENDPOINT = "https://127.0.0.1:9297"
POOL_NAME = "personal-backend-service"
CLIENT_NAME = "bruno-e2e"


def _cognito():
    endpoint = os.getenv("AWS_ENDPOINT_URL", DEFAULT_ENDPOINT).rstrip("/")
    url = urlsplit(endpoint)
    if (
        url.hostname not in {"localhost", "127.0.0.1", "::1"}
        or url.scheme not in {"http", "https"}
        or url.username is not None
        or url.password is not None
        or url.path
        or url.query
        or url.fragment
    ):
        raise ValueError("AWS_ENDPOINT_URL must be a loopback emulator URL")
    return boto3.client(
        "cognito-idp",
        endpoint_url=endpoint,
        verify=os.getenv("AWS_CA_BUNDLE") or True,
        region_name=os.environ["AWS_DEFAULT_REGION"],
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )


def configure_pool(cognito) -> tuple[str, str]:
    pools = cognito.list_user_pools(MaxResults=60)["UserPools"]
    pool_id = next((pool["Id"] for pool in pools if pool["Name"] == POOL_NAME), None)
    if pool_id is None:
        pool_id = cognito.create_user_pool(PoolName=POOL_NAME)["UserPool"]["Id"]

    return pool_id, configure_client(cognito, pool_id, CLIENT_NAME)


def configure_client(cognito, pool_id: str, name: str) -> str:
    clients = cognito.list_user_pool_clients(UserPoolId=pool_id)["UserPoolClients"]
    for client in clients:
        if client["ClientName"] == name:
            return client["ClientId"]

    return cognito.create_user_pool_client(
        UserPoolId=pool_id,
        ClientName=name,
        GenerateSecret=False,
        EnableTokenRevocation=True,
        AccessTokenValidity=5,
        TokenValidityUnits={"AccessToken": "minutes"},
        ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
    )["UserPoolClient"]["ClientId"]


def main() -> None:
    cognito = _cognito()
    pool_id, client_id = configure_pool(cognito)
    issuer = f"{cognito.meta.endpoint_url}/{pool_id}"
    print(f"COGNITO_ISSUER={issuer}")
    print(f"COGNITO_JWKS_URL={issuer}/.well-known/jwks.json")
    print(f"COGNITO_CLIENT_ID={client_id}")


if __name__ == "__main__":
    main()
