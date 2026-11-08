"""Optional personal ZeroGPU Space. Deploy only when your account offers $0 hosting."""

import gradio as gr
import spaces
import torch
from transformers import AutoModelForImageTextToText, AutoProcessor

MODEL = "HuggingFaceTB/SmolVLM-500M-Instruct"
processor = AutoProcessor.from_pretrained(MODEL)
model = AutoModelForImageTextToText.from_pretrained(
    MODEL, torch_dtype=torch.bfloat16
).eval()


@spaces.GPU(duration=30)
def describe(image, prompt):
    if image is None or not isinstance(prompt, str) or not prompt.strip():
        raise gr.Error("Provide a protected image and a short question.")
    image = image.convert("RGB")
    image.thumbnail((512, 512))
    messages = [
        {
            "role": "user",
            "content": [{"type": "image"}, {"type": "text", "text": prompt[:1000]}],
        }
    ]
    text = processor.apply_chat_template(messages, add_generation_prompt=True)
    inputs = processor(text=text, images=[image], return_tensors="pt").to("cuda")
    model.to("cuda")
    with torch.inference_mode():
        outputs = model.generate(**inputs, max_new_tokens=80, do_sample=False)
    return processor.decode(
        outputs[0, inputs["input_ids"].shape[1] :], skip_special_tokens=True
    )


with gr.Blocks(delete_cache=(300, 300)) as demo:
    gr.Markdown(
        "Personal Describe the World demo. Upload only consented images with faces already covered. No training."
    )
    image = gr.Image(type="pil", label="Protected image")
    prompt = gr.Textbox(label="Question", max_lines=4)
    output = gr.Textbox(label="Uncertain model observation")
    gr.Button("Describe").click(
        describe, [image, prompt], output, api_name="describe", concurrency_limit=1
    )
demo.queue(max_size=2).launch()
