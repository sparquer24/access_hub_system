"""Every import of a name from another module of this project must resolve.

A rename that leaves a caller behind only fails when that code path first runs: at start-up
after a rebuild, or as a 500 in one endpoint. This reads the code (no imports are executed)."""
import ast
from pathlib import Path

ROOTS = [p for p in Path(__file__).parents[2].iterdir() if p.is_dir() and p.name in (
    "qdrant-api", "frame-extractor", "object-detector", "face-recognizer", "registration")]
SKIP_DIRS = {"tests", "__pycache__", "migrations", "venv", ".venv"}
# Known dead code: not imported by anything.
KNOWN = ()


def _module_file(base):
    if (base / "__init__.py").exists():
        return base / "__init__.py"
    return base.with_suffix(".py") if base.with_suffix(".py").exists() else None


def _names(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names, star = set(), False

    def visit(body):
        nonlocal star
        for n in body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(n.name)
            elif isinstance(n, ast.Assign):
                names.update(x.id for t in n.targets for x in ast.walk(t) if isinstance(x, ast.Name))
            elif isinstance(n, (ast.AnnAssign, ast.AugAssign)) and isinstance(n.target, ast.Name):
                names.add(n.target.id)
            elif isinstance(n, ast.Import):
                names.update((a.asname or a.name).split(".")[0] for a in n.names)
            elif isinstance(n, ast.ImportFrom):
                for a in n.names:
                    star = star or a.name == "*"
                    names.add(a.asname or a.name)
            elif isinstance(n, (ast.If, ast.Try, ast.With)):
                for field in ("body", "orelse", "finalbody"):
                    visit(getattr(n, field, []))
                for handler in getattr(n, "handlers", []):
                    visit(handler.body)

    visit(tree.body)
    return names, star or "__getattr__" in names


def _problems(root, only_package=None):
    found = []
    for f in sorted(root.rglob("*.py")):
        if SKIP_DIRS & set(f.relative_to(root).parts):
            continue
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            if not isinstance(n, ast.ImportFrom):
                continue
            module = (n.module or "").split(".") if n.module else []
            if n.level:
                base = f.parent
                for _ in range(n.level - 1):
                    base = base.parent
            else:
                if not module or not ((root / module[0]).exists() or (root / (module[0] + ".py")).exists()):
                    continue  # a third-party or standard-library import
                if only_package and module[0] != only_package:
                    continue
                base = root
            package = base.joinpath(*module)
            target = _module_file(package) if module else base / "__init__.py"
            where = f"{f.relative_to(root).as_posix()}:{n.lineno}"
            if target is None or not target.exists():
                found.append(f"{where} imports from missing module {n.module}")
                continue
            names, star = _names(target)
            if star:
                continue
            for a in n.names:
                if a.name != "*" and a.name not in names and not _module_file(package / a.name):
                    found.append(f"{where} imports {a.name} from {n.module or '.'}, which does not define it")
    return [p for p in found if not any(p.startswith(k) for k in KNOWN)]


def test_project_imports_resolve():
    problems = [f"{r.name}/{p}" for r in ROOTS for p in _problems(r)]
    assert not problems, "\n".join(problems)
