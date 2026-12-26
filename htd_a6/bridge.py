"""Synchronous hook for a trusted backend. The existing Office owns locking, QA and persistence."""
import sqlite3
from . import A6Office

def draft_or_local(*, job, task, public_data, approved_public=False, local, office=None):
    """job must be the stable 32-character UUID hex from this task's checkpoint.
    local() is the existing no-cloud path. It may return any local draft value.
    The caller must check status and persist the draft for approval, never auto-publish.
    """
    if approved_public is not True:
        result={"status":"LOCAL","reason":"NOT_PUBLIC"}
    else:
        try:
            adapter=office if office is not None else A6Office()
            result=adapter.draft(job,task,public_data,approved_public=approved_public)
        except (OSError,sqlite3.Error,KeyError):
            result={"status":"LOCAL","reason":"LEDGER_ERROR"}
    if result["status"]=="LOCAL":
        return {"status":"REVIEW","provider":"local","reason":result["reason"],"content":local()}
    if result["status"]=="HOLD":
        return result
    return dict(result,provider="a6api")
