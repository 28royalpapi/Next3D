import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
TRAINING_DIR = ROOT / "training" / "nextai"
if str(TRAINING_DIR) not in sys.path:
    sys.path.insert(0, str(TRAINING_DIR))

from processor_inputs import encode_processor_prompt


class FakeEncoded:
    def __init__(self):
        self.device = None

    def to(self, device):
        self.device = device
        return self


class FakeProcessor:
    def __init__(self):
        self.kwargs = None
        self.result = FakeEncoded()

    def __call__(self, **kwargs):
        self.kwargs = kwargs
        return self.result


class QwenProcessorInputTests(unittest.TestCase):
    def test_text_only_prompt_is_never_passed_as_an_image(self):
        processor = FakeProcessor()
        prompt = "<|im_start|>user\nCalculate the beam reaction.<|im_end|>"

        result = encode_processor_prompt(processor, prompt, device="cuda")

        self.assertIs(result, processor.result)
        self.assertEqual(processor.kwargs["text"], prompt)
        self.assertNotIn("images", processor.kwargs)
        self.assertEqual(processor.kwargs["add_special_tokens"], False)
        self.assertEqual(processor.kwargs["return_tensors"], "pt")
        self.assertEqual(result.device, "cuda")

    def test_image_and_text_are_passed_by_keyword(self):
        processor = FakeProcessor()
        images = [object(), object()]
        prompt = "Describe this floor plan."

        encode_processor_prompt(processor, prompt, images=images, device="cuda")

        self.assertEqual(processor.kwargs["text"], prompt)
        self.assertEqual(processor.kwargs["images"], images)
        self.assertEqual(processor.kwargs["return_tensors"], "pt")

    def test_empty_prompt_fails_before_processor_call(self):
        processor = FakeProcessor()

        with self.assertRaises(ValueError):
            encode_processor_prompt(processor, "   ")

        self.assertIsNone(processor.kwargs)


if __name__ == "__main__":
    unittest.main()
