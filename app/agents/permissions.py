class AgentPermissions:

    def __init__(self, read=True, write=False, execute=False):
        self.permissions = {
            "read": read,
            "write": write,
            "execute": execute
        }

    def check(self, permission):
        if permission not in self.permissions:
            raise ValueError(f"Permiso desconocido: {permission}")

        if not self.permissions[permission]:
            raise PermissionError(
                f"Permiso denegado: {permission}"
            )

        return True

    def grant(self, permission):
        if permission not in self.permissions:
            raise ValueError(f"Permiso desconocido: {permission}")

        self.permissions[permission] = True

    def revoke(self, permission):
        if permission not in self.permissions:
            raise ValueError(f"Permiso desconocido: {permission}")

        self.permissions[permission] = False
