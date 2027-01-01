"""Sticker Print: show only the stickers YOU made in the saved list.
Product labels, storage-box labels and FBP labels are no longer listed (and not offered in the queue list).
Run:   python patch_stickers10.py apps/stickers/templates/stickers/designer.html"""
import sys, shutil
if len(sys.argv) < 2: sys.exit('Usage: python patch_stickers10.py apps/stickers/templates/stickers/designer.html')
p = sys.argv[1]; t = open(p, encoding='utf-8').read()
if 'function mine()' in t: sys.exit('Already patched.')
for o, n in [('  function renderSaved() {\n', '  function mine() { return designs.filter(function (d) { return !d.kind; }); }   /* ready-made labels (product, box, FBP) are not listed */\n  function renderSaved() {\n'), ('if (!designs.length) { box.innerHTML = \'<div class="text-xs text-slate-400 py-2">No saved stickers yet.', 'if (!mine().length) { box.innerHTML = \'<div class="text-xs text-slate-400 py-2">No saved stickers yet.'), ("    designs.forEach(function (d) {\n      var r = document.createElement('div'); r.className = 'st-item'", "    mine().forEach(function (d) {\n      var r = document.createElement('div'); r.className = 'st-item'"), ("$('pq-add').innerHTML = designs.map(function (d) {", "$('pq-add').innerHTML = mine().map(function (d) {")]:
    if t.count(o) != 1: sys.exit('Could not find the expected text, nothing changed. Send me this file.')
    t = t.replace(o, n)
shutil.copy(p, p + '.bak10b'); open(p, 'w', encoding='utf-8').write(t); print('Done. Backup saved as ' + p + '.bak10b')