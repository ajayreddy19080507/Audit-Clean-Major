"""Sandbox worker. Reads ONE JSON job on stdin, runs transform() over the requested cells, prints JSON.

Started by sandbox.py with `python -I` (isolated mode). Defense in depth: the parent has already run an AST allowlist;
here the code additionally gets a minimal builtins table, a guarded import, and CPU / memory limits where supported."""
import io
import json
import sys

ALLOWED = {"re", "math", "datetime", "unicodedata", "string"}
SAFE = ["abs", "all", "any", "ascii", "bin", "bool", "chr", "dict", "divmod", "enumerate", "filter", "float", "format",
        "frozenset", "hex", "int", "isinstance", "iter", "len", "list", "map", "max", "min", "next", "oct", "ord", "pow",
        "range", "repr", "reversed", "round", "set", "sorted", "str", "sum", "tuple", "zip", "Exception", "ValueError",
        "TypeError", "KeyError", "IndexError", "ZeroDivisionError", "AttributeError", "StopIteration"]


def main() -> None:
    job = json.loads(sys.stdin.read())
    real_out, sys.stdout = sys.stdout, io.StringIO()
    try:
        try:
            import resource
            mem = int(job.get("mem_mb", 1024)) * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
            cpu = int(job.get("cpu_s", 20))
            resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
        except Exception:
            pass  # platforms without `resource` (Windows): rely on the parent's wall-clock timeout
        import builtins
        real_import = builtins.__import__

        def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
            if level != 0 or name.split(".")[0] not in ALLOWED:
                raise ImportError(f"import of {name!r} is not allowed")
            return real_import(name, globals, locals, fromlist, level)

        safe = {k: getattr(builtins, k) for k in SAFE}
        safe["__import__"] = guarded_import
        ns = {"__builtins__": safe}
        exec(compile(job["code"], "<step>", "exec"), ns)
        fn = ns["transform"]
        cols, targets, out = job["columns"], job["targets"], []
        for row in job["rows"]:
            ctx = dict(zip(cols, row))
            for c in targets:
                v = fn(row[c], dict(ctx))
                if not isinstance(v, str):
                    raise TypeError(f"transform returned {type(v).__name__}, expected str")
                out.append(v)
        result = {"ok": True, "out": out}
    except BaseException as e:  # includes MemoryError and RecursionError
        result = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}
    sys.stdout = real_out
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
