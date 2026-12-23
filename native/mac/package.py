"""Build a private, relocatable Czech tactical preview. Never distribute this bundle."""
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


def build(app):
    contents = app / 'Contents'
    mac = contents / 'MacOS'
    resources = contents / 'Resources'
    frameworks = contents / 'Frameworks'
    for folder in (mac, resources / 'cz', frameworks):
        folder.mkdir(parents=True)
    shutil.copyfile(HERE / 'Info.plist', contents / 'Info.plist')
    run('xcrun', 'clang', '-arch', 'arm64', '-fobjc-arc', '-O2', '-Wall', '-Wextra',
        '-framework', 'Cocoa', HERE / 'Spellcross.m', '-o', mac / 'Spellcross')
    engine = mac / 'SpellEngine'
    shutil.copy(LOCAL / 'replay-release/tactical_replay', engine)
    bundle_libraries(engine, frameworks)
    for name in ('COMMON.FS', 'T11.FS', 'PUST.FS', 'DEVAST.FS', 'UNITS.FSU', 'TEXTS.FS', 'INFO.FS',
                 'MOVIE.FS', 'SPEAKER.FS', 'SAMPLES.FS', 'MUSIC.FS'):
        shutil.copyfile(LOCAL / 'reloaded/game_data/cz' / name, resources / 'cz' / name)
    shutil.copyfile(LOCAL / 'reference/50894730597/czturn001.scsave', resources / 'opening.scsave')
    shutil.copytree(UPSTREAM / 'spellcross-remaster-main/data', resources / 'data')
    shutil.copytree(UPSTREAM / 'spellcross-remaster-main/locales', resources / 'locales')
    shutil.copytree(UPSTREAM / 'docs/legal', resources / 'legal')
    shutil.copyfile(ROOT / 'NOTICES.md', resources / 'NOTICES.md')
    run('codesign', '--force', '--sign', '-', app)
    run('bash', HERE / 'check_bundle.sh', app)
    # Don't replace a working app with a stale or incompatible engine.
    run(sys.executable, '-B', HERE / 'check_input.py', app)
    run(sys.executable, '-B', HERE / 'check_ui.py', app)
    run(sys.executable, '-B', HERE / 'check_saves.py', app)
    run(sys.executable, '-B', HERE / 'check_menu.py', app)
    run(sys.executable, '-B', HERE / 'check_media.py', app)


if __name__ == '__main__':
    destination = LOCAL / 'Spellcross.app'
    with tempfile.TemporaryDirectory(dir=LOCAL, prefix='Mac build ') as tmp:
        staged = Path(tmp) / destination.name
        build(staged)
        if destination.exists():
            backup = Path(tempfile.mkdtemp(dir=LOCAL, prefix='previous-app-')) / destination.name
            destination.rename(backup)
            print('Previous bundle:', backup)
        staged.rename(destination)
    print('Private build:', destination)
