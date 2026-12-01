"""Password hashing policy and migration tests."""

from types import SimpleNamespace

import pytest
from passlib.hash import bcrypt_sha256, mysql323

import zoom
from zoom.auth import hash_password, validate_password
from zoom.config import Config
from zoom.database import setup_test
from zoom.users import Users


PASSWORD = 'a synthetic password'
# The historical cost-14 example from the validate_password doctest.
COST_14_HASH = (
    '$bcrypt-sha256$v=2,t=2b,r=14$v1UwNPTDgX5pEusaU5XKXe$'
    'y0C3DuzSGp/vuV5UYPrSqzT8HfjCqxS'
)


@pytest.fixture
def make_site(tmp_path):
    def make_site(name, settings=''):
        path = tmp_path / name
        path.mkdir()
        (path / 'site.ini').write_text('[auth]\n' + settings)
        return SimpleNamespace(config=Config(str(path), 'site.ini'), guest='guest')

    return make_site


@pytest.fixture
def users():
    db = setup_test('memory')
    try:
        yield Users(db)
    finally:
        db.close()


def rounds(hashed):
    return bcrypt_sha256.from_string(hashed).rounds


def test_configured_cost_is_per_site(make_site, monkeypatch):
    default = make_site('default-cost')
    override = make_site('override', 'password_hash_cost = 10')
    monkeypatch.setattr(zoom.system, 'site', default)
    assert rounds(hash_password(PASSWORD)) == 12
    assert rounds(hash_password(PASSWORD, site=override)) == 10
    assert rounds(hash_password(PASSWORD)) == 12


@pytest.mark.parametrize('cost', [9, 32, 'invalid'])
def test_invalid_cost(make_site, cost):
    site = make_site('invalid', f'password_hash_cost = {cost}')
    with pytest.raises(ValueError, match='password_hash_cost'):
        hash_password(PASSWORD, site=site)


def test_legacy_hash_upgrades_only_after_success(users, make_site):
    site = make_site('legacy', 'password_hash_cost = 10')
    old = mysql323.hash(PASSWORD)
    users.db('update users set password=%s where id=1', old)
    admin = users.get(1)
    assert admin.authenticate('wrong password', site=site) is False
    assert users.get(1).password == old

    assert admin.authenticate(PASSWORD, site=site) is True
    updated = users.get(1).password
    assert rounds(updated) == 10
    assert admin.password == updated
    assert admin.authenticate(PASSWORD, site=site) is True
    assert users.get(1).password == updated


def test_lower_cost_bcrypt_hash_is_upgraded(make_site):
    site = make_site('upgrade', 'password_hash_cost = 11')
    old = bcrypt_sha256.using(rounds=10).hash(PASSWORD)
    valid, replacement = validate_password(PASSWORD, old, site=site)
    assert valid is True
    assert rounds(replacement) == 11


def test_older_bcrypt_format_migrates_to_default_cost(make_site):
    site = make_site('default-format-migration')
    old = bcrypt_sha256.using(version=1, rounds=13).hash(PASSWORD)
    valid, replacement = validate_password(PASSWORD, old, site=site)
    assert valid is True
    assert rounds(replacement) == 12


def test_explicit_target_downgrades_other_costs(make_site):
    site = make_site('downgrade', 'password_hash_cost = 10')
    old = bcrypt_sha256.using(rounds=11).hash(PASSWORD)
    valid, replacement = validate_password(PASSWORD, old, site=site)
    assert valid is True
    assert rounds(replacement) == 10


@pytest.mark.parametrize('settings, expected_cost', [
    ('', 12),
    ('password_hash_cost = 14', 14),
])
def test_cost_14_login_migration(users, make_site, monkeypatch, settings, expected_cost):
    site = make_site('login', settings)
    users.db('update users set password=%s where id=1', COST_14_HASH)
    admin = users.get(1)
    monkeypatch.setattr(type(admin), 'initialize', lambda self, request: None)
    request = SimpleNamespace(site=site, user=admin, session=SimpleNamespace())

    assert admin.login(request, 'admin') is True
    assert request.session.username == 'admin'
    updated = users.get(1).password
    assert rounds(updated) == expected_cost
    if expected_cost == 14:
        assert updated == COST_14_HASH


def test_rehash_does_not_overwrite_concurrent_reset(users, make_site):
    site = make_site('race', 'password_hash_cost = 10')
    old = mysql323.hash(PASSWORD)
    reset_hash = hash_password('a new synthetic password', site=site)
    users.db('update users set password=%s where id=1', old)
    admin = users.get(1)

    # Simulate a password reset after this request loaded the user.
    users.db('update users set password=%s where id=1', reset_hash)
    assert admin.authenticate(PASSWORD, site=site) is True
    assert users.get(1).password == reset_hash


def test_hash_migration_does_not_log_sql_parameters(users, make_site):
    site = make_site('debug', 'password_hash_cost = 10')
    old = mysql323.hash(PASSWORD)
    users.db('update users set password=%s where id=1', old)
    admin = users.get(1)
    users.db.debug = True
    assert admin.authenticate(PASSWORD, site=site) is True
    assert users.db.log == []
