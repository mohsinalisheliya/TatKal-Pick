"""Run after the other six:  python patch_stickers7.py apps/stickers/templates/stickers/designer.html
Adds "Turn whole page" (90 right / 90 left / upside down) for printers that print the page sideways."""
import sys, shutil
path = sys.argv[1] if len(sys.argv) > 1 else 'stickers/templates/stickers/designer.html'
s = open(path, encoding='utf-8').read()
if 'st-prof' not in s:
    sys.exit('Run the earlier patches (1 to 6) first.')
if 'pm-pr' in s:
    sys.exit('Already patched.')
for old, new in [('            <label><span class="st-lbl">Shift right mm</span>', '            <label class="col-span-2"><span class="st-lbl">Turn whole page (use if it prints sideways or upside down)</span><select id="pm-pr" class="st-in"><option value="0">Normal</option><option value="cw">Turn 90&deg; right</option><option value="ccw">Turn 90&deg; left</option><option value="180">Upside down (180&deg;)</option></select></label>\n            <label><span class="st-lbl">Shift right mm</span>'), ("var PS = ['pm-pw', 'pm-ph',", "var PS = ['pm-pr', 'pm-pw', 'pm-ph',"), ("'pm-rot': '0', 'pm-rgap': '0',", "'pm-rot': '0', 'pm-pr': '0', 'pm-rgap': '0',"), ('      var cwid = r2(cols * cw + (cols - 1) * gap), chei = r2(ch + rgap);', "      var pr = $('pm-pr').value;\n      var cwid = r2(cols * cw + (cols - 1) * gap), chei = r2(ch + rgap);"), ('        pg.appendChild(row); pages.push(pg);', '        pg.appendChild(row); pages.push(turnPage(pg, pw, ph, pr));'), ("      note = 'Paper size to choose: '", "      if (pr === 'cw' || pr === 'ccw') { var tt = pw; pw = ph; ph = tt; }\n      note = 'Paper size to choose: '"), ('  function build() {', "  /* turns a whole printed page (all the stickers on it) 90 / 180 degrees */\n  function turnPage(pg, pw, ph, pr) {\n    if (!pr || pr === '0') return pg;\n    var o = document.createElement('div'); o.className = 'pg';\n    var half = pr === '180';\n    o.style.cssText = 'position:relative;overflow:hidden;width:' + (half ? pw : ph) + 'mm;height:calc(' + (half ? ph : pw) + 'mm - 0.1mm);';\n    pg.className = ''; pg.style.width = pw + 'mm'; pg.style.height = ph + 'mm'; pg.style.position = 'absolute'; pg.style.transformOrigin = '0 0';\n    if (pr === 'cw') { pg.style.transform = 'rotate(90deg)'; pg.style.left = ph + 'mm'; pg.style.top = '0'; }\n    else if (pr === 'ccw') { pg.style.transform = 'rotate(-90deg)'; pg.style.left = '0'; pg.style.top = pw + 'mm'; }\n    else { pg.style.transformOrigin = '50% 50%'; pg.style.transform = 'rotate(180deg)'; pg.style.left = '0'; pg.style.top = '0'; }\n    o.appendChild(pg); return o;\n  }\n  function build() {")]:
    if s.count(old) != 1:
        sys.exit('Could not find the expected text, nothing changed. Send me this file.')
    s = s.replace(old, new)
shutil.copy(path, path + '.bak7')
open(path, 'w', encoding='utf-8').write(s)
print('Done. Backup saved as ' + path + '.bak7')