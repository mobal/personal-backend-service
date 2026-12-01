import base64
import io
import json
import os
import secrets
import uuid
from contextlib import ExitStack
from datetime import UTC, datetime
from random import randint
from typing import TYPE_CHECKING
from unittest.mock import patch

import boto3
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from faker import Faker
from jwt.algorithms import RSAAlgorithm
from moto import mock_aws

from app.jwt_bearer import get_jwks_client

if TYPE_CHECKING:
    from app.models.post import Attachment, Post
    from app.settings import Settings

# Integration modules import the application during collection.
os.environ.update(
    {
        "APP_NAME": "personal-backend-service",
        "ATTACHMENTS_BUCKET_NAME": "attachments",
        "AWS_ACCESS_KEY_ID": "access_key_id",
        "AWS_DEFAULT_REGION": "eu-central-1",
        "AWS_SECRET_ACCESS_KEY": "secret_access_key",
        "COGNITO_ISSUER": "https://issuer.example.test/pool",
        "COGNITO_JWKS_URL": "https://issuer.example.test/pool/.well-known/jwks.json",
        "COGNITO_CLIENT_ID": "test-client",
        "DEBUG": "true",
        "JWT_SECRET_SSM_PARAM_NAME": "/dev/secrets/secret",
        "POWERTOOLS_LOG_LEVEL": "DEBUG",
        "SSH_HOST": "localhost",
        "SSH_PASSWORD_SSM_PARAM_NAME": "/test/personal-backend-service/ssh/password",
        "SSH_USERNAME": "sam",
        "SSH_ROOT_PATH": "/root",
        "STAGE": "test",
    }
)


@pytest.fixture
def patch_object():
    with ExitStack() as patches:

        def replace(obj, name, *args, **kwargs):
            return patches.enter_context(patch.object(obj, name, *args, **kwargs))

        yield replace


@pytest.fixture
def patch_target():
    with ExitStack() as patches:

        def replace(target, *args, **kwargs):
            return patches.enter_context(patch(target, *args, **kwargs))

        yield replace


@pytest.fixture
def faker():
    generator = Faker()
    generator.seed_instance(0)
    return generator


@pytest.fixture(autouse=True)
def setup(monkeypatch, jwt_secret_ssm_param_value: str):
    with mock_aws():
        monkeypatch.setenv(
            "JWT_SECRET_SSM_PARAM_NAME", os.getenv("JWT_SECRET_SSM_PARAM_NAME")
        )
        ssm_client = boto3.client(
            "ssm",
            region_name=os.getenv("AWS_REGION_NAME"),
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        )
        ssm_client.put_parameter(
            Name=os.getenv("JWT_SECRET_SSM_PARAM_NAME"),
            Value=jwt_secret_ssm_param_value,
            Type="SecureString",
        )
        ssm_client.put_parameter(
            Name=os.getenv("SSH_PASSWORD_SSM_PARAM_NAME"),
            Value="test-only-ssh-password",
            Type="SecureString",
        )
        yield


@pytest.fixture
def settings() -> Settings:
    from app.settings import Settings

    return Settings()


@pytest.fixture
def attachment(test_data: bytes, aws_default_region: str) -> Attachment:
    from app.models.post import Attachment

    now = datetime.now(UTC)
    file_name = "lorem.txt"
    return Attachment(
        id=str(uuid.uuid4()),
        bucket="attachments",
        content_length=len(test_data),
        display_name=file_name,
        mime_type="plain/text",
        name=f"/{now.year}/{now.month}/{now.day}/post_with_attachment/{file_name}",
        region=aws_default_region,
    )


@pytest.fixture
def aws_default_region() -> str:
    return os.getenv("AWS_DEFAULT_REGION")


@pytest.fixture
def dynamodb_resource(aws_default_region: str):
    return boto3.Session().resource(
        "dynamodb",
        region_name=aws_default_region,
    )


@pytest.fixture
def initialize_posts_table(
    dynamodb_resource,
    posts: list[Post],
    post_with_attachment: Post,
    posts_table,
    settings: Settings,
):
    dynamodb_resource.create_table(
        AttributeDefinitions=[
            {
                "AttributeName": "id",
                "AttributeType": "S",
            },
            {
                "AttributeName": "post_path",
                "AttributeType": "S",
            },
            {
                "AttributeName": "title",
                "AttributeType": "S",
            },
            {
                "AttributeName": "created_at",
                "AttributeType": "S",
            },
        ],
        TableName=f"{settings.stage}-{settings.app_name}-posts",
        KeySchema=[
            {"AttributeName": "id", "KeyType": "HASH"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "PostPathIndex",
                "KeySchema": [
                    {
                        "AttributeName": "post_path",
                        "KeyType": "HASH",
                    },
                ],
                "Projection": {
                    "ProjectionType": "ALL",
                },
            },
            {
                "IndexName": "TitleIndex",
                "KeySchema": [
                    {
                        "AttributeName": "title",
                        "KeyType": "HASH",
                    },
                ],
                "Projection": {
                    "ProjectionType": "ALL",
                },
            },
            {
                "IndexName": "CreatedAtIndex",
                "KeySchema": [
                    {
                        "AttributeName": "created_at",
                        "KeyType": "HASH",
                    },
                ],
                "Projection": {
                    "ProjectionType": "ALL",
                },
            },
        ],
        ProvisionedThroughput={"ReadCapacityUnits": 1, "WriteCapacityUnits": 1},
    )
    posts.append(post_with_attachment)
    with posts_table.batch_writer() as batch:
        for post in posts:
            batch.put_item(Item=post.model_dump())


@pytest.fixture(scope="session")
def jwt_secret_ssm_param_value() -> str:
    return secrets.token_hex(32)


@pytest.fixture
def make_post(faker):
    from app.models.post import Post

    def make() -> Post:
        now = datetime.now(UTC)
        slug = faker.slug()
        return Post(
            id=str(uuid.uuid4()),
            author=faker.name(),
            content=faker.text(),
            post_path=f"{now.strftime('%Y/%m/%d')}/{slug}",
            created_at=now.isoformat(),
            deleted_at=None,
            published_at=now.isoformat(),
            slug=slug,
            tags=faker.words(randint(1, 6)),
            title=faker.sentence(),
            updated_at=None,
            meta={
                "category": faker.word(),
                "description": faker.sentence(),
                "language": "en",
                "keywords": faker.words(randint(1, 6)),
                "title": faker.word(),
            },
        )

    return make


@pytest.fixture
def post_with_attachment(attachment: Attachment, make_post) -> Post:
    post = make_post()
    post.attachments = [attachment]
    return post


@pytest.fixture
def posts(make_post) -> list[Post]:
    posts = []
    for _ in range(10):
        posts.append(make_post())
    return posts


@pytest.fixture
def posts_table(dynamodb_resource, settings: Settings):
    return dynamodb_resource.Table(f"{settings.stage}-{settings.app_name}-posts")


@pytest.fixture
def s3_resource(aws_default_region: str):
    return boto3.Session().resource(
        "s3",
        region_name=aws_default_region,
    )


@pytest.fixture
def test_data() -> bytes:
    return base64.b64encode(b"Lorem ipsum odor amet, consectetuer adipiscing elit.")


@pytest.fixture
def user_dict() -> dict[str, str | None]:
    return {
        "id": str(uuid.uuid4()),
        "email": "info@netcode.hu",
        "display_name": "root",
        "created_at": datetime.now(UTC).isoformat(),
        "deleted_at": None,
        "updated_at": None,
    }


@pytest.fixture(scope="session")
def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def signing_key(rsa_key, monkeypatch):
    jwk = RSAAlgorithm.to_jwk(rsa_key.public_key(), as_dict=True)
    data = json.dumps({"keys": [dict(jwk, kid="fixture", alg="RS256")]}).encode()

    def open_jwks(opener, request, timeout):
        assert request.full_url == os.environ["COGNITO_JWKS_URL"]
        return io.BytesIO(data)

    get_jwks_client.cache_clear()
    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_jwks)
    yield rsa_key
    get_jwks_client.cache_clear()
