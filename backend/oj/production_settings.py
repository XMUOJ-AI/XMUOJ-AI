from utils.shortcuts import get_env

# Bounded WSGI and worker thread counts in the compact stack make reuse predictable.
# Preserve the existing connection lifecycle for installations that do not opt in.
db_connection_age = int(get_env("OJ_DB_CONN_MAX_AGE", "0"))
if not 0 <= db_connection_age <= 300:
    raise ValueError("OJ_DB_CONN_MAX_AGE must be between 0 and 300 seconds")

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql_psycopg2',
        'HOST': get_env("POSTGRES_HOST", "oj-postgres"),
        'PORT': get_env("POSTGRES_PORT", "5432"),
        'NAME': get_env("POSTGRES_DB"),
        'USER': get_env("POSTGRES_USER"),
        'PASSWORD': get_env("POSTGRES_PASSWORD"),
        'CONN_MAX_AGE': db_connection_age,
        'CONN_HEALTH_CHECKS': db_connection_age > 0
    }
}

REDIS_CONF = {
    "host": get_env("REDIS_HOST", "oj-redis"),
    "port": get_env("REDIS_PORT", "6379")
}

DEBUG = False

ALLOWED_HOSTS = ['*']

DATA_DIR = "/data"
