"""
Tests for JWT token generation and validation.
"""
import time
import pytest

from app.auth.jwt import create_access_token, create_refresh_token, decode_token, TokenData
from app.config import settings


class TestCreateAndDecodeTokens:
    def test_create_access_token(self):
        token = create_access_token({"sub": "user-123", "email": "a@b.com"})
        assert isinstance(token, str)
        assert len(token.split(".")) == 3  # JWT has 3 parts

    def test_decode_access_token(self):
        token = create_access_token({"sub": "user-456", "email": "x@y.com"})
        data: TokenData = decode_token(token)
        assert data.sub == "user-456"
        assert data.email == "x@y.com"
        assert data.token_type == "access"

    def test_create_refresh_token(self):
        token = create_refresh_token({"sub": "user-789"})
        data = decode_token(token)
        assert data.token_type == "refresh"

    def test_invalid_token_raises(self):
        with pytest.raises(Exception):
            decode_token("not.a.valid.token")

    def test_wrong_signature_raises(self):
        token = create_access_token({"sub": "user-abc"})
        # Tamper with the token payload
        parts = token.split(".")
        tampered = parts[0] + "." + "TAMPERED" + "." + parts[2]
        with pytest.raises(Exception):
            decode_token(tampered)

    def test_token_contains_expiry(self):
        import base64
        import json

        token = create_access_token({"sub": "user-exp"})
        # Decode payload without verification to inspect claims
        payload_b64 = token.split(".")[1]
        # Add padding
        payload_b64 += "=" * (4 - len(payload_b64) % 4)
        payload = json.loads(base64.b64decode(payload_b64))
        assert "exp" in payload
        assert payload["exp"] > time.time()

    def test_refresh_token_longer_than_access(self):
        """Refresh tokens should have a later expiry than access tokens."""
        import base64
        import json

        def get_exp(token: str) -> int:
            part = token.split(".")[1]
            part += "=" * (4 - len(part) % 4)
            return json.loads(base64.b64decode(part))["exp"]

        access = create_access_token({"sub": "user-cmp"})
        refresh = create_refresh_token({"sub": "user-cmp"})
        assert get_exp(refresh) > get_exp(access)
