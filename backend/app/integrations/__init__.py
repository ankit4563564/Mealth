"""Adapters for external providers (OCR, structured extraction, embeddings, LLMs).

Each capability is a typing.Protocol with configuration-selected implementations, so
providers and models can be replaced without touching business code (ADR-008).
The first adapters arrive in milestone M3.
"""
