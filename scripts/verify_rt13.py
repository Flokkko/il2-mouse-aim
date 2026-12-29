import os, struct, zipfile, sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(_HERE).lower() == 'tools' and os.path.basename(os.path.dirname(_HERE)).lower() == 'wtmouseaim':
    _GAME_DIR = os.path.dirname(os.path.dirname(_HERE))
else:
    _GAME_DIR = r'D:\SteamLibrary\steamapps\common\IL 2 Sturmovik 1946'
RT_JAR = os.path.join(_GAME_DIR, 'lib', 'rt.jar')

def parse_class_members(data):
    """Return (this_class, super_class, interfaces, methods_set, fields_set)"""
    assert data[:4] == b'\xca\xfe\xba\xbe'
    pos = 8
    cp_count = struct.unpack_from('>H', data, pos)[0]; pos += 2
    cp = [None] * cp_count
    i = 1
    while i < cp_count:
        tag = data[pos]; pos += 1
        if tag == 1:
            ln = struct.unpack_from('>H', data, pos)[0]; pos += 2
            cp[i] = ('utf8', data[pos:pos+ln].decode('utf-8', 'replace')); pos += ln
        elif tag in (7, 8, 16, 19, 20):
            cp[i] = (tag, struct.unpack_from('>H', data, pos)[0]); pos += 2
        elif tag in (3, 4, 9, 10, 11, 12, 17, 18):
            pos += 4
        elif tag in (5, 6):
            pos += 8; i += 1
        elif tag == 15:
            pos += 3
        i += 1
    access, this_c, super_c, if_cnt = struct.unpack_from('>HHHH', data, pos); pos += 8
    this_name = cp[cp[this_c][1]][1]
    super_name = cp[cp[super_c][1]][1] if super_c else None
    ifaces = []
    for _ in range(if_cnt):
        idx = struct.unpack_from('>H', data, pos)[0]; pos += 2
        ifaces.append(cp[cp[idx][1]][1])

    def read_members(p):
        cnt = struct.unpack_from('>H', data, p)[0]; p += 2
        res = set()
        for _ in range(cnt):
            af, ni, di, ac = struct.unpack_from('>HHHH', data, p); p += 8
            res.add((cp[ni][1], cp[di][1]))
            for _ in range(ac):
                an, al = struct.unpack_from('>HI', data, p); p += 6 + al
        return res, p

    fields, pos = read_members(pos)
    methods, pos = read_members(pos)
    return this_name, super_name, ifaces, methods, fields

def verify_jar_against_rt13(jar_path):
    rt = zipfile.ZipFile(RT_JAR, 'r')
    rt_cache = {}
    def read_zip_nocrc(zf, entry):
        with zf.open(entry, 'r') as fp:
            fp._expected_crc = None
            return fp.read()

    def get_rt_class(name):
        if name in rt_cache: return rt_cache[name]
        entry = name + '.class'
        if entry not in rt.namelist():
            rt_cache[name] = None
            return None
        rt_cache[name] = parse_class_members(read_zip_nocrc(rt, entry))
        return rt_cache[name]

    def has_rt_member(cls, name, desc, is_method):
        info = get_rt_class(cls)
        if info is None: return False
        _, sup, ifaces, ms, fs = info
        if (name, desc) in (ms if is_method else fs):
            return True
        if sup and has_rt_member(sup, name, desc, is_method):
            return True
        for iface in ifaces:
            if has_rt_member(iface, name, desc, is_method):
                return True
        return False

    errors = []
    with zipfile.ZipFile(jar_path, 'r') as zf:
        for fn in zf.namelist():
            if not fn.endswith('.class'): continue
            data = zf.read(fn)
            minor, major = struct.unpack_from('>HH', data, 4)
            if (major, minor) != (45, 3):
                errors.append(f'{fn}: wrong version {major}.{minor}')
            pos = 8
            cp_count = struct.unpack_from('>H', data, pos)[0]; pos += 2
            cp = [None] * cp_count
            i = 1
            while i < cp_count:
                tag = data[pos]; pos += 1
                if tag == 1:
                    ln = struct.unpack_from('>H', data, pos)[0]; pos += 2
                    cp[i] = (tag, data[pos:pos+ln].decode('utf-8', 'replace')); pos += ln
                elif tag in (7, 8):
                    cp[i] = (tag, struct.unpack_from('>H', data, pos)[0]); pos += 2
                elif tag in (3, 4):
                    cp[i] = (tag, None); pos += 4
                elif tag in (9, 10, 11, 12):
                    cp[i] = (tag, *struct.unpack_from('>HH', data, pos)); pos += 4
                elif tag in (5, 6):
                    cp[i] = (tag, None); pos += 8; i += 1
                else:
                    errors.append(f'{fn}: forbidden Java 5+ CP tag {tag}')
                    break
                i += 1
            # Check all java/* references against IL-2's Java 1.3.1 rt.jar!
            for item in cp:
                if not item: continue
                if item[0] == 7:
                    cname = cp[item[1]][1]
                    if cname.startswith('java/'):
                        if get_rt_class(cname) is None:
                            errors.append(f'{fn}: missing JDK 1.3 class {cname}')
                elif item[0] in (9, 10, 11):
                    cname = cp[cp[item[1]][1]][1]
                    nt = cp[item[2]]
                    mname, mdesc = cp[nt[1]][1], cp[nt[2]][1]
                    if cname.startswith('java/'):
                        if not has_rt_member(cname, mname, mdesc, item[0] != 9):
                            errors.append(f'{fn}: missing JDK 1.3 member {cname}.{mname}{mdesc}')
    if errors:
        print('VERIFICATION FAILED:')
        for e in errors: print('  ERROR:', e)
        sys.exit(1)
    else:
        print(f'100% VERIFIED: {jar_path} uses ONLY valid Java 1.3.1 classes, methods, fields, and v45.3 bytecode!')

if __name__ == '__main__':
    verify_jar_against_rt13(sys.argv[1])
