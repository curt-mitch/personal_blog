from app.access_log import hash_ip


def test_hash_is_deterministic():
    assert hash_ip("203.0.113.7", "secret") == hash_ip("203.0.113.7", "secret")


def test_hash_differs_by_ip_and_by_secret():
    assert hash_ip("203.0.113.7", "secret") != hash_ip("203.0.113.8", "secret")
    assert hash_ip("203.0.113.7", "secret") != hash_ip("203.0.113.7", "other-secret")


def test_hash_does_not_leak_raw_ip():
    token = hash_ip("203.0.113.7", "secret")
    assert "203.0.113.7" not in token
    assert len(token) == 12
    assert all(c in "0123456789abcdef" for c in token)
