"""Provision the local Cognito pool and print its backend configuration."""

import os

import boto3

ENDPOINT = "https://127.0.0.1:9297"
POOL_NAME = "personal-backend-service"
CLIENT_NAME = "bruno"
ADMIN_GROUP = "blog-admin"


def _cognito():
    return boto3.client(
        "cognito-idp",
        endpoint_url=ENDPOINT,
        verify=os.environ["AWS_CA_BUNDLE"],
        region_name=os.environ["AWS_DEFAULT_REGION"],
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )


def configure_pool(cognito) -> tuple[str, str]:
    pools = cognito.list_user_pools(MaxResults=60)["UserPools"]
    pool_id = next((pool["Id"] for pool in pools if pool["Name"] == POOL_NAME), None)
    if pool_id is None:
        pool_id = cognito.create_user_pool(PoolName=POOL_NAME)["UserPool"]["Id"]

    clients = cognito.list_user_pool_clients(UserPoolId=pool_id)["UserPoolClients"]
    client_id = next(
        (
            client["ClientId"]
            for client in clients
            if client["ClientName"] == CLIENT_NAME
        ),
        None,
    )
    if client_id is None:
        client_id = cognito.create_user_pool_client(
            UserPoolId=pool_id,
            ClientName=CLIENT_NAME,
            GenerateSecret=False,
            ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
        )["UserPoolClient"]["ClientId"]

    group_names = {
        group["GroupName"]
        for group in cognito.list_groups(UserPoolId=pool_id)["Groups"]
    }
    if ADMIN_GROUP not in group_names:
        cognito.create_group(UserPoolId=pool_id, GroupName=ADMIN_GROUP)

    return pool_id, client_id


def main() -> None:
    pool_id, client_id = configure_pool(_cognito())
    issuer = f"{ENDPOINT}/{pool_id}"
    print(f"COGNITO_ISSUER={issuer}")
    print(f"COGNITO_JWKS_URL={issuer}/.well-known/jwks.json")
    print(f"COGNITO_CLIENT_ID={client_id}")
    print(f"COGNITO_ADMIN_GROUP={ADMIN_GROUP}")


if __name__ == "__main__":
    main()
