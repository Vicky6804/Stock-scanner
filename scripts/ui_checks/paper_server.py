from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[2]
OUT = str(REPO / 'artifacts/ui_checks') + '/'; _P(OUT).mkdir(parents=True, exist_ok=True)          # screenshots go here, outside git
import sys
from pathlib import Path
sys.path.insert(0, str(REPO))
from app import nse_paper
nse_paper.DB_PATH = Path(OUT + 'paper_test.sqlite3')
import uvicorn
from app.main import app
uvicorn.run(app, host='127.0.0.1', port=8011, log_level='warning')
