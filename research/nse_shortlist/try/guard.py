"""Runs the given tests and reports every read or write of the real data file."""
from pathlib import Path as _P; REPO = _P(__file__).resolve().parents[3]          # the project folder
import sys, pathlib, builtins, traceback, pytest
sys.path.insert(0, str(REPO)); from app import nse_algo as A
real = A.STORE.resolve(); hits = {'read': 0, 'write': 0}; load, save = A._load, A._save
def spy(kind, fn):
    def run(*a):
        if A.STORE.resolve() == real:
            hits[kind] += 1
            if hits[kind] <= 3: print(f'\n{kind} of the real file from', [f'{f.filename.split(chr(92))[-1]}:{f.lineno}' for f in traceback.extract_stack() if 'test' in f.filename and 'scratchpad' not in f.filename][-1:])
        return fn(*a)
    return run
A._load, A._save = spy('read', load), spy('write', save); code = pytest.main(['-q', '-W', 'ignore', '-p', 'no:cacheprovider', '-s', *sys.argv[1:]]); print('real file:', hits, '| exit', code)
