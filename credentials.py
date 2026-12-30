"""Local Windows current-user DPAPI vault. No application-managed encryption key."""
import base64, ctypes, json, os, tempfile, threading
from pathlib import Path

LOCK=threading.RLock()
FORMAT='windows-dpapi-v1'
def _dpapi(data, decrypt=False):
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_ubyte))]
    buf=(ctypes.c_ubyte*len(data)).from_buffer_copy(data)
    src=Blob(len(data),ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte)));out=Blob()
    lib=ctypes.WinDLL('crypt32',use_last_error=True)
    fn=lib.CryptUnprotectData if decrypt else lib.CryptProtectData
    fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    fn.restype=wintypes.BOOL
    free=ctypes.WinDLL('kernel32',use_last_error=True).LocalFree
    free.argtypes=[ctypes.c_void_p];free.restype=ctypes.c_void_p
    # UI_FORBIDDEN only: no machine-wide flag.
    try:
        if not fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(out)):
            raise ValueError('Windows credential protection failed. Reconnect under your original Windows account.')
        return ctypes.string_at(out.pbData,out.cbData)
    finally:
        ctypes.memset(buf,0,len(data))
        if out.pbData:
            ctypes.memset(out.pbData,0,out.cbData);free(out.pbData)

def private_write(path,data):
    path=Path(path)
    with LOCK:
        raw=json.dumps(data,ensure_ascii=False).encode()
        if os.name=='nt':
            raw=json.dumps({'format':FORMAT,'ciphertext':base64.b64encode(_dpapi(raw)).decode('ascii')}).encode()
        path.parent.mkdir(parents=True,exist_ok=True)
        if os.name!='nt':os.chmod(path.parent,0o700)
        fd,tmp=tempfile.mkstemp(prefix='.credential-',suffix='.tmp',dir=path.parent)
        try:
            with os.fdopen(fd,'wb') as f:f.write(raw)
            os.replace(tmp,path)
        finally:Path(tmp).unlink(missing_ok=True)

def private_read(path):
    path=Path(path)
    with LOCK:
        data=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data,dict):raise ValueError('Invalid credential file.')
        if data.get('format')==FORMAT:
            if os.name!='nt':raise ValueError('This credential belongs to a Windows account.')
            data=json.loads(_dpapi(base64.b64decode(data['ciphertext'],validate=True),True))
            if not isinstance(data,dict):raise ValueError('Invalid credential file.')
            return data
        # Upgrade an existing Preview 1–3 file before returning it on Windows.
        if os.name=='nt':private_write(path,data)
        return data
