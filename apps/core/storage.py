from django.contrib.staticfiles.storage import ManifestStaticFilesStorage


class ModuleManifestStaticFilesStorage(ManifestStaticFilesStorage):
    """Hashed filenames that also rewrite ES-module ``import``/``import()`` paths, so every JS
    module can be served with a long immutable cache and still update on deploy."""

    support_js_module_import_aggregation = True
