import argparse
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import paths
from .application.settings import AppSettings


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in {'fsck', 'backup', 'restore'}:
        from .maintenance import main as maintenance_main
        return maintenance_main(argv)
    parser=argparse.ArgumentParser(description='Local story workshop')
    parser.add_argument('--data-dir',type=Path,default=Path.cwd()/'data')
    parser.add_argument('--env-file',type=Path,default=Path.cwd()/'.env')
    # The checkout port differs from the installed app's preferred 8765, so both run side by side (#233).
    parser.add_argument('--port',type=int,default=8760)
    parser.add_argument('--open-browser',action='store_true')
    args=parser.parse_args(argv)
    from . import desktop
    from .web.app import create_app
    import uvicorn
    settings=AppSettings(data_dir=paths.resolved(args.data_dir),env_file=paths.resolved(args.env_file),port=args.port)
    app=create_app(settings)
    # timeout_graceful_shutdown: a connection that never closes must not keep Ctrl+C from reaching the app shutdown (#627).
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=settings.port,workers=1,log_level='info',
                                         timeout_graceful_shutdown=desktop.GRACEFUL_SHUTDOWN))
    done=threading.Event()
    def open_when_ready():
        while not done.wait(.1):
            if server.started:
                webbrowser.open(f'http://127.0.0.1:{settings.port}')
                return
    if args.open_browser:threading.Thread(target=open_when_ready,daemon=True).start()
    try:
        server.run()
    except KeyboardInterrupt:
        # Ctrl+C: uvicorn has already shut the app down cleanly and re-raises the signal; stop without a traceback.
        pass
    finally:
        done.set()
    return 0


if __name__=='__main__':
    raise SystemExit(main())
