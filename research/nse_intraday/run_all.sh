#!/usr/bin/env bash
# Rebuilds the data and all candidate trades. Stops before any result is computed. usage: bash run_all.sh [processes]
set -e; cd "$(dirname "$0")"; N=${1:-6}; export PYTHONIOENCODING=utf-8 PYTHONWARNINGS=ignore
[ -f store/universe.json ] || python -u s1_daily.py ../../data/archive-nse/catalog.json
python make_meta.py
for try in 1 2 3; do python -u s0_bars.py 6 > store/s0.log 2>&1 && break; tail -1 store/s0.log; sleep 60; [ $try = 3 ] && exit 1; done; tail -1 store/s0.log          # finished stocks are kept, so a retry carries on
python run_pass.py smoke --limit 6 > store/smoke.log 2>&1; tail -1 store/smoke.log; rm -rf store/cand_smoke store/dayinfo_smoke.pkl
for TAG in base delay1; do
  D=0; [ $TAG = delay1 ] && D=1
  pids=(); for ((i = 0; i < N; i++)); do python -u run_pass.py ${TAG}_p$i --part $i/$N --delay $D > store/pass_${TAG}_$i.log 2>&1 & pids+=($!); done
  for p in "${pids[@]}"; do wait $p; done
  python merge_parts.py $TAG $N
done
