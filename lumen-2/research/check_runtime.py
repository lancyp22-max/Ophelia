"""Check portable inference imports; no model weights or personal data read."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import infer_lumen2

root = Path(__file__).resolve().parent
for name in ('coherence_numpy', 'mirror_canon', 'mirrorfield_cdma', 'mirrorfield_numpy',
             'scale_numpy', 'stage11_ecology_numpy', 'stage10_numpy'):
    module_path = Path(sys.modules[name].__file__).resolve()
    assert module_path.is_relative_to(root), (name, module_path)
assert 'torch' not in sys.modules
assert len(infer_lumen2.VALID_MODES) == 9
print('All 7 runtime dependencies resolve inside this distribution; no PyTorch loaded.')
