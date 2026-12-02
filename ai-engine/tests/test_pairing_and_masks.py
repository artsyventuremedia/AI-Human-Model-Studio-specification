"""Regression tests: architecture-paired adapters, shared-UNet adapter state, face exclusion in garment masks."""
import types

import numpy as np
from PIL import Image

from ims_ai.identity import adapter_task, drop_ip_adapters, ensure_ip_adapters
from ims_ai.segmentation import Segmenter


def test_adapter_task_matches_base_architecture():
    assert adapter_task(types.SimpleNamespace(is_xl=True), "identity") == "identity"
    assert adapter_task(types.SimpleNamespace(is_xl=False), "garment") == "garment_dev"


class _Entry:
    def __init__(self, name):
        self.name, self.path = name, f"/m/{name}"
        self.install_config = {"subfolder": "s", "weight_name": "w", "image_encoder_folder": "e"}


class _Reg:
    def resolve(self, task):
        return _Entry(task)


class _Pipe:
    """Two pipelines sharing one UNet, like AutoPipeline.from_pipe()."""

    def __init__(self, unet):
        self.unet, self.image_encoder, self.loads, self.unloads = unet, None, [], 0

    def load_ip_adapter(self, paths, **kw):
        self.loads.append(tuple(paths))
        self.image_encoder = object()

    def unload_ip_adapter(self):
        self.unloads += 1


def test_adapter_state_tracked_on_shared_unet():
    unet = types.SimpleNamespace()
    t2i, inpaint = _Pipe(unet), _Pipe(unet)
    ensure_ip_adapters(t2i, None, _Reg(), ("identity",))
    ensure_ip_adapters(inpaint, None, _Reg(), ("garment", "identity"))  # swaps adapters on the shared UNet
    assert inpaint.unloads == 1
    # t2i must notice the UNet no longer holds only its adapter and reload (the old per-pipeline flag skipped this)
    ensure_ip_adapters(t2i, None, _Reg(), ("identity",))
    assert t2i.loads == [("/m/identity",), ("/m/identity",)] and t2i.unloads == 1
    drop_ip_adapters(t2i)
    assert getattr(unet, "_ims_ip", None) is None


def test_exclude_regions_removes_face_from_garment_mask():
    mask = Image.new("L", (100, 100), 255)
    out = Segmenter.exclude_regions(mask, [(40, 10, 20, 20)], margin=0.25)
    a = np.asarray(out)
    assert a[20, 50] == 0 and a[5, 50] == 0  # face box + margin cleared
    assert a[80, 50] == 255  # garment area kept
    assert Segmenter.exclude_regions(mask, []) is mask
