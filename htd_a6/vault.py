"""Windows Credential Manager. Credentials are scoped to the current OS user."""
import ctypes as c
import os
import re
from ctypes import wintypes as w

SLOTS = tuple(f"A6-{i:02d}" for i in range(1,11))

def check_key(key):
    if not isinstance(key, str) or not re.fullmatch(r"sk-[a-zA-Z0-9._~-]{12,256}",key):
        raise ValueError("INVALID_KEY_FORMAT")
    return key

def target(slot):
    if slot not in SLOTS:
        raise ValueError("INVALID_SLOT")
    return "HTDOffice/A6Free/" + slot

class Credential(c.Structure):
    _fields_ = [("Flags", w.DWORD), ("Type", w.DWORD),
                ("TargetName", w.LPWSTR), ("Comment", w.LPWSTR),
                ("LastWritten", w.FILETIME), ("CredentialBlobSize", w.DWORD),
                ("CredentialBlob", c.c_void_p), ("Persist", w.DWORD),
                ("AttributeCount", w.DWORD), ("Attributes", c.c_void_p),
                ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR)]

PCred = c.POINTER(Credential)

def _win():
    if os.name != "nt":
        raise OSError("WINDOWS_REQUIRED")
    lib = c.WinDLL("Advapi32", use_last_error=True)
    lib.CredReadW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,c.POINTER(PCred)]
    lib.CredReadW.restype=w.BOOL
    lib.CredWriteW.argtypes=[PCred,w.DWORD]
    lib.CredWriteW.restype=w.BOOL
    lib.CredDeleteW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD]
    lib.CredDeleteW.restype=w.BOOL
    lib.CredFree.argtypes=[c.c_void_p]
    lib.CredFree.restype=None
    return lib

def read(slot):
    lib=_win()
    ptr=PCred()
    if not lib.CredReadW(target(slot),1,0,c.byref(ptr)):
        if c.get_last_error()==1168:
            return None
        raise OSError("VAULT_READ_FAILED")
    try:
        info=ptr.contents
        if not 0 < info.CredentialBlobSize <= 512 or not info.CredentialBlob:
            raise ValueError("BAD_KEY_SIZE")
        return check_key(c.string_at(info.CredentialBlob,info.CredentialBlobSize).decode("ascii"))
    finally:
        lib.CredFree(ptr)

def save(slot,key):
    lib=_win()
    blob=c.create_string_buffer(check_key(key).encode("ascii"))
    cred=Credential()
    cred.Type=1  # CRED_TYPE_GENERIC
    cred.Persist=2  # CRED_PERSIST_LOCAL_MACHINE, current user, not roaming
    cred.TargetName=target(slot)
    cred.UserName=slot
    cred.CredentialBlobSize=len(key)
    cred.CredentialBlob=c.addressof(blob)
    try:
        if not lib.CredWriteW(c.byref(cred),0):
            raise OSError("VAULT_WRITE_FAILED")
    finally:
        c.memset(c.addressof(blob),0,c.sizeof(blob))

def forget(slot):
    lib=_win()
    if not lib.CredDeleteW(target(slot),1,0) and c.get_last_error()!=1168:
        raise OSError("VAULT_DELETE_FAILED")
