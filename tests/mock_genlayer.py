"""Minimal local stub of the GenLayer SDK surface the contract uses.

Lets the contract logic run under plain CPython for unit tests. It does NOT
emulate GenVM consensus; nondet calls are driven by test-controlled fakes.
"""
import sys
import types


class _SizedInt(int):
    pass


u8 = u16 = u32 = u64 = u128 = u256 = _SizedInt
i8 = i16 = i32 = i64 = i128 = i256 = _SizedInt
bigint = _SizedInt


class Address(str):
    pass


class TreeMap(dict):
    def __class_getitem__(cls, item):
        return cls


class DynArray(list):
    def __class_getitem__(cls, item):
        return cls


def allow_storage(cls):
    return cls


class _UserError(Exception):
    pass


class _Return:
    def __init__(self, calldata):
        self.calldata = calldata


class _VM:
    UserError = _UserError
    Return = _Return

    @staticmethod
    def run_nondet_unsafe(leader_fn, validator_fn):
        result = leader_fn()
        if not validator_fn(_Return(result)):
            raise _UserError("validator disagreed with leader")
        return result


class _Web:
    # test-controlled: url -> text, or Exception instance to raise
    pages = {}

    @staticmethod
    def render(url, mode="text"):
        page = _Web.pages.get(url, "")
        if isinstance(page, Exception):
            raise page
        return page


class _Nondet:
    web = _Web
    # test-controlled callable(prompt) -> dict
    prompt_handler = None

    @staticmethod
    def exec_prompt(prompt, response_format="text"):
        assert _Nondet.prompt_handler is not None, "set prompt_handler in test"
        return _Nondet.prompt_handler(prompt)


class _Message:
    sender_address = Address("0xCLIENT")
    value = 0


class _Public:
    @staticmethod
    def view(fn):
        return fn

    @staticmethod
    def write(fn):
        return fn


_Public.write.payable = staticmethod(lambda fn: fn)


class _GL:
    Contract = object
    public = _Public
    vm = _VM
    nondet = _Nondet
    message = _Message


gl = _GL()


def install():
    mod = types.ModuleType("genlayer")
    names = {
        "gl": gl, "Address": Address, "TreeMap": TreeMap, "DynArray": DynArray,
        "allow_storage": allow_storage,
        "u8": u8, "u16": u16, "u32": u32, "u64": u64, "u128": u128, "u256": u256,
        "i8": i8, "i16": i16, "i32": i32, "i64": i64, "i128": i128, "i256": i256,
        "bigint": bigint,
    }
    mod.__dict__.update(names)
    mod.__all__ = list(names)
    sys.modules["genlayer"] = mod
    return mod
