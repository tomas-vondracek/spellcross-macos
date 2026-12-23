"""Stream only the pinned interactive reference and its data to agent.sh."""

import shutil
import sys
import tempfile

from .. import reference as ref
from ..trace import require

BASE = ref.PRIVATE / '50894730597'
SOURCE = 'e97755288d40e976cbfd3beb3eef41ae4a576e25'
EXE = 'ed6ce45d3a998e24245e43f17bb0873c87a4a69eaf0bb23a5180f12edb6ceece'


def stage(stream, edition='cz'):
    with tempfile.TemporaryFile(dir=ref.PRIVATE) as bundle:
        inputs = ref.stage(BASE, bundle, interactive=True, edition=edition)
        require(inputs['build']['source'] == SOURCE and inputs['files']['Spellcross.exe'] == EXE,
                'wrong Windows reference')
        bundle.seek(0)
        shutil.copyfileobj(bundle, stream)


if __name__ == '__main__':
    if sys.stdout.isatty() or sys.argv[1:] not in ([], ['cz'], ['en']):
        raise SystemExit('Use ./agent.sh reference or reference-en')
    stage(sys.stdout.buffer, sys.argv[1] if len(sys.argv) > 1 else 'cz')
