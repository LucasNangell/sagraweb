"""Testes do serviço de identidade facial (token + similaridade)."""
from __future__ import annotations

import time

import numpy as np
import pytest
from fastapi import HTTPException

from services import face_identity_service as face_svc


def test_cosine_similarity_identical():
    a = np.ones(128, dtype=np.float32)
    a = a / np.linalg.norm(a)
    assert face_svc.cosine_similarity(a, a) == pytest.approx(1.0, abs=1e-5)


def test_cosine_similarity_orthogonal():
    a = np.zeros(128, dtype=np.float32)
    a[0] = 1.0
    b = np.zeros(128, dtype=np.float32)
    b[1] = 1.0
    assert face_svc.cosine_similarity(a, b) == pytest.approx(0.0, abs=1e-5)


def test_face_token_roundtrip(monkeypatch):
    monkeypatch.setenv("SAGRA_SESSION_SECRET", "test-session-secret-32-chars-minimum!!")
    token = face_svc.create_face_token(
        ponto=1234,
        nome="Teste",
        os_ano=2026,
        os_id=99,
        tablet_ponto=9000,
        ttl_sec=60,
    )
    payload = face_svc.verify_face_token(
        token,
        os_ano=2026,
        os_id=99,
        tablet_ponto=9000,
        consume=True,
    )
    assert payload["ponto"] == 1234
    assert payload["nome"] == "Teste"

    with pytest.raises(HTTPException) as exc:
        face_svc.verify_face_token(
            token,
            os_ano=2026,
            os_id=99,
            tablet_ponto=9000,
            consume=True,
        )
    assert exc.value.status_code == 401


def test_face_token_wrong_os(monkeypatch):
    monkeypatch.setenv("SAGRA_SESSION_SECRET", "test-session-secret-32-chars-minimum!!")
    token = face_svc.create_face_token(
        ponto=1,
        nome="A",
        os_ano=2026,
        os_id=1,
        tablet_ponto=2,
    )
    with pytest.raises(HTTPException) as exc:
        face_svc.verify_face_token(token, os_ano=2026, os_id=2, tablet_ponto=2, consume=False)
    assert exc.value.status_code == 401


def test_face_token_expired(monkeypatch):
    monkeypatch.setenv("SAGRA_SESSION_SECRET", "test-session-secret-32-chars-minimum!!")
    token = face_svc.create_face_token(
        ponto=1,
        nome="A",
        os_ano=2026,
        os_id=1,
        tablet_ponto=2,
        ttl_sec=-1,
    )
    # força exp no passado
    time.sleep(0.05)
    with pytest.raises(HTTPException) as exc:
        face_svc.verify_face_token(token, os_ano=2026, os_id=1, tablet_ponto=2, consume=False)
    assert exc.value.status_code == 401


def test_opencv_embedding_from_synthetic_face(tmp_path, monkeypatch):
    import cv2

    # Imagem com retângulo claro (Haar pode ou não detectar) — testa só embedding interno
    img = np.zeros((240, 240, 3), dtype=np.uint8)
    cv2.rectangle(img, (60, 40), (180, 200), (200, 200, 200), -1)
    cv2.circle(img, (100, 100), 8, (20, 20, 20), -1)
    cv2.circle(img, (140, 100), 8, (20, 20, 20), -1)
    emb = face_svc._opencv_embedding(img)
    assert emb.shape == (128,)
    assert abs(float(np.linalg.norm(emb)) - 1.0) < 1e-4


def _reset_detector(monkeypatch, *, haar=None, yunet=None):
    monkeypatch.setattr(face_svc, "_detector_checked", True)
    monkeypatch.setattr(face_svc, "_haar_cascade", haar)
    monkeypatch.setattr(face_svc, "_yunet_model_path", yunet)


def _jpeg_bytes(h: int = 300, w: int = 300) -> bytes:
    import cv2

    img = (np.random.default_rng(0).random((h, w, 3)) * 255).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def test_detector_unavailable_returns_503(monkeypatch):
    """OpenCV 5 sem CascadeClassifier e sem YuNet: erro claro (503), não 500."""
    _reset_detector(monkeypatch)
    with pytest.raises(HTTPException) as exc:
        face_svc.compute_embedding_from_bytes(_jpeg_bytes())
    assert exc.value.status_code == 503
    assert "opencv-python-headless<5" in exc.value.detail


def test_load_haar_cascade_without_classifier(monkeypatch):
    import cv2

    monkeypatch.delattr(cv2, "CascadeClassifier", raising=False)
    assert face_svc._load_haar_cascade() is None


class _FakeCascade:
    def __init__(self, faces):
        self.faces = faces

    def detectMultiScale(self, gray, **kwargs):  # noqa: N802 - API OpenCV
        return self.faces


def test_no_face_detected_returns_400(monkeypatch):
    _reset_detector(monkeypatch, haar=_FakeCascade(()))
    with pytest.raises(HTTPException) as exc:
        face_svc.compute_embedding_from_bytes(_jpeg_bytes())
    assert exc.value.status_code == 400


def test_enroll_user_face_with_detected_face(monkeypatch, tmp_path):
    _reset_detector(monkeypatch, haar=_FakeCascade([(50, 50, 120, 120), (10, 10, 90, 90)]))
    monkeypatch.setattr(face_svc, "face_images_dir", lambda: tmp_path)
    monkeypatch.setattr(face_svc, "_onnx_checked", True)
    monkeypatch.setattr(face_svc, "_onnx_session", None)
    calls = []
    monkeypatch.setattr(face_svc.db, "execute_query", lambda sql, params=None: calls.append(params))

    out = face_svc.enroll_user_face(4321, _jpeg_bytes())

    assert out == {"ponto": 4321, "active": True, "has_face": True}
    assert (tmp_path / "4321.jpg").is_file()
    ponto, emb_json, path = calls[0]
    assert ponto == 4321
    assert len(face_svc.embedding_from_json(emb_json)) == face_svc.EMBEDDING_DIM
    assert path.endswith("4321.jpg")


def test_large_image_is_downscaled():
    img = face_svc._decode_image(_jpeg_bytes(h=4000, w=3000))
    assert max(img.shape[:2]) == face_svc._MAX_IMAGE_SIDE
