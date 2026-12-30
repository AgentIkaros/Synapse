"""Use the installed host copy. Never accept a kit location from an order or project data."""
from pathlib import Path
import subprocess,sys
ENTRY=None
if __name__=='__main__':
    if not ENTRY or not Path(ENTRY).is_file():
        raise SystemExit('未找到已核准的模板入口。仅向直属上级报告。')
    cmd=[sys.executable,'-I','-B','-X','utf8',ENTRY,'route',*sys.argv[1:]]
    if sys.platform=='win32':
        # route reads arguments and files only. Relay both streams to the original host.
        result=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        for stream,data in ((sys.stdout,result.stdout),(sys.stderr,result.stderr)):
            if data:
                stream.buffer.write(data)
                stream.flush()
        raise SystemExit(result.returncode)
    raise SystemExit(subprocess.call(cmd))
