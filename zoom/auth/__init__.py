"""
    zoom.auth

    TODO: add scrypt support when introduced into passlib (v1.7)
"""

__all__ = ['validate_password', 'hash_password']

from contextlib import closing
from functools import lru_cache
import logging
from sqlite3 import Error as SQLiteError

from pymysql import MySQLError

from zoom.context import context as site_context

# passlib 1.7.x expects bcrypt.__about__.__version__, removed in bcrypt 4.1+.
# Keep a shim so authentication still works if a newer bcrypt is installed.
try:
    import bcrypt as _bcrypt
    if not hasattr(_bcrypt, '__about__'):
        class _About:  # pylint: disable=too-few-public-methods
            __version__ = getattr(_bcrypt, '__version__', '0')
        _bcrypt.__about__ = _About()
except ImportError:
    pass

from passlib.context import CryptContext


DEFAULT_BCRYPT_ROUNDS = 12
logger = logging.getLogger(__name__)


def get_password_policy(site=None):
    """Return the effective password hash cost and whether it was explicitly set."""
    if site is None:
        site = getattr(site_context, 'site', None)
    config = getattr(site, 'config', None)
    if config is None or not config.has_option('auth', 'password_hash_cost'):
        return DEFAULT_BCRYPT_ROUNDS, False

    setting = config.get('auth', 'password_hash_cost')
    message = '[auth] password_hash_cost must be an integer between 10 and 31'
    try:
        rounds = int(setting)
    except ValueError:
        raise ValueError(message) from None
    if not 10 <= rounds <= 31:
        raise ValueError(message)
    return rounds, True


def get_context(site=None):
    """Return the password hashing context for the site."""
    return _password_context(*get_password_policy(site))


@lru_cache(maxsize=23)
def _password_context(rounds, explicit_target):
    return CryptContext(
        schemes=[
            "bcrypt_sha256",
            "mysql41",
            "mysql323"
        ],

        default="bcrypt_sha256",

        deprecated=[
            "mysql41",
            "mysql323"
        ],

        bcrypt_sha256__default_rounds=rounds,
        bcrypt_sha256__min_rounds=rounds,
        bcrypt_sha256__max_rounds=rounds if explicit_target else None,
    )


def hash_password(password, *, site=None):
    """hash a password"""
    context = get_context(site)
    return context.hash(password)


def set_user_password(user, password):
    """Set and save a user's password."""
    user['password'] = hash_password(password)
    user.save()


def validate_password(password, stored_password_hash, *, site=None):
    """validate a password and return the best hash

    >>> hash = '$bcrypt-sha256$v=2,t=2b,r=14$v1UwNPTDgX5pEusaU5XKXe$y0C3DuzSGp/vuV5UYPrSqzT8HfjCqxS'
    >>> validate_password('admin', hash)
    (True, None)

    >>> validate_password('admin1', hash)
    (False, None)

    >>> valid, hash = validate_password('mypass', '6f8c114b58f2ce9e')
    >>> valid
    True
    >>> hash.startswith('$bcrypt')
    True
    >>> len(hash)
    83

    >>> new_hash = hash_password('adminpw')
    >>> validate_password('adminpw', new_hash)
    (True, None)

    Validates the supplied password to see if it matches the stored password
    based one of the accepted algorithms and also returns a hash based on the
    best algorithm that is currently supported.  This allows passwords stored
    with older algorithms to be accepted while providing the ability to
    contantly upgrade algorithms as they improve.
    """
    rounds, explicit_target = get_password_policy(site)
    context = _password_context(rounds, explicit_target)
    try:
        if explicit_target:
            return context.verify_and_update(password, stored_password_hash)
        valid = context.verify(password, stored_password_hash)
    except ValueError:
        return (False, None)
    if not valid:
        return (False, None)

    handler = context.handler('bcrypt_sha256')
    if (handler.identify(stored_password_hash)
            and handler.from_string(stored_password_hash).rounds > rounds):
        # Even a format upgrade must not lower the cost implicitly.
        return (True, None)

    return (True, context.hash(password) if context.needs_update(stored_password_hash) else None)


def authenticate_user(user, password, *, site=None):
    """Verify a user's password and persist any replacement hash."""
    stored_hash = user.password
    valid, replacement = validate_password(password, stored_hash, site=site)
    if valid and replacement is not None:
        store = user.get('__store')
        if store is not None and _replace_password_hash(
            store.db, user.user_id, stored_hash, replacement
        ):
            user['password'] = replacement
    return valid


def _replace_password_hash(db, user_id, stored_hash, replacement):
    """Save a replacement only if the verified hash has not changed."""
    # Compare bytes, not the database's text collation.
    command, params = db.translate(
        'update users set password=%s where id=%s and hex(password)=hex(%s)',
        replacement, user_id, stored_hash,
    )
    try:
        # The regular SQL debug log records parameter values.
        with closing(db.cursor()) as cursor:
            cursor.execute(command, params)
            return cursor.rowcount == 1
    except (SQLiteError, MySQLError):
        logger.warning('unable to refresh password hash for user %s', user_id)
        return False
