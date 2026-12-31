"""Retain legacy research handlers without importing Chroma/models into CH05."""
from fastapi import HTTPException


class DisabledLegacyStudio:
    def __getattr__(self, name):
        raise HTTPException(503, detail="Legacy Research Studio chưa được bật trong runtime CH05.")


rag_engine = DisabledLegacyStudio()


def scope_to_categories(scope):
    raise HTTPException(503, detail="Legacy Research Studio chưa được bật trong runtime CH05.")
