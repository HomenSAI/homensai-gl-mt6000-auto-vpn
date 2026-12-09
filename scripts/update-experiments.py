"""Import a night report into the experimental_settings of experiment_methods.json and rebuild the generated files.

  python scripts/update-experiments.py private/night-run-20261107/night-results.json            write
  python scripts/update-experiments.py private/night-run-20261107/night-results.json --dry-run  only validate and print
The report format is in router/tests/EXPERIMENTAL-NOTE.md ("Night report input"); an example is
router/experiments/night-results.example.json. Statuses (proven / rejected) are never changed by this script: the summary
says per metric whether the router agrees with the simulator and which arm won; the owner decides, then status/status_note
are edited in experiment_methods.json and scripts/build-experiments.py is run again.
After writing: python router/build_sidebar_ui.py (the page module embeds the data) and python scripts/sync-documentation.py."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import experiments_lib as X  # noqa: E402
import experiments_night as N  # noqa: E402


def main(argv):
    ap = argparse.ArgumentParser(prog='update-experiments.py', allow_abbrev=False)
    ap.add_argument('report')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args(argv)
    cat, data = X.load_catalogue()
    report = json.loads(Path(args.report).read_text(encoding='utf-8-sig'))
    try:
        new, lines = N.apply_night_report(data, report, cat)
    except X.SchemaError as error:
        print('NIGHT-REPORT-REFUSED: %s (nothing written)' % error)
        return 2
    for line in lines:
        print(line)
    if args.dry_run:
        print('NIGHT-REPORT-VALID (dry run, nothing written)')
        return 0
    X.SOURCE.write_text(X.source_text(new), encoding='utf-8', newline='\n')  # only the experimental_settings key changes
    for path, text in X.outputs(new, dict(cat, **{X.KEY: new})).items():
        path.write_text(text, encoding='utf-8', newline='\n')
    print('NIGHT-REPORT-IMPORTED run %s; now run: python router/build_sidebar_ui.py && python scripts/sync-documentation.py' % report['run_id'])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
