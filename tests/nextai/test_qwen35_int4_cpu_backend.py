from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import torch
import torchao
from torchao.prototype.quantization.int4 import (
    Int4OpaqueTensor,
    Int4WeightOnlyOpaqueTensorConfig,
)
from torchao.quantization import Int8WeightOnlyConfig, quantize_


class TorchAOCPUInt4BackendTests(unittest.TestCase):
    def test_groupwise_int8_cpu_embedding_forward_and_reload(self):
        self.assertEqual(torchao.__version__, "0.17.0")
        torch.manual_seed(11)
        embedding = torch.nn.Embedding(
            4096, 256, dtype=torch.bfloat16
        ).cpu()
        reference_weights = embedding.weight.detach().clone()
        indices = torch.tensor([[1, 6, 11, 128], [256, 512, 1024, 2048]])
        with torch.inference_mode():
            reference_output = torch.nn.functional.embedding(indices, reference_weights)

        quantize_(
            embedding,
            Int8WeightOnlyConfig(),
            filter_fn=lambda module, _fqn: isinstance(module, torch.nn.Embedding),
        )
        with torch.inference_mode():
            quantized_output = embedding(indices)
        self.assertEqual(tuple(quantized_output.shape), tuple(reference_output.shape))
        self.assertTrue(torch.isfinite(quantized_output).all().item())
        signal = reference_output.float().square().mean()
        noise = (reference_output.float() - quantized_output.float()).square().mean()
        sqnr = float((10.0 * torch.log10(signal / noise)).item())
        self.assertGreater(sqnr, 35.0)

        with tempfile.TemporaryDirectory() as temporary:
            state_path = Path(temporary) / "embedding_state.pt"
            torch.save(embedding.state_dict(), state_path)
            saved_state = torch.load(
                state_path,
                map_location="cpu",
                weights_only=False,
            )
            restored = torch.nn.Embedding(
                4096, 256, dtype=torch.bfloat16
            ).cpu()
            quantize_(
                restored,
                Int8WeightOnlyConfig(group_size=128),
                filter_fn=lambda module, _fqn: isinstance(module, torch.nn.Embedding),
            )
            incompatible = restored.load_state_dict(saved_state, strict=True, assign=True)
            self.assertEqual(incompatible.missing_keys, [])
            self.assertEqual(incompatible.unexpected_keys, [])
            with torch.inference_mode():
                restored_output = restored(indices)
            torch.testing.assert_close(quantized_output, restored_output, rtol=0, atol=0)

    def test_cpu_int4_linear_forward_and_state_dict_reload(self):
        self.assertEqual(torchao.__version__, "0.17.0")
        torch.manual_seed(7)
        config = Int4WeightOnlyOpaqueTensorConfig(
            group_size=128,
            int4_choose_qparams_algorithm="tinygemm",
            set_inductor_config=False,
        )
        original = torch.nn.Linear(256, 256, bias=True, dtype=torch.bfloat16).cpu()
        quantized = torch.nn.Linear(256, 256, bias=True, dtype=torch.bfloat16).cpu()
        quantized.load_state_dict(original.state_dict(), strict=True, assign=True)
        quantize_(quantized, config)

        self.assertIsInstance(quantized.weight, Int4OpaqueTensor)
        input_tensor = torch.randn(2, 256, dtype=torch.bfloat16)
        with torch.inference_mode():
            output = quantized(input_tensor)
        self.assertEqual(tuple(output.shape), (2, 256))
        self.assertTrue(torch.isfinite(output).all().item())

        with tempfile.TemporaryDirectory() as temporary:
            state_path = Path(temporary) / "model_state.pt"
            torch.save(quantized.state_dict(), state_path)
            saved_state = torch.load(
                state_path,
                map_location="cpu",
                weights_only=False,
            )
            restored = torch.nn.Linear(
                256, 256, bias=True, dtype=torch.bfloat16
            ).cpu()
            quantize_(restored, config)
            incompatible = restored.load_state_dict(saved_state, strict=True, assign=True)
            self.assertEqual(incompatible.missing_keys, [])
            self.assertEqual(incompatible.unexpected_keys, [])
            self.assertIsInstance(restored.weight, Int4OpaqueTensor)
            with torch.inference_mode():
                restored_output = restored(input_tensor)
            self.assertTrue(torch.isfinite(restored_output).all().item())
            torch.testing.assert_close(output, restored_output, rtol=0, atol=0)


if __name__ == "__main__":
    unittest.main()
