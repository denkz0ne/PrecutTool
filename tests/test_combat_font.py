import numpy as np
import tempfile
import zipfile
from pathlib import Path
from bf_highlight.review.combat_font import read_glyph_run


def atlas():
    a=np.zeros((128,128),np.uint8)
    patterns={'A':['01110','10001','10001','11111','10001','10001','10001','00000'], 'B':['11110','10001','10001','11110','10001','10001','11110','00000']}
    for c,rows in patterns.items():
        n=ord(c);a[n//16*8:n//16*8+8,n%16*8:n%16*8+5]=np.array([[int(v) for v in row] for row in rows])*255
    return a


def test_font_matching_retains_vertical_baseline_and_measured_scores():
    a=atlas();mask=np.zeros((26,34),bool)
    for index,c in enumerate('AB'):
        import cv2
        n=ord(c);g=a[n//16*8:n//16*8+8,n%16*8:n%16*8+5]
        mask[3:23,index*18:index*18+12]=cv2.resize(g,(12,20),interpolation=cv2.INTER_NEAREST)>0
    result=read_glyph_run(mask,a,allowed='AB',scales=[2.5])
    assert result['text']=='AB'
    assert result['min_iou']==1
    assert result['min_margin']>0


def test_equal_glyph_templates_or_unmatched_pixels_abstain():
    a=atlas();n=ord('A');other=ord('B');a[other//16*8:other//16*8+8,other%16*8:other%16*8+8]=a[n//16*8:n//16*8+8,n%16*8:n%16*8+8]
    import cv2
    mask=np.zeros((26,12),bool);mask[3:23]=cv2.resize(a[n//16*8:n//16*8+8,n%16*8:n%16*8+5],(12,20),interpolation=cv2.INTER_NEAREST)>0
    assert read_glyph_run(mask,a,allowed='AB',scales=[2.5])['text'] is None


def test_clipped_owner_alias_needs_matching_visible_glyph_and_unique_suffix():
    from bf_highlight.review.combat_font import font_panel_tokens
    import cv2
    a=atlas();mask=np.zeros((26,90),bool)
    for index,c in enumerate('ABABAB'):
        n=ord(c);g=a[n//16*8:n//16*8+8,n%16*8:n%16*8+5]
        mask[3:23,index*15:index*15+12]=cv2.resize(g,(12,20),interpolation=cv2.INTER_NEAREST)>0
    panel=np.zeros((26,86,3),np.uint8);panel[mask[:,4:]]=[20,200,20]
    result=font_panel_tokens(panel,a,0,0,{'player_aliases':['ABABAB']})
    assert result[0]['text']=='ABABAB'
    assert result[0]['clipped_alias']
    ambiguous=font_panel_tokens(panel,a,0,0,{'player_aliases':['ABABAB','BBABAB']})
    assert ambiguous[0]['text']==''
    assert ambiguous[0]['unreadable_name']


def test_font_source_reads_atlas_directly_from_local_minecraft_jar():
    from bf_highlight.review.combat_font import load_font_atlas
    import cv2
    source=atlas();ok,png=cv2.imencode('.png',source);assert ok
    with tempfile.TemporaryDirectory() as folder:
        jar=Path(folder)/'client.jar'
        with zipfile.ZipFile(jar,'w') as archive:archive.writestr('assets/minecraft/textures/font/ascii.png',png.tobytes())
        result=load_font_atlas(jar)
        assert result.shape==(128,128)
        assert np.array_equal(result,source)
