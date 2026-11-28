import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from openai import OpenAI
from PIL import Image

from scripts.image_client import ImageClient
from scripts.setup import MODEL_PRESETS


class Image26Tests(unittest.TestCase):
    def test_gui_presets_identify_both_models(self):
        self.assertEqual(MODEL_PRESETS["Image 2.6 Flare"], "gpt-image-2.6-flare")
        self.assertEqual(MODEL_PRESETS["Image 2.6 Sunburst"], "gpt-image-2.6-sunburst")

    def test_sdk_requests_and_responses_for_both_models(self):
        buffer = io.BytesIO()
        Image.new("RGB", (2, 3), "red").save(buffer, format="PNG")
        raw_image = buffer.getvalue()
        encoded = base64.b64encode(raw_image).decode("ascii")
        with tempfile.TemporaryDirectory() as directory:
            reference = Path(directory) / "reference.png"
            reference.write_bytes(raw_image)
            for model in ("gpt-image-2.6-flare", "gpt-image-2.6-sunburst"):
                for mode in ("generate", "edit", "generate_stream", "edit_stream"):
                    with self.subTest(model=model, mode=mode):
                        is_edit = mode.startswith("edit")
                        is_stream = mode.endswith("stream")

                        def handle(request):
                            self.assertEqual(request.method, "POST")
                            self.assertEqual(request.url.path, "/v1/images/edits" if is_edit else "/v1/images/generations")
                            if is_edit:
                                self.assertIn(model.encode("ascii"), request.read())
                            else:
                                self.assertEqual(json.loads(request.read())["model"], model)
                            if is_stream:
                                prefix = "image_edit" if is_edit else "image_generation"
                                events = [
                                    {"type": f"{prefix}.partial_image", "partial_image_index": 0, "b64_json": encoded},
                                    {"type": f"{prefix}.completed", "b64_json": encoded},
                                ]
                                body = "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)
                                return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=body)
                            return httpx.Response(200, json={"created": 0, "data": [{"b64_json": encoded}]})

                        with httpx.Client(transport=httpx.MockTransport(handle)) as http_client:
                            sdk = OpenAI(api_key="fake", base_url="https://relay.invalid/v1", http_client=http_client, max_retries=0)
                            with patch("scripts.image_client.OpenAI", return_value=sdk):
                                client = ImageClient(api_key="fake", base_url="https://relay.invalid/v1")
                            kwargs = {"model": model, "prompt": "test", "size": "1024x1024", "quality": "low"}
                            if is_edit:
                                kwargs["image_paths"] = [str(reference)]
                            previews = []
                            if is_stream:
                                kwargs.update(partial_images=1, on_partial=lambda index, data: previews.append((index, data)))
                            self.assertEqual(getattr(client, mode)(**kwargs), [raw_image])
                            if is_stream:
                                self.assertEqual(previews, [(0, raw_image)])


if __name__ == "__main__":
    unittest.main()
