# Cognito staging smoke test

The owner checked a manually obtained access token locally and confirmed that its `aud` matches the blog API. Keep the existing audience requirement. The token itself was kept local. For a full smoke test, check `iss`, `client_id`, `token_use=access`, `jti`, `iat` and `exp` as well, and record only pass or fail.

OAuth redirects stay disabled while there is no browser login client. Use the existing manual token flow and the post-editing app to exercise API operations. The browser-specific steps below apply if a browser client is registered later.

Run this procedure after approval for the specific AWS environment. Record the deployed pool, public client ID, artifact revisions, test time, HTTP statuses and correlation IDs. Keep credential entry in the managed login page. Exclude callback queries, tokens and credentials from captures.

1. Open a clean browser profile on the registered admin origin. Start sign-in and verify the Cognito domain, exact callback, code response, S256 challenge and resource parameter matching the API audience. Complete initial password setup and enroll TOTP. Confirm an incorrect code fails, then sign in with a valid code. Verify that callback parameters disappear from the address bar.
2. With the admin identity, create a temporary draft and attach a small file. Read the draft, its attachment metadata and the download redirect. Publish it and confirm the public blog can read it. Return it to draft and check that anonymous requests receive 404 for the draft, attachment and redirect. Check 403 for reads and mutations when a supplied bearer has the wrong audience or client. Record the request IDs.
3. Keep the admin page open through one access-token lifetime. Check an authorized operation after renewal. Log out, verify the managed logout return URL, and verify that the revoked refresh token can no longer renew. An offline API can still accept an existing access token until expiry. Verify denial after expiry. Repeat login after clearing the browser session.
4. Inspect the verified access claims locally and check denial with a missing or mismatched audience. Record only pass/fail.
5. Remove the test post through the admin UI. Check public RSS, archive and published article reads and inspect sanitized error rates. Rehearse restoring the previous backend and frontend versions with their matching configuration. Record the owner and result before production approval.

Docker checks exercise SDK sign-in and refresh, real RSA signatures, rejection of ID tokens, expired access tokens and tokens from the wrong app client, and CRUD. The Python suite checks audience binding. AWS Emulator 1.0.978 serves JWKS and OIDC discovery, but its advertised browser authorization endpoint returned 404 during local verification. The staging procedure covers browser authorization with PKCE, managed login, MFA, revocation and the deployed origin policy.
