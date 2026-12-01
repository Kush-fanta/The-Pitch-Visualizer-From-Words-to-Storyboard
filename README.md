# The Pitch Visualizer

The Pitch Visualizer is a web application designed to bridge the gap between narrative storytelling and visual presentation. It takes a block of text, such as a customer success story or a sales pitch, and automatically generates a multi-panel visual storyboard. This tool leverages a multi-AI system to intelligently deconstruct the narrative into key moments and translate them into compelling, descriptive prompts for image generation.

### Key Capabilities
* **Intelligent Scene Segmentation**: Uses an LLM on OpenRouter (Baidu ERNIE 5.5 Flash by default) to analyze a narrative and break it down into logical, context-aware visual scenes.
* **Advanced Prompt Engineering**: For each scene, the LLM acts as an expert prompt engineer, enhancing the simple text into a rich, detailed, and cinematic prompt tailored for an AI image generator.
* **Dynamic Storyboard Generation**: The application can dynamically create storyboards of variable length based on the complexity of the input text.
* **User-Selectable Styles**: Allows the user to choose from a variety of artistic styles to ensure the final visuals match the desired tone of the pitch.

---

## How It Works: The AI Pipeline

The application functions as a sophisticated pipeline that processes text through multiple AI stages to produce a visual output.

1.  **User Input**: The user provides a narrative and selects a visual style via a simple web interface.
2.  **LLM (The "Screenwriter")**: The Flask backend sends the entire narrative to a text model on OpenRouter (`baidu/ernie-5.5-flash-preview:free` by default) in a single API call. A carefully crafted "meta-prompt" instructs the model to:
    * Act as an expert screenwriter.
    * Deconstruct the narrative into a logical number of key scenes.
    * For each scene, provide both a concise description and a new, dramatically enhanced prompt.
    * Return this entire structure as a clean, predictable JSON object.
3.  **Hugging Face (The "Artist")**: The backend parses the JSON reply. For each enhanced prompt, it calls Hugging Face Inference Providers with the **Qwen/Qwen-Image** model to generate an image. If one image fails, that panel shows the error and the rest of the storyboard still renders.
4.  **Flask & Frontend**: The backend collects the generated images and their corresponding text captions, then renders them in a clean, user-friendly storyboard format on a results page.

---

## Stack

* **Python 3.12** and **Flask** (Jinja templates), served with **gunicorn** in production
* **OpenRouter** through the `openai` Python client for scene splitting and prompt writing (default model `baidu/ernie-5.5-flash-preview:free`, JSON output)
* **Hugging Face Inference Providers** through `huggingface_hub.InferenceClient` for images (default model `Qwen/Qwen-Image`, provider chosen automatically)
* **Pillow** to encode images as PNG, **python-dotenv** to load secrets

---

## Setup and Execution

Follow these steps to run the project locally.

### 1. Clone the Repository
```bash
git clone [https://github.com/Kush-fanta/The-Pitch-Visualizer-From-Words-to-Storyboard.git](https://github.com/Kush-fanta/The-Pitch-Visualizer-From-Words-to-Storyboard.git)
cd The-Pitch-Visualizer-From-Words-to-Storyboard
```

### 2. Create and Activate Virtual Environment
* **macOS/Linux:**
    ```bash
    python3 -m venv venv
    source venv/bin/activate
    ```
* **Windows:**
    ```bash
    python -m venv venv
    .\venv\Scripts\activate
    ```

### 3. Install Dependencies
All required packages are listed in `requirements.txt`.
```bash
pip install -r requirements.txt
```

### 4. Set Up API Keys
Copy `.env.example` to `.env` in the same folder as `app.py` and replace the placeholders with your keys. See **Secrets** below.

### 5. Run the Application
```bash
flask run
```
Open your web browser and navigate to `http://127.0.0.1:5000` to use the application. Debug mode is off unless you set `FLASK_DEBUG=1`.

---

## Secrets

The app reads these environment variables. Locally, put them in a `.env` file next to `app.py` (it is gitignored; `.env.example` lists them). For deployment, set them as environment variables on the host instead of uploading a `.env` file.

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `OPENROUTER_API_KEY` | yes | none | OpenRouter key for the text model |
| `OPENROUTER_MODEL` | no | `baidu/ernie-5.5-flash-preview:free` | OpenRouter model that splits the narrative into scenes |
| `HF_TOKEN` | yes | none | Hugging Face access token. It needs the **"Make calls to Inference Providers"** permission. The older name `HUGGINGFACE_API_KEY` is still read if `HF_TOKEN` is not set. |
| `HF_IMAGE_MODEL` | no | `Qwen/Qwen-Image` | Text-to-image model on Hugging Face |
| `HF_PROVIDER` | no | `auto` | Inference provider, for example `fal-ai` or `wavespeed`; `auto` lets Hugging Face choose |
| `FLASK_DEBUG` | no | off | Set to `1` to enable Flask debug mode locally; never in production |

## Deploy on Render

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Kush-fanta/The-Pitch-Visualizer-From-Words-to-Storyboard)

The repo includes a [`render.yaml`](render.yaml) Blueprint that creates a free Python web service:

1. Click **Deploy to Render** (or in Render: **New → Blueprint** and pick this repository).
2. Render asks for `OPENROUTER_API_KEY` and `HF_TOKEN`; paste them and click **Deploy Blueprint**.
3. Later changes to the keys: Render dashboard → **pitch-visualizer** → **Environment**.

The service runs `gunicorn app:app` with a 600-second timeout because a storyboard generates several images in a row. Every push to `main` redeploys it. On the free plan the service sleeps after about 15 minutes without traffic, so the first request after a pause takes a little longer while it wakes up.

---

## Design Choices & Prompt Engineering

Our methodology was centered on creating an intelligent, adaptable system rather than a simple chain of API calls.

* **Moving Beyond NLTK**: I initially used NLTK for sentence segmentation but quickly pivoted. NLTK is rule-based and lacks contextual understanding. By delegating this task to an **LLM**, the application can identify true "visual moments" that may span multiple sentences or exist within a single long one.

* **Single, Structured API Call**: My final architecture makes a single call to the LLM to handle both segmentation and prompt enhancement. We instruct the LLM to return a structured **JSON object**. This is a highly robust and efficient design pattern that reduces latency and simplifies the backend logic, as we receive all the necessary text data in one predictable format.

* **Prompt Engineering as Instruction**: My "meta-prompt" is the core of our AI logic. Instead of just asking the LLM a question, we give it a **persona** ("expert screenwriter") and a **strict set of instructions** (deconstruct text, create new prompts, return only JSON, do not invent new story elements). This level of control is key to getting reliable, high-quality output from modern LLMs and represents the core of our "intelligent prompt engineering" methodology.

