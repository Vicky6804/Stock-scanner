"""The app on port 8011 with a copy of the saved algos and reports; the live price recorder stays off."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import sys; sys.path.insert(0, str(REPO))
from pathlib import Path
from app import nse_algo, nse_recorder
nse_algo.STORE = Path(__file__).resolve().parent / 'studio.json'; nse_recorder.start = lambda *a, **k: None
import uvicorn; from app.main import app; uvicorn.run(app, host='127.0.0.1', port=8011, log_level='warning')
