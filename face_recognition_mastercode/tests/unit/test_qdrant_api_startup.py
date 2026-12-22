"""qdrant-api: its entry point must import real names, and the filter fields must be indexed."""
import ast
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

API = Path(__file__).parents[2] / "qdrant-api"


def _defined_names(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))} | {
        t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}


def test_main_imports_only_names_the_handler_defines():
    # A rename here once left main.py importing a function that no longer existed, which only
    # shows up as a crash loop after the service is rebuilt.
    handler = _defined_names(API / "app" / "services" / "qdrant_handler.py")
    tree = ast.parse((API / "main.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "app.services.qdrant_handler":
            assert {a.name for a in node.names} <= handler


def _load_handler(monkeypatch, exists):
    fake_client = MagicMock()
    fake_client.collection_exists.return_value = exists
    qc = types.ModuleType("qdrant_client")
    qc.QdrantClient = MagicMock(return_value=fake_client)
    http = types.ModuleType("qdrant_client.http")
    http.models = MagicMock()
    qmodels = types.ModuleType("qdrant_client.models")
    qmodels.PointStruct = MagicMock()
    fastapi = types.ModuleType("fastapi")
    fastapi.status = MagicMock()
    cfg = types.ModuleType("app.config")
    cfg.QDRANT_HOST, cfg.QDRANT_PORT, cfg.VECTOR_SIZE, cfg.COLLECTION_NAME = "h", 1, 512, "vec"
    log = types.ModuleType("app.utils.logger")
    log.setup_logger = lambda name: MagicMock()
    for name, mod in {"qdrant_client": qc, "qdrant_client.http": http, "qdrant_client.models": qmodels,
                      "fastapi": fastapi, "app": types.ModuleType("app"), "app.config": cfg,
                      "app.utils": types.ModuleType("app.utils"), "app.utils.logger": log}.items():
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.delitem(sys.modules, "qdrant_handler_under_test", raising=False)
    spec = __import__("importlib.util").util.spec_from_file_location(
        "qdrant_handler_under_test", API / "app" / "services" / "qdrant_handler.py")
    module = __import__("importlib.util").util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, fake_client


def test_filter_fields_are_indexed_for_new_and_existing_collections(monkeypatch):
    for exists in (False, True):
        module, client = _load_handler(monkeypatch, exists)
        assert module.create_collection() is True
        fields = [c.kwargs["field_name"] for c in client.create_payload_index.call_args_list]
        assert fields == ["organization_id", "person_type", "person_id"]
        assert client.create_collection.called is (not exists)


def test_index_failure_does_not_stop_startup(monkeypatch):
    module, client = _load_handler(monkeypatch, True)
    client.create_payload_index.side_effect = RuntimeError("boom")
    assert module.create_collection() is True
