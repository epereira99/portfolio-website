"use client";

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useFrame, type ThreeEvent } from "@react-three/fiber";
import { Html, PointMaterial, useGLTF } from "@react-three/drei";
import {
  BufferAttribute, CanvasTexture, Euler, MeshBasicMaterial, Quaternion, SRGBColorSpace,
  type Group, type Material, type Mesh, type MeshStandardMaterial, type Object3D, type PointLight, type Points,
} from "three";
import { clone } from "three/examples/jsm/utils/SkeletonUtils.js";
import { CAMP_ITEMS, CHAT_NOTICE, STARTERS, type CampItemId } from "@/content/about";
import { toon, toonFigure } from "@/journey/diorama/toon";
import bubbleStyles from "@/ui/JourneyOverlay.module.css";
import { MAX_BUBBLES } from "@/ui/story";
import { PhotoZoom } from "@/ui/ProjectDialog";
import { useOpenProject } from "@/ui/useOpenProject";
import { campSpot, campView, leaveCamp, openThing, useCamp, useOpenThing } from "./camp";
import { MAX_QUESTION, askChat, failLine, linkSlug, type ChatImage, type ChatLink } from "./chat";
import styles from "./Campfire.module.css";

const WALKER_URL = "/models/walker.glb";
const CAMP_URL = "/models/camp.glb";

// A seeded scatter, so the camp looks the same on every visit.
const rand = (i: number) => {
  const x = Math.sin(i * 127.1) * 43758.5453;
  return x - Math.floor(x);
};

type Thing = "tv" | "tv_screen" | "snowboard" | "sporting" | "kit";
const THINGS: Thing[] = ["tv", "tv_screen", "snowboard", "sporting", "kit"];

/** The camp's model (tools/blender/lowpoly/camp.py, after art/references/campfire-art.png): the scenery on one node,
 * each flame tongue on its own (pivoting at its base), and each thing you can click on its own, its node moved to
 * the camp's origin and its place kept in userData.at, so the thing swells round its own middle under the pointer. */
type CampModel = { scenery: Object3D; flames: Object3D[]; things: Record<Thing, Object3D> };

/** The camp in the site's toon light, like the walk's scene: Blender's tones and soft shadow stay in the vertex colours
 * over each part's own colour (fixed: the camp is only ever seen in the journey's last light), and what glows (flames,
 * embers, the lantern) is drawn unlit. Done once per loaded model, which drei caches. */
function campModel(scene: Object3D): CampModel {
  if (scene.userData.camp) return scene.userData.camp as CampModel;
  const made = new Map<string, Material>();
  scene.traverse((o) => {
    const m = o as Mesh;
    if (!m.isMesh) return;
    const was = m.material as MeshStandardMaterial;
    if (!made.has(was.name)) {
      made.set(was.name, was.name === "glow"
        ? new MeshBasicMaterial({ vertexColors: true, toneMapped: false })
        : toon({ name: was.name, color: was.color, vertexColors: true }));
    }
    m.material = made.get(was.name)!;
    if (!m.geometry.attributes.normal) m.geometry.computeVertexNormals(); // exported without them, as the scene is
    m.castShadow = was.name !== "glow";
    m.receiveShadow = true;
  });
  const node = (name: string) => scene.getObjectByName(name)!;
  const things = Object.fromEntries(THINGS.map((name) => [name, node(name)])) as Record<Thing, Object3D>;
  for (const thing of Object.values(things)) {
    thing.userData.at = thing.position.toArray();
    thing.position.set(0, 0, 0);
  }
  const flames = scene.children.filter((o) => o.name.startsWith("flame_"));
  return (scene.userData.camp = { scenery: node("camp"), flames, things });
}

type ItemProps = {
  id: CampItemId;
  children: ReactNode;
  labelAt: [number, number, number];
  hovered: CampItemId | null;
  setHovered: (id: CampItemId | null) => void;
  position?: [number, number, number];
  rotation?: [number, number, number];
};

/** A thing by the fire you can click while at the camp: it swells a little under the pointer and names itself. */
function Item({ id, children, labelAt, hovered, setHovered, position, rotation }: ItemProps) {
  const group = useRef<Group>(null);
  const on = hovered === id;
  useFrame((_, dt) => {
    const g = group.current!;
    g.scale.setScalar(g.scale.x + ((on ? 1.08 : 1) - g.scale.x) * Math.min(dt * 12, 1));
  });
  const title = CAMP_ITEMS.find((i) => i.id === id)!.title;
  return (
    <group
      ref={group}
      position={position}
      rotation={rotation}
      onClick={(e: ThreeEvent<MouseEvent>) => {
        if (!campView.shown) return; // walking past, the camp is scenery
        e.stopPropagation();
        openThing(id);
      }}
      onPointerOver={(e: ThreeEvent<PointerEvent>) => {
        if (!campView.shown) return;
        e.stopPropagation();
        setHovered(id);
      }}
      onPointerOut={() => setHovered(null)}
    >
      {children}
      {on && (
        <Html position={labelAt} center zIndexRange={[20, 10]} style={{ pointerEvents: "none" }}>
          <span className={styles.label}>{title}</span>
        </Html>
      )}
    </group>
  );
}

// Sitting on the log: local bone turns on top of the rest pose, in radians. The log is low (its top 26 cm up), so his
// knees rise above his hips, thighs tilted up 0.33 and knees bent as much more to keep the shins upright: with level
// thighs, shin and foot (33.5 cm) put his soles 8 cm under the ground.
const SIT: Record<string, [number, number, number]> = {
  mixamorigSpine: [0.12, 0, 0],
  mixamorigLeftUpLeg: [1.83, 0, -0.12],
  mixamorigRightUpLeg: [1.83, 0, 0.12],
  mixamorigLeftLeg: [-1.78, 0, 0],
  mixamorigRightLeg: [-1.78, 0, 0],
  mixamorigLeftArm: [0.5, 0, 1.0],
  mixamorigRightArm: [0.5, 0, -1.0],
  mixamorigLeftForeArm: [0, 0, 0.6],
  mixamorigRightForeArm: [0, 0, -0.6],
};

/** Him on his log, facing the road (the camera) and turned a little toward the fire; only there while you visit,
 * since on the road he's the one walking. */
function Him() {
  const walker = useGLTF(WALKER_URL);
  const group = useRef<Group>(null);
  const figure = useMemo(() => {
    const s = clone(walker.scene); // his own copy: the journey's walk keeps the original
    toonFigure(s);
    for (const [name, [x, y, z]] of Object.entries(SIT)) {
      s.getObjectByName(name)?.quaternion.multiply(new Quaternion().setFromEuler(new Euler(x, y, z)));
    }
    return s;
  }, [walker.scene]);
  useFrame(() => void (group.current!.visible = campView.shown));
  return (
    <group ref={group}>
      <primitive object={figure} position={[0, -0.3, 0]} rotation={[0, Math.PI + 0.3, 0]} />
    </group>
  );
}

const EMBERS = 30;
const FIRE_AT: [number, number, number] = [1.15, 0, 0.95]; // where the fire burns in the camp (camp.py's FIRE)

/** Sparks rising off the fire, drifting as they go, and starting again at the logs. */
function Embers() {
  const points = useRef<Points>(null);
  const positions = useMemo(() => new BufferAttribute(new Float32Array(EMBERS * 3), 3), []);
  useFrame(({ clock }) => {
    const t = clock.elapsedTime;
    for (let i = 0; i < EMBERS; i++) {
      const life = (t * (0.25 + rand(i) * 0.2) + rand(i + 7)) % 1;
      const sway = Math.sin(t * 2 + i) * 0.12 * life;
      positions.setXYZ(i, (rand(i + 3) - 0.5) * 0.4 + sway, 0.4 + life * 2.4, (rand(i + 5) - 0.5) * 0.4 + sway * 0.5);
    }
    // eslint-disable-next-line react-hooks/immutability -- three.js state, not React state
    positions.needsUpdate = true;
  });
  return (
    <points ref={points} frustumCulled={false}>
      <bufferGeometry attributes={{ position: positions }} />
      <PointMaterial transparent depthWrite={false} color="#ffb347" size={0.05} sizeAttenuation toneMapped={false} />
    </points>
  );
}

/** The fire's life: its tongues (the model's, each pivoting at its base) licking up on their own beats, its light
 * flickering, sparks rising; all still under reduced motion. */
function Fire({ reduced, flames }: { reduced: boolean; flames: Object3D[] }) {
  const light = useRef<PointLight>(null);
  useFrame(({ clock }) => {
    if (reduced) return;
    const t = clock.elapsedTime;
    light.current!.intensity = 6 + Math.sin(t * 11) * 0.6 + Math.sin(t * 17.3) * 0.4;
    flames.forEach((f, i) => {
      f.scale.y = 1 + Math.sin(t * (6 + rand(i) * 6) + i * 2) * 0.22; // each tongue licks up on its own beat
      f.scale.x = f.scale.z = 1 - Math.sin(t * 9 + i) * 0.08;
    });
  });
  return (
    <>
      {flames.map((f) => (
        <primitive key={f.name} object={f} />
      ))}
      <group position={FIRE_AT}>
        {/* no shadows from the fire: a point light's would redraw the whole world six more times a frame */}
        <pointLight ref={light} position={[0, 0.7, 0]} color="#ff9a4a" intensity={6} distance={8} decay={1.6} />
        {!reduced && <Embers />}
      </group>
    </>
  );
}

/** The TV's screen (its own node in the model, with UVs across it), lit from within by snow. */
function Screen({ reduced, screen }: { reduced: boolean; screen: Object3D }) {
  const tex = useMemo(() => {
    const c = document.createElement("canvas");
    c.width = 64;
    c.height = 48;
    const t = new CanvasTexture(c);
    t.colorSpace = SRGBColorSpace;
    return t;
  }, []);
  const last = useRef(-1);
  useEffect(() => {
    const snow = new MeshBasicMaterial({ map: tex, toneMapped: false, color: "#cfe3ff" });
    screen.traverse((o) => {
      if ((o as Mesh).isMesh) (o as Mesh).material = snow;
    });
    return () => snow.dispose();
  }, [screen, tex]);
  // Snow on the screen, redrawn a dozen times a second (once, and still, under reduced motion).
  // eslint-disable-next-line react-hooks/immutability -- three.js state, not React state
  useFrame(({ clock }) => {
    if (reduced && last.current >= 0) return;
    if (clock.elapsedTime - last.current < 0.08) return;
    last.current = clock.elapsedTime;
    const g = (tex.image as HTMLCanvasElement).getContext("2d")!;
    const img = g.createImageData(64, 48);
    for (let i = 0; i < img.data.length; i += 4) {
      const v = 90 + Math.random() * 165;
      img.data.set([v * 0.85, v * 0.92, v, 255], i);
    }
    g.putImageData(img, 0, 0);
    // eslint-disable-next-line react-hooks/immutability -- three.js state, not React state
    tex.needsUpdate = true;
  });
  return <primitive object={screen} />;
}

/** His camp in the 3D world, off the road near the journey's end: the model (fire, lean-to, woodpile, his things) in
 * the camp's own frame (he sits at the origin, +Z toward the road and the camera), he on his log, the fire alive, and
 * his things there to click. Drawn inside DioramaWalk's canvas. */
export function Camp() {
  const [hovered, setHovered] = useState<CampItemId | null>(null);
  const reduced = useMemo(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches, []);
  const spot = useMemo(() => campSpot(), []);
  const { scene } = useGLTF(CAMP_URL);
  const { scenery, flames, things } = useMemo(() => campModel(scene), [scene]);
  useEffect(() => {
    document.body.style.cursor = hovered ? "pointer" : "";
    return () => void (document.body.style.cursor = "");
  }, [hovered]);
  const item = { hovered, setHovered };
  const at = (thing: Thing) => things[thing].userData.at as [number, number, number];

  return (
    <group position={[spot.x, 0, spot.z]} rotation={[0, spot.yaw, 0]}>
      <primitive object={scenery} />
      <Fire reduced={reduced} flames={flames} />
      <Him />
      {(["sporting", "kit"] as const).map((id) => (
        <Item key={id} id={id} {...item} position={at(id)} labelAt={[0, 0.5, 0]}>
          <primitive object={things[id]} />
        </Item>
      ))}
      <Item id="snowboard" {...item} position={at("snowboard")} labelAt={[0, 0.95, 0]}>
        <primitive object={things.snowboard} />
      </Item>
      <Item id="tv" {...item} position={at("tv")} labelAt={[0, 1.0, 0]}>
        <primitive object={things.tv} />
        <Screen reduced={reduced} screen={things.tv_screen} />
      </Item>
    </group>
  );
}

type Answer = { bubbles: string[]; links: ChatLink[]; images: ChatImage[] };

/** The page's side of the camp: the fade there and back, the way back to the journey, the things as buttons (for
 * keyboards and screen readers), his bubble about whichever thing you last clicked, and asking him anything: his
 * answer in speech bubbles, the photos it mentions (or his thinking) in a thought bubble. */
export function CampScreen() {
  const camp = useCamp();
  const openId = useOpenThing();
  const item = camp ? CAMP_ITEMS.find((i) => i.id === openId) : undefined;
  const { open } = useOpenProject();
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState(false);
  const [thinking, setThinking] = useState(false);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [big, setBig] = useState<ChatImage | null>(null); // the photo enlarged, as on a project's polaroids
  const pending = useRef<AbortController | null>(null);

  async function ask(q: string) {
    q = q.trim();
    if (!q || thinking) return;
    openThing(null); // his answer takes the place of whatever thing he was talking about
    setQuestion("");
    setAsked(true);
    setThinking(true);
    setAnswer({ bubbles: [], links: [], images: [] });
    const ctrl = (pending.current = new AbortController());
    try {
      await askChat(
        q,
        (e) => {
          if (e.event === "bubble") setThinking(false);
          setAnswer((a) =>
            e.event === "bubble" ? { ...a!, bubbles: [...a!.bubbles, e.data.text] }
            : e.event === "links" ? { ...a!, links: e.data }
            : e.event === "images" ? { ...a!, images: e.data }
            : a,
          );
        },
        ctrl.signal,
      );
    } catch (err) {
      if (!ctrl.signal.aborted) setAnswer({ bubbles: [failLine((err as { status?: number }).status)], links: [], images: [] });
    } finally {
      setThinking(false);
    }
  }

  const said = item ? [item.body] : (answer?.bubbles ?? []);
  const links = item ? [] : (answer?.links ?? []);
  const images = item ? [] : (answer?.images ?? []);
  // A fade to black and back each time the camp comes or goes; the world swaps what it draws under the black.
  const [seen, setSeen] = useState(camp);
  const [fades, setFades] = useState(0);
  if (seen !== camp) {
    setSeen(camp);
    setFades((f) => f + 1);
  }

  useEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const swap = setTimeout(() => (campView.shown = camp), reduced ? 0 : 450);
    if (!camp) return () => clearTimeout(swap);
    const root = document.documentElement;
    root.style.overflow = "hidden"; // the journey holds its place while you sit by the fire
    return () => {
      clearTimeout(swap);
      root.style.overflow = "";
      openThing(null);
      pending.current?.abort(); // leaving mid-answer: drop it
    };
  }, [camp]);

  return (
    <>
      {fades > 0 && <div key={fades} className={styles.fade} aria-hidden />}
      {camp && (
        <>
          <h1 className={styles.hidden}>About me</h1>
          <button type="button" className={styles.back} onClick={leaveCamp}>
            ← Back to the journey
          </button>
          {/* the things as buttons for keyboards and screen readers only: on screen, you click the things themselves */}
          <nav className={styles.things} aria-label="Things by the fire">
            {CAMP_ITEMS.map((i) => (
              <button key={i.id} type="button" className={styles.thing} onClick={() => openThing(i.id)}>
                {i.title}
              </button>
            ))}
          </nav>
          {/* he tells you about the thing you clicked, in a bubble beside him like on the road */}
          {/* ...and answers what you ask him there, a sentence a bubble */}
          <aside className={`${bubbleStyles.bubbles} ${styles.campBubbles}`} aria-live="polite">
            {said.slice(-MAX_BUBBLES).map((text, i, shown) => (
              <p className={bubbleStyles.bubble} data-testid="bubble" key={`${item?.id ?? "a"}-${said.length - shown.length + i}`}>
                {text}
                {i === shown.length - 1 &&
                  links.map((l) => {
                    const slug = linkSlug(l.url);
                    return (
                      slug && (
                        <button key={l.url} type="button" className={styles.readMore} onClick={() => open(slug)}>
                          Read more: {l.title}
                        </button>
                      )
                    );
                  })}
              </p>
            ))}
          </aside>
          {/* what he's picturing: the photos his answer mentions, or the dots while he thinks */}
          <aside className={styles.thought} aria-live="polite" hidden={!thinking && images.length === 0}>
            {thinking ? (
              <span className={styles.dots} role="status" aria-label="Thinking">
                <i />
                <i />
                <i />
              </span>
            ) : (
              images.map((img) => (
                // the button carries keyboard and screen-reader use; the figure catches clicks on the caption too
                <figure key={img.src} className={styles.photo} onClick={() => setBig(img)}>
                  <button type="button" aria-label="Enlarge photo">
                    {/* eslint-disable-next-line @next/next/no-img-element -- a photo the API picked, already sized webp */}
                    <img src={img.src} alt={img.alt} />
                  </button>
                  {img.caption && <figcaption>{img.caption}</figcaption>}
                </figure>
              ))
            )}
          </aside>
          {big && <PhotoZoom photo={big} onClose={() => setBig(null)} />}
          <form
            className={styles.chat}
            onSubmit={(e) => {
              e.preventDefault();
              ask(question);
            }}
          >
            {!asked && (
              <div className={styles.starters}>
                {STARTERS.map((q) => (
                  <button key={q} type="button" className={styles.thing} onClick={() => ask(q)}>
                    {q}
                  </button>
                ))}
              </div>
            )}
            <div className={styles.ask}>
              <label htmlFor="camp-ask" className={styles.hidden}>
                Ask me anything
              </label>
              <input
                id="camp-ask"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                maxLength={MAX_QUESTION}
                placeholder="Ask me anything…"
                autoComplete="off"
                enterKeyHint="send"
              />
              <button type="submit" disabled={thinking || !question.trim()}>
                Ask
              </button>
            </div>
            <p className={styles.notice}>{CHAT_NOTICE}</p>
          </form>
        </>
      )}
    </>
  );
}

useGLTF.preload(WALKER_URL);
useGLTF.preload(CAMP_URL);
