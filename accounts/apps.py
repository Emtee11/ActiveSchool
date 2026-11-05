from django.apps import AppConfig

class AccountsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'

    def ready(self):
        # Imported for its side effect: it registers the signal receivers that
        # create a profile whenever a user is created.
        import accounts.signals  # noqa: F401
