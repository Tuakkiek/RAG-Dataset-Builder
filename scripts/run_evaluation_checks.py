"""Run unit, integration and existing regression checks; keep machine-readable evidence."""
import argparse
from pathlib import Path
import time
import unittest

from embedding_io import atomic_json

ROOT=Path(__file__).resolve().parents[1]


def category(identifier):
    if identifier.startswith(("test_retrieval_metrics.","test_evaluation_protocol.","test_comparison_statistics.")) or ".RankingTests." in identifier:
        return "unit"
    if identifier.startswith(("test_retrieval_evaluation.","test_compare_experiments.","test_centralized_evaluation.")):
        return "integration"
    return "regression"


def run(output):
    output=Path(output).resolve()
    output.mkdir(parents=True,exist_ok=True)
    cases=[]
    class Result(unittest.TextTestResult):
        def startTest(self,test):
            super().startTest(test)
            cases.append(dict(id=test.id(),category=category(test.id()),status="running"))
        def addSuccess(self,test):
            super().addSuccess(test);cases[-1]["status"]="passed"
        def addFailure(self,test,err):
            super().addFailure(test,err);cases[-1]["status"]="failed"
        def addError(self,test,err):
            super().addError(test,err);cases[-1]["status"]="error"
        def addSkip(self,test,reason):
            super().addSkip(test,reason);cases[-1]["status"]="skipped";cases[-1]["reason"]=reason
    suite=unittest.defaultTestLoader.discover(str(ROOT/"scripts"),pattern="test_*.py")
    print(f"Running {suite.countTestCases()} checks. Log: {output/'tests.log'}",flush=True)
    started=time.perf_counter()
    with (output/"tests.log").open("w",encoding="utf-8") as log:
        result=unittest.TextTestRunner(stream=log,verbosity=2,resultclass=Result).run(suite)
    groups={}
    for group in ("unit","integration","regression"):
        records=[c for c in cases if c["category"]==group]
        groups[group]=dict(total=len(records),passed=sum(c["status"]=="passed" for c in records),
                           failed=sum(c["status"] in ("failed","error") for c in records),
                           skipped=sum(c["status"]=="skipped" for c in records))
    report=dict(status="passed" if result.wasSuccessful() else "failed",tests_run=result.testsRun,
                failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),
                elapsed_seconds=time.perf_counter()-started,groups=groups,cases=cases)
    atomic_json(output/"test_results.json",report)
    print(report["status"],report["tests_run"],groups,flush=True)
    for test,error in result.failures+result.errors:
        print(test.id(),error,flush=True)
    return result.wasSuccessful()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir",type=Path,default=ROOT/"reports/evaluation")
    args=parser.parse_args()
    raise SystemExit(0 if run(args.output_dir) else 1)
