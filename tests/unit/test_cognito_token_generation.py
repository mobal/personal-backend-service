import pytest

from app.cognito_token_generation import handler

AUDIENCE = "https://test-personal-backend-service"
READ = f"{AUDIENCE}/posts:read"
WRITE = f"{AUDIENCE}/posts:write"


@pytest.mark.parametrize(
    "source", ["TokenGeneration_HostedAuth", "TokenGeneration_RefreshTokens"]
)
@pytest.mark.parametrize(
    ("groups", "expected"),
    [
        (["posts-read"], [WRITE]),
        (["posts-write"], []),
        (["posts-read", "posts-write"], []),
        (["unrelated"], [READ, WRITE]),
        ([], [READ, WRITE]),
        (None, [READ, WRITE]),
        ("posts-write", [READ, WRITE]),
        (["posts-write", None], [READ, WRITE]),
    ],
)
def test_scope_entitlements_use_cognito_groups_on_sign_in_and_refresh(
    monkeypatch, source, groups, expected
):
    monkeypatch.setenv("COGNITO_RESOURCE_AUDIENCE", AUDIENCE)
    event = {
        "version": "2",
        "triggerSource": source,
        "request": {
            "scopes": ["openid", "email", "profile", READ, WRITE],
            "groupConfiguration": {"groupsToOverride": groups},
            "clientMetadata": {"groupsToOverride": ["posts-write"], "scope": WRITE},
        },
        "response": {},
    }
    access = handler(event, None)["response"]["claimsAndScopeOverrideDetails"][
        "accessTokenGeneration"
    ]
    assert access == {"scopesToSuppress": expected}


def test_missing_group_configuration_grants_no_blog_scopes(monkeypatch):
    monkeypatch.setenv("COGNITO_RESOURCE_AUDIENCE", AUDIENCE)
    event = {"version": "2", "request": {}, "response": {}}
    response = handler(event, None)["response"]["claimsAndScopeOverrideDetails"]
    assert response["accessTokenGeneration"]["scopesToSuppress"] == [READ, WRITE]


def test_wrong_trigger_version_fails_closed():
    with pytest.raises(ValueError, match="version 2"):
        handler({"version": "1"}, None)
