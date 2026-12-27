"""The GPU side of ShopToReel, deployed into the user's own Modal workspace with:  modal deploy modal_app.py

- Studio (ComfyUI): image() makes styled images / opening frames, video() animates a frame into a 5 s clip.
  Which model and settings to use come from the local app's catalog (app/catalog.py) as a `spec` on every call,
  and the GPU type is chosen per call (Studio.with_options(gpu=...)).
- Brain (vLLM, OpenAI-compatible server inside the container): a vision-language model that analyses products,
  plans scenes, writes prompts and checks frames. Parametrized by model folder, so switching models needs no deploy.
- download(files): puts catalog model files into the "product-video-models" volume (CPU only), reporting progress
  in the "auto-insta-progress" Dict so the app can show a live bar.
- web(): a tiny public HTTPS endpoint. /m/<name> serves a file the local app uploaded just before posting
  (Instagram's API fetches media from a public URL), and /ig/callback relays Instagram's login back to the local app.
"""
import base64
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import modal

COMFY_TAG = "v0.47.3"
VLLM_VERSION = "0.34.0"
VFI_COMMIT = "26545cc2dd95bc3d27f056016300673bdeee78f5"     # Fannovel16/ComfyUI-Frame-Interpolation (RIFE)
VFI_DIR = "/root/comfy/custom_nodes/ComfyUI-Frame-Interpolation"
ESRGAN_URL = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth"
RIFE_URL = "https://huggingface.co/marduk191/rife/resolve/main/rife47.pth"

VIDEO_SIZES = {"480": (480, 832), "720": (720, 1280)}
VIDEO_NEGATIVE = ("blurry, low quality, distorted product, changed design, warped shape, deformed hands, extra fingers, "
                  "melting, morphing, text, watermark, logo, subtitles, static frame, jitter, flicker, oversaturated")

# what the app used before the catalog existed; used when a call comes without a spec
DEFAULT_IMAGE = {"kind": "qwen_edit", "unet": "qwen_image_edit_2511_fp8mixed.safetensors",
                 "lora": "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors", "steps": 4, "cfg": 1.0}
DEFAULT_VIDEO = {"kind": "wan14", "lora": True, "steps": 4, "steps_high": 8, "cfg": 1.0, "shift": 5.0,
                 "frames": 81, "fps": 16}

app = modal.App("auto-insta")
vol = modal.Volume.from_name("product-video-models", create_if_missing=True)
media_vol = modal.Volume.from_name("auto-insta-media", create_if_missing=True)
progress = modal.Dict.from_name("auto-insta-progress", create_if_missing=True)
web_env = modal.Image.debian_slim(python_version="3.12").pip_install("fastapi[standard]")

image_env = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git", "ffmpeg", "libgl1", "libglib2.0-0")
    .run_commands(
        f"git clone --depth 1 --branch {COMFY_TAG} https://github.com/comfyanonymous/ComfyUI.git /root/comfy",
        "pip install -r /root/comfy/requirements.txt",
        "printf 'vol:\\n  base_path: /models\\n  diffusion_models: diffusion_models\\n  loras: loras\\n"
        "  text_encoders: text_encoders\\n  vae: vae\\n' > /root/comfy/extra_model_paths.yaml",
        # High quality reels: RIFE frame interpolation node + its checkpoint and Real-ESRGAN x2 (~85 MB, in the image)
        f"git clone https://github.com/Fannovel16/ComfyUI-Frame-Interpolation.git {VFI_DIR} && "
        f"git -C {VFI_DIR} checkout {VFI_COMMIT}",
        f"pip install -r {VFI_DIR}/requirements-no-cupy.txt",
        f"mkdir -p {VFI_DIR}/ckpts/rife /root/comfy/models/upscale_models",
        f"python -c \"import urllib.request as u; u.urlretrieve('{RIFE_URL}', '{VFI_DIR}/ckpts/rife/rife47.pth'); "
        f"u.urlretrieve('{ESRGAN_URL}', '/root/comfy/models/upscale_models/RealESRGAN_x2plus.pth')\"",
    )
    .pip_install("huggingface_hub[hf_xet]")
)

llm_env = modal.Image.debian_slim(python_version="3.12").pip_install(f"vllm=={VLLM_VERSION}", "huggingface_hub[hf_xet]")


# ------------------------------------------------------------------ model downloads

def _dir_bytes(p: Path) -> int:
    total = 0
    for root, _, files in os.walk(p):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


@app.function(image=image_env, volumes={"/models": vol}, timeout=6 * 3600, cpu=4, memory=8192)
def download(job: str, files: list[list], total_bytes: int = 0):
    """files = [[repo, path or None (whole repo), volume folder], ...]. Skips files already there.
    Live progress goes to progress[job] = {state, file, of, name, done, total, error}."""
    import shutil
    from huggingface_hub import hf_hub_download, snapshot_download

    incoming = Path("/models/_incoming") / job
    state = {"state": "running", "file": 0, "of": len(files), "name": "", "done": 0, "total": total_bytes,
             "error": "", "started": time.time()}
    base_done = 0
    stop = threading.Event()

    def report():
        while not stop.wait(3):
            progress[job] = {**state, "done": base_done + _dir_bytes(incoming)}

    threading.Thread(target=report, daemon=True).start()
    try:
        for i, (repo, path, folder) in enumerate(files, start=1):
            dest = Path("/models") / folder / (Path(path).name if path else "")
            name = Path(path).name if path else repo
            state.update(file=i, name=name)
            if (path and dest.exists()) or (not path and (dest / "config.json").exists()):
                base_done += _dir_bytes(dest) if not path else dest.stat().st_size
                print(f"have  {name}", flush=True)
                continue
            t0 = time.time()
            shutil.rmtree(incoming, ignore_errors=True)
            incoming.mkdir(parents=True, exist_ok=True)
            if path:
                got = Path(hf_hub_download(repo, path, local_dir=str(incoming)))
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(got), dest)
            else:
                snapshot_download(repo, local_dir=str(incoming))
                shutil.rmtree(incoming / ".cache", ignore_errors=True)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.rmtree(dest, ignore_errors=True)
                shutil.move(str(incoming), dest)
            size = dest.stat().st_size if path else _dir_bytes(dest)
            base_done += size
            vol.commit()
            print(f"got   {name}  {size / 1e9:.2f} GB in {time.time() - t0:.0f} s", flush=True)
        state["state"] = "done"
    except Exception as e:
        state.update(state="error", error=f"{type(e).__name__}: {e}"[:500])
        raise
    finally:
        stop.set()
        shutil.rmtree(incoming, ignore_errors=True)
        vol.commit()
        progress[job] = {**state, "done": base_done}


# ------------------------------------------------------------------ ComfyUI workflows

def image_workflow(imgs: list[str], prompt: str, w: int, h: int, seed: int, spec: dict | None = None) -> dict:
    """Qwen-Image Edit 2511 (ComfyUI template): 1-3 reference photos, output w x h. spec picks the speed LoRA
    (or none, for the full model), steps and cfg."""
    sp = spec or DEFAULT_IMAGE
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": sp["unet"], "weight_dtype": "default"}},
        "5": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_2.5_vl_7b_fp8_scaled.safetensors", "type": "qwen_image", "device": "default"}},
        "6": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
        "20": {"class_type": "EmptySD3LatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
    }
    model = ["1", 0]
    if sp.get("lora"):
        wf["2"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": model, "lora_name": sp["lora"], "strength_model": 1.0}}
        model = ["2", 0]
    wf["3"] = {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": model, "shift": 3.1}}
    wf["4"] = {"class_type": "CFGNorm", "inputs": {"model": ["3", 0], "strength": 1.0}}
    refs = {}
    for i, name in enumerate(imgs[:3], start=1):
        wf[f"3{i}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
        refs[f"image{i}"] = [f"3{i}", 0]
    wf["10"] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["5", 0], "vae": ["6", 0], "prompt": prompt, **refs}}
    wf["11"] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["5", 0], "vae": ["6", 0], "prompt": "", **refs}}
    # 2511 reads its reference images with the index_timestep_zero method, as in ComfyUI's template
    wf["12"] = {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["10", 0], "reference_latents_method": "index_timestep_zero"}}
    wf["13"] = {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["11", 0], "reference_latents_method": "index_timestep_zero"}}
    wf["14"] = {"class_type": "KSampler",
                "inputs": {"model": ["4", 0], "positive": ["12", 0], "negative": ["13", 0], "latent_image": ["20", 0],
                           "seed": seed, "steps": sp["steps"], "cfg": sp["cfg"], "sampler_name": "euler",
                           "scheduler": "simple", "denoise": 1.0}}
    wf["15"] = {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["6", 0]}}
    wf["16"] = {"class_type": "SaveImage", "inputs": {"images": ["15", 0], "filename_prefix": "image"}}
    return wf


def _finish_video(wf: dict, decoded: list, fps: int, high: bool) -> dict:
    """Adds CreateVideo/SaveVideo; high = Real-ESRGAN x2 -> 1080x1920 and RIFE x2 frames on the GPU."""
    images = decoded
    if high:
        wf["20"] = {"class_type": "UpscaleModelLoader", "inputs": {"model_name": "RealESRGAN_x2plus.pth"}}
        wf["21"] = {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["20", 0], "image": decoded}}
        wf["22"] = {"class_type": "ImageScale", "inputs": {"image": ["21", 0], "upscale_method": "lanczos",
                                                           "width": 1080, "height": 1920, "crop": "center"}}
        wf["23"] = {"class_type": "RIFE VFI", "inputs": {"frames": ["22", 0], "ckpt_name": "rife47.pth",
                                                         "clear_cache_after_n_frames": 10, "multiplier": 2,
                                                         "fast_mode": False, "ensemble": True, "scale_factor": 1.0,
                                                         "dtype": "float32", "torch_compile": False, "batch_size": 1}}
        images, fps = ["23", 0], fps * 2
    wf["16"] = {"class_type": "CreateVideo", "inputs": {"images": images, "fps": fps}}
    wf["17"] = {"class_type": "SaveVideo", "inputs": {"video": ["16", 0], "filename_prefix": "video", "format": "mp4", "codec": "h264"}}
    return wf


def video_workflow(img: str, prompt: str, w: int, h: int, frames: int, seed: int, quality: str = "standard",
                   spec: dict | None = None) -> dict:
    """Wan 2.2 image-to-video. kind "wan14": the 14B high/low-noise pair (with or without the lightx2v speed LoRAs);
    kind "wan5": the 5B TI2V model. quality="high" adds steps (if the spec says so), upscaling and RIFE."""
    sp = spec or DEFAULT_VIDEO
    high = quality == "high"
    if sp["kind"] == "wan5":
        wf = {
            "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_ti2v_5B_fp16.safetensors", "weight_dtype": "default"}},
            "5": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": sp["shift"]}},
            "7": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan", "device": "default"}},
            "9": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
            "10": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["7", 0], "text": prompt}},
            "11": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["7", 0], "text": VIDEO_NEGATIVE}},
            "12": {"class_type": "LoadImage", "inputs": {"image": img}},
            "8": {"class_type": "Wan22ImageToVideoLatent",
                  "inputs": {"vae": ["9", 0], "width": 704, "height": 1280, "length": sp["frames"], "batch_size": 1,
                             "start_image": ["12", 0]}},
            "14": {"class_type": "KSampler",
                   "inputs": {"model": ["5", 0], "positive": ["10", 0], "negative": ["11", 0], "latent_image": ["8", 0],
                              "seed": seed, "steps": sp["steps"], "cfg": sp["cfg"], "sampler_name": "uni_pc",
                              "scheduler": "simple", "denoise": 1.0}},
            "15": {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["9", 0]}},
        }
        return _finish_video(wf, ["15", 0], sp["fps"], high)

    steps = sp.get("steps_high", sp["steps"]) if high else sp["steps"]
    split = steps // 2
    s = {"cfg": sp["cfg"], "sampler_name": "euler", "scheduler": "simple", "steps": steps,
         "positive": ["8", 0], "negative": ["8", 1]}
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors", "weight_dtype": "default"}},
        "7": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan", "device": "default"}},
        "9": {"class_type": "VAELoader", "inputs": {"vae_name": "wan_2.1_vae.safetensors"}},
        "10": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["7", 0], "text": prompt}},
        "11": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["7", 0], "text": VIDEO_NEGATIVE}},
        "12": {"class_type": "LoadImage", "inputs": {"image": img}},
        "8": {"class_type": "WanImageToVideo",
              "inputs": {"positive": ["10", 0], "negative": ["11", 0], "vae": ["9", 0], "width": w, "height": h,
                         "length": frames, "batch_size": 1, "start_image": ["12", 0]}},
    }
    hi, lo = ["1", 0], ["2", 0]
    if sp.get("lora"):
        wf["3"] = {"class_type": "LoraLoaderModelOnly",
                   "inputs": {"model": hi, "lora_name": "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors", "strength_model": 1.0}}
        wf["4"] = {"class_type": "LoraLoaderModelOnly",
                   "inputs": {"model": lo, "lora_name": "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors", "strength_model": 1.0}}
        hi, lo = ["3", 0], ["4", 0]
    wf["5"] = {"class_type": "ModelSamplingSD3", "inputs": {"model": hi, "shift": sp["shift"]}}
    wf["6"] = {"class_type": "ModelSamplingSD3", "inputs": {"model": lo, "shift": sp["shift"]}}
    wf["13"] = {"class_type": "KSamplerAdvanced",
                "inputs": {**s, "model": ["5", 0], "latent_image": ["8", 2], "add_noise": "enable", "noise_seed": seed,
                           "start_at_step": 0, "end_at_step": split, "return_with_leftover_noise": "enable"}}
    wf["14"] = {"class_type": "KSamplerAdvanced",
                "inputs": {**s, "model": ["6", 0], "latent_image": ["13", 0], "add_noise": "disable", "noise_seed": 0,
                           "start_at_step": split, "end_at_step": 10000, "return_with_leftover_noise": "disable"}}
    wf["15"] = {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["9", 0]}}
    return _finish_video(wf, ["15", 0], sp["fps"], high)


@app.cls(image=image_env, gpu="L40S", volumes={"/models": vol}, memory=49152, timeout=3600, scaledown_window=60)
class Studio:
    @modal.enter()
    def start(self):
        t0 = time.time()
        self.proc = subprocess.Popen(["python", "main.py", "--listen", "127.0.0.1", "--port", "8188",
                                      "--disable-auto-launch"], cwd="/root/comfy")
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError(f"ComfyUI exited with code {self.proc.returncode}")
            try:
                urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=2)
                break
            except Exception:
                time.sleep(1)
        print(f"ComfyUI up in {time.time() - t0:.0f} s", flush=True)

    def _api(self, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request("http://127.0.0.1:8188" + path,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())

    def _save_inputs(self, photos: list[tuple[bytes, str]]) -> list[str]:
        names = []
        for data, suffix in photos:
            name = f"{uuid.uuid4().hex}{suffix}"
            Path("/root/comfy/input", name).write_bytes(data)
            names.append(name)
        return names

    def _run(self, wf: dict, want: str) -> dict:
        t0 = time.time()
        pid = self._api("/prompt", {"prompt": wf})["prompt_id"]
        while True:
            time.sleep(1)
            hist = self._api(f"/history/{pid}").get(pid)
            if not hist:
                continue
            st = hist.get("status", {})
            if st.get("status_str") == "error":
                errs = [m for m in st.get("messages", []) if m[0] == "execution_error"]
                raise RuntimeError(json.dumps(errs)[:2000])
            if st.get("completed"):
                break
        for out in hist["outputs"].values():
            for f in out.get("images", []) + out.get("videos", []) + out.get("gifs", []):
                p = Path("/root/comfy/output", f.get("subfolder", ""), f["filename"])
                if p.suffix == want:
                    return {"data": p.read_bytes(), "seconds": time.time() - t0}
        raise RuntimeError(f"no {want} in outputs: {json.dumps(hist['outputs'])[:500]}")

    @modal.method()
    def video(self, photo: tuple[bytes, str], prompt: str, res: str, frames: int, seed: int,
              quality: str = "standard", spec: dict | None = None) -> dict:
        (name,) = self._save_inputs([photo])
        w, h = VIDEO_SIZES[res]
        sp = spec or DEFAULT_VIDEO
        return self._run(video_workflow(name, prompt, w, h, sp.get("frames", frames), seed, quality, sp), ".mp4")

    @modal.method()
    def image(self, photos: list[tuple[bytes, str]], prompt: str, w: int, h: int, seed: int,
              spec: dict | None = None) -> dict:
        names = self._save_inputs(photos)
        return self._run(image_workflow(names, prompt, w, h, seed, spec), ".png")

    @modal.exit()
    def stop(self):
        self.proc.terminate()


# ------------------------------------------------------------------ AI brain

@app.cls(image=llm_env, gpu="L4", volumes={"/models": vol}, memory=32768, timeout=1800, scaledown_window=180)
class Brain:
    model: str = modal.parameter(default="llm/Qwen3-VL-8B-Instruct-FP8")
    max_len: int = modal.parameter(default=16384)

    @modal.enter()
    def start(self):
        t0 = time.time()
        path = f"/models/{self.model}"
        if not Path(path, "config.json").exists():
            raise RuntimeError(f"Model {self.model} is not installed in the models volume")
        self.proc = subprocess.Popen([
            "vllm", "serve", path, "--served-model-name", "brain", "--host", "127.0.0.1", "--port", "8001",
            "--max-model-len", str(self.max_len), "--gpu-memory-utilization", "0.90", "--max-num-seqs", "4",
            "--limit-mm-per-prompt", json.dumps({"image": 6, "video": 0}),
            # skip torch.compile and CUDA-graph capture: starts minutes faster; answers are short, so speed is fine
            "--enforce-eager",
        ])
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError(f"vLLM exited with code {self.proc.returncode}")
            try:
                urllib.request.urlopen("http://127.0.0.1:8001/health", timeout=2)
                break
            except Exception:
                time.sleep(2)
        print(f"Brain {self.model} up in {time.time() - t0:.0f} s", flush=True)

    @modal.method()
    def chat(self, system: str, text: str, images: list[bytes] = (), schema: dict | None = None,
             max_tokens: int = 2048, temperature: float = 0.4) -> dict:
        """One chat turn. images are JPEG bytes. With a JSON schema the answer is guaranteed to match it.
        Returns {text, seconds, tokens}."""
        t0 = time.time()
        content = [{"type": "image_url",
                    "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b).decode()}} for b in images]
        content.append({"type": "text", "text": text})
        body = {"model": "brain", "messages": [{"role": "system", "content": system},
                                               {"role": "user", "content": content}],
                "max_tokens": max_tokens, "temperature": temperature}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
        req = urllib.request.Request("http://127.0.0.1:8001/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                out = json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"vLLM {e.code}: {e.read().decode()[:800]}")
        return {"text": out["choices"][0]["message"]["content"], "seconds": time.time() - t0,
                "tokens": out.get("usage", {}).get("total_tokens", 0)}

    @modal.exit()
    def stop(self):
        self.proc.terminate()


# ------------------------------------------------------------------ public endpoint

@app.function(image=web_env, volumes={"/media": media_vol}, scaledown_window=120)
@modal.asgi_app()
def web():
    import re
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import FileResponse, RedirectResponse

    api = FastAPI()

    @api.get("/m/{name}")
    def media(name: str):
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.(jpg|jpeg|png|mp4)", name):
            raise HTTPException(404)
        p = Path("/media") / name
        media_vol.reload()        # see uploads and removals made since this container started
        if not p.exists():
            raise HTTPException(404)
        return FileResponse(p)

    @api.get("/ig/callback")
    def ig_callback(request: Request):
        # state is "<random>.<port>": send the browser back to the local app, which checks state and swaps the code
        port = request.query_params.get("state", "").rpartition(".")[2]
        if not port.isdigit():
            raise HTTPException(400, "bad state")
        return RedirectResponse(f"http://127.0.0.1:{port}/api/ig/callback?{request.url.query}")

    return api
