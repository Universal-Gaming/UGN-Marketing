import os, pathlib, re, shutil, subprocess, tempfile, time, urllib.request, json, tarfile
root=pathlib.Path(__file__).resolve().parents[1]
archive=root/'dist/UGN-Marketing-Preview-26-Linux-x64.tar.gz'
with tempfile.TemporaryDirectory(prefix='UGN Linux test ') as tmp:
    for ix in (1,2):
        dest=pathlib.Path(tmp)/str(ix); dest.mkdir()
        with tarfile.open(archive) as t: t.extractall(dest,filter='data')
        installed=dest/'UGN-Marketing-Preview-26-Linux-x64'
        assert not (installed/'data').exists()
        log=dest/'startup.log'
        with log.open('w') as out:
            p=subprocess.Popen([str(installed/'UGN-Marketing'),'--no-browser'],stdout=out,stderr=out)
            try:
                for _ in range(100):
                    text=log.read_text()
                    match=re.search(r'http://127\.0\.0\.1:(\d+)',text)
                    if p.poll() is not None: raise RuntimeError(text)
                    if match and (installed/'data/setup-code.txt').exists():
                        try:
                            with urllib.request.urlopen(f'http://127.0.0.1:{match[1]}/api/state',timeout=2) as r:
                                assert json.load(r)['setup']
                            break
                        except OSError: pass
                    time.sleep(.25)
                else: raise RuntimeError(log.read_text())
                assert (installed/'data/studio.db').is_file()
                with urllib.request.urlopen(f'http://127.0.0.1:{match[1]}/') as r: assert b'UGN Marketing' in r.read()
            finally:
                p.terminate()
                try:p.wait(10)
                except subprocess.TimeoutExpired:p.kill();p.wait()
    assert (pathlib.Path(tmp)/'1/UGN-Marketing-Preview-26-Linux-x64/data/setup-code.txt').read_text() != (pathlib.Path(tmp)/'2/UGN-Marketing-Preview-26-Linux-x64/data/setup-code.txt').read_text()
print('Linux portable: two isolated fresh installs started successfully')
