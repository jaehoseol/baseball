"""Season-by-season check against Retrosheet: byte round trip + state engine vs Game Log.

    python scripts/sweep_seasons.py WORKDIR RESULTS.jsonl FIRST_YEAR LAST_YEAR

Downloads ``events/<year>eve.zip`` and ``gamelogs/gl<year>.zip`` (needs ``curl``) into WORKDIR,
checks them, appends one JSON line per season to RESULTS.jsonl and deletes the downloaded files.
Retrosheet data carries the notice in the README; do not commit what this downloads.
"""

import glob, json, os, shutil, subprocess, sys, time, zipfile
from baseball.retro import EventFile
from baseball.retro.gamelog import read_gamelog
from baseball.retro.validate import validate_files

WORK = sys.argv[1]
OUT = sys.argv[2]
years = range(int(sys.argv[3]), int(sys.argv[4]) + 1)


def fetch(url, dest):
    r = subprocess.run(["curl", "-s", "-m", "120", "-o", dest, "-w", "%{http_code}", url], capture_output=True, text=True)
    return r.stdout.strip()


for y in years:
    d = os.path.join(WORK, str(y))
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d + "/ev"); os.makedirs(d + "/gl")
    rec = {"year": y}
    t0 = time.time()
    c1 = fetch(f"https://www.retrosheet.org/events/{y}eve.zip", f"{d}/eve.zip")
    c2 = fetch(f"https://www.retrosheet.org/gamelogs/gl{y}.zip", f"{d}/gl.zip")
    rec["http"] = [c1, c2]
    if c1 != "200":
        rec["skipped"] = "no event zip"
        open(OUT, "a").write(json.dumps(rec) + "\n"); shutil.rmtree(d, ignore_errors=True); continue
    zipfile.ZipFile(f"{d}/eve.zip").extractall(d + "/ev")
    paths = sorted(glob.glob(d + "/ev/*.EV[ANFR]"))
    rec["files"] = len(paths)
    bad_rt = []
    for p in paths:
        if EventFile.read(p).to_bytes() != open(p, "rb").read():
            bad_rt.append(os.path.basename(p))
    rec["roundtrip_bad"] = bad_rt
    if c2 == "200":
        zipfile.ZipFile(f"{d}/gl.zip").extractall(d + "/gl")
        gl = glob.glob(d + "/gl/*.txt") + glob.glob(d + "/gl/*.TXT")
        rows = read_gamelog(gl[0])
        rec["gl_rows"] = len(rows)
        summary, details, games = validate_files(paths, gl[0])
        ids = {g.id for p in paths for g in EventFile.read(p).games}
        rec["games"] = games
        rec["summary"] = dict(summary)
        rec["disagree"] = len(details)
        rec["log_only"] = len({r.game_id for r in rows} - ids)
        rec["details"] = {k: v[:4] for k, v in list(details.items())[:15]}
    else:
        rec["games"] = sum(len(EventFile.read(p).games) for p in paths)
        rec["note"] = "no game log"
    rec["secs"] = round(time.time() - t0, 1)
    open(OUT, "a").write(json.dumps(rec) + "\n")
    shutil.rmtree(d, ignore_errors=True)
