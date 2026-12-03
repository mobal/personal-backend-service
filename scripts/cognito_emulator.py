"""Provision local Cognito identities and the Compose-only signing fixture."""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import boto3
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from scripts.init_emulator import REGION, _client

DEFAULT_ENDPOINT = "https://127.0.0.1:9297"
POOL_NAME = "personal-backend-service"
CLIENT_NAME = "bruno-e2e"
SIGNING_KEY = Path("/tmp/blog-e2e-signing.pem")
KEY_ID = "bruno-e2e"
JWKS_BUCKET = "blog-e2e-jwks"
JWKS_OBJECT = "jwks.json"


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

    for group in ("posts-read", "posts-write"):
        try:
            cognito.create_group(UserPoolId=pool_id, GroupName=group)
        except cognito.exceptions.GroupExistsException:
            pass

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


def fixture_issuer(cognito, pool_id: str) -> str:
    return f"{cognito.meta.endpoint_url}/blog-e2e-issuer/{pool_id}"


def publish_test_jwks() -> str:
    # shortcut: Hosted Login and resource-bound tokens need a real Cognito smoke test.
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    fd = os.open(
        SIGNING_KEY, os.O_CREAT | os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(fd, "wb") as private_key:
        private_key.write(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )

    jwk = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwk.update(kid=KEY_ID, use="sig", alg="RS256")
    s3 = _client("s3")
    if not any(
        bucket["Name"] == JWKS_BUCKET for bucket in s3.list_buckets()["Buckets"]
    ):
        s3.create_bucket(
            Bucket=JWKS_BUCKET,
            CreateBucketConfiguration={"LocationConstraint": REGION},
        )
    s3.delete_public_access_block(Bucket=JWKS_BUCKET)
    s3.put_bucket_policy(
        Bucket=JWKS_BUCKET,
        Policy=json.dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Principal": "*",
                        "Action": "s3:GetObject",
                        "Resource": f"arn:aws:s3:::{JWKS_BUCKET}/{JWKS_OBJECT}",
                    },
                ],
            }
        ),
    )
    s3.put_object(
        Bucket=JWKS_BUCKET,
        Key=JWKS_OBJECT,
        Body=json.dumps({"keys": [jwk]}),
        ContentType="application/json",
    )
    return f"{s3.meta.endpoint_url}/{JWKS_BUCKET}/{JWKS_OBJECT}"


def main() -> None:
    cognito = _cognito()
    pool_id, client_id = configure_pool(cognito)
    print(f"COGNITO_ISSUER={fixture_issuer(cognito, pool_id)}")
    print(f"COGNITO_JWKS_URL={publish_test_jwks()}")
    print(f"COGNITO_CLIENT_ID={client_id}")


if __name__ == "__main__":
    main()
