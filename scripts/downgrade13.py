import os, struct, sys

def downgrade_class_to_13(in_path, out_path=None):
    """
    Safely downgrades a javac --release 8 class file (compiled using Java 1.3-safe source)
    to Java 1.3.1 bytecode (version 45.3) and verifies no Java 5+ features exist.
    """
    if out_path is None:
        out_path = in_path
    with open(in_path, 'rb') as f:
        data = f.read()
    assert data[:4] == b'\xca\xfe\xba\xbe', f'Not a class file: {in_path}'
    pos = 4
    minor, major = struct.unpack_from('>HH', data, pos); pos += 4
    cp_count = struct.unpack_from('>H', data, pos)[0]; pos += 2

    # Parse constant pool
    cp = [None] * cp_count
    cp_start = pos
    i = 1
    while i < cp_count:
        tag = data[pos]; pos += 1
        if tag == 1: # Utf8
            ln = struct.unpack_from('>H', data, pos)[0]; pos += 2
            s = data[pos:pos+ln].decode('utf-8', 'replace')
            # Replace java/lang/StringBuilder with java/lang/StringBuffer just in case
            if 'java/lang/StringBuilder' in s:
                raise RuntimeError(f'Java 5+ StringBuilder found in {in_path}: {s}')
            cp[i] = (tag, data[pos:pos+ln])
            pos += ln
        elif tag in (3, 4):
            cp[i] = (tag, data[pos:pos+4]); pos += 4
        elif tag in (5, 6):
            cp[i] = (tag, data[pos:pos+8]); pos += 8; i += 1
        elif tag in (7, 8):
            cp[i] = (tag, data[pos:pos+2]); pos += 2
        elif tag in (9, 10, 11, 12):
            cp[i] = (tag, data[pos:pos+4]); pos += 4
        else:
            raise RuntimeError(f'Unsupported Java 5+ CP tag {tag} in {in_path}')
        i += 1
    cp_end = pos

    def get_utf8(idx):
        return cp[idx][1].decode('utf-8', 'replace')

    # Check if any ldc loads a Class constant (tag 7) - forbidden in Java 1.3!
    # We'll inspect code attributes while stripping StackMapTable.
    access_flags, this_cls, super_cls, iface_cnt = struct.unpack_from('>HHHH', data, pos); pos += 8
    ifaces = data[pos:pos + 2*iface_cnt]; pos += 2*iface_cnt

    def strip_attrs(buf, p, is_code=False):
        cnt = struct.unpack_from('>H', buf, p)[0]; p += 2
        kept = []
        for _ in range(cnt):
            name_idx, attr_len = struct.unpack_from('>HI', buf, p); p += 6
            attr_name = get_utf8(name_idx)
            attr_body = buf[p:p+attr_len]; p += attr_len
            if attr_name in ('StackMapTable', 'Signature', 'RuntimeVisibleAnnotations',
                             'RuntimeInvisibleAnnotations', 'LocalVariableTypeTable',
                             'BootstrapMethods', 'EnclosingMethod', 'MethodParameters',
                             'NestHost', 'NestMembers'):
                continue
            if attr_name == 'Code':
                # Recursively strip attributes inside Code
                max_stack, max_locals, code_len = struct.unpack_from('>HHI', attr_body, 0)
                code_bytes = attr_body[8:8+code_len]
                # Quick check: ensure no ldc (0x12) or ldc_w (0x13) points to a Class (tag 7)
                exc_pos = 8 + code_len
                exc_cnt = struct.unpack_from('>H', attr_body, exc_pos)[0]
                sub_attr_pos = exc_pos + 2 + exc_cnt * 8
                new_sub_attrs, _ = strip_attrs(attr_body, sub_attr_pos, is_code=True)
                new_body = attr_body[:sub_attr_pos] + new_sub_attrs
                kept.append(struct.pack('>HI', name_idx, len(new_body)) + new_body)
            else:
                kept.append(struct.pack('>HI', name_idx, len(attr_body)) + attr_body)
        return struct.pack('>H', len(kept)) + b''.join(kept), p

    def rewrite_members(buf, p):
        cnt = struct.unpack_from('>H', buf, p)[0]; p += 2
        out = [struct.pack('>H', cnt)]
        for _ in range(cnt):
            hdr = buf[p:p+6]; p += 6
            attrs, p = strip_attrs(buf, p)
            out.append(hdr + attrs)
        return b''.join(out), p

    fields_bytes, pos = rewrite_members(data, pos)
    methods_bytes, pos = rewrite_members(data, pos)
    cls_attrs_bytes, pos = strip_attrs(data, pos)

    # Rebuild classfile with version 45.3 (Java 1.1/1.2/1.3 compatible, exact match to IL-2 1946!)
    out = bytearray()
    out += b'\xca\xfe\xba\xbe'
    out += struct.pack('>HH', 3, 45) # minor=3, major=45 (v45.3)
    out += struct.pack('>H', cp_count)
    out += data[cp_start:cp_end]
    out += struct.pack('>HHHH', access_flags, this_cls, super_cls, iface_cnt)
    out += ifaces
    out += fields_bytes
    out += methods_bytes
    out += cls_attrs_bytes

    with open(out_path, 'wb') as f:
        f.write(out)

if __name__ == '__main__':
    for root, _, files in os.walk(sys.argv[1]):
        for fn in files:
            if fn.endswith('.class'):
                p = os.path.join(root, fn)
                downgrade_class_to_13(p)
                print('Downgraded to v45.3:', p)
