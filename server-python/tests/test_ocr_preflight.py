from pathlib import Path
import subprocess

import pytest


def test_tesseract_preflight_verifies_required_languages_without_reading_media(monkeypatch):
    from app.video_context import TesseractOcr
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout='List of available languages (2):\neng\nchi_sim\n', stderr='')
    monkeypatch.setattr('app.video_context.subprocess.run', run)
    TesseractOcr(command='ocr-test').check_available()
    assert calls == [['ocr-test', '--list-langs']]


@pytest.mark.parametrize('failure', ['missing-command', 'missing-language'])
def test_missing_ocr_configuration_has_actionable_safe_error(monkeypatch, failure):
    from app.video_context import TesseractOcr, OcrUnavailable
    def run(command, **kwargs):
        if failure == 'missing-command':
            raise FileNotFoundError('private system output')
        return subprocess.CompletedProcess(command, 0, stdout='eng\n', stderr='private system output')
    monkeypatch.setattr('app.video_context.subprocess.run', run)
    with pytest.raises(OcrUnavailable) as caught:
        TesseractOcr().check_available()
    assert 'private' not in str(caught.value)
    assert ('OCR_COMMAND' if failure == 'missing-command' else 'chi_sim') in str(caught.value)


def test_missing_ocr_skips_video_frame_extraction(tmp_path, monkeypatch):
    from app.video_context import VideoContextBuilder, OcrUnavailable
    from test_video_context import Storage
    class Ocr:
        def check_available(self): raise OcrUnavailable('Tesseract missing')
    def forbidden(*args, **kwargs): pytest.fail('do not extract frames when OCR cannot run')
    monkeypatch.setattr('app.video_context.subprocess.run', forbidden)
    builder = VideoContextBuilder(Storage(), ocr_factory=Ocr, temp_dir=tmp_path)
    with pytest.raises(OcrUnavailable):
        builder._extract_key_frames('video', 'original', tmp_path, None, [])
