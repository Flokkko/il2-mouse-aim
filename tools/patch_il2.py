import os, struct, sys

class ClassFile:
    """Minimal, lossless Java classfile parser/serializer for surgical method/field injection."""
    def __init__(self, path):
        with open(path, 'rb') as f:
            data = f.read()
        assert data[:4] == b'\xca\xfe\xba\xbe'
        pos = 4
        self.minor, self.major, cp_count = struct.unpack_from('>HHH', data, pos); pos += 6
        self.cp = [None] # 1-indexed
        i = 1
        while i < cp_count:
            tag = data[pos]; pos += 1
            if tag == 1:
                ln = struct.unpack_from('>H', data, pos)[0]; pos += 2
                self.cp.append((1, data[pos:pos+ln])); pos += ln
            elif tag in (3, 4):
                self.cp.append((tag, data[pos:pos+4])); pos += 4
            elif tag in (5, 6):
                self.cp.append((tag, data[pos:pos+8])); pos += 8
                self.cp.append(None); i += 1
            elif tag in (7, 8):
                idx = struct.unpack_from('>H', data, pos)[0]; pos += 2
                self.cp.append((tag, idx))
            elif tag in (9, 10, 11, 12):
                a, b = struct.unpack_from('>HH', data, pos); pos += 4
                self.cp.append((tag, a, b))
            else:
                raise RuntimeError(f'Unsupported CP tag {tag}')
            i += 1
        self.access, self.this_cls, self.super_cls, if_cnt = struct.unpack_from('>HHHH', data, pos); pos += 8
        self.interfaces = list(struct.unpack_from(f'>{if_cnt}H', data, pos)); pos += 2 * if_cnt
        self.fields, pos = self._read_members(data, pos)
        self.methods, pos = self._read_members(data, pos)
        self.attrs, pos = self._read_attrs(data, pos)

    def _read_attrs(self, data, pos):
        cnt = struct.unpack_from('>H', data, pos)[0]; pos += 2
        res = []
        for _ in range(cnt):
            ni, ln = struct.unpack_from('>HI', data, pos); pos += 6
            res.append([ni, data[pos:pos+ln]]); pos += ln
        return res, pos

    def _read_members(self, data, pos):
        cnt = struct.unpack_from('>H', data, pos)[0]; pos += 2
        res = []
        for _ in range(cnt):
            af, ni, di = struct.unpack_from('>HHH', data, pos); pos += 6
            attrs, pos = self._read_attrs(data, pos)
            res.append([af, ni, di, attrs])
        return res, pos

    def utf8(self, idx):
        return self.cp[idx][1].decode('utf-8', 'replace')

    def add_cp(self, entry):
        for i in range(1, len(self.cp)):
            if self.cp[i] == entry:
                return i
        idx = len(self.cp)
        self.cp.append(entry)
        if entry[0] in (5, 6):
            self.cp.append(None)
        return idx

    def add_utf8(self, s):
        return self.add_cp((1, s.encode('utf-8')))

    def add_class(self, name):
        return self.add_cp((7, self.add_utf8(name)))

    def add_nat(self, name, desc):
        return self.add_cp((12, self.add_utf8(name), self.add_utf8(desc)))

    def add_fieldref(self, cls, name, desc):
        return self.add_cp((9, self.add_class(cls), self.add_nat(name, desc)))

    def add_methodref(self, cls, name, desc):
        return self.add_cp((10, self.add_class(cls), self.add_nat(name, desc)))

    def save(self, path):
        out = bytearray(b'\xca\xfe\xba\xbe')
        out += struct.pack('>HHH', self.minor, self.major, len(self.cp))
        i = 1
        while i < len(self.cp):
            e = self.cp[i]
            if e is None:
                i += 1; continue
            tag = e[0]
            out.append(tag)
            if tag == 1:
                out += struct.pack('>H', len(e[1])) + e[1]
            elif tag in (3, 4, 5, 6):
                out += e[1]
            elif tag in (7, 8):
                out += struct.pack('>H', e[1])
            elif tag in (9, 10, 11, 12):
                out += struct.pack('>HH', e[1], e[2])
            i += 1
        out += struct.pack('>HHHH', self.access, self.this_cls, self.super_cls, len(self.interfaces))
        for iface in self.interfaces:
            out += struct.pack('>H', iface)
        for members in (self.fields, self.methods):
            out += struct.pack('>H', len(members))
            for af, ni, di, attrs in members:
                out += struct.pack('>HHH', af, ni, di)
                self._write_attrs(out, attrs)
        self._write_attrs(out, self.attrs)
        with open(path, 'wb') as f:
            f.write(out)

    def _write_attrs(self, out, attrs):
        out += struct.pack('>H', len(attrs))
        for ni, body in attrs:
            out += struct.pack('>HI', ni, len(body)) + body

def remap_cp_index(src_cf, dst_cf, idx, cache, rename_cls_from=None, rename_cls_to=None):
    if idx == 0: return 0
    if idx in cache: return cache[idx]
    e = src_cf.cp[idx]
    tag = e[0]
    if tag == 1:
        s = e[1].decode('utf-8', 'replace')
        if rename_cls_from and s == rename_cls_from:
            s = rename_cls_to
        new_i = dst_cf.add_utf8(s)
    elif tag in (3, 4, 5, 6):
        new_i = dst_cf.add_cp(e)
    elif tag in (7, 8):
        new_i = dst_cf.add_cp((tag, remap_cp_index(src_cf, dst_cf, e[1], cache, rename_cls_from, rename_cls_to)))
    elif tag in (9, 10, 11, 12):
        a = remap_cp_index(src_cf, dst_cf, e[1], cache, rename_cls_from, rename_cls_to)
        b = remap_cp_index(src_cf, dst_cf, e[2], cache, rename_cls_from, rename_cls_to)
        new_i = dst_cf.add_cp((tag, a, b))
    else:
        raise RuntimeError(f'Cannot remap tag {tag}')
    cache[idx] = new_i
    return new_i

def remap_bytecode(code, src_cf, dst_cf, cache, rf, rt):
    """Remaps all CP indices inside JVM bytecode instructions."""
    b = bytearray(code)
    pc = 0
    n = len(b)
    # Instruction lengths for standard JVM opcodes
    # CP-referencing opcodes:
    # 1-byte CP idx: 0x12 (ldc) -> if new idx > 255, we must handle, so we check!
    # 2-byte CP idx: 0x13(ldc_w), 0x14(ldc2_w), 0xb2..0xb8(get/put/invoke), 0xbb(new), 0xbd(anewarray), 0xc0(checkcast), 0xc1(instanceof)
    # 4-byte (2-byte CP + 2): 0xb9(invokeinterface), 0xc5(multianewarray -> 2-byte CP + 1)
    OP_LEN = {
        0x10:2, 0x11:3, 0x15:2, 0x16:2, 0x17:2, 0x18:2, 0x19:2,
        0x36:2, 0x37:2, 0x38:2, 0x39:2, 0x3a:2, 0x84:3,
        0x99:3, 0x9a:3, 0x9b:3, 0x9c:3, 0x9d:3, 0x9e:3,
        0x9f:3, 0xa0:3, 0xa1:3, 0xa2:3, 0xa3:3, 0xa4:3,
        0xa5:3, 0xa6:3, 0xa7:3, 0xa8:3, 0xa9:2, 0xbc:2,
        0xc6:3, 0xc7:3, 0xc8:5, 0xc9:5,
    }
    # To handle ldc (0x12) -> ldc_w (0x13) if dst CP idx > 255, note Main3D has ~2800 CP entries!
    # So we use a clean 2-pass emitter if any ldc needs widening, OR we widen ldc -> ldc_w and update branch offsets!
    # Even simpler: check if bridge uses any ldc (only string literals!) and update branch offsets cleanly.
    insts = [] # list of (old_pc, opcode, raw_bytes_or_info)
    while pc < n:
        op = b[pc]
        if op == 0x12: # ldc (1-byte cp)
            old_idx = b[pc+1]
            new_idx = remap_cp_index(src_cf, dst_cf, old_idx, cache, rf, rt)
            insts.append((pc, op, ('ldc', new_idx)))
            pc += 2
        elif op in (0x13, 0x14, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xbb, 0xbd, 0xc0, 0xc1):
            old_idx = struct.unpack_from('>H', b, pc+1)[0]
            new_idx = remap_cp_index(src_cf, dst_cf, old_idx, cache, rf, rt)
            insts.append((pc, op, ('raw', bytes([op]) + struct.pack('>H', new_idx))))
            pc += 3
        elif op == 0xb9: # invokeinterface
            old_idx = struct.unpack_from('>H', b, pc+1)[0]
            new_idx = remap_cp_index(src_cf, dst_cf, old_idx, cache, rf, rt)
            insts.append((pc, op, ('raw', bytes([op]) + struct.pack('>H', new_idx) + bytes(b[pc+3:pc+5]))))
            pc += 5
        elif op == 0xc5: # multianewarray
            old_idx = struct.unpack_from('>H', b, pc+1)[0]
            new_idx = remap_cp_index(src_cf, dst_cf, old_idx, cache, rf, rt)
            insts.append((pc, op, ('raw', bytes([op]) + struct.pack('>H', new_idx) + bytes([b[pc+3]]))))
            pc += 4
        elif op in (0x99,0x9a,0x9b,0x9c,0x9d,0x9e,0x9f,0xa0,0xa1,0xa2,0xa3,0xa4,0xa5,0xa6,0xa7,0xa8,0xc6,0xc7):
            rel = struct.unpack_from('>h', b, pc+1)[0]
            insts.append((pc, op, ('br16', pc + rel)))
            pc += 3
        elif op in (0xc8, 0xc9):
            rel = struct.unpack_from('>i', b, pc+1)[0]
            insts.append((pc, op, ('br32', pc + rel)))
            pc += 5
        elif op in (0xaa, 0xab, 0xc4):
            raise RuntimeError(f'Unexpected switch/wide opcode 0x{op:02x} in bridge')
        else:
            ln = OP_LEN.get(op, 1)
            insts.append((pc, op, ('raw', bytes(b[pc:pc+ln]))))
            pc += ln

    # Compute new PCs
    old_to_new = {}
    cur = 0
    for old_pc, op, info in insts:
        old_to_new[old_pc] = cur
        if info[0] == 'ldc':
            cur += 2 if info[1] <= 255 else 3
        elif info[0] == 'br16':
            cur += 3
        elif info[0] == 'br32':
            cur += 5
        else:
            cur += len(info[1])
    old_to_new[n] = cur

    # Emit bytes
    out = bytearray()
    for old_pc, op, info in insts:
        new_pc = old_to_new[old_pc]
        if info[0] == 'ldc':
            if info[1] <= 255:
                out += bytes([0x12, info[1]])
            else:
                out += bytes([0x13]) + struct.pack('>H', info[1])
        elif info[0] == 'br16':
            target_new = old_to_new[info[1]]
            out += bytes([op]) + struct.pack('>h', target_new - new_pc)
        elif info[0] == 'br32':
            target_new = old_to_new[info[1]]
            out += bytes([op]) + struct.pack('>i', target_new - new_pc)
        else:
            out += info[1]
    return bytes(out), old_to_new

def transplant_bridge_into_main3d(main3d_in, bridge_cls, main3d_out):
    m3d = ClassFile(main3d_in)
    br = ClassFile(bridge_cls)
    cache = {}
    rf = 'com/maddox/il2/game/Main3DBridge'
    rt = 'com/maddox/il2/game/Main3D'

    # 1. Transplant static fields
    for af, ni, di, attrs in br.fields:
        new_ni = remap_cp_index(br, m3d, ni, cache, rf, rt)
        new_di = remap_cp_index(br, m3d, di, cache, rf, rt)
        m3d.fields.append([af, new_ni, new_di, []])

    # 2. Transplant static methods (_wtEnsureInit, _wtOnPreRender, _wtOnRender, _wtOnFlightTick)
    code_attr_name = m3d.add_utf8('Code')
    for af, ni, di, attrs in br.methods:
        mname = br.utf8(ni)
        if not mname.startswith('_wt'):
            continue
        new_ni = remap_cp_index(br, m3d, ni, cache, rf, rt)
        new_di = remap_cp_index(br, m3d, di, cache, rf, rt)
        new_attrs = []
        for ani, abody in attrs:
            if br.utf8(ani) != 'Code':
                continue
            max_stack, max_locals, code_len = struct.unpack_from('>HHI', abody, 0)
            old_code = abody[8:8+code_len]
            new_code, pc_map = remap_bytecode(old_code, br, m3d, cache, rf, rt)
            exc_pos = 8 + code_len
            exc_cnt = struct.unpack_from('>H', abody, exc_pos)[0]
            exc_out = bytearray(struct.pack('>H', exc_cnt))
            p = exc_pos + 2
            for _ in range(exc_cnt):
                sp, ep, hp, ct = struct.unpack_from('>HHHH', abody, p); p += 8
                new_ct = remap_cp_index(br, m3d, ct, cache, rf, rt) if ct else 0
                exc_out += struct.pack('>HHHH', pc_map[sp], pc_map[ep], pc_map[hp], new_ct)
            # Zero sub-attributes (no LineNumberTable/StackMapTable needed)
            new_body = struct.pack('>HHI', max_stack, max_locals, len(new_code)) + new_code + bytes(exc_out) + struct.pack('>H', 0)
            new_attrs.append([code_attr_name, new_body])
        m3d.methods.append([af, new_ni, new_di, new_attrs])

    # 3. Replace empty preRenderHUD() and renderHUD() bodies with 1-line bridge calls
    pre_mref = m3d.add_methodref('com/maddox/il2/game/Main3D', '_wtOnPreRender', '(Ljava/lang/Object;)V')
    ren_mref = m3d.add_methodref('com/maddox/il2/game/Main3D', '_wtOnRender', '(Ljava/lang/Object;)V')
    patched_pre = patched_ren = False
    for m in m3d.methods:
        mname = m3d.utf8(m[1])
        mdesc = m3d.utf8(m[2])
        if mname == 'preRenderHUD' and mdesc == '()V':
            code = bytes([0x2A, 0xB8]) + struct.pack('>H', pre_mref) + bytes([0xB1]) # aload_0; invokestatic; return
            new_body = struct.pack('>HHI', 2, 1, len(code)) + code + struct.pack('>HH', 0, 0)
            m[3] = [[code_attr_name, new_body]]
            patched_pre = True
        elif mname == 'renderHUD' and mdesc == '()V':
            code = bytes([0x2A, 0xB8]) + struct.pack('>H', ren_mref) + bytes([0xB1])
            new_body = struct.pack('>HHI', 2, 1, len(code)) + code + struct.pack('>HH', 0, 0)
            m[3] = [[code_attr_name, new_body]]
            patched_ren = True
    assert patched_pre and patched_ren, 'Failed to locate preRenderHUD/renderHUD in Main3D'
    m3d.save(main3d_out)
    print(f'Patched Main3D -> {main3d_out} (CP size={len(m3d.cp)})')

def patch_flightmodelmain(fm_in, fm_out):
    fm = ClassFile(fm_in)
    code_attr_name = fm.add_utf8('Code')
    hook_ni = fm.add_utf8('_wtUpdateHook')
    hook_di = fm.add_utf8('(F)V')
    hook_mref = fm.add_methodref('com/maddox/il2/fm/FlightModelMain', '_wtUpdateHook', '(F)V')
    orig_update_mref = fm.add_methodref('com/maddox/il2/fm/FlightModelMain', 'update', '(F)V')
    wt_tick_mref = fm.add_methodref('com/maddox/il2/game/Main3D', '_wtOnFlightTick', '(Ljava/lang/Object;F)V')

    # Add private void _wtUpdateHook(float dt):
    #   aload_0; fload_1; invokestatic Main3D._wtOnFlightTick(Object, float)V;
    #   aload_0; fload_1; invokevirtual FlightModelMain.update(float)V;
    #   return
    hook_code = (
        bytes([0x2A, 0x23, 0xB8]) + struct.pack('>H', wt_tick_mref) +
        bytes([0x2A, 0x23, 0xB6]) + struct.pack('>H', orig_update_mref) +
        bytes([0xB1])
    )
    hook_body = struct.pack('>HHI', 3, 2, len(hook_code)) + hook_code + struct.pack('>HH', 0, 0)
    fm.methods.append([0x0002, hook_ni, hook_di, [[code_attr_name, hook_body]]]) # ACC_PRIVATE

    # Surgically scan tick() for invokevirtual update(F)V (2A 25 B6 <orig_update_mref>)
    # and replace with 3-byte invokespecial _wtUpdateHook(F)V (ZERO offset shifts, works on both ModAct & BAT 4.0!)
    patched = False
    target_seq = bytes([0x2A, 0x25, 0xB6]) + struct.pack('>H', orig_update_mref)
    for m in fm.methods:
        if fm.utf8(m[1]) == 'tick' and fm.utf8(m[2]) == '()Z':
            for attr in m[3]:
                if fm.utf8(attr[0]) == 'Code':
                    body = bytearray(attr[1])
                    max_stack, max_locals, code_len = struct.unpack_from('>HHI', body, 0)
                    code_slice = bytes(body[8:8+code_len])
                    off = code_slice.find(target_seq)
                    assert off >= 0, f'Could not find invokevirtual update(F)V in tick()'
                    base = 8 + off
                    body[base+2] = 0xB7 # invokespecial
                    struct.pack_into('>H', body, base+3, hook_mref)
                    attr[1] = bytes(body)
                    patched = True
                    print(f'Patched FlightModelMain.tick() at pc={off}')
    assert patched, 'Failed to patch FlightModelMain.tick()'
    fm.save(fm_out)
    print(f'Patched FlightModelMain -> {fm_out} (CP size={len(fm.cp)})')

MAIN3D_HASH = '6C333082A95FC852'
FM_HASH = '294ABC86A89FAEB4'


def find_module_sources(mod_dir):
    """Find unpatched Main3D and FlightModelMain inside a module (#SAS or B.A.T. #WAW3/#DOF3/#TGA3/#JTW3)."""
    main3d_candidates = [
        os.path.join(mod_dir, 'Classes-BAT', 'com', 'maddox', 'il2', 'game', 'Main3D.class'),
        os.path.join(mod_dir, 'XTD', MAIN3D_HASH),
        os.path.join(mod_dir, 'STD', 'com', 'maddox', 'il2', 'game', 'Main3D.class'),
    ]
    fm_candidates = [
        os.path.join(mod_dir, 'Classes-BAT', 'com', 'maddox', 'il2', 'fm', 'FlightModelMain.class'),
        os.path.join(mod_dir, 'XTD', FM_HASH),
        os.path.join(mod_dir, 'STD', 'com', 'maddox', 'il2', 'fm', 'FlightModelMain.class'),
    ]
    m3d = next((p for p in main3d_candidates if os.path.isfile(p)), None)
    fm = next((p for p in fm_candidates if os.path.isfile(p)), None)
    return m3d, fm


def auto_install(il2_dir, bridge_cls):
    if not os.path.isfile(bridge_cls):
        raise FileNotFoundError(f'Precompiled bridge class not found: {bridge_cls}')
    if not os.path.isdir(il2_dir):
        raise FileNotFoundError(f'IL-2 directory not found: {il2_dir}')

    # Discover all #SAS and B.A.T. (#DOF*, #TGA*, #WAW*, #JTW*, or any #* with Classes-BAT/XTD) modules
    targets = []
    for name in sorted(os.listdir(il2_dir)):
        mod_path = os.path.join(il2_dir, name)
        if not os.path.isdir(mod_path) or not name.startswith('#'):
            continue
        m3d, fm = find_module_sources(mod_path)
        if m3d and fm:
            is_bat = os.path.isdir(os.path.join(mod_path, 'Classes-BAT')) or name.upper() != '#SAS'
            out_folder = '!00_WTMouseAim' if is_bat else '00_WTMouseAim'
            targets.append((name, m3d, fm, os.path.join(mod_path, out_folder)))

    if not targets:
        print(f'ERROR: No SAS ModAct (#SAS\\XTD) or B.A.T. (#WAW3/#DOF3/#TGA3/#JTW3\\Classes-BAT) modules found in:')
        print(f'  {il2_dir}')
        print('Make sure the WTMouseAim folder is placed directly inside your IL-2 Sturmovik 1946 root directory.')
        sys.exit(1)

    print(f'IL-2 Root: {il2_dir}')
    print(f'Bridge:    {bridge_cls}')
    print(f'Detected {len(targets)} module(s): ' + ', '.join(t[0] for t in targets))
    print('')

    for mod_name, m3d_in, fm_in, out_dir in targets:
        os.makedirs(out_dir, exist_ok=True)
        print(f'[{mod_name}] -> {os.path.relpath(out_dir, il2_dir)}')
        transplant_bridge_into_main3d(m3d_in, bridge_cls, os.path.join(out_dir, MAIN3D_HASH))
        patch_flightmodelmain(fm_in, os.path.join(out_dir, FM_HASH))
        print('')

    # Check conf.ini mouseUse setting
    conf_path = os.path.join(il2_dir, 'conf.ini')
    if os.path.isfile(conf_path):
        try:
            with open(conf_path, 'r', encoding='latin-1', errors='ignore') as f:
                conf_txt = f.read()
            if 'mouseUse=1' not in conf_txt:
                print('NOTE: In conf.ini under [rts], set mouseUse=1 for clean Alt-Tab & mouse lock.')
        except Exception:
            pass
    print('SUCCESS! Mouse Aim bridge installed for all detected modules.')


if __name__ == '__main__':
    here = os.path.dirname(os.path.abspath(__file__))
    default_bridge = os.path.join(here, 'bridge', 'Main3DBridge.class')

    # Legacy manual mode: python patch_il2.py <src_dir> <out_dir> [bridge.class]
    if len(sys.argv) >= 3 and not sys.argv[1].startswith('--'):
        src_dir = sys.argv[1]
        out_dir = sys.argv[2]
        bridge_cls = sys.argv[3] if len(sys.argv) >= 4 else default_bridge
        os.makedirs(out_dir, exist_ok=True)
        m3d_in = os.path.join(src_dir, MAIN3D_HASH)
        if not os.path.isfile(m3d_in):
            m3d_in = os.path.join(src_dir, 'com', 'maddox', 'il2', 'game', 'Main3D.class')
        fm_in = os.path.join(src_dir, FM_HASH)
        if not os.path.isfile(fm_in):
            fm_in = os.path.join(src_dir, 'com', 'maddox', 'il2', 'fm', 'FlightModelMain.class')
        transplant_bridge_into_main3d(m3d_in, bridge_cls, os.path.join(out_dir, MAIN3D_HASH))
        patch_flightmodelmain(fm_in, os.path.join(out_dir, FM_HASH))
    else:
        il2_dir = os.environ.get('IL2_DIR', '')
        if len(sys.argv) >= 2 and sys.argv[1] != '--auto':
            il2_dir = sys.argv[1]
        if not il2_dir:
            # Auto-detect from <IL-2>\WTMouseAim\tools\patch_il2.py
            cand = os.path.dirname(os.path.dirname(here))
            if os.path.isfile(os.path.join(cand, 'il2fb.exe')) or os.path.isdir(os.path.join(cand, '#SAS')):
                il2_dir = cand
        if not il2_dir:
            print('Usage: place WTMouseAim inside your IL-2 1946 folder and run Install.bat,')
            print('       or pass your IL-2 folder: python tools\\patch_il2.py "C:\\path\\to\\IL 2 Sturmovik 1946"')
            sys.exit(1)
        auto_install(il2_dir, default_bridge)
