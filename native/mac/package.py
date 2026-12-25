"""Assemble a relocatable Apple Silicon preview for personal use."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCAL = ROOT / 'local'
UPSTREAM = LOCAL / 'spellcross-reloaded'


def run(*command):
    subprocess.run(command, check=True)


def bundle_libraries(engine, frameworks):
    # Walk the *original* load commands, including transitive Homebrew codecs.
    # Only rewrite copies. No search paths back into the development machine.
    pending = [engine]
    sources = {}
    while pending:
        binary = pending.pop()
        lines = subprocess.check_output(['otool', '-L', binary], text=True).splitlines()
        flags = []
        if binary != engine:
            flags += ['-id', '@loader_path/' + binary.name]
            lines = lines[1:]  # first load command is the dylib's own install ID
        for line in lines[1:]:
            dep = line.strip().rsplit(' (compatibility version ', 1)[0]
            if dep.startswith(('/System/Library/', '/usr/lib/')):
                continue
            source = Path(dep)
            # Homebrew WebP uses LC_RPATH @loader_path/../lib for its sibling codec.
            if binary.name.startswith('libwebp.') and dep == '@rpath/libsharpyuv.0.dylib':
                source = sources[binary.name].parent / source.name
            if not source.is_absolute() or source.suffix != '.dylib':
                raise ValueError(f'unsupported dependency: {dep}')
            name = source.name
            if name not in sources:
                sources[name] = source.resolve(strict=True)
                pending.append(Path(shutil.copyfile(source, frameworks / name)))
            elif sources[name] != source.resolve(strict=True):
                raise ValueError(f'conflicting dependency: {dep}')
            prefix = '@executable_path/../Frameworks/' if binary == engine else '@loader_path/'
            flags += ['-change', dep, prefix + name]
        if flags:
            run('install_name_tool', *flags, binary)
        run('codesign', '--force', '--sign', '-', binary)


def assemble(app, upstream, executable):
    contents = app / 'Contents'
    mac = contents / 'MacOS'
    resources = contents / 'Resources'
    frameworks = contents / 'Frameworks'
    for folder in (mac, resources, frameworks):
        folder.mkdir(parents=True)
    shutil.copyfile(HERE / 'Info.plist', contents / 'Info.plist')
    run('xcrun', 'clang', '-arch', 'arm64', '-fobjc-arc', '-O2', '-Wall', '-Wextra',
        '-framework', 'Cocoa', HERE / 'Spellcross.m', '-o', mac / 'Spellcross')
    engine = mac / 'SpellEngine'
    shutil.copy(executable, engine)
    bundle_libraries(engine, frameworks)
    shutil.copyfile(HERE / 'retail.json', resources / 'retail.json')
    shutil.copytree(upstream / 'spellcross-remaster-main/data', resources / 'data')
    shutil.copytree(upstream / 'spellcross-remaster-main/locales', resources / 'locales')
    shutil.copytree(upstream / 'docs/legal', resources / 'legal')
    shutil.copyfile(ROOT / 'NOTICES.md', resources / 'NOTICES.md')
    return resources


def sign_and_check(app):
    run('codesign', '--force', '--sign', '-', app)
    run('bash', HERE / 'check_bundle.sh', app)


def from_source(app, upstream):
    # No retail data or diagnostic save is ever staged in this build.
    resources = assemble(app, upstream, LOCAL / 'mac-build/build/tactical_replay')
    if any((resources / name).exists() for name in ('cz', 'en', 'opening.scsave')):
        raise ValueError('unexpected private resources')
    sign_and_check(app)
    mac = app / 'Contents/MacOS'
    subprocess.run([sys.executable, '-B', '-m', 'verification.native', mac / 'SpellEngine'], cwd=ROOT, check=True)
    # An empty install must reject an incomplete import without opening a window.
    launcher = mac / 'Spellcross'
    if b'--probe\0' not in launcher.read_bytes():
        raise ValueError('missing windowless probe')
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / '.disposable').touch()
        result = subprocess.run([launcher, '--probe'], cwd=tmp,
                                env={'SC_TEST_SLOT_ROOT': tmp, 'SC_TEST_IMPORT': tmp},
                                input=b'observe\n', stdout=subprocess.PIPE, timeout=15)
        if result.returncode != 2 or result.stdout:
            raise ValueError('expected rejection of missing retail data')
    print('PASS: no embedded game media; incomplete import rejected. Retail gameplay checks NOT RUN.')


def build(app, *, portable=False):
    resources = assemble(app, UPSTREAM, LOCAL / 'replay-release/tactical_replay')
    # Run the complete fixture suite on these executables before stripping
    # private inputs from the portable build and testing the first-run import.
    catalog = json.loads((HERE / 'retail.json').read_text())
    for edition, source in [('cz', LOCAL / 'reloaded/game_data/cz'), ('en', LOCAL / 'retail-en')]:
        if edition == 'en' and not source.exists():
            continue
        folder = resources / edition
        folder.mkdir()
        for name in catalog[edition]:
            shutil.copyfile(source / name, folder / name)
    shutil.copyfile(LOCAL / 'reference/50894730597/czturn001.scsave', resources / 'opening.scsave')
    sign_and_check(app)
    # Don't replace a working app with a stale or incompatible engine.
    run(sys.executable, '-B', HERE / 'check_input.py', app)
    run(sys.executable, '-B', HERE / 'check_ui.py', app)
    subprocess.run([sys.executable, '-B', '-m', 'verification.parity.audit', app], cwd=ROOT, check=True)
    run(sys.executable, '-B', HERE / 'check_saves.py', app)
    run(sys.executable, '-B', HERE / 'check_menu.py', app)
    run(sys.executable, '-B', HERE / 'check_media.py', app)
    if (resources / 'en').exists():
        run(sys.executable, '-B', HERE / 'check_editions.py', app)
        run(sys.executable, '-B', HERE / 'check_interrupt.py', app)
        subprocess.run([sys.executable, '-B', '-m', 'verification.parity.contact', app], cwd=ROOT, check=True)
        subprocess.run([sys.executable, '-B', '-m', 'verification.parity.volley', app], cwd=ROOT, check=True)
        subprocess.run([sys.executable, '-B', '-m', 'verification.parity.audit', app, '--english'], cwd=ROOT, check=True)
        subprocess.run([sys.executable, '-B', '-m', 'verification.parity.experience', app, '--mac-only'],
                       cwd=ROOT, check=True)
    if portable:
        for edition in catalog:
            if (resources / edition).exists():
                shutil.rmtree(resources / edition)
        (resources / 'opening.scsave').unlink()
        sign_and_check(app)
        run(sys.executable, '-B', HERE / 'check_editions.py', app, '--portable')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--portable', action='store_true', help='omit retail media and diagnostic save; verify imports')
    mode.add_argument('--from-source', type=Path, metavar='ENGINE_DIR', help='media-free build via build-mac.sh')
    options = parser.parse_args()
    folder = LOCAL / 'portable' if options.portable else LOCAL
    if options.from_source:
        folder = LOCAL / 'mac-build'
    destination = folder / 'Spellcross.app'
    destination.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=LOCAL, prefix='Mac build ') as tmp:
        staged = Path(tmp) / destination.name
        if options.from_source:
            from_source(staged, options.from_source)
        else:
            build(staged, portable=options.portable)
        backup = None
        if destination.exists():
            backup = Path(tempfile.mkdtemp(dir=LOCAL, prefix='previous-app-')) / destination.name
            destination.rename(backup)
            print('Previous bundle:', backup)
        try:
            staged.rename(destination)
        except OSError:
            if backup and not destination.exists():
                backup.rename(destination)
            raise
    print('Private build:', destination)
