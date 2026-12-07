from .settings import *  # noqa: F401,F403

# FALLBACK FOR TESTS ONLY. The running system always uses PostgreSQL on Supabase.
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

# Faster password hashing so the tests run quickly
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']