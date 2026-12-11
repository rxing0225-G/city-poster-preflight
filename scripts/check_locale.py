#!/usr/bin/env python3
"""City Poster Preflight: local files only. Computational checks do not replace review."""
import argparse,csv,hashlib,html,json,math,re,struct,sys,tempfile,unicodedata as ud,zlib
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
COORDS=re.compile(r"(\d{1,2})°(\d{2})′([NS]) (\d{1,3})°(\d{2})′([EW])",re.ASCII)
TAG=re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*",re.ASCII)
SHA=re.compile(r"[0-9a-fA-F]{64}")
RTL=set("ar fa he ur dv ps yi sd ug ckb".split())
LTR=set("zh ja ko fr en pt es de th hi ru it nl id vi tr pl sv ms tl uk cs ro el hu fi da no".split())
SCRIPTS={**dict.fromkeys("Arab Hebr Thaa Nkoo Adlm Rohg Syrc Mand".split(),"rtl"),**dict.fromkeys("Latn Jpan Hans Hant Cyrl Kore Thai Deva Grek".split(),"ltr")}
ALIASES={'id':'asset_id','city':'city_local','spot':'spot_local','source':'name_source','review':'status','png_sha256':'file_sha256'}
STATES={'draft','review','release-ready'}
PROFILES={'general','yibi-yicheng','client'}
CHECKS={'raster','copy','layout','landmark','location','locked_regions','svg'}
MODES={'review','revise','batch'} # art direction uses the human workflow, not this checker

def coordinates(v):
    m=COORDS.fullmatch(v) if isinstance(v,str) else None
    if not m:return None
    a,b,n,c,d,e=m.groups(); a,b,c,d=map(int,(a,b,c,d))
    if b>=60 or d>=60 or a*60+b>5400 or c*60+d>10800:return None
    return ((a+b/60)*(1 if n=='N' else -1),(c+d/60)*(1 if e=='E' else -1))

def valid_coordinates(v): return coordinates(v) is not None
def string(v): return isinstance(v,str) and bool(v.strip())
def safe_text(v):
    if not string(v): return 'missing or empty'
    if ud.normalize('NFC',v)!=v:return 'normalize to NFC'
    for i,ch in enumerate(v,1):
        if ud.category(ch) in {'Cc','Cs','Zl','Zp'} or ud.bidirectional(ch) in {'LRE','RLE','LRO','RLO','PDF','LRI','RLI','FSI','PDI'} or ch in '\u200e\u200f\u061c\ufffd':
            return f'invalid/control U+{ord(ch):04X} at character {i}'
    return None

def evidence_url(v):
    if not string(v): return False
    try: u=urlsplit(v.strip());return u.scheme in {'http','https'} and bool(u.hostname) and not (u.username or u.password)
    except ValueError: return False

def fingerprint(values):
    return hashlib.sha256(json.dumps(values,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def normalize(src):
    r=dict(src); conflict=[]
    for legacy,key in ALIASES.items():
        if legacy not in r: continue
        if key in r and r[key]!=r[legacy]: conflict.append(f'{legacy} conflicts with {key}')
        else: r[key]=r[legacy]
        del r[legacy]
    if 'profile' not in r:
        r['profile']='yibi-yicheng' if src.get('edition')=='B' or ('review' in src and 'edition' in src) else 'general'
    return r,conflict

def scope_keys(r,sha,crop):
    # Scopes deliberately separate proof reuse from file changes.
    name=[r.get('city_local'),r.get('spot_local'),r.get('name_source'),r.get('landmark_source')]
    pos=[*name,r.get('coordinate_source'),r.get('source_crs'),r.get('coordinates'),r.get('lat'),r.get('lon'),r.get('point_type')]
    typ=[r.get('locale'),r.get('direction'),r.get('copy_mode'),r.get('headline'),r.get('expected_copy'),r.get('typeface')]
    return {'raster':fingerprint([sha]),'copy':fingerprint([sha,name,typ]),
            'layout':fingerprint([sha,r.get('channel'),crop,r.get('protected_regions'),r.get('crop_min_fraction',1),r.get('typeface'),r.get('expected_copy')]),
            'landmark':fingerprint([sha,name,r.get('art_intent')]),'location':fingerprint(pos),
            'locked_regions':fingerprint([sha,r.get('before_sha256'),r.get('allowed_regions'),r.get('locked_regions'),r.get('tolerance',0)]),
            'svg':fingerprint([r.get('svg_sha256'),r.get('svg_editable_text',True)])}

def validate_record(src,root,idx,out=None):
    r,errors=normalize(src); holds=[]; notes=[]; proof={}; inspected=[]
    label=r.get('asset_id')
    if safe_text(label):errors.append('asset_id: missing/invalid')
    profile=r.get('profile'); status=r.get('status','draft'); mode=r.get('mode','review')
    if profile not in PROFILES:errors.append('unknown profile')
    if status not in STATES:errors.append('unknown status; use draft, review, release-ready (intent, not approval)')
    if mode not in MODES:errors.append('unknown mode; use review, revise, batch')
    copy=r.get('copy_mode','none' if r.get('edition')=='A' else 'with-copy')
    if copy not in ('none','with-copy'):errors.append('unknown copy_mode')
    if profile=='yibi-yicheng' and (r.get('edition')!='B' or copy!='with-copy'):
        errors.append('yibi-yicheng expects copy-bearing B; use general for a no-copy study')
    if profile=='yibi-yicheng' and status=='release-ready' and r.get('art_intent')=='overwrite-approved':
        errors.append('approved yibi-yicheng master may not be overwritten')
    tag=r.get('locale')
    if not isinstance(tag,str) or not TAG.fullmatch(tag):
        errors.append('locale: invalid language tag shape'); tag=''
    parts=tag.split('-'); lang=parts[0].lower()
    scripts=[x.title() for x in parts[1:] if len(x)==4 and x.isalpha()]
    expected=SCRIPTS.get(scripts[0]) if scripts else ('rtl' if lang in RTL else 'ltr' if lang in LTR else None)
    if r.get('direction') not in ('ltr','rtl') or expected and r.get('direction')!=expected:errors.append('direction: missing or inconsistent')
    if not expected and tag:holds.append('unknown locale/script for built-in direction rules; human locale review required')
    for key in ('city_local','spot_local','headline'):
        v=r.get(key)
        if key=='headline' and copy=='none':
            if string(v):errors.append('no-copy edition cannot carry headline')
            continue
        if key=='spot_local' and profile!='yibi-yicheng' and not r.get('spot_local') and not any(r.get(k) is not None for k in ('coordinates','lat','lon')):continue
        issue=safe_text(v)
        if issue: errors.append(f'{key}: {issue}')
    if 'expected_copy' in r:
        if not isinstance(r['expected_copy'],dict):errors.append('expected_copy must be a field-to-text object')
        else:
            for k,v in r['expected_copy'].items():
                if safe_text(v):errors.append(f'expected_copy.{k}: {safe_text(v)}')
            if copy=='none' and r['expected_copy'].keys() & {'headline','copy','subtitle'}:errors.append('no-copy edition has copy fields in expected_copy')
    for key in ('name_source','coordinate_source','landmark_source'):
        if key in r and r[key] is not None and not evidence_url(r[key]):errors.append(f'{key}: nonempty HTTP(S) source required')
    if r.get('source_crs') is not None and r.get('source_crs') not in ('WGS84','EPSG:4326'):errors.append('source_crs: convert to WGS84 and record separately before use')
    pos=coordinates(r.get('coordinates')); loc=any(r.get(k) is not None for k in ('coordinates','lat','lon')) or profile=='yibi-yicheng'
    if r.get('coordinates') is not None and not pos:errors.append('coordinates: invalid WGS84 degree-minute display')
    nums=[r.get('lat'),r.get('lon')]
    if any(n is not None for n in nums):
        if not all(type(n) in (int,float) and math.isfinite(n) and abs(n)<=s for n,s in zip(nums,(90,180))):
            errors.append('lat/lon must be a finite WGS84 pair within range')
        elif pos and any(abs(a-b)>1/120+1e-10 for a,b in zip(pos,nums)):
            errors.append('decimal and displayed coordinates diverge beyond rounding tolerance')
    if pos==(0,0) and r.get('point_type')!='intentionally-zero':holds.append('0°,0° for a named place is suspicious; independent spatial review required')
    if loc and status=='release-ready':
        for k in ('coordinates','coordinate_source','source_crs','lat','lon'):
            if r.get(k) is None:holds.append(f'missing location evidence: {k}')
        if r.get('point_type') not in ('landmark','viewpoint','area'):holds.append('point_type must distinguish landmark, viewpoint or area')
        if r.get('coordinate_source') and r.get('coordinate_source')==r.get('name_source') and not string(r.get('coordinate_locator')):
            holds.append('name and location share a source; give precise coordinate_locator evidence')
    if status=='release-ready' and r.get('spot_local'):
        if not r.get('name_source'):holds.append('missing independent place-name evidence')
        if not r.get('landmark_source'):holds.append('missing evidence connecting depicted landmark to named structure')
    sha=None; size=None; p=None; hit=None
    for k in ('file_sha256','before_sha256','svg_sha256'):
        if k in r and not (isinstance(r[k],str) and SHA.fullmatch(r[k])):errors.append(f'{k}: expect 64 hex characters')
    if r.get('file'):
        try:
            p=safe_file(root,r['file'])
            if p.suffix.lower()!='.png':raise ValueError('file must reference a PNG for pixel preflight')
            sha=filesha(p); size=png_size(p)
            proof.update(file_sha256=sha,canvas=list(size))
            try:
                from PIL import Image
                with Image.open(p) as im:
                    if im.format!='PNG' or getattr(im,'n_frames',1)!=1: raise ValueError('expected a still PNG')
                    im.verify()
                inspected.append('Pillow verifies still PNG stream')
            except ImportError:
                notes.append('Pillow unavailable: exact pixel decode not performed')
            if r.get('file_sha256') and str(r['file_sha256']).lower()!=sha:errors.append('file_sha256 mismatch: actual PNG was re-exported or changed')
            if status=='release-ready' and not r.get('file_sha256'):holds.append('save actual file_sha256 and sign the exact export')
            if profile=='yibi-yicheng' and size not in ((1080,1440),(2880,3840)):errors.append('incorrect yibi-yicheng output dimensions')
            inspected.append('PNG signature/IHDR and SHA-256')
        except (OSError,ValueError) as e:errors.append(f'file: {e}')
    if status=='release-ready' and not sha:holds.append('release needs actual PNG file and fingerprint')
    if profile=='yibi-yicheng' and status=='release-ready' and r.get('corner_radius_px')!=36:holds.append('review 36px absolute corners and record corner_radius_px=36')
    svg_sha=None
    if r.get('svg_file'):
        try:
            v=safe_file(root,r['svg_file'])
            if v.suffix.lower()!='.svg':raise ValueError('svg_file expects SVG')
            svg_sha=filesha(v); proof['svg_sha256']=svg_sha; info=svg_structure(v); proof['svg']=info
            if r.get('svg_sha256') and str(r['svg_sha256']).lower()!=svg_sha:errors.append('svg_sha256 mismatch')
            if r.get('svg_editable_text',True) and copy=='with-copy' and not info['text']:errors.append('editable text required but SVG has no text elements')
            if info['duplicate_ids']:errors.append('SVG has duplicate IDs')
            if info['external_refs']:holds.append('SVG uses external references; packaging/editability must be reviewed')
            if info['images']:notes.append('SVG contains embedded/linked raster; do not describe as fully vector')
            inspected.append('SVG structure only; app editability not tested')
        except (OSError,ValueError,ET.ParseError) as e:errors.append(f'svg_file: {e}')
    if profile=='yibi-yicheng' and status=='release-ready' and not svg_sha:holds.append('B deliverable needs SVG')
    pc={}; locked={}; allowed=[]; crop=None
    for group in ('protected_regions','locked_regions','allowed_regions','target_crop'):
        val=r.get(group)
        if val is None:continue
        if not size:
            holds.append(f'{group}: actual canvas is not available');continue
        try:
            if group=='target_crop':crop=crop_rect(val,*size)
            elif group=='allowed_regions':
                if not isinstance(val,list):raise ValueError('expected array of rectangles')
                allowed=[rect(b,*size) for b in val]
            else:
                if not isinstance(val,dict):raise ValueError('expected {label:[x,y,w,h]}')
                boxes={k:rect(v,*size) for k,v in val.items()}
                if group=='locked_regions':locked=boxes
                else:pc=boxes
        except (TypeError,ValueError) as e:errors.append(f'{group}: {e}')
    if crop is not None:
        proof['crop']=crop
        if not pc:holds.append('target_crop without protected rectangles: no geometric clearance')
        limit=r.get('crop_min_fraction',1)
        if type(limit) not in (int,float) or not 0<limit<=1:errors.append('crop_min_fraction must be in (0,1]');limit=1
        proof['crop_regions']=[{'region':k,'rect':b,'retained':round(overlap(crop,b)/(b[2]*b[3]),6)} for k,b in pc.items()]
        for k,b in pc.items():
            if overlap(crop,b)/(b[2]*b[3])<limit:errors.append(f'crop clips {k}: retained {overlap(crop,b)/(b[2]*b[3]):.1%}')
        notes.append('crop percentages measure rectangle area, not text legibility or platform policy')
    if mode=='revise' and (not r.get('before_file') or not allowed or not locked):
        holds.append('revision needs baseline PNG, allowed regions, and locked region(s)')
    if r.get('before_file') and p and size:
        try:
            before=safe_file(root,r['before_file'])
            prior=filesha(before); proof['before_sha256']=prior
            if r.get('before_sha256') and str(r['before_sha256']).lower()!=prior:errors.append('before_sha256 mismatch')
            tol=r.get('tolerance',0)
            if type(tol) is not int or not 0<=tol<=8:raise ValueError('tolerance must be 0..8; the default is exact')
            diff=pixel_diff(before,p,allowed,locked,tol)
            if diff is None:holds.append('Pillow not available; locked-region pixel diff not performed')
            else:
                proof['diff'],hit=diff
                if proof['diff']['unexpected_pixels']:errors.append(f"pixels outside allowed regions changed: {proof['diff']['unexpected_pixels']}")
                if proof['diff']['locked_changes']:errors.append('locked regions changed: '+', '.join(x['region'] for x in proof['diff']['locked_changes']))
        except (OSError,ValueError,TypeError) as e:errors.append(f'pixel diff: {e}')
    for key in ('project','city_id','version','channel'):
        if status=='release-ready' and not string(r.get(key)):holds.append(f'{key}: missing release identity')
    # Hash scope includes observed content even while checking incomplete manifests.
    active=dict(r,copy_mode=copy,before_sha256=proof.get('before_sha256'),svg_sha256=svg_sha)
    signatures=scope_keys(active,sha,crop)
    proof['scopes']=signatures
    required={'raster'}|({'copy'} if copy=='with-copy' else set())|({'layout'} if crop or status=='release-ready' else set())|({'landmark'} if r.get('spot_local') else set())|({'location'} if loc else set())|({'svg'} if r.get('svg_file') else set())|({'locked_regions'} if mode=='revise' else set())
    check=r.get('checks',{})
    if not isinstance(check,dict):errors.append('checks must be an object');check={}
    checked={}
    for k in sorted(required|set(check)):
        v=check.get(k)
        if k not in CHECKS:errors.append(f'unknown check: {k}');continue
        if v is None:
            if k in required and status=='release-ready':holds.append(f'missing signoff: {k}')
            checked[k]='HOLD';continue
        if not isinstance(v,dict) or v.get('result') not in ('PASS','FAIL','HOLD','N/A'):
            errors.append(f'{k}: invalid signoff result (PASS/FAIL/HOLD/N/A)');continue
        state=v['result']
        if state=='FAIL':errors.append(f'{k}: reviewed FAIL')
        if state=='HOLD' and k in required:holds.append(f'{k}: reviewed HOLD')
        if state=='N/A' and (k in required or not string(v.get('reason'))):
            holds.append(f'{k}: N/A cannot replace required evidence and needs a reason')
        if state=='PASS':
            try: stamp=date.fromisoformat(v.get('reviewed_at','')); assert stamp.isoformat()==v.get('reviewed_at')
            except (TypeError,ValueError,AssertionError):stamp=None
            if not all([string(v.get('reviewer')),bool(stamp),string(v.get('evidence')),v.get('fingerprint')==signatures[k]]):
                holds.append(f'{k}: PASS lacks reviewer/date/evidence or does not match the current scope fingerprint'); state='HOLD'
        checked[k]=state
    for k,kind in (('copy_review','copy'),('raster_review','raster')):
        if k in r and str(r[k]).strip().upper() in ('HOLD','FAIL'):
            (errors if str(r[k]).strip().upper()=='FAIL' else holds).append(f'{kind}: legacy {r[k]} is not approval')
    derived='FAIL' if errors else 'HOLD' if holds or status!='release-ready' else 'PASS'
    if status!='release-ready' and not errors:notes.append('draft/review record: does not authorize release')
    report=dict(line=idx,asset_id=label if string(label) else f'row-{idx}',profile=profile,intent=status,result=derived,
        errors=errors,holds=holds,notes=notes,checks=checked,proof=proof,inspected=inspected,
        city_local=r.get('city_local'), spot_local=r.get('spot_local'), channel=r.get('channel'), responsible=r.get('responsible'),
        review_record=check,evidence={'name_source':r.get('name_source'),'coordinate_source':r.get('coordinate_source'),'landmark_source':r.get('landmark_source')})
    if out and p and size: write_proof(out,idx,p,proof,hit,locked,errors)
    return report

def filesha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, 'sha256').hexdigest() if hasattr(hashlib,'file_digest') else _streamsha(f)


def _streamsha(f):
    h=hashlib.sha256()
    for b in iter(lambda:f.read(1024*1024),b''):
        h.update(b)
    return h.hexdigest()


def safe_file(root, rel):
    if not isinstance(rel,str) or not rel.strip() or any(c in rel for c in (':','\\','\x00')): raise ValueError("use a relative forward-slash asset path")
    p=Path(rel)
    if p.is_absolute() or '..' in p.parts: raise ValueError("asset path escapes manifest directory")
    full=(root/p).resolve()
    if not full.is_relative_to(root.resolve()): raise ValueError("asset path escapes manifest directory")
    return full


def png_size(p):
    with p.open('rb') as f: b=f.read(33)
    if len(b)!=33 or b[:16]!=b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR' or zlib.crc32(b[12:29])!=struct.unpack('>I',b[29:33])[0]:
        raise ValueError("invalid PNG signature or IHDR")
    w,h=struct.unpack('>II',b[16:24])
    if not w or not h or w*h>50_000_000: raise ValueError('invalid or excessive PNG size')
    return w,h


def svg_structure(p):
    if p.stat().st_size>30_000_000: raise ValueError('SVG too large for structure check')
    src=p.read_bytes()
    if b'\0' in src: raise ValueError('use UTF-8 SVG')
    if re.search(br'<!\s*(DOCTYPE|ENTITY)\b',src,re.I): raise ValueError('DTD/ENTITY not accepted')
    root=ET.fromstring(src)
    if root.tag.split('}')[-1]!='svg': raise ValueError('not an SVG document')
    kinds=Counter(el.tag.split('}')[-1] for el in root.iter())
    links=[]; ids=[]
    for el in root.iter():
        if el.get('id'): ids.append(el.get('id'))
        for k,v in el.attrib.items():
            if k.split('}')[-1]=='href' and not v.startswith(('#','data:image/')): links.append(v)
    return {'text':kinds['text'],'groups':kinds['g'],'images':kinds['image'],'paths':kinds['path'],'external_refs':len(links),'duplicate_ids':len(ids)-len(set(ids))}


def rect(val,w,h):
    if not isinstance(val,list) or len(val)!=4 or any(type(x) is not int for x in val): raise ValueError('rectangle must contain four integers [x,y,w,h]')
    x,y,b,c=val
    if min(x,y)<0 or min(b,c)<1 or x+b>w or y+c>h: raise ValueError('rectangle outside original pixels')
    return val


def crop_rect(spec,w,h):
    if isinstance(spec,list): return rect(spec,w,h)
    if not isinstance(spec,dict) or set(spec)-{'aspect','offset'}: raise ValueError('target_crop must be a rectangle or {aspect:[w,h], offset:[x,y]}')
    asp=spec.get('aspect')
    if not isinstance(asp,list) or len(asp)!=2 or any(type(x) is not int or not 1<=x<=1000 for x in asp): raise ValueError('bad crop aspect')
    a,b=asp; g=math.gcd(a,b); a//=g; b//=g
    k=min(w//a,h//b); cw,ch=a*k,b*k
    off=spec.get('offset',[0,0])
    if not isinstance(off,list) or len(off)!=2 or any(type(x) is not int for x in off): raise ValueError('bad crop offset')
    return rect([(w-cw)//2+off[0],(h-ch)//2+off[1],cw,ch],w,h)


def overlap(c,b):
    x,y,w,h=c; i,j,k,l=b
    return max(0,min(x+w,i+k)-max(x,i))*max(0,min(y+h,j+l)-max(y,j))


def pixel_diff(before,after,allowed,locked,tol):
    try:
        from PIL import Image,ImageChops,ImageOps,ImageDraw
    except ImportError: return None
    w,h=png_size(after)
    if png_size(before)!=(w,h): raise ValueError("baseline and export dimensions differ; do not auto-align or resize")
    paths=(before,after)
    tensors=[]
    for p in paths:
        with Image.open(p) as im:
            if im.format!='PNG' or getattr(im,'n_frames',1)!=1: raise ValueError('require still PNG')
            rgba=im.convert('RGBA')
            # Compare how the image renders, not hidden RGB in transparent pixels.
            q=Image.new('RGBA',rgba.size,(0,0,0,0));q.alpha_composite(rgba)
            tensors.append(q)
    d=ImageChops.difference(*tensors); channels=d.split()
    peak=channels[0]
    for band in channels[1:]: peak=ImageChops.lighter(peak,band)
    hit=peak.point([255 if i>tol else 0 for i in range(256)])
    a=Image.new("L",(w,h));draw=ImageDraw.Draw(a)
    for x,y,b,c in allowed: draw.rectangle((x,y,x+b-1,y+c-1),fill=255)
    unexpected=ImageChops.multiply(hit,ImageOps.invert(a))
    locked_hit=[]
    for label,(x,y,b,c) in locked.items():
        n=hit.crop((x,y,x+b,y+c)).histogram()[255]
        if n: locked_hit.append({'region':label,'pixels':n})
    return {'unexpected_pixels':unexpected.histogram()[255],'unexpected_bbox':unexpected.getbbox(),'locked_changes':locked_hit,'changed_pixels':hit.histogram()[255],'tolerance':tol},hit

def write_proof(out,idx,p,proof,hit,locked,errors):
    try:
        from PIL import Image,ImageDraw
    except ImportError: return
    try:
        with Image.open(p) as im:
            im=im.convert('RGBA'); d=ImageDraw.Draw(im)
            for name,b in locked.items():
                x,y,w,h=b; d.rectangle((x,y,x+w-1,y+h-1),outline='magenta',width=4)
            for it in proof.get('crop_regions',[]):
                x,y,w,h=it['rect'];d.rectangle((x,y,x+w-1,y+h-1),outline='orange',width=4)
            if proof.get('crop'):
                x,y,w,h=proof['crop']; d.rectangle((x,y,x+w-1,y+h-1),outline='cyan',width=4)
                im.crop((x,y,x+w,y+h)).save(out/f'{idx:03}-crop.png')
            b=proof.get('diff',{}).get('unexpected_bbox')
            if b:d.rectangle((b[0],b[1],b[2]-1,b[3]-1),outline='red',width=6)
            im.thumbnail((960,1440));im.save(out/f'{idx:03}-annotated.png')
            if hit: hit.save(out/f'{idx:03}-difference.png')
    except (OSError,ValueError) as e: errors.append(f'could not render proof PNG: {e}')


def batch(doc,root,out=None):
    doc=doc.get('assets',[doc]) if isinstance(doc,dict) else doc
    if not isinstance(doc,list) or not doc: raise ValueError('empty batch or expected records/list/{assets:[...]}')
    seen=Counter()
    for r in doc:
        if isinstance(r,dict):
            k=r.get('asset_id',r.get('id'))
            if string(k):seen[k.strip()]+=1
    results=[]
    for i,src in enumerate(doc,1):
        try:
            if not isinstance(src,dict):raise ValueError('record must be an object')
            r=validate_record(src,root,i,out)
            if seen[r['asset_id'].strip()]>1:r['errors'].append('duplicate asset_id: use a distinct ID for each locale/channel/version')
            if r['errors']:r['result']='FAIL'
        except (ValueError,TypeError,OverflowError) as e:
            r=dict(line=i,asset_id=f'row-{i}',result='FAIL',intent='draft',errors=[str(e)],holds=[],notes=[],proof={},checks={})
        results.append(r)
    return results


def read_json(s):
    def unique(pairs):
        o={}
        for k,v in pairs:
            if k in o:raise ValueError(f'duplicate JSON key {k!r}')
            o[k]=v
        return o
    def no_constant(s): raise ValueError(f'invalid non-finite number: {s}')
    return json.loads(s,object_pairs_hook=unique,parse_constant=no_constant)


def emit(out,rows,prior=None):
    counts=Counter(r['result'] for r in rows)
    old_index={r['asset_id']:r for r in prior.get('assets',[]) if isinstance(r,dict) and string(r.get('asset_id'))} if isinstance(prior,dict) else {}
    for r in rows:
        old=old_index.get(r['asset_id'])
        if not old: r['recheck']={'new':True};continue
        now=r['proof'].get('scopes',{});prev=old.get('proof',{}).get('scopes',{})
        r['recheck']={'before':old.get('result'),'now':r['result'],'invalidated':[k for k,v in now.items() if prev.get(k)!=v],
                      'unchanged_scopes':[k for k,v in now.items() if prev.get(k)==v],
                      'resolved_issues':sorted(set(old.get('errors',[])+old.get('holds',[]))-set(r['errors']+r['holds'])),
                      'new_issues':sorted(set(r['errors']+r['holds'])-set(old.get('errors',[])+old.get('holds',[])))}
    payload={'report_version':2,'counts':dict(counts),'assets':rows}
    (out/'recheck.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'issues.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f); writer.writerow(['asset_id','status','issue','responsible','recheck_condition'])
        def cell(v):
            s=str(v or '')
            return "'"+s if s[:1] in ('=','+','-','@','\t','\r','\n') else s
        for r in rows:
            for v in r['errors']+r['holds'] or ['No recorded blocker']:
                writer.writerow(map(cell,[r['asset_id'],r['result'],v,r.get('responsible'),'Review affected scopes and current export']))
    esc=lambda s:html.escape(str(s))
    lines=['# 海报审查摘要','',f"PASS {counts['PASS']} · HOLD {counts['HOLD']} · FAIL {counts['FAIL']}",'','机器检查与人工结论分开。本报告不能证明事实正确或传播效果。','']
    common=Counter(v for r in rows for v in set(r['errors']+r['holds']))
    root_causes=[(v,n) for v,n in common.most_common() if n>1]
    if root_causes:
        lines += ['## 批次共性阻塞']+[f"- {n} 张：{v}（{', '.join(r['asset_id'] for r in rows if v in r['errors']+r['holds'])}）" for v,n in root_causes]+['']
    blocks=['<!doctype html><meta charset="utf-8"><title>Poster proofs</title><h1>审查校样</h1><p>青色：裁窗；橙色：保护区；品红：锁定区；红色：越界改动范围。</p>']
    for r in rows:
        label=r['asset_id']; status=r['result']
        lines.extend([f"## {label} · {status}",*('- '+v for v in r['errors']+r['holds']),''])
        i=r['line']; blocks.extend([f'<h2>{esc(label)} · {esc(status)}</h2>', '<ul>'+''.join(f'<li>{esc(s)}</li>' for s in r['errors']+r['holds'])+'</ul>'])
        for name in ('annotated','crop','difference'):
            f=f'{i:03}-{name}.png'
            if (out/f).exists():blocks.append(f'<a href="{f}"><img loading="lazy" src="{f}" alt="{name}" style="max-width:30vw;max-height:64vh"></a>')
    (out/'summary.md').write_text('\n'.join(lines),encoding='utf-8')
    (out/'proofs.html').write_text('\n'.join(blocks),encoding='utf-8')
    return payload


def png_fixture(p,w=1080,h=1440,change=None):
    """A real tiny-compressed RGBA fixture, generated locally, no reference photos."""
    def chunk(t,b):
        return struct.pack('>I',len(b))+t+b+struct.pack('>I',zlib.crc32(t+b))
    row=b'\0'+b'\xf1\xea\xdf\xff'*w
    rows=[row]*h
    if change:
        x,y=change;rows[y]=row[:x*4+1]+b'\0\0\0\xff'+row[x*4+5:]
    p.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(b''.join(rows)))+chunk(b'IEND',b''))


DRAFTS=[
 {'id':'jp','city':'東京','spot':'東京タワー','headline':'塔に明かりがともる','locale':'ja-JP','direction':'ltr','edition':'B','review':'draft'},
 {'id':'fr','city':'Montréal','spot':'Belvédère Kondiaronk','headline':'Au pied du mont Royal','locale':'fr-CA','direction':'ltr','edition':'B','review':'draft'},
 {'id':'ar','city':'دبي','spot':'خور دبي','headline':'خط على الماء','locale':'ar-AE','direction':'rtl','edition':'B','review':'draft'}]


def self_test():
    total=0
    def ck(condition):
        nonlocal total
        total+=1
        if not condition: raise AssertionError(f'test {total}')
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        d= DRAFTS[0]; fr=DRAFTS[1]; ar=DRAFTS[2]
        def one(row):return batch([row],root)[0]
        for r in DRAFTS:ck(one(r)['result']=='HOLD' and not one(r)['errors'])
        for row in (dict(ar,direction='ltr'),dict(fr,city='Montre\u0301al'),dict(d,headline='\u202eaaa'),dict(d,headline=' '),dict(d,coordinates='90°01′N 180°00′E'),dict(d,png_sha256='0'),dict(d,review='release-rady'),dict(d,source=' '),dict(d,asset_id='other'),dict(d,id=None,headline=None),dict(d,edition='A')):
            ck(one(row)['result']=='FAIL')
        ck(one(dict(d,locale='qqq-Zzzz'))['holds']!=[])
        ck(one(dict(d,coordinates='00°00′N 000°00′E'))['holds']!=[])
        ck(one(dict(d,status='release-ready',review='release-ready'))['intent']=='release-ready')
        ck(len(batch([None,d],root))==2 and batch([None,d],root)[0]['result']=='FAIL')
        ck(batch(d,root)[0]['asset_id']=='jp')
        ck(all(x['result']=='FAIL' for x in batch([d,d],root)))
        try: batch([],root); ck(False)
        except ValueError:ck(True)
        try: read_json('{"id":"a","id":"b"}');ck(False)
        except ValueError:ck(True)
        for c in ('33°52′S 151°13′E','90°00′N 180°00′W'):ck(valid_coordinates(c))
        ck(not valid_coordinates('25°13′N 055°60′E'))
        p=root/'a.png';png_fixture(p)
        b={'asset_id':'a','project':'generic','city_id':'CN-QD','city_local':'青岛','profile':'general','locale':'zh-CN',
           'direction':'ltr','copy_mode':'none','status':'release-ready','file':'a.png','file_sha256':filesha(p),'version':'1','channel':'square'}
        ck(one(b)['result']=='HOLD')
        scopes=one(b)['proof']['scopes']
        b['checks']={k:dict(result='PASS',reviewer='fixture, synthetic only',reviewed_at='2026-01-01',evidence='positive fixture',fingerprint=scopes[k]) for k in ('raster','layout')}
        ck(one(b)['result']=='PASS')
        ck(one(dict(b,file_sha256='0'*64))['result']=='FAIL')
        ck(one(dict(b,file='../a.png'))['result']=='FAIL')
        for n in ('copy_review','raster_review'):ck(one(dict(b,**{n:'HOLD'}))['result']=='HOLD')
        ck(one(dict(b,channel='poster'))['checks']['raster']=='PASS')
        ck(one(dict(b,channel='poster'))['checks']['layout']=='HOLD')
        c=dict(b,target_crop={'aspect':[1,1]},protected_regions={'title':[80,108,480,120],'credit':[20,1180,250,50]})
        ck(one(c)['proof']['crop_regions'][0]['retained']==.4)
        ck(one(c)['result']=='FAIL')
        c['protected_regions']['title']=[80,228,480,120]
        ck(all(x['retained']==1 for x in one(c)['proof']['crop_regions']))
        ck(one(c)['result']=='HOLD')
        c['target_crop']['offset']=[0,-90]
        ck(one(c)['proof']['crop_regions'][1]['retained']==0)
        svg=root/'a.svg';svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><g id="a"><text>青岛</text></g></svg>',encoding='utf8')
        ck(svg_structure(svg)['text']==1)
        ck(one(dict(b,svg_file='a.svg'))['result']=='HOLD')
        png_fixture(root/'next.png',change=(25,1200))
        alt=dict(c,mode='revise',file='next.png',file_sha256=filesha(root/'next.png'),before_file='a.png',target_crop=None,
                 allowed_regions=[[80,228,480,120]],locked_regions={'credit':[20,1180,250,50]})
        diff=one(alt)['proof'].get('diff')
        if diff:
            ck(diff['unexpected_pixels']==1 and diff['locked_changes'][0]['region']=='credit')
            ck(one(alt)['result']=='FAIL')
        else: ck(any('Pillow' in i for i in one(alt)['holds']))
        out=root/'out';out.mkdir(); result=batch([alt],root,out);emit(out,result)
        ck(all((out/name).is_file() for name in ('recheck.json','summary.md','issues.csv','proofs.html')))
    print(f'{total} self-tests passed. Synthetic checks only; no city, language or visual approval implied.')


def main():
    try:sys.stdout.reconfigure(encoding='utf-8',errors='backslashreplace')
    except AttributeError:pass
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest',nargs='?',help='JSON file or - for stdin')
    p.add_argument('--asset-root',type=Path,help='override relative asset root')
    p.add_argument('--self-test',action='store_true')
    p.add_argument('--report-dir',type=Path,help='NEW folder; never overwrites a report')
    p.add_argument('--previous-report',type=Path,help='compare check fingerprints; does not auto-approve')
    p.add_argument('--require-release',action='store_true')
    p.add_argument('--json',action='store_true')
    args=p.parse_args()
    try:
        if args.self_test:self_test()
        if not args.manifest:return 0 if args.self_test else p.error('provide a JSON manifest, - or --self-test')
        m=Path(args.manifest)
        doc=read_json(sys.stdin.buffer.read().decode('utf-8-sig') if args.manifest=='-' else m.read_text(encoding='utf-8-sig'))
        root=(args.asset_root or (m.parent if args.manifest!='-' else Path.cwd())).resolve()
        prior=read_json(args.previous_report.read_text(encoding='utf-8-sig')) if args.previous_report else None
        if args.report_dir:args.report_dir.mkdir(parents=True,exist_ok=False)
        rows=batch(doc,root,args.report_dir)
        if args.report_dir:emit(args.report_dir,rows,prior)
        if args.json:print(json.dumps(rows,ensure_ascii=False,indent=2))
        else:
            for r in rows:print(f"{r['asset_id']}: {r['result']} | "+'; '.join(r['errors']+r['holds']+r['notes']))
            print('No automated assertion of landmark facts, copy quality, or visual approval.')
        return int(any(r['result']=='FAIL' or ((args.require_release or r['intent']=='release-ready') and r['result']!='PASS') for r in rows))
    except (OSError,ValueError,TypeError,AssertionError) as e:
        print(f'Preflight error: {e}',file=sys.stderr);return 2

if __name__=='__main__':raise SystemExit(main())
