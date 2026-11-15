# Blender 3D Asset Pipeline: Implementation Brief

Methods adapted from Kensei's guide "Create 3D Game Models for Free: Opus 5.5 + Blender + Tripo"
(https://x.com/0xKense1/status/2118717647357395170, 6 Nov 2026). This brief is a rewritten spec,
not the original text.

---

## 0. Project conventions (put in CLAUDE.md)

- Blender runs headless: `blender -b <file>.blend --python <script>.py`
  - macOS path: `/Applications/Blender.app/Contents/MacOS/Blender`
- Every pipeline step is its own rerunnable `.py` script. Never do a step only interactively.
- After each script, render the result to PNG and open it to inspect.
- Units: metres, scale 1. Origin at base centre. Forward axis: -Y (adjust to the engine).
- Fix loops: at most 3 rounds per part or problem, then stop and report to the user.
- Renders for comparison: 768 px, orthographic, same view as the reference, placed side by side with it.

Glossary: mesh = geometry; GLB/FBX = file formats; ortho = no-perspective view; UV/texture = image
mapped on the mesh; normal map = texture faking fine detail; decimate = reduce triangles;
armature = skeleton; weights = per-vertex bone influence; rest pose = pose the rig is built in;
A-pose = arms down ~45°; IK = end effector fixed, limb bends to reach.

---

## 1. Route selection

Rule of thumb: use code if you could measure the object with a ruler, and a generator if it would have to be sculpted.

| Route | Use for | Cost | Notes |
|---|---|---|---|
| Python/bmesh in Blender | Props, weapons, crates, furniture, vehicles, buildings, city blocks | Free | Exact dimensions, low poly, editable. Bad at organic shapes (characters look like toy robots). |
| Hunyuan3D 2.0 (local GPU) | Characters, creatures | Free | Official spec 16 GB VRAM for shape+texture. The portable build (Hunyuan3D-2-WinPortable, Windows+NVIDIA) works on 8 GB with softer faces, hands fused to held items, 40k-face cap, ~4 min per model. Local server on port 8080, multiview mode. **Licence excludes EU, UK, South Korea.** |
| Tripo API | Characters, creatures | 1 credit = $0.01. Geometry 20–30 credits, texture +10–30, so about 60 credits ($0.60) with detailed texture | Failed or cancelled tasks are free. Don't buy Tripo retopo (10–40) or auto-rig (25); Blender does both. |

All routes converge on the same cleanup → rig → clips → export pipeline (sections 4–6).

---

## 2. Hard-surface props from code

### 2.1 Reference images
- AI concept sheets with perspective, shadows or inconsistent views cannot be measured. They are the cause
  of parts that float or leave gaps.
- Generate separate views: exact side / front / top, **orthographic**, white background, flat
  colours, no shadows or reflections, identical scale across views, nothing cropped.
- If there is one multi-view image, split it into separate files first.
- If a view is missing, the user supplies that dimension manually.

### 2.2 Dimensions before geometry
- Read the reference views and write `parts.json` first. For each part:
  start/end position along the length (cm, measured from a fixed end), height, width, colour, parent part.
- **Stop and get user approval of parts.json before modelling.**

### 2.3 Prop rules (CLAUDE.md)
- Triangle budget for the whole prop (e.g. 2,000, set per asset).
- Max 3 materials, flat colours, no image textures.
- Bevel hard edges: 2 mm, 1 segment. Apply all modifiers before export.

### 2.4 Build loop
- **One part per session/prompt.** Building the whole prop in one session re-renders everything on each fix
  and fills the context.
- Per part: build with bmesh. For outlines, threshold the side reference, trace its contour,
  simplify to ~30 points, extrude to the width, bevel. Render next to the reference, list the differences in
  cm, fix, max 3 rounds.
- Model choice: Sonnet for simple parts (barrels, boxes, planks); Opus for outlines and joints.

### 2.5 Assembly check, then export
- Load all parts and print:
  - Gap between each part and its parent (must be 0).
  - Total triangle count.
  - Bounding size compared with parts.json.
- Render front, side and 3/4 views.
- Export FBX + GLB with modifiers applied.

### 2.6 Buildings and streets
- Write a parametric generator (e.g. `buildings.py`): one function per building type, parameters
  for width, depth, floors, roof type and colour. Windows and doors are placed by rule, colours are flat.
- Produce variants from different seeds, export each as GLB, render them in a row.
- Do **not** use image-to-3D for buildings, fences or vehicles: it produces near-square footprints
  (things stretched to length go flat) and noisy textures.

---

## 3. Characters from a generator

### 3.1 Turnaround sheet
- Front, right side and back views, orthographic, same height for each.
- A-pose, arms clear of the body, legs apart.
- **Empty hands.** Held items fuse into the mesh and can't be separated afterwards. Make props on a
  separate sheet.
- Light grey background, flat lighting, no shadows. Name the colour of each clothing piece.
- Watch for image tools mirroring the right view to produce the left (straps and weapons swap sides).
  Send only genuine views.

### 3.2 Generation
- Split the sheet into `view_front.png`, `view_right.png`, `view_back.png`, one view per file, at equal height.
- Tripo multiview takes up to 4 slots (front, left, back, right). Front is required, minimum 2 views.
- **Each image goes in the slot matching the side it shows.** A wrong slot produces artefacts such as a second
  face on the back of the head. Leave unused slots empty.
- Enable texture + PBR. Store the API key in an environment variable. Write a small client that
  uploads, starts the multiview task, polls and downloads the GLB.
- After download, render front and back and confirm which side the face is on.
- Cost savers: verify the views before submitting (a bad view means a paid redo); skip texture for background
  characters you'll colour flat in the engine.

### 3.3 Mesh cleanup (before any rigging)
1. Orient to the engine's forward axis, feet at Z=0, scale to target height, apply transforms.
   (Tripo GLBs arrive facing +X.)
2. **Merge vertices by distance**, then print the loose-part count. Duplicated seam vertices get
   different weights and split open when animated.
3. Recalculate normals. Report flipped faces, holes and zero-length normals (which show up as white
   discs or black triangles).
4. Decimate a copy to the budget, keep the UVs, and bake the base colour and a normal map from the original.
5. Render front, side and back on a 5 cm grid.

Triangle budgets: Roblox ≤20,000 per mesh (platform limit); Unity hero 40,000–70,000;
crowd copy ~3,000. Always make the crowd copy: in the source build, 238 full-res characters
on screen ran at 9 fps.

---

## 4. Rigging without stretched clothing

Problem: generators output one fused shell (coat welded to legs, sleeves to hands). Automatic
weights can't tell cloth from body, so raising an arm drags the coat and chest with it.

### 4.1 Split into parts
- Tag every face as a part: head, torso, arm L/R, hand L/R, leg L/R, plus clothing (coat, scarf,
  belt...).
- Classify by **texture colour and body position**. Colour alone mis-tags (e.g. a dark
  coat patch tagged as scarf moves with the scarf and leaves a hole).
- Where parts only touch (hand against coat, coat against leg), split the edge.
- Render each part in a flat colour, front and back, for checking.

### 4.2 Joint placement
- Render ortho front and side with a 5 cm grid and labelled axes.
- Write hips, spine, chest, neck, head, shoulders, elbows, wrists, knees, ankles and toes to
  `joints.json` (metres). Draw them as dots on the renders for checking.
- Verify before building bones: a shoulder 3 cm too high stretches the whole sleeve.
- Use Mixamo bone names (Hips, Spine, LeftArm, ...) so Unity Humanoid auto-maps the rig.
- Animals: same process with their own joints (spine, tail, four legs), imported as Generic.

### 4.3 Weight rules (rerunnable script)
Build the armature from joints.json. Long cloth below the hips gets 2 dedicated bones (front and back)
parented to Hips. Bind with automatic weights, then override in code:
- Torso and upper clothing (collar, scarf, coat body): 0 weight on all arm bones.
- Head bone influences only head + hair. Head is 100% on Head.
- Each hand is 100% on its hand bone.
- Belt, pouches, sash: 100% on Hips.
- Coat skirt goes on the cloth bones.
- Max 4 bones per vertex, then normalise.

Fallbacks and cautions:
- If automatic weights fail on a holey generated mesh, bind a voxel-remeshed copy and transfer the
  weights to the real mesh.
- **Never smooth weights across part boundaries.** It leaks hand weight into the coat and creates spikes.
  Smooth only within a part, around shoulders, elbows and knees.
- Known side-effect: these rules cut the worst stretch from 40× to 16× with arms raised 90°, but made
  the head turn and leg step worse (collar weighted to chest touching the head; hip weight running
  down the thighs). Fix those seams per vertex in 4.4.

### 4.4 Pose tests
- Poses: arms up 90°, arms forward 60°, a step with each leg, head turned 60°.
- For each pose, render front and side, and print:
  - The longest stretched edge compared with the rest pose.
  - The 10 worst vertices with their dominant bone.
- Fix the weights there, rerun, max 3 rounds, then report what remains.
- Keep shoulder rotations near the rest pose. Generated meshes have no spare armpit geometry and
  tear on large rotations.

---

## 5. Animation clips as code

### 5.1 Rules
- Store one rest pose for the armature. Every clip starts from it.
- Never copy clips from a rig with a different rest pose (this causes twisted knees and broken legs).
- Joint limits: knees and elbows bend one way only; wrist ≤60°; spine ≤30° per bone; head ≤70° left/right.
- 30 fps. For loops, the last frame equals the first.

### 5.2 Clip specs
- `idle.py`: 2 s loop, breathing plus a slight weight shift.
- `walk.py`: 1 s loop, exactly two footsteps, feet IK-planted during contact, hips bob 2 cm.
- Combat example `attack_1.py`: 0.8 s. Weapon parented to the right hand bone, shield to the left forearm.
  Key poses as joint angles: guard → wind-up → strike → follow-through → guard. Feet IK-locked.
  Render key poses and get user approval before adding in-betweens.
- Render a frame sheet for each clip.

### 5.3 Numeric validation, per clip
- Foot slide during planted contact (cm).
- Lowest vertex (must stay above the floor).
- Hip height range.
- First-vs-last frame difference for loops.
- Flag all failures and render a frame sheet. Visual review is still required.

---

## 6. Export

- FBX containing mesh, armature and all clips. **Apply Transform OFF** (Blender docs mark it
  unreliable with armatures; transforms were already applied in 3.3). Add Leaf Bones OFF. Scale 1.
- Re-import into an empty scene, play every clip, and print the bone count, triangle count and height.

**Unity**
- Humanoid for biped characters; Generic for animals (with a named root bone).
- Loop Time must be set in the import settings because FBX doesn't carry it.

**Roblox**
- File → Import 3D, rig type Custom.
- Enable "Keep Zero Influence Bones" if helper bones are used (e.g. weapon sockets); it's off by default.
- Bones: scale 1, rotation 0, root at origin, no skin weight on Root. Max 4 bones per vertex.
- Textures 1024 px; normal maps in OpenGL convention.
- Include a small probe cube and measure it after import, since the importer can rescale the whole file.

---

## 7. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Prop parts float / gaps | Perspective reference | 2.1, 2.2 |
| Session limit hit on one prop | Whole-prop prompts, large renders | 2.4 (one part per session, 768 px) |
| Second face on back of head | View in wrong multiview slot | 3.2 |
| Extra tail or limb | Generator only had the front view | Add back view |
| Prop melted into hand | Item held on sheet | 3.1 |
| Clothes stretch with arms | Torso/coat weighted to arm bones | 4.3 |
| Spike out of coat | Weights smoothed across parts | 4.3 |
| Head/hips tear when turning | Rigid part meets another bone's weight at seam | 4.4 |
| Twisted knees in clip | Clip from different rest pose | 5.1 |
| Boots point backwards | Foot orientation | Rotate foot 180° about shin before rigging |
| White discs / black triangles | Zero-length normals | 3.3 |
| Thin wires, text, logos missing | Generators drop fine detail | Build those parts in code |

---
