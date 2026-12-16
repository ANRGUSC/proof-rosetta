"""Fast post-development check on every public family. Refuse mixed or incomplete replays."""
import json
from pathlib import Path
import sys
from evaluate import run

if __name__ == "__main__":
    report = {}
    for name,limit in (("mutations",54),("transfer",30),("historical",None),
                       ("blind",None),("prospective",None),("hard",None)):
        r = run(name,lean=True,smt=name in ("historical","blind","prospective","hard"),limit=limit)
        score = r["metrics"]["kernel"]
        report[name] = dict(metrics=score, digests=r["kernel_batches"], data=r["dataset_sha256"],
                            checker=r["checker_sha256"], failures=r["kernel_failures"],
                            seconds=r["total_s"], inference=r["inference"])
        assert not (score["passed_drift"] or score["flagged_control"] or score["deferred_drift"]), name
        assert score["deferred_control"] <= int(name == "prospective"), name
    with Path(sys.argv[1]).open("x") as fp:
        json.dump(report, fp, indent=2, ensure_ascii=False)
        fp.write("\n")
