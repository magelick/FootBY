import pytest


@pytest.fixture(autouse=True)
def local_email_delivery(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
