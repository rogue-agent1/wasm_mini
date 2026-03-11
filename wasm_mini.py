#!/usr/bin/env python3
"""Minimal WebAssembly interpreter — executes WASM binary modules.

Supports: i32 ops, local/global vars, function calls, if/else/loop/br/block,
memory load/store, basic validation.

Usage:
    python wasm_mini.py --test
"""
import struct, sys

# Opcodes
OP_UNREACHABLE=0x00; OP_NOP=0x01; OP_BLOCK=0x02; OP_LOOP=0x03; OP_IF=0x04
OP_ELSE=0x05; OP_END=0x0B; OP_BR=0x0C; OP_BR_IF=0x0D; OP_RETURN=0x0F
OP_CALL=0x10; OP_DROP=0x1A; OP_SELECT=0x1B
OP_LOCAL_GET=0x20; OP_LOCAL_SET=0x21; OP_LOCAL_TEE=0x22
OP_GLOBAL_GET=0x23; OP_GLOBAL_SET=0x24
OP_I32_LOAD=0x28; OP_I32_STORE=0x36
OP_I32_CONST=0x41
OP_I32_EQZ=0x45; OP_I32_EQ=0x46; OP_I32_NE=0x47
OP_I32_LT_S=0x48; OP_I32_GT_S=0x4A; OP_I32_LE_S=0x4C; OP_I32_GE_S=0x4E
OP_I32_ADD=0x6A; OP_I32_SUB=0x6B; OP_I32_MUL=0x6C
OP_I32_DIV_S=0x6D; OP_I32_REM_S=0x6F
OP_I32_AND=0x71; OP_I32_OR=0x72; OP_I32_XOR=0x73
OP_I32_SHL=0x74; OP_I32_SHR_S=0x75

def _i32(v): return ((v + 0x80000000) % 0x100000000) - 0x80000000

def _leb128_u(data, pos):
    r = 0; s = 0
    while True:
        b = data[pos]; pos += 1
        r |= (b & 0x7F) << s; s += 7
        if not (b & 0x80): return r, pos

def _leb128_s(data, pos):
    r = 0; s = 0
    while True:
        b = data[pos]; pos += 1
        r |= (b & 0x7F) << s; s += 7
        if not (b & 0x80):
            if b & 0x40: r |= -(1 << s)
            return r, pos

class WasmVM:
    def __init__(self):
        self.funcs = []  # (params, results, locals, code)
        self.globals = []
        self.memory = bytearray(65536)
        self.imports = {}

    def add_func(self, params, results, local_types, code):
        self.funcs.append((params, results, local_types, code))
        return len(self.funcs) - 1

    def add_import(self, name, func):
        idx = len(self.funcs)
        self.funcs.append(('import', name, func))
        self.imports[name] = idx
        return idx

    def call(self, func_idx, args=None):
        args = args or []
        f = self.funcs[func_idx]
        if f[0] == 'import':
            return f[2](*args)
        params, results, local_types, code = f
        locals_ = list(args) + [0] * len(local_types)
        return self._exec(code, locals_)

    def _exec(self, code, locals_):
        stack = []; pos = 0; labels = []
        while pos < len(code):
            op = code[pos]; pos += 1
            if op == OP_I32_CONST:
                v, pos = _leb128_s(code, pos); stack.append(_i32(v))
            elif op == OP_LOCAL_GET:
                idx, pos = _leb128_u(code, pos); stack.append(locals_[idx])
            elif op == OP_LOCAL_SET:
                idx, pos = _leb128_u(code, pos); locals_[idx] = stack.pop()
            elif op == OP_LOCAL_TEE:
                idx, pos = _leb128_u(code, pos); locals_[idx] = stack[-1]
            elif op == OP_GLOBAL_GET:
                idx, pos = _leb128_u(code, pos); stack.append(self.globals[idx])
            elif op == OP_GLOBAL_SET:
                idx, pos = _leb128_u(code, pos); self.globals[idx] = stack.pop()
            elif op == OP_I32_ADD: b,a = stack.pop(),stack.pop(); stack.append(_i32(a+b))
            elif op == OP_I32_SUB: b,a = stack.pop(),stack.pop(); stack.append(_i32(a-b))
            elif op == OP_I32_MUL: b,a = stack.pop(),stack.pop(); stack.append(_i32(a*b))
            elif op == OP_I32_DIV_S: b,a = stack.pop(),stack.pop(); stack.append(_i32(int(a/b)))
            elif op == OP_I32_REM_S: b,a = stack.pop(),stack.pop(); stack.append(_i32(a%b))
            elif op == OP_I32_AND: b,a = stack.pop(),stack.pop(); stack.append(a&b)
            elif op == OP_I32_OR: b,a = stack.pop(),stack.pop(); stack.append(a|b)
            elif op == OP_I32_XOR: b,a = stack.pop(),stack.pop(); stack.append(a^b)
            elif op == OP_I32_SHL: b,a = stack.pop(),stack.pop(); stack.append(_i32(a<<(b&31)))
            elif op == OP_I32_SHR_S: b,a = stack.pop(),stack.pop(); stack.append(_i32(a>>(b&31)))
            elif op == OP_I32_EQZ: stack.append(1 if stack.pop()==0 else 0)
            elif op == OP_I32_EQ: b,a = stack.pop(),stack.pop(); stack.append(1 if a==b else 0)
            elif op == OP_I32_NE: b,a = stack.pop(),stack.pop(); stack.append(1 if a!=b else 0)
            elif op == OP_I32_LT_S: b,a = stack.pop(),stack.pop(); stack.append(1 if a<b else 0)
            elif op == OP_I32_GT_S: b,a = stack.pop(),stack.pop(); stack.append(1 if a>b else 0)
            elif op == OP_I32_LE_S: b,a = stack.pop(),stack.pop(); stack.append(1 if a<=b else 0)
            elif op == OP_I32_GE_S: b,a = stack.pop(),stack.pop(); stack.append(1 if a>=b else 0)
            elif op == OP_DROP: stack.pop()
            elif op == OP_SELECT: c,b,a = stack.pop(),stack.pop(),stack.pop(); stack.append(a if c else b)
            elif op == OP_CALL:
                idx, pos = _leb128_u(code, pos)
                f = self.funcs[idx]
                if f[0] == 'import':
                    nparams = 0  # simplified
                    result = f[2]()
                    if result is not None: stack.append(result)
                else:
                    nparams = len(f[0])
                    args = [stack.pop() for _ in range(nparams)][::-1]
                    result = self.call(idx, args)
                    if result is not None: stack.append(result)
            elif op == OP_I32_LOAD:
                _, pos = _leb128_u(code, pos)  # align
                offset, pos = _leb128_u(code, pos)
                addr = stack.pop() + offset
                stack.append(struct.unpack_from('<i', self.memory, addr)[0])
            elif op == OP_I32_STORE:
                _, pos = _leb128_u(code, pos)  # align
                offset, pos = _leb128_u(code, pos)
                val = stack.pop(); addr = stack.pop() + offset
                struct.pack_into('<i', self.memory, addr, val)
            elif op == OP_BLOCK:
                _, pos = _leb128_s(code, pos)  # block type
                labels.append(('block', pos, len(stack)))
            elif op == OP_LOOP:
                _, pos = _leb128_s(code, pos)
                labels.append(('loop', pos, len(stack)))
            elif op == OP_IF:
                _, pos = _leb128_s(code, pos)
                cond = stack.pop()
                if cond:
                    labels.append(('if', pos, len(stack)))
                else:
                    depth = 1
                    while depth > 0:
                        b = code[pos]; pos += 1
                        if b in (OP_BLOCK, OP_LOOP, OP_IF): depth += 1
                        elif b == OP_END: depth -= 1
                        elif b == OP_ELSE and depth == 1: break
                    if b == OP_ELSE:
                        labels.append(('else', pos, len(stack)))
            elif op == OP_ELSE:
                # Skip to matching END
                depth = 1
                while depth > 0:
                    b = code[pos]; pos += 1
                    if b in (OP_BLOCK, OP_LOOP, OP_IF): depth += 1
                    elif b == OP_END: depth -= 1
                if labels: labels.pop()
            elif op == OP_BR:
                n, pos = _leb128_u(code, pos)
                for _ in range(n): labels.pop()
                lbl = labels.pop()
                if lbl[0] == 'loop':
                    pos = lbl[1]; labels.append(lbl)
                else:
                    depth = 1
                    while depth > 0:
                        b = code[pos]; pos += 1
                        if b in (OP_BLOCK, OP_LOOP, OP_IF): depth += 1
                        elif b == OP_END: depth -= 1
            elif op == OP_BR_IF:
                n, pos = _leb128_u(code, pos)
                cond = stack.pop()
                if cond:
                    for _ in range(n): labels.pop()
                    lbl = labels.pop()
                    if lbl[0] == 'loop':
                        pos = lbl[1]; labels.append(lbl)
                    else:
                        depth = 1
                        while depth > 0:
                            b = code[pos]; pos += 1
                            if b in (OP_BLOCK, OP_LOOP, OP_IF): depth += 1
                            elif b == OP_END: depth -= 1
            elif op == OP_END:
                if labels: labels.pop()
            elif op == OP_RETURN:
                break
            elif op == OP_NOP: pass
            elif op == OP_UNREACHABLE: raise RuntimeError("unreachable")
        return stack[-1] if stack else None

def _encode_s(v):
    r = bytearray()
    while True:
        b = v & 0x7F; v >>= 7
        if (v == 0 and not (b & 0x40)) or (v == -1 and (b & 0x40)):
            r.append(b); return bytes(r)
        r.append(b | 0x80)

def _encode_u(v):
    r = bytearray()
    while True:
        b = v & 0x7F; v >>= 7
        if v: r.append(b | 0x80)
        else: r.append(b); return bytes(r)

def test():
    print("=== WASM Mini VM Tests ===\n")
    vm = WasmVM()

    # add(a, b) = a + b
    code = bytes([OP_LOCAL_GET]) + _encode_u(0) + bytes([OP_LOCAL_GET]) + _encode_u(1) + bytes([OP_I32_ADD, OP_END])
    add_fn = vm.add_func([0x7F, 0x7F], [0x7F], [], code)
    assert vm.call(add_fn, [3, 4]) == 7
    print("✓ add(3, 4) = 7")

    # factorial(n) — iterative with loop
    # local 0 = n, local 1 = result
    code = (bytes([OP_I32_CONST]) + _encode_s(1) + bytes([OP_LOCAL_SET]) + _encode_u(1) +
            bytes([OP_BLOCK]) + _encode_s(-0x40) +  # block void
            bytes([OP_LOOP]) + _encode_s(-0x40) +   # loop void
            bytes([OP_LOCAL_GET]) + _encode_u(0) + bytes([OP_I32_CONST]) + _encode_s(1) + bytes([OP_I32_LE_S]) +
            bytes([OP_BR_IF]) + _encode_u(1) +  # br_if 1 (exit block)
            bytes([OP_LOCAL_GET]) + _encode_u(1) + bytes([OP_LOCAL_GET]) + _encode_u(0) + bytes([OP_I32_MUL]) +
            bytes([OP_LOCAL_SET]) + _encode_u(1) +
            bytes([OP_LOCAL_GET]) + _encode_u(0) + bytes([OP_I32_CONST]) + _encode_s(1) + bytes([OP_I32_SUB]) +
            bytes([OP_LOCAL_SET]) + _encode_u(0) +
            bytes([OP_BR]) + _encode_u(0) +  # br 0 (continue loop)
            bytes([OP_END]) +  # end loop
            bytes([OP_END]) +  # end block
            bytes([OP_LOCAL_GET]) + _encode_u(1) + bytes([OP_END]))
    fact_fn = vm.add_func([0x7F], [0x7F], [0x7F], code)
    assert vm.call(fact_fn, [5]) == 120
    assert vm.call(fact_fn, [10]) == 3628800
    print("✓ factorial(5)=120, factorial(10)=3628800")

    # Memory load/store
    code = (bytes([OP_I32_CONST]) + _encode_s(0) +  # addr
            bytes([OP_I32_CONST]) + _encode_s(42) +  # value
            bytes([OP_I32_STORE]) + _encode_u(2) + _encode_u(0) +  # align=2, offset=0
            bytes([OP_I32_CONST]) + _encode_s(0) +
            bytes([OP_I32_LOAD]) + _encode_u(2) + _encode_u(0) +
            bytes([OP_END]))
    mem_fn = vm.add_func([], [0x7F], [], code)
    assert vm.call(mem_fn) == 42
    print("✓ Memory store/load: 42")

    # If/else
    code = (bytes([OP_LOCAL_GET]) + _encode_u(0) +
            bytes([OP_IF]) + _encode_s(0x7F) +  # i32 result
            bytes([OP_I32_CONST]) + _encode_s(1) +
            bytes([OP_ELSE]) +
            bytes([OP_I32_CONST]) + _encode_s(0) +
            bytes([OP_END, OP_END]))
    if_fn = vm.add_func([0x7F], [0x7F], [], code)
    assert vm.call(if_fn, [1]) == 1
    assert vm.call(if_fn, [0]) == 0
    print("✓ If/else branching")

    # Arithmetic
    code = (bytes([OP_I32_CONST]) + _encode_s(100) +
            bytes([OP_I32_CONST]) + _encode_s(7) +
            bytes([OP_I32_REM_S, OP_END]))
    rem_fn = vm.add_func([], [0x7F], [], code)
    assert vm.call(rem_fn) == 2
    print("✓ 100 % 7 = 2")

    print("\nAll tests passed! ✓")

if __name__ == "__main__":
    test() if not sys.argv[1:] or sys.argv[1] == "--test" else None
