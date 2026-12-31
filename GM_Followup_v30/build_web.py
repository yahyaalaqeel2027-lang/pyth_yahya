"""يدمج register.js و theme.css وخط Cairo داخل index.html (ملف واحد تحمّله نافذة سطح المكتب)."""
import re
from pathlib import Path
WEB = Path(__file__).resolve().parent / 'web'
page = (WEB / 'index.html').read_text(encoding='utf-8')
for tag, source in (('motionlib', 'motion.js'), ('motioncss', 'motion.css'), ('motionui', 'motion-ui.js'), ('reportsjs', 'reports.js'), ('reportscss', 'reports.css'), ('icons', 'icons.js'), ('ux', 'ux.js'), ('prefs', 'prefs.js'), ('windows', 'windows.js'), ('register', 'register.js'), ('theme', 'theme.css'), ('fonts', 'fonts.css')):
    body = (WEB / source).read_text(encoding='utf-8')
    page, count = re.subn(rf'(/\*<{tag}>\*/\n).*?(/\*</{tag}>\*/)', lambda m: m[1] + body + m[2], page, flags=re.S)
    assert count == 1, tag
(WEB / 'index.html').write_text(page, encoding='utf-8')
