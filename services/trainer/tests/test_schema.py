import json
import subprocess

from fencepost_trainer.features import (
    FEATURE_NAMES,
    FEATURE_VERSION,
    NUM_FEATURES,
    SCHEMA_HASH,
    schema_hash,
)


def test_schema_hash_pinned():
    assert FEATURE_VERSION == 1
    assert NUM_FEATURES == 31
    assert len(set(FEATURE_NAMES)) == NUM_FEATURES
    assert schema_hash() == SCHEMA_HASH


def test_schema_matches_go(model_check):
    out = json.loads(
        subprocess.run(
            [str(model_check), "-schema"], capture_output=True, check=True, text=True
        ).stdout
    )
    assert out["feature_version"] == FEATURE_VERSION
    assert tuple(out["feature_names"]) == FEATURE_NAMES
    assert int(out["schema_hash"], 16) == SCHEMA_HASH
