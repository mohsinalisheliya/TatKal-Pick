"""Run after the other seven:  python patch_stickers8.py apps/stickers/templates/stickers/designer.html
Adds the tick box "Choose the paper in the print window" - prints the way Word does (fixes sideways label prints)."""
import sys, shutil
path = sys.argv[1] if len(sys.argv) > 1 else 'stickers/templates/stickers/designer.html'
s = open(path, encoding='utf-8').read()
if 'pm-pr' not in s:
    sys.exit('Run the earlier patches (1 to 7) first.')
if 'pm-auto' in s:
    sys.exit('Already patched.')
for old, new in [('          <label class="flex items-center gap-2 mt-2 text-xs font-bold text-slate-600 dark:text-slate-300 cursor-pointer"><input id="pm-cut"', '          <label class="flex items-start gap-2 mt-3 text-xs font-bold text-slate-700 dark:text-slate-200 cursor-pointer rounded-xl border border-amber-500/40 bg-amber-500/10 p-2.5"><input id="pm-auto" type="checkbox" class="accent-amber-500 mt-0.5"><span>Choose the paper in the print window <span class="font-semibold text-slate-500">(tick this for your label printer: it prints the same way as Word)</span></span></label>\n          <label class="flex items-center gap-2 mt-2 text-xs font-bold text-slate-600 dark:text-slate-300 cursor-pointer"><input id="pm-cut"'), ("var PS = ['pm-pr',", "var PS = ['pm-auto', 'pm-pr',"), ("'pm-rot': '0', 'pm-pr': '0',", "'pm-rot': '0', 'pm-pr': '0', 'pm-auto': false,"), ("var css = LABEL_CSS + '@page{size:' + b.pw + 'mm ' + b.ph + 'mm;margin:0}", "var css = LABEL_CSS + '@page{' + ($('pm-auto').checked ? '' : 'size:' + b.pw + 'mm ' + b.ph + 'mm;') + 'margin:0}"), ("$('pm-info').textContent = b.note;", "$('pm-info').textContent = b.note + ($('pm-auto').checked ? ' \\u00b7 pick this paper size in the print window' : '');")]:
    if s.count(old) != 1:
        sys.exit('Could not find the expected text, nothing changed. Send me this file.')
    s = s.replace(old, new)
shutil.copy(path, path + '.bak8')
open(path, 'w', encoding='utf-8').write(s)
print('Done. Backup saved as ' + path + '.bak8')     