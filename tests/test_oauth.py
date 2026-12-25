from urllib.parse import parse_qs, urlsplit

from mountain import OAuth2Client


def test_authorization_url_uses_root_domain_and_pkce() -> None:
    client = OAuth2Client("client_123", "secret", base_url="https://mountain.rustdactyl.tech")
    url, verifier = client.authorization_url(
        "https://example.com/callback", state="state-value-that-is-long-enough"
    )
    parsed = urlsplit(url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "mountain.rustdactyl.tech"
    assert parsed.path == "/oauth2/authorize"
    assert params["scope"] == ["identify"]
    assert params["code_challenge_method"] == ["S256"]
    assert len(verifier) >= 43
    assert len(params["code_challenge"][0]) == 43


def test_user_oauth_rejects_unsupported_scopes() -> None:
    client = OAuth2Client("client_123", "secret")
    try:
        client.authorization_url(
            "https://example.com/callback",
            state="state-value-that-is-long-enough",
            scopes=("identify", "messages:read"),
        )
    except ValueError as error:
        assert "identify" in str(error)
    else:
        raise AssertionError("unsupported scopes must be rejected")
