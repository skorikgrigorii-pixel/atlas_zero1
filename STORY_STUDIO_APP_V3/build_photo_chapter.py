# -*- coding: utf-8 -*-
"""Shared photo chapter assembly, generalized from STORY05 CH05.
Same text-position timing, ffconcat and separate AAC mux; only local FFmpeg.
"""
import argparse,csv,hashlib,json,math,re,subprocess,shutil
from pathlib import Path

FPS=25

def run(args):
    print('COMMAND:',args[0],flush=True)
    subprocess.run(args,check=True)

def probe(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type,duration,width,height,nb_frames','-of','json',str(path)],encoding='utf-8'))

def file_line(p):
    return "file '"+p.resolve().as_posix().replace("'","'\\''")+"'"

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def prepare(manifest,audio):
    base=manifest.parent.resolve()
    cfg=json.loads(manifest.read_text(encoding='utf-8-sig'))
    if not audio.is_file():raise ValueError('Audio not found')
    if cfg.get('audio_sha256') and digest(audio)!=cfg['audio_sha256']:raise ValueError('Audio changed')
    if audio.name.lower()!=cfg['audio_filename'].lower():raise ValueError('Wrong audio filename; expected '+cfg['audio_filename'])
    dur=float(probe(audio)['format']['duration'])
    if not math.isfinite(dur) or not cfg['audio_min_seconds']<=dur<=cfg['audio_max_seconds']:raise ValueError('Unexpected audio duration: '+str(dur))
    with (base/'shot_map.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    txt=re.sub(r'\s+',' ',(base/'script.txt').read_text(encoding='utf-8-sig').strip())
    if not txt or len(rows)!=int(cfg['expected_shots']):raise ValueError('Wrong script or shot count')
    positions=[]; images=[]
    for i,r in enumerate(rows,1):
        if int(r['shot'])!=i:raise ValueError('Wrong shot order')
        p=int(r['anchor_character_position']); a=r['audio_anchor_es']
        if p<0 or not txt.startswith(a,p):raise ValueError('Bad text anchor: '+str(i))
        img=(base/r['image']).resolve()
        if base not in img.parents or not img.is_file() or digest(img)!=r['sha256']:raise ValueError('Missing or changed image: '+str(img))
        positions.append(p);images.append(img)
    if positions!=sorted(set(positions)):raise ValueError('Invalid anchor sequence')
    cuts=[0]+[round(dur*p/len(txt)*FPS) for p in positions[1:]]+[round(dur*FPS)]
    if any(b<=a for a,b in zip(cuts,cuts[1:])):raise ValueError('Nonpositive shot duration')
    name=cfg['output_filename']
    if Path(name).name!=name or not name.endswith('.mp4'):raise ValueError('Invalid output name')
    return cfg,dur,rows,images,cuts

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--manifest',type=Path,required=True);ap.add_argument('--audio',type=Path,required=True);ap.add_argument('--destination',type=Path,required=True)
    a=ap.parse_args();audio=a.audio.resolve();manifest=a.manifest.resolve();dest=a.destination.resolve()
    cfg,dur,rows,images,cuts=prepare(manifest,audio)
    if dest==manifest.parent or manifest.parent in dest.parents:raise ValueError('Output inside source folder')
    dest.mkdir(parents=True,exist_ok=False)
    pcm=dest/'audio_decoded.wav'
    run(['ffmpeg','-v','error','-nostdin','-n',
         '-i',str(audio),'-vn','-ar','44100',
         '-ac','1','-c:a','pcm_s16le',str(pcm)])
    original_dur=dur
    dur=float(probe(pcm)['format']['duration'])
    if not math.isfinite(dur) or not cfg['audio_min_seconds']<=dur<=cfg['audio_max_seconds']:
        raise ValueError('Unexpected decoded audio duration: '+str(dur))
    txt=re.sub(r'\s+',' ',(manifest.parent/'script.txt').read_text(encoding='utf-8-sig').strip())
    positions=[int(r['anchor_character_position']) for r in rows]
    cuts=[0]+[round(dur*x/len(txt)*FPS) for x in positions[1:]]+[round(dur*FPS)]
    if any(b<=a for a,b in zip(cuts,cuts[1:])):
        raise ValueError('Invalid decoded audio timing')
    print(f'MP3_METADATA={original_dur:.3f} DECODED_AUDIO={dur:.3f}',flush=True)
    if cfg.get('normalize_images'):
        frame_dir=dest/'normalized';frame_dir.mkdir(); normalized=[]
        for i,img in enumerate(images,1):
            target=frame_dir/f'{i:03d}.jpg'
            print(f'PREPARE {i}/{len(images)}',flush=True)
            run(['ffmpeg','-v','error','-nostdin','-n','-i',str(img),'-vf','scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1','-frames:v','1','-q:v','2',str(target)])
            normalized.append(target)
        render_images=normalized
    else:render_images=images
    concat=dest/'frames.ffconcat'; lines=['ffconcat version 1.0']
    for i,img in enumerate(render_images):lines.extend([file_line(img),f'duration {(cuts[i+1]-cuts[i])/FPS:.5f}'])
    lines.append(file_line(render_images[-1]));concat.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    video=dest/'video_only.mp4';partial=dest/'review.partial.mp4';out=dest/cfg['output_filename']
    try:
        print('STAGE VIDEO EXACT',flush=True)
        segments=dest/'segments'
        segments.mkdir()
        for i,img in enumerate(render_images,1):
            n=cuts[i]-cuts[i-1]
            target=segments/f'{i:03d}.mp4'
            print(f'RENDER {i}/{len(render_images)} FRAMES={n}',flush=True)
            run(['ffmpeg','-v','error','-nostdin','-n',
                 '-framerate','25','-i',str(img),
                 '-vf','scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,loop=loop=-1:size=1:start=0,setpts=N/(25*TB)',
                 '-frames:v',str(n),'-r','25','-c:v','libx264',
                 '-preset','veryfast','-crf','22','-bf','0',
                 '-threads','3','-video_track_timescale','25000',
                 '-an',str(target)])
            st=next(x for x in probe(target)['streams'] if x['codec_type']=='video')
            if int(st['nb_frames'])!=n or abs(float(st['duration'])-n/FPS)>.001:
                raise ValueError(f'Shot {i} timing mismatch: {st}')
        concat=dest/'segments.ffconcat'
        concat.write_text('ffconcat version 1.0\n'+''.join(f"file 'segments/{i:03d}.mp4'\n" for i in range(1,len(render_images)+1)),encoding='ascii')
        run(['ffmpeg','-v','error','-nostdin','-n',
             '-safe','1','-f','concat','-i',str(concat),
             '-map','0:v:0','-c:v','copy',
             '-video_track_timescale','25000','-an',str(video)])
        shutil.rmtree(segments)
        print('STAGE AUDIO',flush=True)
        run(['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-n','-i',str(video),'-i',str(pcm),'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','160k','-ar','44100','-ac','1','-movflags','+faststart',str(partial)])
        info=probe(partial);streams={s['codec_type']:s for s in info['streams']}
        if not {'audio','video'}<=set(streams):raise ValueError('Missing stream')
        ad=float(streams['audio']['duration']);vd=float(streams['video']['duration'])
        print(f'DURATION CHECK: TARGET={dur:.3f} AUDIO={ad:.3f} VIDEO={vd:.3f}',flush=True)
        if max(abs(ad-dur),abs(vd-dur))>.25:raise ValueError(f'Duration mismatch: TARGET={dur:.6f}, AUDIO={ad:.6f}, VIDEO={vd:.6f}')
        print('STAGE CHECK',flush=True)
        run(['ffmpeg','-v','error','-xerror','-nostdin','-i',str(partial),'-f','null','-'])
        with (dest/'timeline_approx.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['shot','start_seconds','end_seconds','image','audio_anchor_es','timing_method'])
            for i,r in enumerate(rows):w.writerow([r['shot'],cuts[i]/FPS,cuts[i+1]/FPS,r['image'],r['audio_anchor_es'],'APPROXIMATE_TEXT_POSITION'])
        partial.rename(out)
        (dest/'review_report.json').write_text(json.dumps({'status':'REVIEW_NOT_APPROVED','chapter':cfg['chapter'],'audio_seconds':dur,'audio_mp4_seconds':ad,'video_seconds':vd,'shots':len(rows),'unique_images':len(set(images)),'audio_sha256':digest(audio),'output_sha256':digest(out),'timing_method':'APPROXIMATE_TEXT_POSITION'},indent=2),encoding='utf-8')
        print('SUCCESS:',out,flush=True);print(f'AUDIO_SOURCE_SECONDS: {dur:.3f} AUDIO_MP4_SECONDS: {ad:.3f} VIDEO_MP4_SECONDS: {vd:.3f} SHOTS: {len(rows)}',flush=True)
        print('REVIEW REQUIRED: phrase-level scene transitions are approximate.',flush=True)
    finally:
        if pcm.exists():pcm.unlink()
        if video.exists():video.unlink()
        if partial.exists():partial.unlink()

if __name__=='__main__':main()
