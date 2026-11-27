import tempfile,json,sys
from pathlib import Path
import az_production_review_v1 as r
import studio_core as c

def attempt(p,body,**kw):
    p.mkdir(parents=True);c.write(p/'request.json',dict(status='ERROR',error='Insufficient tokens',**kw));c.write(p/'response.json',{'http_status':200,'body':json.dumps(body)})

def run():
    with tempfile.TemporaryDirectory() as t:
        root=Path(t);a=root/'shot'/'a';attempt(a,{'errors':[{'message':'Insufficient tokens'}]});assert r.eligible(a.parent)==a;assert not r.unlocked(a.parent);print('PASS explicit rejection only')
        c.write(a/'balance_retry_approved.json',{'request_sha256':c.digest(a/'request.json'),'response_sha256':c.digest(a/'response.json')});assert r.unlocked(a.parent);print('PASS hash-bound unlock')
        actual=[{'extensions':{'code':'HttpException','details':'An error occurred processing your request.','statusCode':402},'locations':[],'message':'Insufficient tokens','path':[]}]
        p=root/'real'/'attempt';attempt(p,actual);assert r.eligible(p.parent)==p
        c.write(p/'balance_retry_approved.json',{'request_sha256':c.digest(p/'request.json'),'response_sha256':c.digest(p/'response.json')});assert r.unlocked(p.parent)
        print('PASS real HTTP 200 / nested 402 rejection and unlock')
        for i,body in enumerate([[],[{'message':'Insufficient tokens'}],[dict(actual[0],extensions={'statusCode':500})],[dict(actual[0],extensions={'statusCode':402,'generationId':'x'})],actual+[{'message':'unknown'}],[dict(actual[0],data={'id':'x'})]]):
            p=root/('real_negative_'+str(i));attempt(p,body);assert not r.rejected(p),i
        print('PASS array ambiguity and generation ID protected')
        b=a.parent/'b';attempt(b,{'errors':[{'message':'An error occurred'}]});assert not r.unlocked(a.parent);print('PASS ambiguous history blocks retry')
        for i,body in enumerate([{'error':'Insufficient tokens','data':{'id':'x'}},{'message':'Insufficient tokens'},{'errors':[{'message':'Insufficient tokens'},{'message':'unknown'}]}]):
            p=root/str(i);attempt(p,body);assert not r.rejected(p)
        p=root/'id';attempt(p,{'error':'Insufficient tokens'},generation_id='x');assert not r.rejected(p);print('PASS generation ID and ambiguous responses protected')
        p=root/'candidate';attempt(p,{'error':'Insufficient tokens'});(p/'candidate_01.jpg').write_bytes(b'x');assert not r.rejected(p);print('PASS existing candidate protected')
        image=root/'frame.jpg';image.write_bytes(b'fixture');rows=[{'image':'','anchor':'a'},{'leo_candidate':str(image),'anchor':'b'}];out,gaps=r.draft_rows(rows);assert gaps==[1] and out[0]['image']==str(image) and not rows[0]['image'];assert 'image' not in rows[1];print('PASS draft candidate and temporary coverage without approval')
        v=root/'full.mp4';v.write_bytes(b'film');ch=root/'chapter';ch.mkdir();p=ch/'chapter.mp4';p.write_bytes(b'chapter');c.write(ch/'review_report.json',{'output_sha256':c.digest(p),'chapter':'01'});(ch/'timeline_approx.csv').write_text('shot,start_seconds,end_seconds\n1,0,2\n2,2,4\n');c.write(root/'full_report.json',{'sha256':c.digest(v),'inputs':[{'path':str(p),'sha256':c.digest(p)}],'segment_offsets':[0.0]});c.write(root/'draft_gaps.json',{'01':[1]});_,scenes=r.load_map(v);assert scenes[0]['placeholder'] and scenes[1]['start']==2;print('PASS actual cut map and placeholder marker')
        v.write_bytes(b'changed');
        try:r.load_map(v)
        except ValueError:pass
        else:raise AssertionError('changed film allowed')
        print('PASS changed film rejected')
    print('API CALLS: 0')
if __name__=='__main__':run()
