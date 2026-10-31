import hashlib
import json

import pytest
from app.ml.portability import reference, verify
from test_learning_models import write_test_model
from test_phase5_models import fitted  # noqa: F401


def test_read_only_model_parity_and_reject_changed_evidence(tmp_path, fitted):  # noqa: F811
    source, _, _ = fitted
    root = tmp_path / "models"
    meta, _ = write_test_model(source, root, "nfl-SYNTHETIC-portability")
    before = {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()}
    data = reference(root, [("NFL", meta["model_version"])])
    path = tmp_path / "reference.json"
    path.write_text(json.dumps(data))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert verify(root, path, digest)["models_checked"] == 1
    assert before == {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()}
    with pytest.raises(ValueError, match="checksum"):
        verify(root, path, "0" * 64)
    data["models"][0]["predictions"][0] += 0.01
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Numerical"):
        verify(root, path, hashlib.sha256(path.read_bytes()).hexdigest())
    data["libraries"]["numpy"] = "wrong-version"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="library"):
        verify(root, path, hashlib.sha256(path.read_bytes()).hexdigest())
