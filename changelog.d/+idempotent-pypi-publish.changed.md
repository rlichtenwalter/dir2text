`make publish` is now idempotent: a retry skips files PyPI already holds byte for byte, and a changed file under a published version fails before any upload.
