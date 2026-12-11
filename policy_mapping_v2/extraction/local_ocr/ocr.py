"""Spatial RapidOCR, with locally provisioned model files and no implicit downloads."""
from importlib.util import find_spec
from pathlib import Path
import threading

from policy_mapping_v2.extraction.local_ocr.storage import digest

MODEL_NAMES = {'Det': 'PP-OCRv6_det_small.onnx', 'Cls': 'ch_ppocr_mobile_v2.0_cls_mobile.onnx',
               'Rec': 'PP-OCRv6_rec_small.onnx'}


class RapidEngine:
    def __init__(self, model_paths=None):
        self.model_paths = model_paths or {}
        self.engine = None
        self.lock = threading.RLock()
        self.snapshot = {}

    def inventory(self):
        spec = find_spec('rapidocr')
        root = Path(spec.origin).parent/'models' if spec and spec.origin else Path('.')
        return {kind: {'path': str(path.resolve()), 'sha256': digest(path.read_bytes()) if path.is_file() else None}
            for kind, name in MODEL_NAMES.items() for path in [Path(self.model_paths.get(kind) or root/name)]}

    def load(self):
        if self.engine is not None:
            return
        spec = find_spec('rapidocr')
        if spec is None:
            raise RuntimeError('RapidOCR is unavailable. Install local_pdf_extraction/requirements.txt in your existing environment.')
        root = Path(spec.origin).parent/'models'
        paths = {kind: Path(self.model_paths.get(kind) or root/name) for kind, name in MODEL_NAMES.items()}
        missing = [str(path) for path in paths.values() if not path.is_file()]
        if missing:
            raise RuntimeError('Offline OCR models missing; no download was attempted. Supply installed ONNX paths: '+', '.join(missing))
        import onnxruntime
        onnxruntime.disable_telemetry_events()
        from rapidocr import RapidOCR
        parameters = {f'{kind}.model_path': str(path.resolve()) for kind, path in paths.items()}
        parameters.update({'EngineConfig.onnxruntime.use_cuda': False,
            'EngineConfig.onnxruntime.intra_op_num_threads': 2, 'EngineConfig.onnxruntime.inter_op_num_threads': 1,
            'Global.log_level': 'error'})
        self.engine = RapidOCR(params=parameters)
        self.snapshot = {kind: {'filename': path.name, 'sha256': digest(path.read_bytes())} for kind, path in paths.items()}

    def recognize(self, image_path):
        with self.lock:
            self.load()
            result = self.engine(str(image_path))
            if result.boxes is None or result.txts is None:
                return []
            if result.scores is None or len(result.boxes) != len(result.txts) or len(result.txts) != len(result.scores):
                raise ValueError('OCR returned inconsistent text/box/confidence arrays')
            return [{'text': str(text), 'polygon': [[float(x), float(y)] for x, y in polygon],
                'confidence': float(score)} for polygon, text, score in zip(result.boxes, result.txts, result.scores)]
