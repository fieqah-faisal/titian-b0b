"""Offline test suite for the Titian backend.

Checks here run with the ``Fake_Extractor`` and no credentials; idempotency and
atomicity checks additionally run against the Firestore emulator when
``FIRESTORE_EMULATOR_HOST`` is set.
"""
