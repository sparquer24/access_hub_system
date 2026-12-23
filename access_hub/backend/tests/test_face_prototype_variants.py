"""
Camera-look enrollment vectors (face_prototype ENROLL_VARIANTS): what is embedded, what is
sent to qdrant-api, and that the photo vector is unchanged. Models are faked.
"""
import logging
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from app.utils import face_prototype as fp

LOG = logging.getLogger("test")


def _face(seed=0):
    rng = np.random.default_rng(seed)
    face = rng.integers(40, 220, (112, 112, 3), dtype=np.uint8)
    face[..., 2] = np.clip(face[..., 2].astype(int) + 40, 0, 255)  # some colour
    return face


class FakeEmbedder:
    """Embeds by image statistics, so grey / small / colour faces get different vectors."""

    def __init__(self):
        self.calls = []

    def get_embeddings(self, faces):
        self.calls.append(list(faces))
        out = []
        for f in faces:
            small = np.asarray(f, dtype=np.float32)[::14, ::14].reshape(-1)  # 8x8x3 = 192
            v = np.concatenate([small, np.zeros(512 - small.size, dtype=np.float32)])
            v[-1] = float(np.std(f[..., 2].astype(np.float32) - f[..., 0]))  # colour
            out.append(v + 1.0)
        return np.stack(out)


class TestAlignedFaceVectors:
    def test_photo_only_by_default(self):
        assert fp.ENROLL_VARIANTS == ()
        emb = FakeEmbedder()
        out = fp.aligned_face_vectors(_face(), emb, LOG)
        assert [v for v, _ in out] == ["photo"]
        assert len(emb.calls) == 1 and len(emb.calls[0]) == 26

    def test_variants_are_separate_unit_vectors_in_one_call(self):
        emb = FakeEmbedder()
        out = fp.aligned_face_vectors(_face(), emb, LOG, variants=("cctv", "night"), views=6,
                                      rng=np.random.default_rng(1))
        assert [v for v, _ in out] == ["photo", "cctv", "night"]
        for _, vec in out:
            assert vec.shape == (512,) and np.isclose(np.linalg.norm(vec), 1.0)
        assert len(emb.calls) == 1 and len(emb.calls[0]) == 26 + 12
        assert not np.allclose(out[0][1], out[1][1])

    def test_photo_vector_does_not_change_with_variants(self):
        np.random.seed(0)
        a = fp.aligned_face_vectors(_face(), FakeEmbedder(), LOG, variants=(), num_variants=0)
        b = fp.aligned_face_vectors(_face(), FakeEmbedder(), LOG, variants=("cctv",), views=4, num_variants=0,
                                    rng=np.random.default_rng(2))
        assert np.allclose(a[0][1], b[0][1])

    def test_unknown_variant_ignored(self):
        out = fp.aligned_face_vectors(_face(), FakeEmbedder(), LOG, variants=("cctv", "sepia"), views=3)
        assert [v for v, _ in out] == ["photo", "cctv"]

    def test_embedding_failure_returns_nothing(self):
        emb = MagicMock()
        emb.get_embeddings.return_value = None
        assert fp.aligned_face_vectors(_face(), emb, LOG, variants=("cctv",), views=3) == []


class TestViews:
    def test_night_view_is_grey(self):
        view = fp.night_view(_face(), np.random.default_rng(3))
        assert view.shape == (112, 112, 3)
        assert (view[..., 0] == view[..., 1]).all() and (view[..., 1] == view[..., 2]).all()

    def test_cctv_view_keeps_size_and_loses_detail(self):
        face = _face()
        view = fp.cctv_view(face, np.random.default_rng(4))
        assert view.shape == face.shape and view.dtype == np.uint8
        assert fp.calculate_sharpness_bgr(view) < fp.calculate_sharpness_bgr(face)

    def test_to_gray3(self):
        g = fp.to_gray3(_face())
        assert g.shape == (112, 112, 3) and (g[..., 0] == g[..., 2]).all()


class TestEnrollPhotosRequest:
    def _enroll(self, vectors_per_photo, photos=2):
        response = MagicMock(status_code=200, text="ok")
        with patch.object(fp, "decode_image_b64", return_value=np.zeros((10, 10, 3), np.uint8)), \
             patch.object(fp, "build_face_vectors", side_effect=vectors_per_photo), \
             patch.object(fp.requests, "post", return_value=response) as post:
            result = {}
            ok = fp.enroll_photos("e1", ["a"] * photos, "http://q/embedding", "employee_id", LOG, "[T]",
                                  organization_id="org-1", result=result)
        return ok, result, post

    def test_sends_every_vector_with_its_variant(self):
        v = np.ones(512) / np.sqrt(512)
        ok, result, post = self._enroll([[("photo", v), ("cctv", v), ("night", v)], [("photo", v)]])
        assert ok
        body = post.call_args.kwargs["json"]
        assert body["variants"] == ["photo", "cctv", "night", "photo"]
        assert len(body["embeddings"]) == 4
        assert body["person_type"] == "employee" and body["organization_id"] == "org-1"
        # "photos enrolled" in the UI counts photos, not vectors
        assert result["stored"] == 2 and result["vectors"] == 4

    def test_photo_without_face_is_skipped(self):
        v = np.ones(512) / np.sqrt(512)
        ok, result, post = self._enroll([[], [("photo", v)]])
        assert ok and result["stored"] == 1
        assert post.call_args.kwargs["json"]["variants"] == ["photo"]

    def test_no_face_anywhere(self):
        ok, result, post = self._enroll([[], []])
        assert not ok and "No clear face" in result["reason"]
        post.assert_not_called()


@pytest.mark.parametrize("value, expected", [("", ()), ("cctv", ("cctv",)), ("night, cctv", ("night", "cctv")),
                                             ("cctv,bogus", ("cctv",))])
def test_enroll_variants_setting(monkeypatch, value, expected):
    import importlib
    monkeypatch.setenv("ENROLL_VARIANTS", value)
    try:
        assert importlib.reload(fp).ENROLL_VARIANTS == expected
    finally:
        monkeypatch.delenv("ENROLL_VARIANTS")
        importlib.reload(fp)
