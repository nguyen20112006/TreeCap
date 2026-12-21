"""subprocess.run without reader threads.

On this Windows machine, once price.dll is loaded, every later thread start in
the Python process stalls for a long time (0.3 s to 20 s were seen). The
original call subprocess.run(..., capture_output=True, timeout=0.35) starts
reader threads, so a 5 ms enumeration was recorded as a timeout. Here stdin and
stdout are temporary files, which needs no thread. Programs, inputs, outputs
and time limits are unchanged.
"""
import subprocess, tempfile


def run(cmd, input=None, capture_output=True, text=True, check=True, timeout=None):
    with tempfile.TemporaryFile("w+") as fin, tempfile.TemporaryFile("w+") as fout:
        fin.write(input or "")
        fin.flush()
        fin.seek(0)
        p = subprocess.Popen(cmd, stdin=fin, stdout=fout, stderr=subprocess.DEVNULL)
        try:
            code = p.wait(timeout)
        except BaseException:
            p.kill()
            p.wait()
            raise
        fout.seek(0)
        out = fout.read()
    if check and code:
        raise subprocess.CalledProcessError(code, cmd, out)
    return subprocess.CompletedProcess(cmd, code, out, "")

def run_bytes(cmd, timeout):
    with tempfile.TemporaryFile() as fout:
        p = subprocess.Popen(cmd, stdout=fout, stderr=subprocess.STDOUT)
        try:
            code = p.wait(timeout)
        except BaseException:
            p.kill()
            p.wait()
            raise
        fout.seek(0)
        return subprocess.CompletedProcess(cmd, code, fout.read(), b"")