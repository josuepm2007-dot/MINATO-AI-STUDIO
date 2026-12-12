import difflib


class ChangePreview:

    @staticmethod
    def generate(original, modified, filename="archivo"):
        return list(difflib.unified_diff(
            original.splitlines(keepends=True),
            modified.splitlines(keepends=True),
            fromfile=f"original/{filename}",
            tofile=f"modificado/{filename}",
            lineterm=""
        ))

    @staticmethod
    def has_changes(original, modified):
        return original != modified
