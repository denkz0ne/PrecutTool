"""Optional deterministic glyph evidence from a locally provisioned font atlas.

The atlas is never bundled or downloaded. Scores are measured bitmap IoU and
runner-up margins, not calibrated identity probabilities.
"""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import string
import zipfile
import cv2
import numpy as np


@lru_cache(maxsize=2)
def _load_atlas(path,mtime):
    source=Path(path)
    if source.suffix.lower()=='.jar':
        with zipfile.ZipFile(source) as archive:
            try: raw=archive.read('assets/minecraft/textures/font/ascii.png')
            except KeyError as exc: raise ValueError('Minecraft client JAR does not contain the Java pixel-font atlas.') from exc
        image=cv2.imdecode(np.frombuffer(raw,dtype=np.uint8),cv2.IMREAD_UNCHANGED)
    else:image=cv2.imread(path,cv2.IMREAD_UNCHANGED)
    if image is None or image.shape[:2]!=(128,128):raise ValueError('Font atlas must be a 128 by 128 local image.')
    return image[:,:,3] if image.ndim==3 and image.shape[2]==4 else (cv2.cvtColor(image,cv2.COLOR_BGR2GRAY) if image.ndim==3 else image)


def load_font_atlas(path):
    file=Path(path);return _load_atlas(str(file.resolve()),file.stat().st_mtime_ns)


def _runs(mask):
    runs=[];start=None
    for i,on in enumerate(mask.any(axis=0).tolist()+[False]):
        if on and start is None:start=i
        if not on and start is not None:runs.append((start,i));start=None
    return runs


def read_glyph_run(mask,atlas,allowed=string.ascii_letters+string.digits+'_+',scales=None,min_iou=.55,min_margin=.04):
    mask=np.asarray(mask,dtype=bool);atlas=np.asarray(atlas)>0
    scales=scales or np.arange(1.5,4.05,.05)
    matches=[]
    for left,right in _runs(mask):
        glyph=mask[:,left:right];scores=[]
        for character in allowed:
            n=ord(character);template=atlas[n//16*8:n//16*8+8,n%16*8:n%16*8+8]
            yy,xx=np.nonzero(template)
            if len(xx)==0:continue
            template=template[:,xx.min():xx.max()+1];best=0.
            for scale in scales:
                height=round(8*scale)
                if abs(template.shape[1]*scale-glyph.shape[1])>1.2 or height>glyph.shape[0]:continue
                enlarged=cv2.resize(template.astype(np.uint8),(glyph.shape[1],height),interpolation=cv2.INTER_NEAREST)>0
                for offset in range(min(8,glyph.shape[0]-height)+1):
                    candidate=np.zeros_like(glyph);candidate[offset:offset+height]=enlarged
                    union=np.count_nonzero(candidate|glyph)
                    score=np.count_nonzero(candidate&glyph)/union if union else 0.
                    best=max(best,score)
            scores.append((best,character))
        scores.sort(reverse=True)
        best=scores[0] if scores else (0.,None);runner=scores[1][0] if len(scores)>1 else 0.
        matches.append({'character':best[1],'iou':float(best[0]),'margin':float(best[0]-runner),'x':left,'width':right-left})
    accepted=bool(matches and all(g['iou']>=min_iou and g['margin']>=min_margin for g in matches))
    return {'text':''.join(g['character'] for g in matches) if accepted else None,'glyphs':matches,'min_iou':min((g['iou'] for g in matches),default=None),'min_margin':min((g['margin'] for g in matches),default=None)}


def _clipped_alias(mask,result,atlas,aliases):
    glyphs=result['glyphs']
    if len(glyphs)<6 or any(g['iou']<.55 or g['margin']<.04 for g in glyphs[1:]):return None
    suffix=''.join(g['character'] for g in glyphs[1:])
    matches=[a for a in aliases if len(a)==len(glyphs) and a[1:]==suffix]
    if len(matches)!=1:return None
    alias=matches[0];n=ord(alias[0]);template=atlas[n//16*8:n//16*8+8,n%16*8:n%16*8+8]>0
    yy,xx=np.nonzero(template)
    if not len(xx):return None
    template=template[:,xx.min():xx.max()+1];glyph=mask[:,glyphs[0]['x']:glyphs[0]['x']+glyphs[0]['width']];best=0.
    for scale in np.arange(1.5,4.05,.05):
        width=round(template.shape[1]*scale);height=round(8*scale)
        if not glyph.shape[1]<=width<=glyph.shape[1]*2 or height>glyph.shape[0]:continue
        resized=cv2.resize(template.astype(np.uint8),(width,height),interpolation=cv2.INTER_NEAREST)>0
        resized=resized[:,width-glyph.shape[1]:]
        for offset in range(min(8,glyph.shape[0]-height)+1):
            candidate=np.zeros_like(glyph);candidate[offset:offset+height]=resized
            union=np.count_nonzero(candidate|glyph)
            best=max(best,np.count_nonzero(candidate&glyph)/union if union else 0.)
    if best<.55:return None
    return {'text':alias,'min_iou':min(best,min(g['iou'] for g in glyphs[1:])), 'glyphs':glyphs,'min_margin':min(g['margin'] for g in glyphs[1:]),'clipped_alias':True}


def font_panel_tokens(panel,atlas,x,y,settings):
    hsv=cv2.cvtColor(panel,cv2.COLOR_BGR2HSV)
    # Saturated names and bright white owner/assist text both carry roles.
    foreground=((hsv[:,:,1]>60)&(hsv[:,:,2]>65)) | (panel.min(axis=2)>160)
    runs=_runs(foreground);words=[]
    for a,b in runs:
        if words and a-words[-1][1]<=max(4,panel.shape[0]*.18):words[-1][1]=b
        else:words.append([a,b])
    tokens=[]
    for a,b in words:
        result=read_glyph_run(foreground[:,a:b],atlas,min_iou=float(settings.get('font_min_iou',.55)),min_margin=float(settings.get('font_min_margin',.04)))
        if not result['text'] and x+a==0:
            alias=_clipped_alias(foreground[:,a:b],result,atlas,settings.get('player_aliases',[]))
            if alias:result=alias
        if not result['text']:
            if len(result['glyphs'])<2:continue
            tokens.append({'text':'','unreadable_name':True,'candidate_text':''.join(g['character'] or '?' for g in result['glyphs']),'confidence':result['min_iou'],'bbox':[int(x+a),int(y),int(b-a),int(panel.shape[0])],'glyphs':result['glyphs'],'font_min_margin':result['min_margin']})
            continue
        tokens.append({'text':result['text'],'confidence':result['min_iou'],'confidence_basis':'minimum_glyph_bitmap_iou','font_match_accepted':True,'clipped_alias':bool(result.get('clipped_alias')),'glyphs':result['glyphs'],'font_min_margin':result['min_margin'],'bbox':[int(x+a),int(y),int(b-a),int(panel.shape[0])]})
    return tokens
