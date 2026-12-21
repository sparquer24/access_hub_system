"""Exercise the real batch splitting logic without loading a model or GPU."""
import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


@pytest.mark.parametrize('failure', ['truncated', 'out_of_memory'])
def test_batched_vectors_stay_aligned_with_all_twenty_faces(failure):
    path = Path(__file__).parents[2] / 'face-recognizer' / 'services' / 'arcface.py'
    spec = importlib.util.spec_from_file_location('test_arcface_impl', path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {name: MagicMock() for name in ('config', 'utils.logger', 'onnxruntime', 'cv2')}):
        spec.loader.exec_module(module)
    model = module.FaceEmbedder.__new__(module.FaceEmbedder)
    model.input_name, model.output_name = 'in', 'out'
    model.session = MagicMock()

    def predict(outputs, feeds):
        ids = feeds['in']
        if len(ids) > 4:
            if failure == 'out_of_memory':
                raise RuntimeError('batch too large')
            ids = ids[:1]
        return [np.repeat(ids[:, None], 512, axis=1)]

    model.session.run.side_effect = predict
    vectors = model._embed_batch(np.arange(20))
    assert vectors.shape == (20, 512)
    np.testing.assert_array_equal(vectors[:, 0], np.arange(20))
