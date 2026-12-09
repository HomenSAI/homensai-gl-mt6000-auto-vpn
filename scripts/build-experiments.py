"""Generate the Help topic and docs/EXPERIMENTS.<lang>.md from the key experimental_settings of experiment_methods.json.

  python scripts/build-experiments.py           validate and write every output
  python scripts/build-experiments.py --check   validate and exit 1 when an output is stale (writes nothing)
After writing, rebuild the page (python router/build_sidebar_ui.py) so that the module exp<N>.js embeds the new data, and the
Help docs (python scripts/sync-documentation.py). Format: router/tests/EXPERIMENTAL-NOTE.md."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import experiments_lib as X  # noqa: E402


def main(argv):
    ap = argparse.ArgumentParser(prog='build-experiments.py', allow_abbrev=False)
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args(argv)
    cat, data = X.load_catalogue()
    stale = []
    for path, text in X.outputs(data, cat).items():
        current = path.read_text(encoding='utf-8').replace(chr(13)+chr(10), chr(10)) if path.is_file() else None  # a Windows checkout may hold CR LF
        if current != text:
            stale.append(path.relative_to(X.ROOT).as_posix())
            if not args.check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding='utf-8', newline='\n')
    if args.check:
        if stale:
            print('EXPERIMENTS-STALE: '+', '.join(stale)+' (run python scripts/build-experiments.py)')
            return 1
        print('EXPERIMENTS-CURRENT %d methods' % len(data['methods']))
        return 0
    print('EXPERIMENTS-WRITTEN %d methods; changed: %s' % (len(data['methods']), ', '.join(stale) or 'nothing'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
