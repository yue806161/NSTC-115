"""Run the authors' original Source-LDA program, one round by default.

Each round runs src_lda_noprune.exe (-K=1 -mu=1 -sigma=0, 1,000 iterations,
native output, no -raw); articles whose credit_risk share in theta.dat is
>= THRESHOLD are kept. The pipeline uses a single round (DECISIONS D20).
Passing rounds > 1 is kept as a fallback (multi-round cascade): each further
round reruns the program on the articles kept by the previous round.

    python native/cascade_native.py <data dir from export_orig.py> <output dir> [rounds, default 1]
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXE = HERE.parents[1] / "source-lda" / "src" / ("src_lda_noprune.exe" if os.name == "nt" else "src_lda_noprune")
# Windows: the MinGW runtime DLLs must be on PATH, otherwise the exe fails
# with bad_alloc when saving. Override with $MINGW_BIN.
MINGW = os.environ.get("MINGW_BIN", r"D:\Program\msys64\mingw64\bin" if os.name == "nt" else "")
ARGS = ["-alg=src", "-K=1", "-mu=1", "-sigma=0", "-I=1000", "-P=1"]
THRESHOLD = 0.5


def credit_share(line: str) -> float:
    for part in line.split()[1:]:
        name, p = part.rsplit(":", 1)
        if name == "credit_risk":
            return float(p)
    return 0.0


def main() -> None:
    data, out = Path(sys.argv[1]), Path(sys.argv[2])
    rounds = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    env = dict(os.environ, PATH=MINGW + os.pathsep + os.environ["PATH"]) if MINGW else None
    docs = (data / "input.dat").read_text(encoding="utf-8").splitlines()
    ids = (data / "ids.txt").read_text(encoding="utf-8").splitlines()
    assert len(docs) == len(ids)
    for r in range(1, rounds + 1):
        d = out / f"r{r}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "input.dat").write_text("\n".join(docs) + "\n", encoding="utf-8", newline="\n")
        (d / "ids.txt").write_text("\n".join(ids) + "\n", encoding="utf-8", newline="\n")
        shutil.copy(data / "ks.dat", d / "ks.dat")
        cmd = [str(EXE), *ARGS, "-in=input.dat", "-ks=ks.dat", "-out=."]
        with open(d / "output.log", "w", encoding="utf-8") as log:
            subprocess.run(cmd, cwd=d, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
        theta = (d / "theta.dat").read_text(encoding="utf-8").splitlines()
        assert len(theta) == len(docs), (len(theta), len(docs))
        keep = [i for i, line in enumerate(theta) if credit_share(line) >= THRESHOLD]
        print(f"round {r}: {len(docs)} articles -> {len(keep)} kept", flush=True)
        docs, ids = [docs[i] for i in keep], [ids[i] for i in keep]
    final = out / "final"
    final.mkdir(exist_ok=True)
    (final / "input.dat").write_text("\n".join(docs) + "\n", encoding="utf-8", newline="\n")
    (final / "ids.txt").write_text("\n".join(ids) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
