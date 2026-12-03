"""Restrict the Cognito access token to the blog scopes its user may request."""

import os
from typing import Any


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    if event.get("version") != "2":
        raise ValueError("Expected Cognito pre-token-generation event version 2")

    audience = os.environ["COGNITO_RESOURCE_AUDIENCE"]
    request = event["request"]
    configuration = request.get("groupConfiguration")
    groups = (
        configuration.get("groupsToOverride")
        if isinstance(configuration, dict)
        else None
    )

    allowed = set()
    if isinstance(groups, list) and all(isinstance(group, str) for group in groups):
        if "posts-write" in groups:
            allowed = {"posts:read", "posts:write"}
        elif "posts-read" in groups:
            allowed = {"posts:read"}

    event["response"] = {
        "claimsAndScopeOverrideDetails": {
            "accessTokenGeneration": {
                "scopesToSuppress": [
                    f"{audience}/{name}"
                    for name in ("posts:read", "posts:write")
                    if name not in allowed
                ],
            },
        },
    }
    return event
