import os
import io
import re
import json
import base64
import logging

from flask import Flask, render_template, request
from dotenv import load_dotenv
from openai import OpenAI, OpenAIError, RateLimitError
from huggingface_hub import InferenceClient

# Load environment variables from .env file
load_dotenv()

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

# --- AI & API Configuration ---
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_TEXT_MODEL = "baidu/ernie-5.5-flash-preview:free"
DEFAULT_IMAGE_MODEL = "Qwen/Qwen-Image"
IMAGE_TIMEOUT_SECONDS = 120  # per image


class StoryboardError(Exception):
    """An error whose message is safe and useful to show to the user."""


def _status_code(exc):
    """HTTP status of a failed API call (openai and huggingface_hub errors), or None."""
    return getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)


def describe_text_api_error(exc):
    """Plain-language message for common OpenRouter failures, or None if it's something else."""
    status = _status_code(exc)
    if status == 429 or isinstance(exc, RateLimitError):
        return ("The AI service is busy right now: the shared free quota has been used up. "
                "Please wait a few minutes or try again later.")
    if status in (401, 403):
        return "The OpenRouter API key was rejected. Check OPENROUTER_API_KEY in the app's environment settings."
    if status == 402:
        return "The OpenRouter account is out of credits for this model. Please try again later."
    return None


def describe_image_api_error(exc):
    """Plain-language message for common Hugging Face image failures, or None if it's something else."""
    status = _status_code(exc)
    if status in (429, 402):
        return "Image quota reached on Hugging Face, try again later."
    if status in (401, 403):
        return "Hugging Face token rejected \u2014 it needs the 'Make calls to Inference Providers' permission."
    return None


# --- Flask App Initialization ---
app = Flask(__name__)


# --- Core AI Functions ---
def parse_scenes_json(raw):
    """Parse the scene list from an LLM reply.

    Accepts a bare JSON array or an object such as {"scenes": [...]}, and tolerates
    reasoning-model output: <think> blocks, ```json fences and text around the JSON.
    """
    if not raw:
        raise ValueError("empty reply")
    t = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    fence = re.search(r"```[a-zA-Z]*\s*(.*?)```", t, flags=re.DOTALL)
    if fence:
        t = fence.group(1).strip()
    try:
        data = json.loads(t)
    except json.JSONDecodeError:
        starts = [i for i in (t.find("["), t.find("{")) if i != -1]
        if not starts:
            raise ValueError("no JSON found in reply")
        data, _ = json.JSONDecoder().raw_decode(t[min(starts):])
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [data])
    if not isinstance(data, list):
        raise ValueError("reply JSON is not a list of scenes")
    return [s for s in data if isinstance(s, dict)]


def get_storyboard_scenes(text, style):
    """
    Uses an LLM on OpenRouter to perform both scene segmentation and prompt enhancement in a single call.
    Returns a list of dictionaries, where each dict contains a scene and an enhanced prompt.
    """
    api_key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
    if not api_key:
        raise StoryboardError("OPENROUTER_API_KEY is not set. Add it to your .env file or host environment.")
    model = os.getenv("OPENROUTER_MODEL") or DEFAULT_TEXT_MODEL

    prompt = (
        "Your task is to analyze the following `narrative_text` and break it into logical number of distinct visual scenes. "
        "For each scene, you must extract the core action or description directly from the text to create a `scene_description`. "
        "Then, expand that `scene_description` into a detailed `enhanced_prompt` for an AI image generator, matching the visual style of '{style}'. "
        "**Do not invent new story elements that are not present in the original text.** Base all output strictly on the provided `narrative_text`. "
        "Provide your response ONLY as a valid JSON object of the form "
        '{{"scenes": [{{"scene_description": "...", "enhanced_prompt": "..."}}]}}.\n\n'
        "narrative_text: '''{text}'''"
    )

    log.info("Requesting scenes from %s", model)
    client = OpenAI(base_url=OPENROUTER_BASE_URL, api_key=api_key)
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt.format(text=text, style=style)}],
            response_format={"type": "json_object"},
        )
    except OpenAIError as e:
        log.exception("Text model request failed")
        raise StoryboardError(describe_text_api_error(e) or f"The text model request failed: {e}") from e

    raw = response.choices[0].message.content if response.choices else None
    try:
        scenes = parse_scenes_json(raw)
    except ValueError as e:
        log.error("Could not parse scenes from model reply: %r", (raw or "")[:500])
        raise StoryboardError(f"The text model returned a reply that could not be read as scenes ({e}).") from e

    log.info("Got %d scenes from the text model.", len(scenes))
    return scenes


def generate_image(prompt, style):
    """Generates one image with Hugging Face Inference Providers and returns it as base64 PNG.

    Raises on failure so the caller can show a per-panel error.
    """
    token = (os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_API_KEY") or "").strip()
    if not token:
        raise StoryboardError("HF_TOKEN is not set. Add it to your .env file or host environment.")
    full_prompt = f"{prompt}. Visual style: {style}."
    model = os.getenv("HF_IMAGE_MODEL") or DEFAULT_IMAGE_MODEL

    log.info("Generating image with %s", model)
    client = InferenceClient(
        provider=os.getenv("HF_PROVIDER") or "auto",
        api_key=token,
        timeout=IMAGE_TIMEOUT_SECONDS,
    )
    image = client.text_to_image(full_prompt, model=model)

    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


# --- Main Application Pipeline ---
def create_storyboard(text, style):
    """The main pipeline: scenes from the text model, then one image per scene."""
    storyboard_panels = []
    scenes = get_storyboard_scenes(text, style)

    for scene in scenes:
        enhanced_prompt = scene.get('enhanced_prompt')
        scene_description = scene.get('scene_description')

        if not enhanced_prompt or not scene_description:
            continue  # Skip if the scene data is incomplete

        panel = {
            "original_text": scene_description,
            "enhanced_prompt": enhanced_prompt,
            "image_data": None,
            "image_error": None,
        }
        try:
            panel["image_data"] = generate_image(enhanced_prompt, style)
        except Exception as e:
            log.exception("Image generation failed")
            panel["image_error"] = describe_image_api_error(e) or f"Image generation failed: {str(e)[:300]}"
        storyboard_panels.append(panel)

    if not storyboard_panels:
        raise StoryboardError("The text model did not return any usable scenes. Please try again.")
    return storyboard_panels


# --- Flask Web Routes ---
@app.route('/')
def home():
    """Renders the main input page."""
    return render_template('index.html')


@app.route('/generate', methods=['POST'])
def generate():
    """Handles the form submission and displays the storyboard."""
    narrative_text = (request.form.get('text') or '').strip()
    visual_style = (request.form.get('style') or '').strip()

    if not narrative_text or not visual_style:
        return render_template('index.html', error="Please provide a narrative and select a style.",
                               text=narrative_text), 400

    try:
        storyboard_data = create_storyboard(narrative_text, visual_style)
    except StoryboardError as e:
        return render_template('index.html', error=str(e), text=narrative_text), 502
    except Exception as e:
        log.exception("Unexpected error while creating storyboard")
        return render_template('index.html', error=f"Something went wrong: {e}", text=narrative_text), 500

    return render_template('storyboard.html', storyboard=storyboard_data)


# --- Main execution ---
if __name__ == '__main__':
    debug = os.getenv("FLASK_DEBUG", "").strip().lower() in {"1", "true", "yes", "on"}
    app.run(debug=debug)
