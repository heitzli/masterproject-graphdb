from contextlib import contextmanager
from functools import wraps
from time import time_ns

from .expression import BinOp, Expr, Key, Literal


def pretty(expr: Expr) -> str:
    if isinstance(expr, Key):
        return expr.name
    if isinstance(expr, Literal):
        return repr(expr.value)
    if isinstance(expr, BinOp):
        return f"({pretty(expr.left)} {expr.op} {pretty(expr.right)})"
    return str(expr)


def timeit(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        start = time_ns()
        result = func(*args, **kwargs)
        elapsed = (time_ns() - start) / 1_000_000

        if args and hasattr(args[0].__class__, func.__name__):
            class_name = args[0].__class__.__name__
            print(f"{class_name}.{func.__name__}: {elapsed:.3f}ms")
        else:
            print(f"{func.__name__}: {elapsed:.3f}ms")

        return result

    return wrapper


@contextmanager
def time_block(name: str):
    """Context manager for timing a block of code."""
    start = time_ns()
    try:
        yield
    finally:
        elapsed = (time_ns() - start) / 1_000_000
        print(f"{name}: {elapsed:.3f}ms")
