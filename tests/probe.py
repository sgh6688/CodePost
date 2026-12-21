import os, tempfile, fixture, post
from test_post import C, mail
from pathlib import Path
from unittest.mock import patch
import managed

with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, dict(
    PATH=os.environ['PATH'], HOME=d, TMPDIR=d, XDG_CONFIG_HOME=d,
    XDG_DATA_HOME=d, XDG_CACHE_HOME=d, OPENCODE_DISABLE_MODELS_FETCH='true',
    OPENCODE_DISABLE_AUTOUPDATE='true', OPENCODE_CONFIG_CONTENT=fixture.start()), clear=True):
    db=post.open_db(':memory:')
    out=[]
    with managed.Service(Path(d), print, pure=True) as svc:
        assert svc.proc is None
        for i in range(1,4):
            post.enqueue(db,mail(str(i), parent=out[-1]['Message-ID'] if out else None),C)
            post.step(db,C,svc.create,svc.ask,out.append,print)
            assert post.body(out[-1])==f'fixture-{i}',out[-1].get_content()
            assert 'CodePost 飞笺' in out[-1].get_content().replace('\r\n','\n')
            proc=svc.proc
            if i==1:
                svc.tick(svc.last+899);assert svc.proc is proc
                svc.tick(svc.last+900);assert proc.poll() is not None
            elif i==2:
                proc.kill();proc.wait(10)
        assert len({x[0] for x in db.execute('select sid from jobs')})==1
    assert proc.poll() is not None
    with managed.Service(Path(d),print,pure=True) as independent:
        other=independent.ready()
        with managed.Service(Path(d),print,pure=True) as diagnostic:
            diagnostic.check(print)
            assert diagnostic.api.port != other.port
        other.check()
        print('PASS independent service unaffected')
    print('PASS lazy, idle threshold, crash recovery, 3 turns same session, shutdown')