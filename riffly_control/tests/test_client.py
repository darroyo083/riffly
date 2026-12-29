import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from riffly_control.client import Client, ControlError, api_base, local_file, youtube_id

ID = str(uuid4())
BASE = 'http://127.0.0.1:8087'
VIDEO = 'AbCdEf_123-'
LINK = 'https://youtu.be/' + VIDEO
JOB = {'id': ID, 'name': 'Test riff.wav', 'status': 'ready', 'origin': None,
       'score': {'notes': [{'fret': 7}], 'bpm': 111, 'fingering': {'tuning': [64,59,55,50,45,40]}}}
CAPS = {'local_transcriber': 'local', 'local_models': [{'id':'bs-roformer-6s','stems':['guitar','bass']} ]}


def fake(tmp_path, handler=None, roots=None):
    seen=[]
    def respond(req):
        seen.append((req.method, str(req.url)))
        if handler is not None:
            override=handler(req)
            if override is not None: return override
        match (req.method, req.url.path):
            case ('GET','/api/health'): return httpx.Response(200,json={'status':'ok'})
            case ('GET','/api/capabilities'): return httpx.Response(200,json=CAPS)
            case ('GET','/api/jobs'): return httpx.Response(200,json=[JOB])
            case ('GET', path) if path==f'/api/jobs/{ID}': return httpx.Response(200,json=JOB)
            case ('POST','/api/jobs'): return httpx.Response(202,json={**JOB,'status':'queued','score':None})
            case _: return httpx.Response(404,json={'detail':'missing'})
    return Client(BASE, roots=roots, link_db=tmp_path/'links.sqlite', transport=httpx.MockTransport(respond)),seen


@pytest.mark.parametrize('bad',['https://127.0.0.1:8087','http://example.org:8087','http://localhost:8087/path',
                                'http://name:secret@localhost:8087','http://localhost:8087/?x=1','http://localhost:99999',
                                'http://127.0.0.1:8087#job=a','http://localhost'])
def test_api_only_loopback(bad):
    with pytest.raises(ControlError): api_base(bad)


@pytest.mark.parametrize('url',[LINK, 'https://www.youtube.com/watch?v='+VIDEO+'&t=12', 'https://m.youtube.com/shorts/'+VIDEO])
def test_video_id(url): assert youtube_id(url)==VIDEO


@pytest.mark.parametrize('url',['https://youtube.com.evil.example/watch?v='+VIDEO,'https://youtube.com@evil.example/watch?v='+VIDEO,
                                'https://youtu.be/not_valid','https://youtube.com/watch?v='+VIDEO+'&v=AbCdEf_000-'])
def test_bad_video_id(url): assert youtube_id(url) is None


def test_status_and_link(tmp_path):
    with fake(tmp_path)[0] as c:
        info=c.status(BASE+'/#job='+ID)
        assert info['score_summary']['notes']==1 and 'score' not in info
        assert c.status(BASE+'/api/jobs/'+ID)['id']==ID
        assert c.list('RIFF')['total']==1
        assert c.list('not matched')['jobs']==[]
        with pytest.raises(ControlError): c.status('http://127.0.0.1:8081/#job='+ID)
        with pytest.raises(ControlError): c.status('../health')


def test_association_only_local(tmp_path):
    c, seen=fake(tmp_path)
    with c:
        assert not c.find(LINK)['found']
        assert not c.link_db.exists()
        c.associate(ID, LINK); c.associate(ID, LINK)
        result=c.find('https://youtube.com/watch?v='+VIDEO)
        assert result['found'] and len(result['jobs'])==1
        assert all(url.startswith(BASE+'/') for _,url in seen)
        assert all(method=='GET' for method,_ in seen)
    with fake(tmp_path)[0] as c:
        assert c.find(LINK)['found']


def test_find_existing_origin_without_db(tmp_path):
    with fake(tmp_path, lambda req: httpx.Response(200,json=[{**JOB,'origin':{'video_id':VIDEO}}]) if req.url.path=='/api/jobs' else None)[0] as c:
        assert c.find(LINK)['found']
        assert not c.link_db.exists()


def test_upload_local_stream_and_source(tmp_path):
    p=tmp_path/'test.wav'; p.write_bytes(b'local audio sample')
    def handler(req):
        if req.method=='POST':
            data=req.read()
            assert b'local audio sample' in data and b'bs-roformer-6s' in data and b'filename="test.wav"' in data
            assert VIDEO.encode() not in data
    c,seen=fake(tmp_path,handler,roots=(tmp_path,))
    with c:
        result=c.submit(str(p),bpm=110,source_link=LINK)
        assert result['status']=='queued'
        assert c.find(LINK)['found']
        assert sum(method=='POST' for method,_ in seen)==1


def test_invalid_upload_never_queues(tmp_path):
    outside=tmp_path/'outside'; outside.mkdir(); audio=outside/'a.wav'; audio.write_bytes(b'x')
    allowed=tmp_path/'allowed'; allowed.mkdir(); inside=allowed/'a.wav'; inside.write_bytes(b'x')
    c,seen=fake(tmp_path,roots=(allowed,))
    with c:
        for path, opts in [(str(audio),{}),(str(inside),{'bpm':250}),(str(inside),{'profile':'bad'}),
                           (str(inside),{'source_link':'https://example.com/song'}),(str(inside),{'isolation_model':'missing'}),
                           ('https://example.com/song.wav',{})]:
            with pytest.raises(ControlError): c.submit(path,**opts)
        assert all(method!='POST' for method,_ in seen)


def test_no_remote_provider(tmp_path):
    p=tmp_path/'test.wav'; p.write_bytes(b'x')
    c,seen=fake(tmp_path,lambda req:httpx.Response(200,json={'local_transcriber':None}) if req.url.path=='/api/capabilities' else None)
    with c:
        with pytest.raises(ControlError,match='No local transcriber'): c.submit(str(p))
        assert all(method!='POST' for method,_ in seen)


def test_wait_and_timeout(tmp_path):
    with fake(tmp_path)[0] as c:
        assert c.wait(ID,seconds=1,interval=.25)['timed_out'] is False
    with fake(tmp_path,lambda req:httpx.Response(200,json={**JOB,'status':'queued'}) if req.url.path.endswith(ID) else None)[0] as c:
        assert c.wait(ID,seconds=1,interval=.25)['timed_out'] is True
        with pytest.raises(ControlError): c.wait(ID,seconds=1000)


def test_http_errors(tmp_path):
    for response, text in [(httpx.Response(404,json={'detail':'nothing'}),'404'),
                           (httpx.Response(302,headers={'Location':'https://example.org'}),'302'),
                           (httpx.Response(200,text='not json'),'invalid JSON')]:
        with fake(tmp_path,lambda _:response)[0] as c:
            with pytest.raises(ControlError,match=text): c.health()


def test_symlink_escape_and_size(tmp_path):
    root=tmp_path/'allowed'; root.mkdir(); outside=tmp_path/'outside.wav'; outside.write_bytes(b'1234')
    try: (root/'escape.wav').symlink_to(outside)
    except OSError: pass
    else:
        with pytest.raises(ControlError,match='outside'): local_file(str(root/'escape.wav'),{'.wav'},(root,))
    with pytest.raises(ControlError,match='size'): local_file(str(outside),{'.wav'},limit=3)


def test_reference_tuning_benchmark_is_nonsaving(tmp_path, monkeypatch):
    import benchmarks.compare_gp as benchmark
    reference=tmp_path/'ref.gp5';reference.write_bytes(b'local provided fixture')
    tuning=[59,54,50,45,40,33]
    monkeypatch.setattr(benchmark,'reference',lambda path,tracks:{'duration':2.,'tracks':[{'tuning':[tuning]}],
        'notes':[{'pitch':33,'start':.5,'end':.7,'string':6,'fret':0,'track':0}]})
    score={'notes':[{'start':.5,'end':.7,'string':6,'fret':0}],'bpm':120,'fingering':{'instrument':'electric','mode':'auto','tuning':tuning}}
    def respond(req):
        if req.url.path==f'/api/jobs/{ID}':return httpx.Response(200,json={**JOB,'track':'guitar','revision':2,'score':score})
        if req.url.path==f'/api/jobs/{ID}/fingering':
            body=json.loads(req.read()); assert body=={'revision':2,'source':'original','settings':{'instrument':'electric','mode':'authentic','tuning':tuning}}
            return httpx.Response(200,json=score)
    c,seen=fake(tmp_path,respond)
    with c:
        report=c.benchmark(ID,str(reference),reference_tuning=True,fingering_mode='authentic')
        assert report['draft_only'] is True and report['metrics']['tab_f1']==1
        assert all(method!='PATCH' for method,_ in seen)
        assert sum(method=='POST' for method,_ in seen)==1
        with pytest.raises(ControlError,match='either'):
            c.benchmark(ID,str(reference),anchors=['0:0'],estimate_alignment=True)
