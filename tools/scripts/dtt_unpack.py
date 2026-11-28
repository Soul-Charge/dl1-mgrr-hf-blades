# Driver for MGR2Blender2MGR's READY-MADE dat_dtt/importer/dat_unpacker.py
# We import the UNMODIFIED upstream module (it is a Blender addon; Blender-only imports
# bpy/bmesh/numpy/mathutils are stubbed) and call its own read_header/get_fileinfo/
# extract_file functions directly, only replacing its output-path handling (its
# filename.replace(ROOT_DIR,'') yields a drive-relative path on Windows).
# No parsing logic is re-implemented here.
import sys, os, types, importlib.util, json

ROOT = r'<WORK_DIR>/tools/MGR2Blender2MGR-master'


class _StubMeta(type):
    def __getattr__(cls, name):
        return _make(name)


def _make(name):
    return _StubMeta(name, (object,), {
        '__init__': lambda self, *a, **k: None,
        '__getattr__': lambda self, n: _make(n),
    })


class _StubModule(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _make(name)


for _n in ('bpy', 'bmesh', 'mathutils', 'numpy'):
    sys.modules[_n] = _StubModule(_n)
sys.modules['mathutils'].Vector = _make('Vector')


def mkpkg(name, path):
    m = types.ModuleType(name)
    m.__path__ = [path]
    sys.modules[name] = m
    return m


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


mkpkg('mgr', ROOT)
mkpkg('mgr.utils', os.path.join(ROOT, 'utils'))
mkpkg('mgr.dat_dtt', os.path.join(ROOT, 'dat_dtt'))
mkpkg('mgr.dat_dtt.importer', os.path.join(ROOT, 'dat_dtt', 'importer'))
load('mgr.utils.ioUtils', os.path.join(ROOT, 'utils', 'ioUtils.py'))
try:
    load('mgr.utils.util', os.path.join(ROOT, 'utils', 'util.py'))
except Exception as e:
    print('NOTE: utils.util stub-load failed (%s); using upstream saveDatInfo body only.' % e)
    _u = types.ModuleType('mgr.utils.util')

    def saveDatInfo(filepath, files, filename):
        files = list(set(files))
        files.sort()
        base, ext = os.path.splitext(filename)
        with open(filepath, 'w') as f:
            json.dump({'version': 1, 'files': files, 'basename': base, 'ext': ext[1:]}, f, indent=4)

    _u.saveDatInfo = saveDatInfo
    sys.modules['mgr.utils.util'] = _u

du = load('mgr.dat_dtt.importer.dat_unpacker',
          os.path.join(ROOT, 'dat_dtt', 'importer', 'dat_unpacker.py'))

BASE = os.path.abspath(sys.argv[1])
OUT = os.path.abspath(sys.argv[2])
only = sys.argv[3] if len(sys.argv) > 3 else None

targets = []
for dirpath, dirnames, filenames in os.walk(BASE):
    for f in filenames:
        if f.endswith('.dat') or f.endswith('.dtt'):
            targets.append(os.path.join(dirpath, f))
targets.sort()
if only:
    targets = [t for t in targets if only.lower() in os.path.basename(t).lower()]

ok = 0
fail = 0
for t in targets:
    rel = os.path.relpath(t, BASE)
    outdir = os.path.join(OUT, rel.replace('.dtt', '').replace('.dat', ''))
    try:
        with open(t, 'rb') as fp:
            headers = du.read_header(fp)
            if not headers:
                fail += 1
                continue
            (FileCount, FileTableOffset, ExtensionTableOffset,
             NameTableOffset, SizeTableOffset, hashMapOffset) = headers
            for i in range(FileCount):
                (index, Filename, FileOffset, Size,
                 Extension) = du.get_fileinfo(fp, i, FileTableOffset,
                                            ExtensionTableOffset, NameTableOffset,
                                            SizeTableOffset)
                du.extract_file(fp, Filename, FileOffset, Size, outdir)
            du.extract_hashes(fp, outdir, FileCount, hashMapOffset, NameTableOffset,
                              os.path.basename(t))
        ok += 1
    except Exception as e:
        print('ERR', rel, type(e).__name__, e)
        fail += 1
print('DONE unpacked=%d fail=%d of %d' % (ok, fail, len(targets)))
