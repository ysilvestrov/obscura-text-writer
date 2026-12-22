import asyncio
import logging
import socket
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from tests.onboarding.helpers import dismiss_wizard
from fastapi.testclient import TestClient
from storygen.application.settings import AppSettings
from storygen.web.app import create_app
from storygen.server import main


def test_installed_package_finds_templates_outside_repo(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    with TestClient(create_app(AppSettings(data_dir=tmp_path/'data')),base_url='http://127.0.0.1:8765') as client:
        dismiss_wizard(client.app.state.repo)  # the empty library shows the library, not the first-run wizard
        assert 'Історії починаються тут' in client.get('/').text
        assert client.get('/static/runs.js').status_code==200


def test_server_help_does_not_start_models(capsys):
    with pytest.raises(SystemExit) as exc:main(['--help'])
    assert exc.value.code==0
    assert '--data-dir' in capsys.readouterr().out


def test_browser_documents_and_imported_modules_are_not_cached(tmp_path):
    with TestClient(create_app(AppSettings(data_dir=tmp_path/'data')),base_url='http://127.0.0.1:8765') as client:
        for path in ['/', '/static/versions.js', '/static/editor.js', '/static/api.js', '/static/app.css']:
            response=client.get(path)
            assert response.status_code==200
            assert response.headers.get('cache-control')=='no-store',path
        script=client.get('/static/versions.js')
        conditional=client.get('/static/versions.js',headers={'If-None-Match':script.headers['etag']})
        assert conditional.status_code in {200,304}
        assert conditional.headers.get('cache-control')=='no-store'


def test_ctrl_c_stops_the_server_quietly(tmp_path,monkeypatch,capsys,uvicorn_loggers):
    # uvicorn shuts down gracefully and then re-raises KeyboardInterrupt; the launcher must not print a traceback.
    import uvicorn
    monkeypatch.setattr(uvicorn.Server,'run',lambda self,*a,**k:(_ for _ in ()).throw(KeyboardInterrupt()))
    assert main(['--data-dir',str(tmp_path/'data'),'--env-file',str(tmp_path/'.env')])==0
    assert capsys.readouterr().err==''


@pytest.fixture
def uvicorn_loggers():
    # server.main keeps uvicorn's default log config, which changes these loggers for the whole process.
    loggers=[logging.getLogger(name) for name in ('uvicorn','uvicorn.error','uvicorn.access')]
    before=[(logger,logger.level,logger.propagate,logger.handlers[:]) for logger in loggers]
    yield
    for logger,level,propagate,handlers in before:
        logger.setLevel(level)
        logger.propagate=propagate
        logger.handlers[:]=handlers


def open_stream(server,url):
    response=urllib.request.urlopen(url+'/test-stream',timeout=5)
    response.read(10)
    return response


def uncounted_detach(server,url):
    # asyncio still counts a connection uvicorn no longer has: wait_closed() never ends (#627).
    server.servers[0]._attach()


@pytest.mark.parametrize('hold',[open_stream,uncounted_detach],ids=['open-stream','uncounted-detach'])
@pytest.mark.loopback
@pytest.mark.req('RUNTIME-001')
def test_stop_is_bounded_while_a_connection_stays(tmp_path,monkeypatch,uvicorn_loggers,hold):
    import uvicorn
    from fastapi.responses import StreamingResponse
    from storygen import desktop
    from storygen.web import app as web
    apps,servers,codes=[],[],[]
    real_app,real_server=web.create_app,uvicorn.Server

    async def endless():
        while True:
            yield b'data: tick\n\n'
            await asyncio.sleep(.05)

    def create(settings):
        app=real_app(settings)
        app.add_api_route('/test-stream',lambda:StreamingResponse(endless(),media_type='text/event-stream'))
        apps.append(app)
        return app

    def server(config):
        servers.append(real_server(config))
        return servers[-1]
    monkeypatch.setattr(desktop,'GRACEFUL_SHUTDOWN',1)
    monkeypatch.setattr(web,'create_app',create)
    monkeypatch.setattr(uvicorn,'Server',server)
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0))
        port=probe.getsockname()[1]
    argv=['--data-dir',str(tmp_path/'data'),'--env-file',str(tmp_path/'.env'),'--port',str(port)]
    thread=threading.Thread(target=lambda:codes.append(main(argv)),daemon=True)
    thread.start()
    deadline=time.monotonic()+30
    while time.monotonic()<deadline and not (servers and servers[0].started):
        time.sleep(.05)
    held=hold(servers[0],f'http://127.0.0.1:{port}')
    coordinator=apps[0].state.coordinator
    servers[0].should_exit=True
    thread.join(15)
    assert codes==[0]
    assert coordinator.shutdown.is_set() and not coordinator.thread.is_alive()
    del held
