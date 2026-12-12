try:
    import keyring as _system_keyring
except ImportError:
    _system_keyring = None

SERVICE_NAME = "minato-ai-studio"


class SecretStore:
    def __init__(self, service_name=SERVICE_NAME, backend=None):
        self.service_name = service_name
        self._backend = backend

    def _keyring(self):
        if self._backend is not None:
            return self._backend
        if _system_keyring is None:
            return None
        try:
            kr = _system_keyring.get_keyring()
        except Exception:
            return None
        mod = getattr(type(kr), "__module__", "")
        name = getattr(type(kr), "__name__", "")
        if "fail" in mod.lower() or "null" in name.lower():
            return None
        return _system_keyring

    def is_available(self):
        return self._keyring() is not None

    def get_api_key(self, provider_name, fallback=""):
        kr = self._keyring()
        if kr is not None and provider_name:
            try:
                value = kr.get_password(self.service_name, provider_name)
                if value:
                    return str(value)
            except Exception:
                pass
        return str(fallback or "")

    def set_api_key(self, provider_name, api_key):
        kr = self._keyring()
        if kr is None or not provider_name:
            return False
        try:
            if not api_key:
                self.delete_api_key(provider_name)
                return True
            kr.set_password(self.service_name, provider_name, api_key)
            return True
        except Exception:
            return False

    def delete_api_key(self, provider_name):
        kr = self._keyring()
        if kr is None or not provider_name:
            return False
        try:
            kr.delete_password(self.service_name, provider_name)
            return True
        except Exception:
            return False
