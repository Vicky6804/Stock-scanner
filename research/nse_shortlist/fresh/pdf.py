import sys, re
from pathlib import Path
try: import pypdf as P
except ImportError: import PyPDF2 as P
for f in sorted(Path(sys.argv[1]).glob('prs*.pdf')):
    try: t = '\n'.join((p.extract_text() or '') for p in P.PdfReader(str(f)).pages)
    except Exception as e: print(f.name, 'unreadable', type(e).__name__); continue
    f.with_suffix('.txt').write_text(t, encoding='utf-8'); n = [m.start() for m in re.finditer(r'(?i)nifty\s*500\b', t)]; print(f.name, len(t), 'characters,', len(n), 'mentions of NIFTY 500')
