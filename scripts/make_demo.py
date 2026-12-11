#!/usr/bin/env python3
"""Generate five clearly fictional posters and two independent review folders."""
import argparse
import json
from pathlib import Path
from check_locale import batch, emit, filesha

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('output',type=Path);args=p.parse_args()
    try:from PIL import Image,ImageDraw
    except ImportError:p.exit(2,'Demo requires Pillow: python -m pip install Pillow\n')
    root=args.output.resolve();root.mkdir(parents=True,exist_ok=False)
    def mock(name,top,color,wrong=False):
        im=Image.new('RGB',(1080,1440),'#eee6d8');d=ImageDraw.Draw(im)
        d.rectangle((80,top,559,top+119),fill=color)
        d.polygon([(125,884),(215,603),(435,850),(635,480),(950,884)],fill=color)
        d.rectangle((20,1180,269,1229),fill='#211f21' if not wrong else '#994441')
        d.text((95,top+31),'SYNTHETIC / '+name,fill='white')
        d.text((70,1290),'Fictional sample. No geographic or design approval.',fill='#373132')
        im.save(root/(name+'.png'))
    for name,y,col,wrong in [('A-before',108,'#24566e',False),('A-after',228,'#24566e',False),
        ('B-origin',240,'#4d5d54',False),('B-bad',240,'#4d5d54',True),('C',240,'#64577b',False),
        ('D',240,'#a26959',False),('E',240,'#373945',False)]:
        # Keep original B documents visually the same except the credit block.
        mock(name,y,col,wrong)
    for variant in ('B-bad','B-fixed'):
        with Image.open(root/'B-origin.png') as im:
            im=im.copy();d=ImageDraw.Draw(im)
            d.rectangle((120,320,180,330),fill='#ad8272')
            if variant=='B-bad':d.rectangle((20,1180,269,1229),fill='#994441')
            im.save(root/(variant+'.png'))
    def row(i,filename,lang='en-US',**changes):
        d=dict(asset_id=i,project='synthetic five-poster demo',city_id=i,city_local='Example '+i,
            profile='general',version='1',channel='illustrative proof',status='release-ready',
            locale=lang,direction='rtl' if lang=='ar-AE' else 'ltr',copy_mode='none',
            file=filename+'.png',file_sha256=filesha(root/(filename+'.png')))
        return {**d,**changes}
    crop=dict(target_crop={'aspect':[1,1]},protected_regions={'title':[80,108,480,120],'credit':[20,1180,250,50]})
    b=dict(mode='revise',before_file='B-origin.png',allowed_regions=[[100,295,300,100]],locked_regions={'credit':[20,1180,250,50]})
    docs=[row('A','A-before',**crop),row('B','B-bad',**b),
        row('C','C',spot_local='Example riverbank',name_source='https://example.org/place',coordinates='31°13′N 121°28′E',point_type='viewpoint'),
        row('D','D','ar-AE',copy_mode='with-copy',headline='مثال توضيحي'),
        row('E','E')]
    sig=batch(docs,root)[4]['proof']['scopes']
    docs[4]['checks']={k:dict(result='PASS',reviewer='Synthetic fixture only',reviewed_at='2026-01-01',evidence='Synthetic positive control; not a design or city approval',fingerprint=sig[k]) for k in ('raster','layout')}
    def run(records,n,prior=None):
        folder=root/n;folder.mkdir()
        (root/(n+'.json')).write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
        return emit(folder,batch(records,root,folder),prior)
    first=run(docs,'review-01')
    crop['protected_regions']={'title':[80,228,480,120],'credit':[20,1180,250,50]}
    revised=[row('A','A-after',**crop),row('B','B-fixed',**b),*docs[2:]]
    second=run(revised,'review-02',first)
    assert first['counts']=={'FAIL':2,'HOLD':2,'PASS':1}, first['counts']
    assert second['counts']=={'HOLD':4,'PASS':1}, second['counts']
    assert not second['assets'][1]['proof']['diff']['locked_changes']
    assert second['assets'][0]['proof']['crop_regions'][0]['retained']==1
    print('Synthetic first review: 2 FAIL, 2 HOLD, 1 PASS. Revision: crop and changed credit repaired; 4 HOLD, 1 PASS.')
if __name__=='__main__':main()
