"""Run after the other four:  python patch_stickers5.py apps/stickers/templates/stickers/designer.html
Images keep their own format (PNG stays PNG, transparent stays transparent). Only huge files are shrunk."""
import sys, shutil
path = sys.argv[1] if len(sys.argv) > 1 else 'stickers/templates/stickers/designer.html'
s = open(path, encoding='utf-8').read()
if 'keep the file exactly as it is' in s:
    sys.exit('Already patched.')
OLD = "        var max = 1400, sc = Math.min(1, max / Math.max(im.width, im.height));\n        var c = document.createElement('canvas'); c.width = Math.round(im.width * sc); c.height = Math.round(im.height * sc);\n        var g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(im, 0, 0, c.width, c.height);\n        var src = /png|gif|webp|svg/i.test(f.type) ? c.toDataURL('image/png') : c.toDataURL('image/jpeg', 0.9);\n        var ar = c.width / c.height;\n"
NEW = "        /* keep the file exactly as it is (PNG stays PNG, transparency stays); only shrink very large files */\n        var iw = im.naturalWidth || im.width || 300, ih = im.naturalHeight || im.height || 300;\n        var png = /png|gif|webp|svg/i.test(f.type) || /\\.(png|gif|webp|svg)$/i.test(f.name);\n        var src = rd.result, ar = iw / ih;\n        if (!/svg/i.test(f.type) && (Math.max(iw, ih) > 2400 || rd.result.length > 5000000)) {\n          var sc = Math.min(1, 2000 / Math.max(iw, ih));\n          var c = document.createElement('canvas'); c.width = Math.round(iw * sc); c.height = Math.round(ih * sc);\n          var g = c.getContext('2d');\n          if (png) { g.drawImage(im, 0, 0, c.width, c.height); src = c.toDataURL('image/png'); }\n          else { g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(im, 0, 0, c.width, c.height); src = c.toDataURL('image/jpeg', 0.95); }\n        }\n"
if s.count(OLD) != 1:
    sys.exit('Could not find the expected text, nothing changed. Send me this file.')
shutil.copy(path, path + '.bak5')
open(path, 'w', encoding='utf-8').write(s.replace(OLD, NEW))
print('Done. Backup saved as ' + path + '.bak5')