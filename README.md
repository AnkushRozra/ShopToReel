<div align="center">

# ShopToReel

**Turn shop product links into Instagram posts and reels, planned by AI and made on your own GPU.**

Paste a product. The AI works out what it is and how it should be shown: skincare being applied, jewellery being
worn, decor placed in the right room. Then it writes the prompts, makes the images and video clips, checks them, adds
price tags, and can post or schedule them on your Instagram.

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?logo=windows)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-local%20app-009688?logo=fastapi&logoColor=white)
![Modal](https://img.shields.io/badge/GPU-Modal-7FEE64)
![Models](https://img.shields.io/badge/models-open%20weights-orange)
![License](https://img.shields.io/badge/license-MIT-green)

<img src="docs/demo/post-living-room.jpg" width="260" alt="Living room post">&nbsp;
<img src="docs/demo/reel-jhumka.gif" width="185" alt="Jhumka reel">&nbsp;
<img src="docs/demo/post-bedroom.jpg" width="260" alt="Bedroom post">

</div>

[![ShopToReel plans a post, makes it, fixes a tag and plays a reel](docs/media/demo.webp)](https://ankushrozra.github.io/projects/auto-insta/)

[Watch the full film and clips on the project page](https://ankushrozra.github.io/projects/auto-insta/) · [Download the film (MP4)](docs/media/demo.mp4)

<sub>The recordings show the app under its earlier name, Auto Insta. The film uses a copy of the app that replays saved results, so waits are shorter than in real use. The plan and the
living room post come from two separate runs.</sub>

---

## Contents

- [What it does](#what-it-does)
- [Demo results](#demo-results)
- [Screenshots](#screenshots)
- [Install](#install)
- [First run: setup wizard](#first-run-setup-wizard)
- [How to use it](#how-to-use-it)
- [Models and costs](#models-and-costs)
- [How it works](#how-it-works)
- [Instagram](#instagram)
- [Project layout](#project-layout)
- [Troubleshooting](#troubleshooting)
- [Contributing](#contributing)
- [License and disclaimer](#license-and-disclaimer)

## What it does

| | |
|---|---|
| 🛍 **Products from any shop** | Paste links, use the **Send to ShopToReel** bookmark on any product page (works on shops that block scripts, such as Meesho), or add a product by hand. |
| 🧠 **AI product analysis** | A vision model looks at the product photos and records its category, what it is, material, real size, how it's used, where it belongs and who buys it. You can correct it once and it's reused from then on. |
| 🎬 **AI-planned posts and reels** | No fixed templates. For each post the AI plans the scene and where each product goes; for each reel it plans the story and every shot (opening frame + motion), then writes the image and video prompts. You can review and edit the plan before anything is made. |
| 🖼 **Posts** | 4:5 photos with up to 6 products, price tags with arrows pointing at the right product, and a title. You get 1–3 options to choose from. |
| 📱 **Reels** | 9:16, 2–3 shots: unboxing, placing it, using it, wearing it, showcase, or **Auto** (the AI picks). Same room and same person across shots, a hook line, a price card, and an optional "High quality" mode (8 steps, AI upscale, 32 fps). |
| ✅ **Quality check** | Before a frame is animated, the AI checks that the product is there and unchanged, with no stray text, watermark or odd hands. A bad frame is redone automatically. |
| 📅 **Post or schedule** | An Instagram-style gallery: pick an option, move tags, edit the caption, download, **Post now** or **Schedule**. |
| ⚙️ **Your own GPU, your own models** | Everything runs on **your Modal account** with open-weight models. A **Models** page shows what's installed, the cost per job on each GPU, your storage and your monthly bill, and lets you install, remove or switch models and GPUs. |

Each person runs their own copy on their own PC, with their own Modal and Instagram accounts. There is no server to
sign up to and no subscription.

## Demo results

All made by the app with the default models; nothing was edited by hand.

### Posts: product photos in, styled post out

<table>
<tr>
<td align="center" width="40%"><b>Input: 4 product photos</b><br><br><img src="docs/demo/input-photos.jpg" width="320"></td>
<td align="center" width="10%">➜</td>
<td align="center" width="50%"><b>Output: one post</b><br><br><img src="docs/demo/post-living-room.jpg" width="330"></td>
</tr>
</table>

The AI chose a warm living-room corner, put the clock, wall art and folk-musician hanging on the wall and the vase on
the sideboard, and pointed each price tag at the right product.

<table>
<tr>
<td align="center"><img src="docs/demo/post-modern-living.jpg" width="300"><br><sub>Wall shelf, deer-head hook and candle holder: white living room</sub></td>
<td align="center"><img src="docs/demo/post-bedroom.jpg" width="300"><br><sub>The same products, planned as a bedroom makeover</sub></td>
</tr>
</table>

### Reels

<table>
<tr>
<td align="center"><img src="docs/demo/reel-jhumka.gif" width="220"><br><b>Wearing it</b><br><sub>Jewellery → the AI planned a woman wearing the earrings, same room and person in both shots</sub></td>
<td align="center"><img src="docs/demo/reel-vase.gif" width="220"><br><b>Placing it in the home</b><br><sub>Decor → a hand places the vase on a coffee table, then a slow push-in</sub></td>
<td align="center"><img src="docs/demo/reel-diya.gif" width="220"><br><b>Unboxing</b><br><sub>Opening the box, lifting out the diya holder, with a hook line in the first seconds</sub></td>
</tr>
</table>

<sub>The GIFs are shrunk to keep the repository small; the real reels are 1080×1920 MP4. The pill/badge on the posts
is just the branding set on the Setup page; change it to your own page name.</sub>

## Screenshots

<details open>
<summary><b>Plan with AI: post</b>: the scene, where each product goes and its tag name, all editable</summary>
<br>
<img src="docs/screenshots/post-plan.png" width="820">
</details>

<details>
<summary><b>Plan with AI: reel</b>: the AI's shot list with the opening-frame and video prompts it wrote</summary>
<br>
<img src="docs/screenshots/reel-plan.png" width="820">
</details>

<details>
<summary><b>Products</b> and <b>What the AI sees</b> (the analysis you can correct)</summary>
<br>
<img src="docs/screenshots/products.png" width="820">
<br><br>
<img src="docs/screenshots/analysis.png" width="820">
</details>

<details>
<summary><b>Gallery</b> and the item viewer (options, tag editor, caption, post / schedule)</summary>
<br>
<img src="docs/screenshots/gallery.png" width="820">
<br><br>
<img src="docs/screenshots/viewer-post.png" width="820">
<br><br>
<img src="docs/screenshots/viewer-reel.png" width="820">
<br><br>
<img src="docs/media/insta-schedule.webp" width="820">
<br><br>
<img src="docs/media/insta-log.webp" width="820">
</details>

<details>
<summary><b>Models</b>: what's installed on your Modal, cost per job, GPU per job, storage and bill</summary>
<br>
<img src="docs/screenshots/models.png" width="820">
</details>

<details>
<summary><b>Setup</b> and the <b>setup wizard</b></summary>
<br>
<img src="docs/screenshots/wizard.png" width="820">
<br><br>
<img src="docs/screenshots/setup.png" width="820">
</details>

## Install

### What you need

| | |
|---|---|
| **Windows 10 or 11** | The app is a local web app; the installer and launcher are PowerShell. |
| **Python 3.12** | The installer offers to install it with `winget`. |
| **FFmpeg** | Edits the reels. The installer offers to install it with `winget`. |
| **Microsoft Edge** | Draws the text overlays (comes with Windows). |
| **A [Modal](https://modal.com) account** | Free to create. The Starter plan includes **$30 of GPU credit every month**, which covers a lot of posts and reels. |
| **Instagram** *(optional)* | A Business or Creator account, to post from the app. Without it you can still download everything. |

No local GPU is needed: all AI work runs on Modal.

### Steps

1. Get the code:

   ```powershell
   git clone https://github.com/AnkushRozra/ShopToReel.git
   cd ShopToReel
   ```

   (or **Code → Download ZIP** on GitHub and unzip it, for example to `C:\ShopToReel`).

2. Run the installer from that folder:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```

   It checks for Python 3.12, FFmpeg and Edge (and offers to install what's missing), creates the app's own Python
   environment, installs the packages and puts an **ShopToReel** shortcut on your desktop.

3. Start **ShopToReel** from the desktop shortcut (or run `.\start.ps1`). It opens at <http://127.0.0.1:8000>.

Keep the window open while you use the app, and while anything is scheduled.

## First run: setup wizard

The wizard opens by itself the first time (you can reopen it later from **Setup → Run setup wizard**).

| Step | What happens |
|---|---|
| **1. Welcome** | What the app does and what it costs. |
| **2. Modal account** | At [modal.com](https://modal.com) go to **Settings → API tokens → New token** and paste the token ID and secret. **Test** shows your workspace name. (If this PC already has a Modal CLI login, that is used and this step is optional.) |
| **3. GPU & models** | **Deploy** puts the ShopToReel GPU app on your Modal account (1–3 min). **Install** downloads the default models into your Modal storage once: about 80 GB, 15–25 min, a few cents. It keeps going even if you close the app. |
| **4. Instagram** *(optional)* | Connect your account (see [Instagram](#instagram)), or skip and download files instead. |
| **5. Brand** | Page name for the pill, badge letter, colours and hashtags used on posts and captions. |

## How to use it

### 1. Add products

On **Products**:

- **Send to ShopToReel button:** drag it to your bookmarks bar, open any product page and click it. The name, price
  and photos are sent to the app. This works on shops that block apps (Meesho, Amazon, Flipkart…).
- **Paste links:** works for shops that allow it.
- **Add by hand:** name, price, link and one photo.

Each product is analysed by the AI in the background. Its chip (for example `decor · White ceramic vase…`) opens
**What the AI sees**, where you can fix anything; your version is used for every post and reel of that product.

### 2. Make a post

**Posts → + New post**, pick 1–6 products, choose a scene (or **Auto**), the look (**Real** phone photo or
**Polished** shoot) and how many options to generate.

- **Plan with AI →** shows the AI's plan: the scene, where each product goes, the tag names and the image prompt it
  wrote. Edit anything, then **Create post**.
- **Create without review** skips the plan step.

If the products don't belong in one photo (say, a face serum and a sofa), the plan says so and suggests splitting them.

### 3. Make a reel

**Reels → + New reel**, pick one product and a story: **Auto**, Unboxing, Placing it in the home, Using it, Wearing it,
or Product showcase. Optionally add a setting, notes for the AI ("show it at a Diwali puja", "use a man"), an opening
line and a line under the price.

**Plan with AI →** shows every shot: the opening frame (image prompt), what happens in the 5 seconds (video prompt) and
whether a person is in it. Edit, then **Create reel**. A 2-shot reel takes about 4–8 minutes.

### 4. Review, post or schedule

**Gallery** shows everything, Instagram-style. Open an item to:

- pick the best option;
- edit tag names and prices and **Redraw** (no GPU needed); 📍 lets you click the product to move its tag and arrow;
- edit the caption, **Download**, **Post now** or **Schedule**;
- see the **AI plan** and the full log.

Failed jobs can be **retried**; they reuse the GPU work already done.

### 5. Models and settings

- **Models:** choose which model does each job and on which GPU, install or remove models, and watch storage and spend.
- **Setup:** Modal account and monthly usage, Instagram, where the AI brain runs (your Modal GPU or Google Gemini),
  and branding.

## Models and costs

All models are open weights and run on your Modal account. Defaults (change them on the **Models** page):

| Job | Default model | Default GPU | Other choices |
|---|---|---|---|
| **AI brain**: analysis, plans, prompts, checks | Qwen3-VL 8B Instruct (FP8) | L4 | Qwen3-VL 4B (cheaper), Qwen3-VL 32B (smartest) |
| **Images**: posts and opening frames | Qwen-Image Edit 2511 · Lightning 4-step | L40S | Lightning 8-step, full 40-step |
| **Video**: reel clips | Wan 2.2 14B image-to-video · lightx2v 4-step | L40S | Wan 2.2 14B full 20-step, Wan 2.2 5B |
| **Add-ons** (High quality reels) | Real-ESRGAN x2 upscale, RIFE 4.7 interpolation | | |

Typical cost with the defaults:

| | Modal credit |
|---|---|
| One post option | about ₹2–5 ($0.03–0.06) |
| A 2-shot reel | about ₹15–25 ($0.20–0.30) |
| A High quality reel | about twice that |
| Model storage (≈80 GB volume) | about $7/month at Modal's volume price |

The $30 monthly credit on Modal's Starter plan covers these. The Models page shows the live numbers from your account.

The AI brain's GPU sleeps when idle, so the first plan of a session takes 2–3 minutes to start; later ones take under
a minute. Opening a post or reel form starts it in the background. If you prefer, the brain can use **Google Gemini**
instead (Setup → AI brain; needs a free API key, and product photos then go to Google).

## How it works

```
product page ──► name, price, photos ──► AI brain: analysis (category, use, size, who / where)
                                                         │
                                                         ▼
                        AI brain: plan (scene or shots, person, placements) + prompts ──► you review / edit
                                                         │
          ┌──────────────────────────────────────────────┴───────────────────────────────┐
          ▼                                                                              ▼
 POST:  Qwen-Image Edit (products into the scene)                     REEL:  Qwen-Image Edit opening frames
        ──► AI check (redo once if bad)                                      ──► AI check (redo once if bad)
        ──► AI locates each product ──► HTML price tags + arrows             ──► Wan 2.2 clips (same room / person)
        ──► post.jpg + caption                                               ──► FFmpeg edit + hook + price card
                                                                             ──► reel.mp4 + caption
          └──────────────────────────────────────────────┬───────────────────────────────┘
                                                         ▼
                 Post / schedule: temporary public link on Modal ──► Instagram API ──► link deleted
```

- Text (titles, tags, prices) is never drawn by the AI. It's rendered by the browser from HTML templates, so it's
  always sharp and spelled right.
- The planner gives every product a fixed slot, so tags can't get swapped between products. An extra close-up check
  of the image edges catches watermarks or seller IDs copied from product photos.
- On Modal, ComfyUI runs the image and video workflows and vLLM serves the vision model. Models live in a Modal Volume,
  so installing a new model from the catalog needs no redeploy.

## Instagram

Instagram's API needs a **Business or Creator** account and a small Meta app of your own. You are its admin, so Meta
doesn't need to review it. The steps are also in the app under **Setup → Instagram → Connect an account**.

1. In the Instagram app: **Settings → Account type** → switch to Business or Creator.
2. At [developers.facebook.com/apps](https://developers.facebook.com/apps) create an app, add the **Instagram** product
   and choose **API setup with Instagram login**.
3. Add your Instagram account as a tester (**App roles → Roles → Instagram testers**) and accept the invite in Instagram.
4. Then either:
   - **Log in with Instagram:** copy the redirect URL shown in the app into the Meta dashboard, paste the App ID, App
     secret (and Configuration ID for new "Unified login" apps), and click **Connect with Instagram**; or
   - **Paste a token:** in the Meta dashboard use **Generate access tokens**, then paste the token into the app.

Tokens last 60 days and are refreshed automatically. Instagram's API has no scheduling, so scheduled items are posted
by the app itself at that time: **keep it running**. There is an option to add Instagram's "AI info" label to posts.

## Project layout

```
ShopToReel/
├── install.ps1          # Windows installer (Python, FFmpeg, venv, desktop shortcut)
├── start.ps1            # starts the app at http://127.0.0.1:8000
├── modal_app.py         # GPU side on Modal: Studio (ComfyUI image/video), Brain (vLLM), model downloads, media endpoint
├── app/
│   ├── main.py          # FastAPI server and API
│   ├── catalog.py       # model catalog, GPU prices, plan facts: one source of truth for app and Modal
│   ├── ai.py            # AI brain interface: analysis, checks, product locating, captions (Modal or Gemini)
│   ├── planner.py       # AI planning of posts and reels, prompt writing
│   ├── prompts.py       # looks, prompt rules and fallback templates
│   ├── pipelines.py     # post and reel jobs
│   ├── studio.py        # Modal account, models state, GPU calls
│   ├── render.py        # HTML overlays rendered with Edge (Playwright)
│   ├── instagram.py     # Instagram Graph API: login, publish, refresh
│   ├── scrape.py        # reading product pages and photos
│   └── db.py            # SQLite (or Postgres via DATABASE_URL)
├── templates/           # post.html, reel.html: the text overlays
├── web/                 # the front end (plain HTML/CSS/JS)
├── docs/                # README screenshots and demo results
└── data/                # created on first run: database and all media (not in git)
```

### For developers

```powershell
.\start.ps1                        # run the app (no auto-reload: restart after Python changes)
.\.venv\Scripts\modal deploy modal_app.py   # redeploy the GPU side (also: Setup → Redeploy Modal app)
```

Settings, tokens and keys are stored in the local SQLite database in `data/`, never in the code. They are not encrypted there, so keep
that folder private. `DATABASE_URL` can
point to Postgres instead.

## Troubleshooting

| Problem | Fix |
|---|---|
| The first plan takes minutes | The AI brain's GPU is starting (2–3 min). Later calls are fast. |
| "does not let apps read its pages" | That shop blocks scripts. Open the product page and use the **Send to ShopToReel** bookmark. |
| Reels fail at the edit step | FFmpeg isn't installed or not found. Run `install.ps1` again or `winget install Gyan.FFmpeg`. |
| Models show "Not installed" or "Needs X GB more" | Click **Install** on the Models page (or rerun step 3 of the wizard). |
| A tag points at the wrong spot | Open the item, click 📍 next to the tag, then click the product in the image. |
| Instagram says the token expired | **Setup → Instagram → Refresh token**, or connect again. |
| Something failed | Open the item, check **Details & log**, then **Retry**. It reuses finished GPU work. |

## Contributing

Issues and pull requests are welcome. Good places to start:

- macOS / Linux launch scripts (the Python app itself is cross-platform; the installer and the Edge renderer are
  Windows-first).
- New workflows for models in `app/catalog.py` + `modal_app.py`.
- More reel story types and post scenes in `app/prompts.py` / `app/planner.py`.

Please don't commit anything from `data/` (your database holds tokens).

## License and disclaimer

[MIT](LICENSE).

The AI models are downloaded from their own sources and keep their own licences (the defaults are Apache-2.0); check
them before commercial use. You are responsible for the products, photos and brand names you use, for following
Instagram's terms, and for your Modal bill. ShopToReel is not affiliated with Instagram, Meta, Modal or any shop. Shop
names in the demos only show where product links came from.
