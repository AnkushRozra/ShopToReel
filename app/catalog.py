"""The model catalog: every model the app can use, what it needs, and which one is selected for each job.

This file is the single source of truth. The Modal app (modal_app.py) gets the file list and workflow settings from
here at call time, so adding a model to this catalog needs no redeploy as long as its workflow kind already exists.
"""
from .db import get_setting

# Modal GPU types: (VRAM GB, USD per second). Checked against modal.com/pricing on 2026-12-05.
GPUS = {
    "T4": (16, 0.000150),
    "L4": (24, 0.000206),
    "A10": (24, 0.000275),
    "L40S": (48, 0.000553),
    "A100-40GB": (40, 0.000608),
    "A100-80GB": (80, 0.000747),
    "H100": (80, 0.001192),
}

# Plan facts Modal does not expose through its API (shown with this date and a link, never as live data).
PLAN_FACTS = {
    "checked": "2026-12-05",
    "url": "https://modal.com/pricing",
    "plans": [
        {"name": "Starter", "price": "$0 + compute", "credit_usd": 30, "gpu_concurrency": 10, "containers": 250},
        {"name": "Team", "price": "$250 + compute", "credit_usd": 100, "gpu_concurrency": None, "containers": None},
    ],
    "volume_usd_per_gib_month": 0.09,
    "volume_note": "Modal lists Volumes at $0.09 per GiB per month (see the pricing page for included free storage).",
}

WAN_REPO = "Comfy-Org/Wan_2.2_ComfyUI_Repackaged"
QWEN_EDIT_REPO = "Comfy-Org/Qwen-Image-Edit_ComfyUI"
QWEN_IMAGE_REPO = "Comfy-Org/Qwen-Image_ComfyUI"
LIGHTNING_REPO = "lightx2v/Qwen-Image-Edit-2511-Lightning"

# file = (Hugging Face repo, path in repo or None for the whole repo, folder in the models volume)
_QWEN_BASE = [
    (QWEN_EDIT_REPO, "split_files/diffusion_models/qwen_image_edit_2511_fp8mixed.safetensors", "diffusion_models"),
    (QWEN_IMAGE_REPO, "split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors", "text_encoders"),
    (QWEN_IMAGE_REPO, "split_files/vae/qwen_image_vae.safetensors", "vae"),
]
_WAN14_BASE = [
    (WAN_REPO, "split_files/diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors", "diffusion_models"),
    (WAN_REPO, "split_files/diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors", "diffusion_models"),
    (WAN_REPO, "split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors", "text_encoders"),
    (WAN_REPO, "split_files/vae/wan_2.1_vae.safetensors", "vae"),
]
_WAN14_LORAS = [
    (WAN_REPO, "split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors", "loras"),
    (WAN_REPO, "split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors", "loras"),
]

MODELS = {
    # ---------------- brain: looks at product photos, plans scenes, writes prompts, checks frames
    "qwen3-vl-8b": {
        "role": "brain", "name": "Qwen3-VL 8B (FP8)", "default": True,
        "about": "Good planning and reliable JSON. The best balance of quality, speed and cost.",
        "files": [("Qwen/Qwen3-VL-8B-Instruct-FP8", None, "llm/Qwen3-VL-8B-Instruct-FP8")],
        "gb": 10.6, "vram": 24, "gpu": "L4", "licence": "Apache-2.0", "commercial": True,
        "spec": {"path": "llm/Qwen3-VL-8B-Instruct-FP8", "max_len": 16384},
        "per_job_s": 25,
    },
    "qwen3-vl-4b": {
        "role": "brain", "name": "Qwen3-VL 4B",
        "about": "Faster and cheaper; plans are simpler and it follows long instructions less closely.",
        "files": [("Qwen/Qwen3-VL-4B-Instruct", None, "llm/Qwen3-VL-4B-Instruct")],
        "gb": 8.9, "vram": 24, "gpu": "L4", "licence": "Apache-2.0", "commercial": True,
        "spec": {"path": "llm/Qwen3-VL-4B-Instruct", "max_len": 16384},
        "per_job_s": 15,
    },
    "qwen3-vl-32b": {
        "role": "brain", "name": "Qwen3-VL 32B (FP8)",
        "about": "The smartest planner and the best at spotting flaws in frames. Needs a 48 GB GPU and costs more.",
        "files": [("Qwen/Qwen3-VL-32B-Instruct-FP8", None, "llm/Qwen3-VL-32B-Instruct-FP8")],
        "gb": 35.5, "vram": 48, "gpu": "L40S", "licence": "Apache-2.0", "commercial": True,
        "spec": {"path": "llm/Qwen3-VL-32B-Instruct-FP8", "max_len": 8192},
        "per_job_s": 40,
    },
    # ---------------- image: product photo(s) -> styled scene / opening frame
    "qwen-edit-2511-4step": {
        "role": "image", "name": "Qwen-Image Edit 2511 · Lightning 4-step", "default": True,
        "about": "Fast (about 15 s an image) and keeps the product faithful. Slightly soft fine detail.",
        "files": _QWEN_BASE + [(LIGHTNING_REPO, "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors", "loras")],
        "gb": 31.0, "vram": 48, "gpu": "L40S", "licence": "Apache-2.0", "commercial": True,
        "spec": {"kind": "qwen_edit", "unet": "qwen_image_edit_2511_fp8mixed.safetensors",
                 "lora": "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors", "steps": 4, "cfg": 1.0},
        "per_job_s": 20,
    },
    "qwen-edit-2511-8step": {
        "role": "image", "name": "Qwen-Image Edit 2511 · Lightning 8-step",
        "about": "Sharper textures and fewer small mistakes, about 2x the time of 4-step.",
        "files": _QWEN_BASE + [(LIGHTNING_REPO, "Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors", "loras")],
        "gb": 31.0, "vram": 48, "gpu": "L40S", "licence": "Apache-2.0", "commercial": True,
        "spec": {"kind": "qwen_edit", "unet": "qwen_image_edit_2511_fp8mixed.safetensors",
                 "lora": "Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors", "steps": 8, "cfg": 1.0},
        "per_job_s": 35,
    },
    "qwen-edit-2511-full": {
        "role": "image", "name": "Qwen-Image Edit 2511 · full 40-step",
        "about": "The model's own best quality, without the speed LoRA. About 1.5 min an image.",
        "files": list(_QWEN_BASE),
        "gb": 30.2, "vram": 48, "gpu": "L40S", "licence": "Apache-2.0", "commercial": True,
        "spec": {"kind": "qwen_edit", "unet": "qwen_image_edit_2511_fp8mixed.safetensors",
                 "lora": None, "steps": 40, "cfg": 4.0},
        "per_job_s": 100,
    },
    # ---------------- video: opening frame -> 5 s clip
    "wan22-14b-4step": {
        "role": "video", "name": "Wan 2.2 14B · lightx2v 4-step", "default": True,
        "about": "Good motion in about 2.5 min a clip. High quality uses 8 steps.",
        "files": _WAN14_BASE + _WAN14_LORAS,
        "gb": 38.0, "vram": 48, "gpu": "L40S", "licence": "Apache-2.0", "commercial": True,
        "spec": {"kind": "wan14", "lora": True, "steps": 4, "steps_high": 8, "cfg": 1.0, "shift": 5.0,
                 "frames": 81, "fps": 16},
        "per_job_s": 160,
    },
    "wan22-14b-full": {
        "role": "video", "name": "Wan 2.2 14B · full 20-step",
        "about": "The most natural motion and detail, but about 5x slower. A100 80 GB or H100 recommended.",
        "files": list(_WAN14_BASE),
        "gb": 35.6, "vram": 48, "gpu": "A100-80GB", "licence": "Apache-2.0", "commercial": True,
        "spec": {"kind": "wan14", "lora": False, "steps": 20, "cfg": 3.5, "shift": 8.0, "frames": 81, "fps": 16},
        "per_job_s": 800,
    },
    "wan22-5b": {
        "role": "video", "name": "Wan 2.2 5B (TI2V)",
        "about": "The cheapest: 24 fps, 720p, smaller model. Simpler motion and less product fidelity.",
        "files": [
            (WAN_REPO, "split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors", "diffusion_models"),
            (WAN_REPO, "split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors", "text_encoders"),
            (WAN_REPO, "split_files/vae/wan2.2_vae.safetensors", "vae"),
        ],
        "gb": 18.2, "vram": 24, "gpu": "L40S", "licence": "Apache-2.0", "commercial": True,
        "spec": {"kind": "wan5", "steps": 20, "cfg": 5.0, "shift": 8.0, "frames": 121, "fps": 24},
        "per_job_s": 240,
    },
}

ROLES = {"brain": "AI brain (analysis, planning, prompts, checks)", "image": "Image model (posts, opening frames)",
         "video": "Video model (reel clips)"}
ADDONS = [
    {"name": "Real-ESRGAN x2", "about": "AI upscaler used by High quality reels.", "where": "built into the GPU image"},
    {"name": "RIFE 4.7", "about": "Frame interpolation (16 -> 32 fps) used by High quality reels.",
     "where": "built into the GPU image"},
]


def file_key(f: tuple) -> str:
    """Where a catalog file lives in the models volume (a folder for whole repos)."""
    repo, path, folder = f
    return f"{folder}/{path.rsplit('/', 1)[-1]}" if path else folder


def default_model(role: str) -> str:
    return next(k for k, m in MODELS.items() if m["role"] == role and m.get("default"))


def selected(role: str) -> str:
    mid = get_setting(f"model_{role}", "")
    return mid if mid in MODELS and MODELS[mid]["role"] == role else default_model(role)


def selected_gpu(role: str) -> str:
    m = MODELS[selected(role)]
    gpu = get_setting(f"gpu_{role}", "")
    return gpu if gpu in GPUS and GPUS[gpu][0] >= m["vram"] else m["gpu"]


def gpus_for(model_id: str) -> list[str]:
    need = MODELS[model_id]["vram"]
    return [g for g, (vram, _) in GPUS.items() if vram >= need]


def usd_per_s(gpu: str) -> float:
    return GPUS.get(gpu, GPUS["L40S"])[1]


def spec(role: str) -> dict:
    return dict(MODELS[selected(role)]["spec"])
