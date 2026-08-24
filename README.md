# One Image → 3D Model: A Working Method

A practical guide to turning a single concept image into a detailed, printable 3D mesh
using ComfyUI, Wan 2.2, and TRELLIS.2.

This isn't theory. It's the method behind a donkey headdress that was printed, painted,
and worn on stage in a production of *A Midsummer Night's Dream*. It's written down
because getting here took about 50 mesh experiments and one bug that cost weeks.

**Repo:** <https://github.com/cuzelac/howto-img-to-model-trellis2>

---

## Read this first: provenance

You're getting two sets of workflows, and the difference matters.

| Folder | What it is | Trust level |
|---|---|---|
| `workflows/originals-from-chris/` | The exact files that ran on my machine and produced the final mesh. Cluttered, rig-specific, dependent on ~6 custom node packs. | **Known good.** These worked. |
| `workflows/*.json` | Clean API-format workflows derived from those originals. Minimal, no custom-node clutter, commented. | **Structurally checked, never executed.** |

The clean ones were built from the originals' known-good parameter names and validated for
JSON structure and link integrity — but they have not been run end to end. Node parameter
names in particular can drift between versions of ComfyUI-Trellis2.

So there's a validator: **`scripts/comfy_workflow.py verify`** checks every `class_type`
and every input name in a workflow against your actual running ComfyUI, in about a second.
Run it before you run anything else. If a name has drifted, it tells you exactly which one
and suggests the closest match.

```bash
python scripts/comfy_workflow.py verify workflows/*.json
```

If the clean workflows give you trouble, fall back to the originals and rebuild from there.

---

## What you'll actually get

A watertight, high-poly, textured GLB — good enough to take into Blender for print prep.
Surface detail is genuinely good: fine cracks, bark texture, recessed features.

**What it is not:** a finished printable object. Expect real Blender work afterward
(hollowing, wall thickness, supports, splitting for print volume). On my project the mesh
pipeline was one week and the Blender/fabrication work was about four.

---

## Hardware

TRELLIS.2 and Wan 2.2 14B are both heavy. Pick your lane:

| VRAM | Orbit video | TRELLIS.2 | Notes |
|---|---|---|---|
| **24–32 GB** (4090 / 5090) | Wan 2.2 I2V 14B fp16, 1024×1024, 121 frames | `pipeline_type=1024`, SSR 32, `low_vram=False` | The happy path. Everything in this guide works as written. |
| **16 GB** (4080 / 4070 Ti S) | Wan 2.2 I2V 14B **fp8** or GGUF Q6, 832×832, 81 frames | `pipeline_type=1024`, SSR 32, `low_vram=True` | Works. Slower. Keep `keep_models_loaded=False`. |
| **12 GB** (3060 / 4070) | Wan 2.2 **5B ti2v** at 704×704, 61 frames | `pipeline_type=512`, SSR 32, `low_vram=True`, `downsampling=32` | Tight but viable. Expect softer geometry. Skip the refiner if you OOM. |
| **< 12 GB** | — | — | Not realistic locally. Rent a cloud GPU for the mesh stage. |

`pipeline_type=1536_cascade` OOMs even on 32 GB for a reasonably complex subject
(~41K tokens). Don't reach for it.

**System RAM matters too.** With `low_vram=True` the models shuttle between GPU and system
RAM constantly. 32 GB system RAM minimum, 64 GB comfortable.

---

## Install

### 1. ComfyUI-Trellis2

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/visualbruno/ComfyUI-Trellis2
```

Then the wheels. **This is the step that eats an afternoon.** Read carefully:

```bash
# Activate your ComfyUI venv FIRST
cd ComfyUI
source .venv/bin/activate          # Windows: .\.venv\Scripts\activate

cd custom_nodes/ComfyUI-Trellis2
pip install --no-deps ./wheels/<platform>/<TorchXXXX>/<CUDA XX.X>/cumesh-*.whl
pip install --no-deps ./wheels/<platform>/<TorchXXXX>/<CUDA XX.X>/flex_gemm-*.whl
pip install --no-deps ./wheels/<platform>/<TorchXXXX>/<CUDA XX.X>/nvdiffrast-*.whl
pip install --no-deps ./wheels/<platform>/<TorchXXXX>/<CUDA XX.X>/o_voxel-*.whl
```

Three rules, each learned the hard way:

- **`--no-deps` is mandatory.** Without it, pip decides it needs a different PyTorch,
  uninstalls yours, and fails partway through — leaving a venv where `import torch` works
  but `torch-<version>.dist-info` is gone. ComfyUI's launcher then refuses to start because
  it can't read package metadata, and `pip install --force-reinstall torch` *also* fails
  because there's no `RECORD` file to uninstall from. The way out is deleting the
  `torch-*.dist-info` directory by hand and reinstalling. Just use `--no-deps`.
- **Match the CUDA subfolder to your torch build, not your driver.** Check with
  `python -c "import torch; print(torch.__version__)"`. If it says `2.10.0+cu130`, you want
  the CUDA 13.x wheels. Picking wrong gives you a `DLL load failed` on `cumesh._C` at startup.
- **Stop ComfyUI before installing.** Windows locks loaded `.pyd`/`.dll` files and the
  install fails with `Access is denied`.

Verify it loaded:

```bash
python scripts/comfy_workflow.py inputs Trellis2MeshWithVoxelMultiViewGenerator
```

### 2. Multi-view refiner (recommended)

The stock refiner accepts only one reference image. It renders your mesh from several
internal angles and compares all of them against that single photo, which **symmetrizes
asymmetric designs** — detail from one cheek bleeds onto the other. If your subject is
asymmetric, you want this add-on:

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/cuzelac/ComfyUI-Trellis2-MultiViewRefiner
```

It's a drop-in that adds one node, `Trellis2 - Mesh Refiner Multi-View`, taking up to four
views with a `blend_temperature` control. MIT, and it fails loudly with a clear error if
upstream ComfyUI-Trellis2 changes underneath it.

### 3. CLAHE preprocessor node (optional)

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/cuzelac/ComfyUI-CLAHE-Preprocessor
```

Does the Stage 4 image preprocessing inside ComfyUI with a live preview, instead of running
a script over files. Optional — `scripts/preprocess_views.py` does the same job — but much
nicer for tuning. Details in [Stage 4](#stage-4-clahe-preprocessing-model-food).

### 4. Models

| What | Where it goes |
|---|---|
| `TRELLIS.2-4B` | Auto-downloads from HF on first run (~8 GB) |
| `wan2.2_i2v_high_noise_14B` + `low_noise_14B` | `models/diffusion_models/wan2.2/` |
| `umt5_xxl_fp8_e4m3fn_scaled.safetensors` | `models/text_encoders/` |
| `wan2.2_vae.safetensors` | `models/vae/` |
| Orbit/surround camera LoRA | `models/loras/wan22/` |
| Wan2.2-Lightning 4-step LoRA | `models/loras/Wan2.2-Lightning/` |

The orbit LoRA is the one non-obvious dependency — search Civitai for a Wan 2.2 "surround
camera" or "orbit" LoRA. Mine uses trigger word `ymq` and is applied to the **high-noise
model only** (the file is literally named `Surround camera High - no low`). Camera motion is
decided early in sampling, so that's where the LoRA needs to be. Whichever LoRA you get,
check its trigger word and update the prompt in `workflows/00_wan22_orbit.json`.

### 5. Python deps for the helper scripts

```bash
pip install opencv-python numpy      # comfy_workflow.py is stdlib-only
```

---

## The pipeline

```
hero image
   │
   ├─ 1. orbit video (Wan 2.2 I2V)          ← the important one
   ├─ 2. extract 4 frames + VERIFY          ← where projects go wrong
   ├─ 3. mask out anything unwanted (manual)
   ├─ 4. CLAHE preprocess                   ← "model food"
   ├─ 5. generate geometry (TRELLIS.2)
   ├─ 6. refine (multi-view)
   └─ 7. texture (using ORIGINAL COLOR images)
   │
   └→ GLB → Blender
```

---

### Stage 0 — Prepare the hero image

- **Square-ish, subject centered, filling most of the frame.**
- **Flat, even lighting.** This matters more than it sounds. Dramatic lighting will be
  interpreted as geometry later. If you're generating the concept art too, render a
  neutral studio-lit variant specifically for this pipeline.
- **Crop tightly to what you actually want.** If your subject is a mask, crop out the neck.
  Generative models have strong anatomical priors — leave a neck visible and every
  downstream stage will keep giving you one back. Cropping the source was the single
  biggest quality win on my project.
- Plain, uncluttered background.

### Stage 1 — Orbit video

**Use image-to-video. Do not use an image-editing model to "rotate" your subject.**

This is the central lesson of the whole guide, so here's why.

The obvious approach is to take your hero image into Qwen Image Edit (or similar) and prompt
*"rotate this 90 degrees to show the left side."* It works. The outputs look completely
plausible. I did exactly this and it cost me weeks.

The problem is that each view is generated **independently**, and the angles drift. A view
labeled 90° is actually somewhere between 75° and 100°. Worse, individual features drift on
their own — on my subject the ears would render at a different pitch than the head geometry
implied. Reviewing images one at a time, which is how you naturally review images, reveals
nothing wrong.

But TRELLIS.2 isn't looking at them one at a time. It's reconciling four images that
describe geometrically incompatible objects. Given contradictory evidence about where the
ears were, it did something reasonable: **it built four ears.**

I spent multiple full experiment rounds treating this as a generation problem — raising
guidance strength, sweeping seeds, tuning blend temperature. My notes from that period say
things like *"guide=12 reliably suppresses extra-ear artifact."* All true, and all beside
the point. I was tuning a model to compensate for bad input.

**The fix:** ask a model to *perform* a rotation continuously rather than *imagine* one
repeatedly. Run the hero image through image-to-video with a turntable prompt, then extract
frames. A video model has to maintain temporal coherence across every intermediate frame —
it can't let a feature drift between views, because that drift would be visible as the
object deforming mid-spin. The frames you pull out are genuinely consistent views of one object.

The four-ear artifact vanished immediately, at default settings.

**Workflow:** `workflows/00_wan22_orbit.json`

```bash
python scripts/comfy_workflow.py verify workflows/00_wan22_orbit.json
python scripts/comfy_workflow.py run workflows/00_wan22_orbit.json
```

Key settings:

| Setting | Value | Why |
|---|---|---|
| Resolution | 1024×1024 | Square keeps the subject centered through the turn |
| Length | 121 frames | Enough to land cleanly on all four cardinals |
| Sampler stage 1 | 30 steps, cfg 3.5, `euler_ancestral`, steps 0–10 | High-noise model: establishes camera motion |
| Sampler stage 2 | 30 steps, cfg 2.4, `dpmpp_2m_sde`, steps 10–end | Low-noise model: resolves detail |
| `ModelSamplingSD3` shift | 8 | Both models |

The prompt matters. Mine:

> `ymq, studio product shot, centered composition, surround camera movement, the camera circles 360 degrees from the front to the back of the subject, <YOUR SUBJECT>, neutral gray studio backdrop with soft gradient lighting`

And the negative prompt is doing real work — note what's in it:

> `object rotation, camera shake, jump cuts, teleporting camera, multiple objects, deformation, melting, warping, changing shape, zooming, dolly movement, tilt, pitch, roll, scene change`

**We explicitly negative-prompt "object rotation."** We want the *camera* to orbit a
*stationary* subject. If the object spins instead, lighting and shadows travel across the
surface and you get baked-in highlights that lie about the geometry. Same reason `tilt`,
`pitch`, `roll`, and `zoom` are all suppressed: any camera motion other than a level orbit
changes the apparent proportions between frames.

### Stage 2 — Extract frames, then actually verify them

```bash
# Look at what you got before trusting any math
python scripts/extract_frames.py orbit.mp4 --contact-sheet -o ./views/

# Pick the real cardinal frames off the sheet
python scripts/extract_frames.py orbit.mp4 --frames 0,31,61,92 -o ./views/
```

The orbit is rarely exactly 360° and rarely starts exactly at front, so proportional
spacing is a starting guess, not an answer.

**Verify the four views against each other, not individually.** Pick a distinctive feature —
an ear tip, a brow ridge, the end of a muzzle — and confirm it lands where it should in all
four. A view that looks fine alone can still be geometrically wrong.

> **Diagnostic:** duplicated or contradictory geometry in your mesh — extra ears, doubled
> features, phantom limbs — means inconsistent input views. It does **not** mean bad
> generation parameters. Go back and fix the views. Don't open a parameter sweep.

### Stage 3 — Mask out what you don't want

The video model will happily render parts you cropped out of the source. Mine kept adding a
neck, because it knows heads have necks.

I tried to solve this generatively for hours: cropping, inpainting along the cut line,
explicit prompts for a hollow mask shape. The model's anatomical prior won every time.

The fix was ten minutes in Photoshop, masking the neck out of each side and rear view by hand.

Generative tools are extraordinary at producing plausible *content* and stubbornly bad at
producing *absence*. Knowing when to stop negotiating with the model and just open an image
editor is a real skill. Use a soft edge and fill with mid-gray, not black or white — a hard
black edge reads as a geometric lip.

### Stage 4 — CLAHE preprocessing ("model food")

TRELLIS.2 reads color literally. Warm light becomes geometry. A specular highlight across a
cheek becomes a sharp ridge. On my project the ember glow in the concept art produced false
cheek ridges and *inverted* surface cracks — raised where they should have been recessed.

```bash
python scripts/preprocess_views.py views/*.png -o ./clahe/ --compare
```

What it does, in order:

1. **Custom grayscale**, 15% R / 65% G / 20% B. The green channel carries the best
   structural detail; red is dominated by warm lighting.
2. **Specular suppression** — pixels above the 90th percentile blend toward a
   Gaussian-blurred local average. Kills hot spots without flattening form.
3. **CLAHE**, clip 3.0, tile 8×8. Boosts local surface texture without amplifying broad
   lighting gradients.
4. **3-channel RGB output.** Non-negotiable — TRELLIS nodes reject single-channel PNGs with
   `TypeError: Cannot handle this data type: (1, 1, W), |u1`.

Use `--compare` to get a side-by-side of every stage. If your source has *flat* lighting
already, try `--clip 2.0` — the default is tuned for images with strong lighting to strip out.

#### Or do it inside ComfyUI

I packaged this pipeline as a node, so you can skip the script entirely:

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/cuzelac/ComfyUI-CLAHE-Preprocessor
pip install opencv-python
```

It shows up as **CLAHE Preprocess** under `image/preprocessing`, with the same eight knobs
(`red_weight`, `green_weight`, `blue_weight`, `specular_percentile`, `specular_blur`,
`clip_limit`, `tile_size`) at the same defaults.

The reason to prefer it: **live preview with auto-update.** The processed result renders on
the node and re-renders ~500 ms after you change any parameter, so you can drag `clip_limit`
and watch surface detail come up or blow out in real time. Tuning that takes several
round-trips with the CLI script takes about thirty seconds here. It also handles batched
image tensors, so you can push all four views through one node.

To wire it in, put it between your loader and TRELLIS:

```
LoadImage (colour view) → CLAHE Preprocess → Trellis2PreProcessImage → …Generator
```

In API format the class is `CLAHEPreprocess`. If you go this route, feed the generation
workflow your **original colour views** and let the node do the conversion, rather than
pre-baking CLAHE PNGs on disk.

One small caveat if you compare the two: the node replaces above-threshold pixels with the
blurred value directly, while the CLI script ramps the blend across the bright range. Results
are very close but not bit-identical. Either is fine — just don't mix them across views in a
single run.

**Keep your original color views.** You need them again in Stage 7.

### Stage 5 — Generate geometry

Upload the four CLAHE images to `ComfyUI/input/`, then:

```bash
python scripts/comfy_workflow.py verify workflows/01_geometry_fast.json
python scripts/comfy_workflow.py run workflows/01_geometry_fast.json --set 10.seed=42
```

`01_geometry_fast.json` deliberately **skips refinement and texturing** — those add 10–60
minutes per run. Iterate on geometry first; only run the full pipeline once you've got a
base mesh you like.

Settings that came out of ~25 experiments:

| Parameter | Value | What we found |
|---|---|---|
| `sparse_structure_resolution` | **32** | The sweet spot. 64 doubles runtime for marginal gain. 128 OOMs or goes noisy. 48 fragments. |
| `shape_steps` | **50** | Default 25 is too few for detailed subjects. |
| `shape_guidance_strength` | **12.0** | Deeper recesses. Default 6.5 is too shallow. Above ~15 gets artifacty. |
| `shape_guidance_rescale` | **0.05** | Produces chunky, fissured surface texture. |
| `shape_guidance_interval_start` | 0.1 | 0.0 is the *only* way to get fine crackling detail, but costs stability. Try it if your subject needs it. |
| `pipeline_type` | **1024** | 1536_cascade OOMs on 32 GB. |
| `sampler` | **euler** | rk5 is comparable at equal steps; rk4 gave nothing. |
| `blend_temperature` | 1.0 | Leave at default here; tighten it in refinement instead. |

**Seed matters more than you'd like.** The generation seed controls *structural* geometry,
and structural defects are unfixable downstream. Across an 8-seed sweep on identical
settings, one seed always doubled an ear, another always punched holes under the eyelids, and
a third was clean. Run 3–4 seeds early and pick a structurally sound base before you invest
in refinement.

### Stage 6 — Refine

```bash
python scripts/comfy_workflow.py run workflows/02_generate_and_refine.json
```

This regenerates and then refines, exporting both a pre-refine and a refined GLB so you can
compare.

| Parameter | Value | What we found |
|---|---|---|
| `blend_temperature` | **0.3** | The big lever. Tighter = each view has sharper influence at its own angle. Won a round-robin against 0.5, 1.0, and 2.0. |
| `shape_steps` | **25** | 15 is a gentler lever that preserves surface texture — but *only* at looser blend. At 0.3 it under-converges. |
| `shape_guidance_strength` | **6.5** | Default. 3.0 improves ears but kills fine surface detail when combined with tight blending. |
| `downsampling` | **16** | Valid values are 16, 32, 64 only. 8 is rejected. 32 slightly reduces symmetry bleed at real cost to detail. |
| `seed` | 12345 | The refiner seed affects surface detail and symmetry-breaking, not structure. Default won for us. |

**Combinations don't stack.** Individually-good settings frequently hurt together —
`guidance=3.0` + `blend=0.3` + `steps=15` lost fine detail almost completely. Test
combinations explicitly.

Refinement reliably improves recessed detail and edges, and trades a little fine crackling
for broader surface texture.

### Stage 7 — Texture

**This is the two-image insight, and it's the one people miss.**

The CLAHE images built the *shape*. They're grayscale and lighting-stripped, which is exactly
wrong for appearance. For texturing, feed the **original color views** onto the refined geometry.

```bash
python scripts/comfy_workflow.py verify workflows/03_texture_from_glb.json
python scripts/comfy_workflow.py run workflows/03_texture_from_glb.json
```

`Trellis2LoadMesh` takes a GLB path directly, so you can texture an existing mesh without
re-running generation and refinement.

| Parameter | Value |
|---|---|
| `texture_steps` | 25 |
| `texture_guidance_strength` | 3.0 |
| `resolution` | 1536 |
| `texture_size` | 4096 |
| `alpha_mode` | OPAQUE |

Expect ~90 MB for a 4096px-textured GLB. (Conveniently under GitHub's 100 MB file limit if
you want to throw it on GitHub Pages with `<model-viewer>` to show someone — just remember
to add an empty `.nojekyll` file or Pages renders your README instead of your page.)

> Of the four clean workflows, **this is the one I'm least confident about** —
> `Trellis2MeshTexturingMultiView`'s exact parameter names couldn't be cross-checked against
> a known-good API export the way the others could. Run `verify` on it first. If names have
> drifted, `python scripts/comfy_workflow.py inputs Trellis2MeshTexturingMultiView` prints
> the truth.

---

## Gotchas

**ComfyUI silently ignores unknown parameter names.** Misspell one and the node uses its
default, the job reports success, and your output quietly ignored half your settings. This is
the single most expensive failure mode in the whole stack. Always `verify` first. Known
real-world mismatches: `target_face_num` (not `target_face_count`), `reorient_vertices` (not
`rotation`), `file_format` (not `format`), `shape_rescale_t` (not `shape_guidance_rescale_t`).

**`get_history` lies about success.** It can report `output_nodes=0` for both a successful
GLB export and a hard failure. Use `/history/<prompt_id>` and check `status` — which is what
`comfy_workflow.py run` does.

**After a CUDA OOM, restart ComfyUI.** A `cudaErrorIllegalAddress` kills the worker thread;
queued jobs then sit "pending" forever and no amount of waiting helps.

**Parallel API calls cascade-fail.** If one job in a batch errors, its siblings often error
too. Retry individually rather than re-queuing the batch.

**Port conflicts.** An old ComfyUI process holding `:8188` makes the new instance bind
`:8189` — and you'll queue jobs to a server you're not watching. Kill the old process first.

**Desktop-app stdout bug.** ComfyUI Desktop's `--log-stdout` pipe can go stale, and then
*any* `print()` during node init throws `OSError: [Errno 22]`. This cascades — every custom
node that prints a banner at startup fails to import, which looks like a dozen unrelated
node packs breaking at once. Restarting usually clears it.

---

## What's in this bundle

```
index.html                         this guide, rendered — open it in a browser
README.md                          the same content in Markdown (the source of truth)
build_site.py                      regenerates index.html from README.md
scripts/
  comfy_workflow.py                verify / run / inspect API workflows (stdlib only)
  extract_frames.py                pull cardinal views out of an orbit video
  preprocess_views.py              CLAHE "model food" preprocessing
workflows/
  00_wan22_orbit.json              Wan 2.2 I2V turntable
  01_geometry_fast.json            multi-view geometry, no refine — for iteration
  02_generate_and_refine.json      full generate + multi-view refine
  03_texture_from_glb.json         texture an existing GLB with color views
  originals-from-chris/
    I2V Rotate Object - wan2.2_image2video.json   my actual orbit workflow (UI format)
    MR_base.json                                  multi-view gen + stock refiner (API)
    MR1_A1.json                                   a refiner param-sweep variant (API)
    Trellis2_High_Quality.json                    single-view full pipeline (UI format)
    Trellis2_Master_KitchenSink.json              214-node everything workflow (UI format)
```

The originals need these custom node packs to load: `rgthree-comfy`, `ComfyUI-Custom-Scripts`
(pysssss), `ComfyUI-Frame-Interpolation` (RIFE), `ComfyUI-Olm-DragCrop`, `wlsh_nodes`, and
`ComfyUI_essentials`. The clean workflows need none of them.

`Trellis2_Master_KitchenSink.json` includes a Qwen Image Edit rotation path. **Ignore that
part** — it's the approach this guide tells you not to use. It's included because its
texturing and mesh-loading sections are useful references.

### Reading it offline or hosting it

Open `index.html` in any browser — everything is inlined, no server needed, and the download
links work off the local filesystem.

To host it on GitHub Pages: push this folder to a repo, then Settings → Pages → deploy from
branch. The `.nojekyll` file is already there, which matters — without it Jekyll renders
`README.md` and ignores `index.html` entirely.

To edit: change `README.md`, then `pip install markdown && python build_site.py`. The nav,
the download cards, and their file sizes all regenerate from the folder contents.

---

## Rough time budget

From my project, so you can calibrate:

- Environment setup and wheel-wrangling: **1–2 days.** Not a joke.
- Orbit video + frame extraction + masking: **half a day**
- Preprocessing: **an hour**
- Geometry experiments to a mesh you like: **2–3 days**
- Refinement tuning: **1–2 days**
- Texturing: **a few hours**

Call it a week to a good textured mesh, assuming the install cooperates. Then budget
several more weeks for Blender and fabrication if you're actually printing the thing.

---

*Method developed for the donkey headdress in Pocket Opera's* A Midsummer Night's Dream,
*2026. Questions → Chris.*
# howto-img-to-model-trellis2
