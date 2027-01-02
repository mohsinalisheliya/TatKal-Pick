"""Run after the other three:  python patch_stickers4.py apps/stickers/templates/stickers/designer.html
Adds: image Fit / Fill / Stretch to the sticker, +10% / -10% buttons, and more room round the sticker so corners can always be grabbed."""
import sys, shutil
path = sys.argv[1] if len(sys.argv) > 1 else 'stickers/templates/stickers/designer.html'
s = open(path, encoding='utf-8').read()
if 'st-rh' not in s:
    sys.exit('Run patch_stickers.py, 2 and 3 first.')
if 'istretch' in s:
    sys.exit('Already patched.')
shutil.copy(path, path + '.bak4')
for old, new in [('      h += \'<button type="button" id="p-repl" class="st-btn sm w-full"><i class="fa-solid fa-image"></i> Replace image</button>\';', '      h += \'<button type="button" id="p-repl" class="st-btn sm w-full"><i class="fa-solid fa-image"></i> Replace image</button>\';\n      h += \'<div><span class="st-lbl">Make image fit the sticker</span><div class="grid grid-cols-3 gap-1"><button type="button" class="st-btn sm" data-act="ifit" title="Whole image, as big as possible, nothing cut off">Fit</button><button type="button" class="st-btn sm" data-act="ifill" title="Covers the whole sticker, edges may be cropped">Fill</button><button type="button" class="st-btn sm" data-act="istretch" title="Stretched to the sticker shape">Stretch</button></div><div class="grid grid-cols-2 gap-1 mt-1"><button type="button" class="st-btn sm" data-act="small"><i class="fa-solid fa-minus"></i> 10%</button><button type="button" class="st-btn sm" data-act="big"><i class="fa-solid fa-plus"></i> 10%</button></div></div>\';'), ("    if (a === 'r0') e.rot = 0;", "    if (a === 'r0') e.rot = 0;\n    if (a === 'ifit' || a === 'ifill' || a === 'istretch') { e.x = 0; e.y = 0; e.w = S.w; e.h = S.h; e.fit = a === 'ifit' ? 'contain' : a === 'ifill' ? 'cover' : 'fill'; e.rot = 0; }\n    if (a === 'big' || a === 'small') { var f = a === 'big' ? 1.1 : 1 / 1.1, cx = e.x + e.w / 2, cy = e.y + e.h / 2; e.w = r2(e.w * f); e.h = r2(e.h * f); e.x = r2(cx - e.w / 2); e.y = r2(cy - e.h / 2); }"), ('margin:28px;width:', 'margin:56px;width:'), ('st.clientWidth - 70, ah = st.clientHeight - 70;', 'st.clientWidth - 124, ah = st.clientHeight - 124;')]:
    if s.count(old) != 1:
        sys.exit('Could not find the expected text, nothing changed. Send me this file.')
    s = s.replace(old, new)
open(path, 'w', encoding='utf-8').write(s)
print('Done. Backup saved as ' + path + '.bak4')