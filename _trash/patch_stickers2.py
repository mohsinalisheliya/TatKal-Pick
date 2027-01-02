"""Run AFTER patch_stickers.py:  python patch_stickers2.py stickers\\templates\\stickers\\designer.html
Adds: Paper width / Paper height (set them to your printer paper, e.g. 105 x 25) - the stickers are centred on it."""
import sys, shutil
path = sys.argv[1] if len(sys.argv) > 1 else 'stickers/templates/stickers/designer.html'
s = open(path, encoding='utf-8').read()
if 'pm-rot' not in s:
    sys.exit('Run patch_stickers.py first, then this one.')
if 'pm-pw' in s:
    sys.exit('Already patched.')
shutil.copy(path, path + '.bak2')
for old, new in [('            <label><span class="st-lbl">Shift right mm</span>', '            <label><span class="st-lbl">Paper width mm</span><input id="pm-pw" type="number" min="0" max="300" step="0.5" placeholder="auto" class="st-in"></label>\n            <label><span class="st-lbl">Paper height mm</span><input id="pm-ph" type="number" min="0" max="400" step="0.5" placeholder="auto" class="st-in"></label>\n            <label><span class="st-lbl">Shift right mm</span>'), ('      pw = r2(cols * cw + (cols - 1) * gap); ph = r2(ch + rgap);\n', "      var cwid = r2(cols * cw + (cols - 1) * gap), chei = r2(ch + rgap);\n      pw = num($('pm-pw').value, 0) || cwid; ph = num($('pm-ph').value, 0) || chei;\n      var offx = r2((pw - cwid) / 2), offy = r2((ph - chei) / 2);\n"), ("left:' + sx + 'mm;top:' + sy + 'mm;display:flex;", "left:' + r2(sx + offx) + 'mm;top:' + r2(sy + offy) + 'mm;display:flex;"), ("var PS = ['pm-cols', 'pm-gap',", "var PS = ['pm-pw', 'pm-ph', 'pm-cols', 'pm-gap',")]:
    if s.count(old) != 1:
        sys.exit('Could not find the expected text, nothing changed. Send me this file.')
    s = s.replace(old, new)
open(path, 'w', encoding='utf-8').write(s)
print('Done. Backup saved as ' + path + '.bak2')  